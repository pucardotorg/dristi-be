"""Read models: the lists, the details, history and the filer's correction view (spec 0024 #7).

Lists are split in two: ``*_list`` returns the filtered, ordered rounds and
the tab counts, for the view to paginate; ``*_rows`` turns one page of rounds
into rows with a fixed number of queries (case columns from one batched
summary call, flag counts from one aggregate).
"""

import datetime
from collections import defaultdict

from django.db.models import Case as Choice
from django.db.models import Count, DateTimeField, Exists, F, OuterRef, Q, Subquery, When
from django.utils import timezone
from rest_framework.exceptions import NotFound

from apps.cases.models import CaseParticipant, CaseStatus
from apps.core import services as configuration
from apps.organizations import selectors as court
from apps.organizations.models import Organization

from . import case_selectors, ports
from . import court_actions as actions
from .checks.service import evaluate_checks
from .enums import ANSWERS, FlagStatus, FlagTarget, ResponseKind, RoundDecision, RoundStage
from .models import ScrutinyFlag, ScrutinyRound

TABS = ("registry", "advocate", "closed")
CLAIMED = ("me", "unassigned", "anyone")
CLOSED_TAB_DAYS = 30

STAGE_LABELS = {
    "AWAITING_SCRUTINY": "Awaiting scrutiny",
    "UNDER_SCRUTINY": "Under scrutiny",
    "AWAITING_RESCRUTINY": "Awaiting re-scrutiny",
    "SENT_BACK": "Sent back",
    "FORWARDED": "Forwarded",
    "REGISTERED": "Registered",
}
LIST_STAGES = tuple(STAGE_LABELS)
# ``waiting_days`` ascending is the most recent first.
REGISTRATION_ORDERING = {
    "-waiting_days": ("case__filed_at", "case__filing_number"),
    "waiting_days": ("-case__filed_at", "case__filing_number"),
}
# Every status a flag can be in once it has been sent to the filer.
SENT = (FlagStatus.RAISED, FlagStatus.RESPONDED, FlagStatus.CARRIED, FlagStatus.RESOLVED)
# Sent to the filer and not yet settled by the officer's next decision (#4.5).
UNSETTLED = (FlagStatus.RAISED, FlagStatus.RESPONDED)


# Shared pieces


def _local(moment):
    return timezone.localdate(moment) if moment else None


def _day(moment):
    """``13 Jul``, as the history writes dates."""
    day = _local(moment)
    return f"{day.day} {day:%b}" if day else ""


def _items(count):
    return f"{count} item{'' if count == 1 else 's'}"


def _person(user):
    return {"id": user.pk, "name": user.name} if user else None


def response_view(response):
    return {
        "kind": response.kind,
        "note": response.note,
        "value_after": response.value_after,
        # Null under a section flag, which does not say which field changed.
        "value_after_label": ports.value_label(response.flag.target_ref, response.value_after),
        "document_id": response.document_id,
        "responded_at": response.responded_at,
        # An explanation without a change is contested (#3.6).
        "contested": response.kind == ResponseKind.EXPLAINED,
    }


def _last_response(flag):
    """Return the flag's latest answer, skipping an oath's ``RERECORDED`` record (#5.2)."""
    answers = [response for response in flag.responses.all() if response.kind in ANSWERS]
    return answers[-1] if answers else None


def _rerecorded(flag):
    """Return the ``RERECORDED`` record after the flag's latest answer, or None."""
    responses = list(flag.responses.all())
    latest = responses[-1] if responses else None
    return latest if latest is not None and latest.kind == ResponseKind.RERECORDED else None


def _chain(flag):
    """Return the earlier flags this one raises again, newest first."""
    history, item = [], flag.carried_from
    while item is not None:
        history.append(
            {
                "flag_id": item.pk,
                "round": item.round.number,
                "stage": item.round.stage,
                "note": item.note,
                "status": item.status,
                "responses": [response_view(response) for response in item.responses.all()],
            }
        )
        item = item.carried_from
    return history


def flag_view(flag):
    return {
        "id": flag.pk,
        "target_type": flag.target_type,
        "target_ref": flag.target_ref,
        "target_label": flag.target_label,
        "section_id": flag.section_id,
        "reason_code": flag.reason_code,
        "note": flag.note,
        "value_at_flag": flag.value_at_flag,
        "value_at_flag_label": ports.value_label(flag.target_ref, flag.value_at_flag),
        "status": flag.status,
        "auto_marked_by": flag.auto_marked_by_id,
        "linked_flag": flag.linked_flag_id,
        "carried_from": flag.carried_from_id,
        "resolved_at": flag.resolved_at,
        "responses": [response_view(response) for response in flag.responses.all()],
        "history": _chain(flag),
    }


def _round_flags(round_):
    return list(
        round_.flags.exclude(status=FlagStatus.WITHDRAWN)
        .select_related("carried_from__round")
        .prefetch_related("responses", "carried_from__responses")
        .order_by("created_at")
    )


def _round_summary(case):
    """``"3 rounds · 1 item open since 7 Jul"``: since the earliest open item was first raised.

    Open: sent back and not yet settled by the officer's decision; one raised
    again stays open through its source until then, and through its own copy
    once that is sent. Dates marked by the chain are not counted.
    """
    count = ScrutinyRound.objects.filter(case=case).count()
    text = f"{count} round{'' if count == 1 else 's'}"
    open_items = list(
        ScrutinyFlag.objects.filter(
            round__case=case, status__in=UNSETTLED, auto_marked_by__isnull=True
        ).select_related("round", "carried_from__round")
    )
    if not open_items:
        return text
    raised = []
    for flag in open_items:
        root = flag
        while root.carried_from is not None:
            root = root.carried_from
        raised.append(root.round.decided_at)
    return f"{text} · {_items(len(open_items))} open since {_day(min(filter(None, raised)))}"


def _courtroom(courtroom_id):
    room = Organization.objects.filter(pk=courtroom_id).only("name").first()
    return {"id": room.pk, "name": room.name} if room else None


def prefilled_courtroom_id(round_):
    """Return the latest courtroom chosen on ``round_``'s case, or None (``SCR-16``, #2.5).

    The round's own when it has one (a registration round copies Forward's),
    else that of the latest earlier round with one: send back never clears it.
    Read from the rounds, never ``case.court_id``, which may be the filer's draft court.
    """
    if round_.courtroom_id:
        return round_.courtroom_id
    return (
        ScrutinyRound.objects.filter(
            case_id=round_.case_id, created_at__lt=round_.created_at, courtroom_id__isnull=False
        )
        .order_by("-created_at")
        .values_list("courtroom_id", flat=True)
        .first()
    )


def prefilled_courtroom(round_, rooms):
    """Return the pre-filled courtroom among ``rooms`` (the active ones), or None (#2.5)."""
    chosen = prefilled_courtroom_id(round_)
    return next((room for room in rooms if chosen and str(room.pk) == str(chosen)), None)


def _choices(round_):
    rooms = ports.courtrooms(round_.establishment_id)
    room = prefilled_courtroom(round_, rooms)
    return {
        "courtroom": {"id": room.pk, "name": room.name} if room else None,
        "courtrooms": [{"id": room.pk, "name": room.name} for room in rooms],
        "registration_types": [
            {"code": kind.code, "label": kind.label}
            for kind in ports.registration_types(round_.establishment_id)
        ],
    }


def allowed_actions(round_, held):
    """Return what the caller may do: the round's stage combined with their actions there (#7.2).

    ``held`` is the action codes the caller is allowed at the round's
    establishment (``organizations.selectors.actions_of``). Each step is
    offered when its service would allow it.
    """
    if not round_.is_open:
        return []

    def allowed(*needed):
        return all(action.code in held for action in needed)

    if round_.stage == RoundStage.SCRUTINY:
        offered = []
        if allowed(actions.FLAG):
            offered.append("flag")
        if allowed(actions.SEND_BACK):
            offered.append("send_back")
        # Forward is never offered to someone who would forward to themselves (SCR-11).
        if allowed(actions.FORWARD):
            offered.append("register" if allowed(actions.REGISTER) else "forward")
        stage = actions.SCRUTINY_STAGE
    else:
        offered = []
        if allowed(actions.REGISTER):
            offered.append("register")
        if allowed(actions.REGISTRATION_SEND_BACK):
            offered.append("send_back")
        stage = actions.REGISTRATION_STAGE
    # Start is the duty's first step: any action of the stage allows it (spec 0029 #3.3).
    if not round_.started_by_id and any(action.code in held for action in stage):
        offered.insert(0, "start")
    return offered


# Lists (#7.1, #7.3)


def _latest_rounds():
    latest = (
        ScrutinyRound.objects.filter(case=OuterRef("case")).order_by("-created_at").values("pk")[:1]
    )
    return ScrutinyRound.objects.filter(pk=Subquery(latest))


def _search(rounds, text):
    # An institution's own name, which the list shows, or the person acting for it.
    names = CaseParticipant.objects.active().filter(
        Q(name_at_filing__icontains=text) | Q(entity_name_at_filing__icontains=text),
        case=OuterRef("case"),
    )
    return rounds.filter(
        Q(case__filing_number__icontains=text)
        | Q(case__case_number__icontains=text)
        | Exists(names)
    )


def _tab_filter(tab, closed_since):
    if tab == "registry":
        return Q(stage=RoundStage.SCRUTINY, decision="")
    if tab == "advocate":
        return Q(decision=RoundDecision.SENT_BACK)
    # Forwarded (now at registration) or registered, recently.
    moved_on = Q(
        stage=RoundStage.SCRUTINY,
        decision__in=(RoundDecision.FORWARDED, RoundDecision.REGISTERED),
    ) | Q(stage=RoundStage.REGISTRATION, decision__in=("", RoundDecision.REGISTERED))
    return moved_on & Q(waiting_from__gte=closed_since)


def scrutiny_list(user, *, establishment_ids, tab="registry", claimed="anyone", search=""):
    """Return ``{"counts", "rounds"}`` for the scrutiny officer's list (#7.1), of the establishments.

    One row per case, from its latest round: *with registry* while its
    scrutiny round is open, *with advocate* once sent back, *closed* once
    forwarded or registered within ``scrutiny.closed_tab_days``. Longest
    waiting first, then filing number.
    """
    rounds = _latest_rounds().annotate(
        # Waiting since the round opened (registry, forwarded) or was decided.
        waiting_from=Choice(
            When(decision="", then=F("created_at")),
            When(
                stage=RoundStage.REGISTRATION,
                decision=RoundDecision.REGISTERED,
                then=F("created_at"),
            ),
            default=F("decided_at"),
            output_field=DateTimeField(),
        )
    )
    rounds = rounds.filter(establishment_id__in=establishment_ids)
    if claimed == "me":
        rounds = rounds.filter(started_by=user)
    elif claimed == "unassigned":
        rounds = rounds.filter(started_by__isnull=True)
    if search and search.strip():
        rounds = _search(rounds, search.strip())
    days = configuration.get_int("scrutiny", "closed_tab_days", CLOSED_TAB_DAYS)
    closed_since = timezone.now() - datetime.timedelta(days=days)
    counts = rounds.aggregate(
        **{name: Count("pk", filter=_tab_filter(name, closed_since)) for name in TABS}
    )
    page = (
        rounds.filter(_tab_filter(tab, closed_since))
        .select_related("case", "started_by")
        .order_by("waiting_from", "case__filing_number")
    )
    return {"counts": counts, "rounds": page}


def _flag_stats(rounds):
    """Return per round: the items it sent back, and of the previous round's, how many were answered or contested.

    A send back's items are its own flags; answered and contested are read
    from the flags the previous round sent back, by each one's latest answer.
    Dates marked by the chain are not counted.
    """
    round_ids = [round_.pk for round_ in rounds]
    earlier = (
        ScrutinyRound.objects.filter(case_id__in={round_.case_id for round_ in rounds})
        .values_list("pk", "case_id", "created_at")
        .order_by("created_at")
    )
    previous, last = {}, {}
    for pk, case_id, _created in earlier:
        previous[pk] = last.get(case_id)
        last[case_id] = pk
    wanted = set(round_ids) | {previous.get(pk) for pk in round_ids} - {None}
    flags = (
        ScrutinyFlag.objects.filter(
            round_id__in=wanted, status__in=SENT, auto_marked_by__isnull=True
        )
        .prefetch_related("responses")
        .order_by("created_at")
    )
    by_round = defaultdict(list)
    for flag in flags:
        by_round[flag.round_id].append(flag)
    stats = defaultdict(lambda: {"answered": 0, "contested": 0, "raised": 0, "sent": 0})
    for pk in round_ids:
        sent = by_round.get(previous.get(pk), [])
        latest = [_last_response(flag) for flag in sent]
        stats[pk] = {
            "raised": len(by_round.get(pk, [])),
            "sent": len(sent),
            "answered": sum(1 for response in latest if response is not None),
            "contested": sum(
                1
                for response in latest
                if response is not None and response.kind == ResponseKind.EXPLAINED
            ),
        }
    return stats


def _stage_and_reason(round_, summary, stat):
    """Return the list's stage and its reason line (#7.1)."""
    if round_.decision == RoundDecision.SENT_BACK:
        # A registration send back raises no items, only the registerer's comment.
        if round_.stage == RoundStage.REGISTRATION:
            return "SENT_BACK", "Sent back at registration"
        return "SENT_BACK", f"Sent back with {_items(stat['raised'])}"
    if round_.decision == RoundDecision.REGISTERED:
        return "REGISTERED", summary["case_number"] or ""
    if round_.stage == RoundStage.REGISTRATION or round_.decision:
        return "FORWARDED", ""
    if round_.started_by_id:
        return "UNDER_SCRUTINY", ""
    if round_.number == 1:
        return (
            "AWAITING_SCRUTINY",
            round_.get_routing_reason_display() if round_.routing_reason else "",
        )
    if stat["contested"]:
        return "AWAITING_RESCRUTINY", f"{_items(stat['contested'])} contested"
    if stat["sent"] and stat["answered"] == stat["sent"]:
        return "AWAITING_RESCRUTINY", "All items answered"
    return "AWAITING_RESCRUTINY", ""


def scrutiny_rows(rounds, today=None):
    """Return the list rows for one page of ``scrutiny_list`` rounds."""
    rounds = list(rounds)
    today = today or timezone.localdate()
    summaries = case_selectors.get_case_summaries({round_.case_id for round_ in rounds})
    stats = _flag_stats(rounds)
    rows = []
    for round_ in rounds:
        summary = summaries[round_.case_id]
        stage, reason = _stage_and_reason(round_, summary, stats[round_.pk])
        rows.append(
            {
                "case_id": round_.case_id,
                "filing_number": summary["filing_number"],
                "parties": summary["parties"],
                "case_type": summary["case_type"],
                "stage": stage,
                "stage_label": STAGE_LABELS[stage],
                "reason": reason,
                "advocate": summary["advocate"],
                "with": _person(round_.started_by),
                "waiting_days": (today - _local(round_.waiting_from)).days,
                "round": round_.number,
                # Tasks come with the 0011 engine.
                "task_id": None,
            }
        )
    return rows


def registration_list(user, *, establishment_ids, search="", ordering="-waiting_days"):
    """Return the open registration rounds of the establishments for the Case registerer (#7.3)."""
    rounds = ScrutinyRound.objects.filter(
        stage=RoundStage.REGISTRATION, decision="", establishment_id__in=establishment_ids
    )
    if search and search.strip():
        rounds = _search(rounds, search.strip())
    order = REGISTRATION_ORDERING.get(ordering, REGISTRATION_ORDERING["-waiting_days"])
    return rounds.select_related("case").order_by(*order)


def registration_rows(rounds, today=None):
    """Return the list rows for one page of ``registration_list`` rounds."""
    rounds = list(rounds)
    today = today or timezone.localdate()
    summaries = case_selectors.get_case_summaries({round_.case_id for round_ in rounds})
    rooms = Organization.objects.in_bulk({round_.courtroom_id for round_ in rounds} - {None})
    rows = []
    for round_ in rounds:
        summary = summaries[round_.case_id]
        room = rooms.get(round_.courtroom_id)
        submitted = summary["submitted_at"]
        rows.append(
            {
                "case_id": round_.case_id,
                "case_name": summary["parties"],
                "filing_number": summary["filing_number"],
                "advocates": summary["advocates"],
                "days_since_submitted": (today - submitted).days if submitted else None,
                "days_since_cleared": (today - _local(round_.created_at)).days,
                "courtroom": {"id": room.pk, "name": room.name} if room else None,
                "registration_type": round_.registration_type,
                "round": round_.number,
            }
        )
    return rows


# Details (#7.2, #7.4)


def scrutiny_detail(case, round_, user, today=None):
    """Return one filing as the Scrutiny officer sees it, for ``round_`` (#7.2)."""
    today = today or timezone.localdate()
    summary = case_selectors.get_case_summary(case)
    catalogue = ports.fields(case, today)
    flags = _round_flags(round_)
    live = {(flag.target_type, flag.target_ref): flag.pk for flag in flags}
    sections = case_selectors.get_filing_view(case, catalogue)
    for section in sections:
        for group in section["groups"]:
            for field in group["fields"]:
                field["flag_id"] = live.get((FlagTarget.FIELD, field["ref"]))
    bundle = case_selectors.get_bundle(case)
    for item in bundle:
        document_id = item["document_id"]
        item["flag_id"] = document_id and live.get((FlagTarget.DOCUMENT, str(document_id)))
    previous = (
        ScrutinyRound.objects.filter(case=case, created_at__lt=round_.created_at)
        .order_by("-created_at")
        .first()
    )
    # Each flag of the previous round raised again here, by its draft (#4.5).
    raised_again = {
        flag.carried_from_id: flag.pk
        for flag in flags
        if flag.status == FlagStatus.DRAFT and flag.carried_from_id is not None
    }
    # Not while the filer is still correcting: the round on screen is then the
    # one sent back, and what they changed so far is not submitted.
    returned = (
        round_.is_open and previous is not None and previous.decision == RoundDecision.SENT_BACK
    )
    establishment = Organization.objects.filter(pk=round_.establishment_id).first()
    detail = {
        "case": {
            "id": case.pk,
            "filing_number": summary["filing_number"],
            "parties": summary["parties"],
            "submitted_at": summary["submitted_at"],
            "advocate": summary["advocate"],
        },
        "round": {
            "id": round_.pk,
            "stage": round_.stage,
            "number": round_.number,
            "started_by": _person(round_.started_by),
            "summary": _round_summary(case),
        },
        "sections": sections,
        "bundle": bundle,
        "checklist": case_selectors.checklist(case),
        "alerts": case_selectors.missing_facts_alerts(case)
        + evaluate_checks(establishment, case_selectors.check_facts(case, today)),
        **_choices(round_),
        "flags": {
            "draft": [flag_view(flag) for flag in flags if flag.status == FlagStatus.DRAFT],
            "raised_last_round": [
                {**flag_view(flag), "raised_again_flag_id": raised_again.get(flag.pk)}
                for flag in (_round_flags(previous) if previous else [])
                if flag.status in SENT
            ],
        },
        "field_changes": ports.field_changes(case, previous.decided_at) if returned else [],
        "allowed_actions": allowed_actions(round_, court.actions_of(user, round_.establishment_id)),
        "workflow_version": ports.workflow_version(case),
    }
    if ports.oath_required(case):
        detail["oaths"] = ports.oaths(case)
    paper_upload = case_selectors.paper_upload_reason(case)
    if paper_upload is not None:
        detail["paper_upload"] = paper_upload
    return detail


def registration_detail(case, round_, user, today=None):
    """Return a forwarded case as the Case registerer sees it (#7.4)."""
    today = today or timezone.localdate()
    rounds = list(
        ScrutinyRound.objects.filter(case=case)
        .select_related("decided_by", "started_by")
        .order_by("created_at")
    )
    scrutiny_rounds = [item for item in rounds if item.stage == RoundStage.SCRUTINY]
    forwarded = next(
        (
            item
            for item in reversed(scrutiny_rounds)
            if item.decision == RoundDecision.FORWARDED and item.created_at < round_.created_at
        ),
        None,
    )
    if round_.stage != RoundStage.REGISTRATION or forwarded is None:
        raise NotFound("No registration for this case.")
    entered, cleared = _local(scrutiny_rounds[0].created_at), _local(forwarded.decided_at)
    return {
        "case": {"id": case.pk, **_case_block(case)},
        "summary": case_selectors.get_registration_summary(case),
        "scrutiny": {
            "cleared_by": _person(forwarded.decided_by),
            "round_count": len(scrutiny_rounds),
            "days_taken": (cleared - entered).days,
            "rounds": [
                _round_brief(item) for item in rounds if item.created_at < round_.created_at
            ],
        },
        "timeline": case_selectors.get_registration_timeline(case, entered, cleared, today),
        **_choices(round_),
        "registration_type": round_.registration_type,
        "allowed_actions": allowed_actions(round_, court.actions_of(user, round_.establishment_id)),
        "workflow_version": ports.workflow_version(case),
    }


def _case_block(case):
    summary = case_selectors.get_case_summary(case)
    return {
        "filing_number": summary["filing_number"],
        "parties": summary["parties"],
        "submitted_at": summary["submitted_at"],
        "advocates": summary["advocates"],
    }


def _round_brief(round_):
    return {
        "id": round_.pk,
        "stage": round_.stage,
        "number": round_.number,
        "started_by": _person(round_.started_by),
        "decision": round_.decision,
        "decided_by": _person(round_.decided_by),
        "decided_at": round_.decided_at,
        "item_count": round_.flags.filter(status__in=SENT, auto_marked_by__isnull=True).count()
        if round_.decision == RoundDecision.SENT_BACK
        else 0,
    }


# History (#7.5)


def _sent_items(round_):
    return [
        flag
        for flag in _round_flags(round_)
        if flag.status in SENT and flag.auto_marked_by_id is None
    ]


def _history_item(flag):
    """One item of a send back: what was wrong and how the filer answered in that round."""
    answer = None if flag.status == FlagStatus.RAISED else _last_response(flag)
    return {
        "flag_id": flag.pk,
        "target_type": flag.target_type,
        "target_ref": flag.target_ref,
        "target_label": flag.target_label,
        "reason_code": flag.reason_code,
        "note": flag.note,
        "value_at_flag": flag.value_at_flag,
        "value_at_flag_label": ports.value_label(flag.target_ref, flag.value_at_flag),
        "answer": {
            "kind": answer.kind if answer else None,
            "text": _answer_text(flag, answer),
            "at": answer.responded_at if answer else None,
            "note": answer.note if answer else "",
        },
    }


def _answer_text(flag, answer):
    """``corrected 13 Jul``, ``kept as filed 13 Jul``, ``not answered`` (#7.5)."""
    if answer is None:
        return "not answered"
    if answer.kind == ResponseKind.WILL_RERECORD:
        recorded = _rerecorded(flag)
        if recorded is None:
            return "to be recorded again at signing"
        return f"re-recorded {_day(recorded.responded_at)}"
    if answer.kind == ResponseKind.EXPLAINED and flag.target_type == FlagTarget.OATH:
        return f"kept as filed {_day(answer.responded_at)}"
    verb = {
        ResponseKind.CORRECTED: "corrected",
        ResponseKind.REUPLOADED: "re-uploaded",
        ResponseKind.EXPLAINED: "explained",
    }[answer.kind]
    return f"{verb} {_day(answer.responded_at)}"


def history(case, for_filer=False):
    """Return the round timeline and its header summary (#7.5).

    The filing side sees the same timeline without the court staff's names.
    Each send back lists its items with what was wrong and the filer's answer
    in that round. There is no separate trail for a flag across rounds: a flag
    raised again is a new item under the next send back.
    """
    rounds = list(
        ScrutinyRound.objects.filter(case=case)
        .select_related("started_by", "decided_by")
        .order_by("created_at")
    )
    entries = []
    if case.filed_at:
        entries.append(_entry("FILED", case.filed_at, f"Filed · {case.created_by.name}"))
    previous = None
    for round_ in rounds:
        entries += _round_entries(case, round_, previous, for_filer)
        previous = round_
    return {
        "summary": _round_summary(case) if rounds else "",
        "entries": entries,
    }


def _round_entries(case, round_, previous, for_filer):
    entries = []
    scrutiny = round_.stage == RoundStage.SCRUTINY
    if scrutiny and previous is not None and previous.decision == RoundDecision.SENT_BACK:
        items = _sent_items(previous) if previous.stage == RoundStage.SCRUTINY else []
        answered = sum(1 for flag in items if _last_response(flag))
        contested = sum(
            1
            for flag in items
            if (response := _last_response(flag)) and response.kind == ResponseKind.EXPLAINED
        )
        resubmitted = "Resubmitted"
        if items:
            resubmitted += f" · {_items(answered)} answered"
        entries.append(_entry("RESUBMITTED", round_.created_at, resubmitted, round_))
        entries.append(
            _entry(
                "RETURNED",
                round_.created_at,
                f"Returned to scrutiny · {_items(contested)} contested",
                round_,
            )
        )
    elif scrutiny and previous is None:
        routed = "Routed to scrutiny"
        if round_.routing_reason:
            routed += f" · {round_.get_routing_reason_display()}"
        entries.append(_entry("ROUTED", round_.created_at, routed, round_))
    if round_.started_at:
        started = f"{'Scrutiny' if scrutiny else 'Registration'} started"
        if not for_filer:
            started += f" · {round_.started_by.name}"
        entries.append(_entry("STARTED", round_.started_at, started, round_))
    if round_.decision == RoundDecision.SENT_BACK and scrutiny:
        items = _sent_items(round_)
        entry = _entry(
            "SENT_BACK",
            round_.decided_at,
            f"Sent back with {_items(len(items))} · round {round_.number}",
            round_,
        )
        entry["items"] = [_history_item(flag) for flag in items]
        entries.append(entry)
    elif round_.decision == RoundDecision.SENT_BACK:
        entry = _entry(
            "SENT_BACK_AT_REGISTRATION", round_.decided_at, "Sent back at registration", round_
        )
        entry["comment"] = round_.comment
        entries.append(entry)
    elif round_.decision == RoundDecision.FORWARDED:
        room = _courtroom(round_.courtroom_id)
        text = f"Forwarded · {room['name']}" if room else "Forwarded"
        entries.append(_entry("FORWARDED", round_.decided_at, text, round_))
    elif round_.decision == RoundDecision.REGISTERED:
        text = f"Registered · {case.case_number}" if case.case_number else "Registered"
        room = _courtroom(round_.courtroom_id)
        text = f"{text} · {room['name']}" if room else text
        entries.append(_entry("REGISTERED", round_.decided_at, text, round_))
    return entries


def _entry(kind, at, text, round_=None):
    return {
        "kind": kind,
        "at": at,
        "text": text,
        "round": round_.number if round_ else None,
        "stage": round_.stage if round_ else None,
    }


# Filer correction view (#7.6)


def _direct_answers(flag):
    """The answers the filer gives an item directly, besides changing it (#5.2).

    Every item may be explained. A flagged oath offers *Record again at
    signing* (``WILL_RERECORD``) and *Keep as filed* (``EXPLAINED``).
    """
    if flag.target_type == FlagTarget.OATH:
        return [ResponseKind.WILL_RERECORD, ResponseKind.EXPLAINED]
    return [ResponseKind.EXPLAINED]


def corrections(case):
    """Return the items of the latest send back, as the filing side corrects them.

    Grouped as the screen groups them: *Flags — advocate fixes* and *Document
    issues — advocate re-uploads*; for a registration send back, the Case
    registerer's comment instead. ``open`` says whether the case is still in
    correction, and per item whether its target may be changed. ``open_refs``,
    ``open_sections``, ``open_records``, ``open_advocates`` and ``open_poa`` are
    everything a ``MARKED`` correction opens, flagged or not; all empty when
    ``mode`` is ``ALL``.
    """
    round_ = ScrutinyRound.objects.filter(case=case).order_by("-created_at").first()
    empty = {
        "open": False,
        "mode": None,
        "round": None,
        "comment": "",
        "open_refs": [],
        "open_sections": [],
        "open_records": [],
        "open_advocates": [],
        "open_poa": [],
        "flags": [],
        "document_issues": [],
    }
    if round_ is None or round_.decision != RoundDecision.SENT_BACK:
        return empty
    in_correction = case.status == CaseStatus.PENDING_CORRECTION
    view = {**empty, "open": in_correction, "round": round_.number}
    if round_.stage == RoundStage.REGISTRATION:
        return {**view, "mode": "ALL", "comment": round_.comment}
    scope = (ports.correction_scope(case) or {}) if in_correction else {}
    scoped = {
        FlagTarget.FIELD: set(scope.get("fields", [])),
        FlagTarget.SECTION: set(scope.get("sections", [])),
        FlagTarget.DOCUMENT: set(scope.get("documents", [])),
        FlagTarget.OATH: set(scope.get("oaths", [])),
    }
    view["mode"] = "MARKED"
    view["open_refs"] = sorted(ports.open_refs(case, scope))
    view["open_sections"] = sorted(scope.get("sections", []))
    view["open_records"] = sorted(scope.get("records", []))
    view["open_advocates"] = sorted(scope.get("advocates_for", []))
    view["open_poa"] = sorted(scope.get("poa_for", []))
    for flag in _round_flags(round_):
        if flag.status not in SENT:
            continue
        response = _last_response(flag)
        item = {
            "id": flag.pk,
            "target_type": flag.target_type,
            "target_ref": flag.target_ref,
            "target_label": flag.target_label,
            "section_id": flag.section_id,
            "reason_code": flag.reason_code,
            "note": flag.note,
            "status": flag.status,
            "auto_marked_by": flag.auto_marked_by_id,
            "response": response_view(response) if response else None,
            "open": flag.target_ref in scoped[flag.target_type],
            "answers": _direct_answers(flag),
        }
        group = "document_issues" if flag.target_type == FlagTarget.DOCUMENT else "flags"
        view[group].append(item)
    return view
