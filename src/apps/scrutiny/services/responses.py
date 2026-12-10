"""The filer's answers to raised flags, and resubmission (spec 0024 #5.2, #5.3).

Corrections and re-uploads are recorded from ``apps.cases`` changes, never
reported by the filer. Two answers are given directly: *explain*, and for a
flagged oath *record again at signing* (``WILL_RERECORD``); explaining an oath
keeps it as filed. The latest answer decides the flag's status: one that
undoes the change (a value set back to the flagged one, the flagged document
put back) leaves the flag unanswered again.

An oath is recorded again only at re-signing, after the correction is
submitted; that recording adds ``RERECORDED`` to its flag as a record and
leaves the flag's status alone.
"""

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import NotFound

from apps.api.errors import BusinessError
from apps.cases.models import Case, CaseStatus

from .. import errors, ports
from ..enums import ANSWERS, FlagStatus, FlagTarget, ResponseKind, RoundDecision, RoundStage
from ..models import ScrutinyFlagResponse, ScrutinyRound
from .flags import current_target
from .rounds import UNRESOLVED


def _correction_round(case_id, quiet=False):
    """Return the locked case in correction and the round that sent it back.

    A case not in correction is refused, or with ``quiet`` gives ``(None, None)``.
    """
    try:
        case = ports.lock_case(case_id)
    except Case.DoesNotExist as exc:
        if quiet:
            return None, None
        raise NotFound("Case not found.") from exc
    if case.status != CaseStatus.PENDING_CORRECTION:
        if quiet:
            return None, None
        raise BusinessError(errors.ROUND_NOT_OPEN, "This case is not open for correction.")
    round_ = ScrutinyRound.objects.filter(case=case).order_by("-created_at").first()
    if round_ is None and quiet:
        # Put in correction by something other than a send back (an admin, a shell).
        return None, None
    return case, round_


def _respond(flag, actor, kind, *, whole=False, **fields):
    """Record ``kind`` on ``flag`` and set its status from it.

    ``whole`` is for a write of a whole party: it carries no value of the
    flagged field, so it can never be the flagged value put back.
    """
    response = ScrutinyFlagResponse.objects.create(
        flag=flag, kind=kind, responded_by=actor, responded_at=timezone.now(), **fields
    )
    undone = not whole and _undoes(flag, response)
    flag.status = FlagStatus.RAISED if undone else FlagStatus.RESPONDED
    flag.save()
    return response


def _undoes(flag, response):
    """Whether ``response`` puts back what was flagged, so the flag is unanswered again."""
    if response.kind == ResponseKind.CORRECTED and flag.target_type == FlagTarget.FIELD:
        return _blank(response.value_after) == _blank(flag.value_at_flag)
    if response.kind == ResponseKind.REUPLOADED:
        # A file belongs to one case document only, so the flagged one put back is that document.
        return str(response.document_id) == flag.target_ref
    return False


def _blank(value):
    # A cleared value arrives as "" or as nothing.
    return None if value == "" else value


def record_field_change(case_id, field_ref, section, old, new, actor, *, records=()):
    """Record a correction of ``field_ref`` against its raised flag, or the flag on ``section``.

    Receiver of ``case_field_changed``. ``field_ref`` is None for a change with
    no field of its own (a party, an item added or removed), which only a
    section flag answers, or, for a party edit, the field flags on the party's
    ``records``: a party is written whole, so the write cannot say which of its
    values changed. An advocate has no records; a change to one answers every
    field flag in ``ADV``. A change outside correction is ignored.
    """
    with transaction.atomic():
        case, round_ = _correction_round(case_id, quiet=True)
        if case is None:
            return None
        open_flags = round_.flags.filter(status__in=UNRESOLVED)
        flag = None
        if field_ref is not None:
            flag = open_flags.filter(target_type=FlagTarget.FIELD, target_ref=field_ref).first()
        if flag is None and section:
            flag = open_flags.filter(target_type=FlagTarget.SECTION, target_ref=section).first()
        if flag is None and field_ref is None and section in ports.PARTY_SECTIONS:
            field_flags = open_flags.filter(target_type=FlagTarget.FIELD, section_id=section)
            if section in ports.RECORD_SECTIONS:
                field_flags = [
                    field_flag
                    for field_flag in field_flags
                    if ports.split_ref(field_flag.target_ref)[1] in records
                ]
            answered = [
                _respond(field_flag, actor, ResponseKind.CORRECTED, whole=True)
                for field_flag in field_flags
            ]
            return answered[0] if answered else None
        if flag is None:
            return None
        return _respond(flag, actor, ResponseKind.CORRECTED, value_after=new)


def record_document_replaced(case_id, old_document_id, new_document_id, actor):
    """Record a re-upload against the flag on the replaced document.

    Receiver of ``case_document_replaced``. A replacement outside correction is ignored.
    """
    with transaction.atomic():
        case, round_ = _correction_round(case_id, quiet=True)
        if case is None:
            return None
        old = str(old_document_id)
        flags = round_.flags.filter(status__in=UNRESOLVED, target_type=FlagTarget.DOCUMENT)
        # The flagged document, or the upload that last replaced it.
        flag = next(
            (
                flag
                for flag in flags.order_by("created_at")
                if old in (flag.target_ref, current_target(flag))
            ),
            None,
        )
        if flag is None:
            return None
        return _respond(flag, actor, ResponseKind.REUPLOADED, document_id=new_document_id)


def latest_answer(flag):
    """Return the flag's latest answer, skipping the ``RERECORDED`` record, or None."""
    answers = [response for response in flag.responses.all() if response.kind in ANSWERS]
    return answers[-1] if answers else None


def record_oath_recorded(case_id, oath_id, actor):
    """Record that an oath the filer chose to record again was recorded at re-signing.

    Receiver of ``case_oath_recorded``. Adds ``RERECORDED`` to the oath's flag
    in the latest send back at Scrutiny when that flag's latest response is
    ``WILL_RERECORD``; the flag stays ``RESPONDED``. Any other recording, such
    as a first one at filing, is ignored.
    """
    with transaction.atomic():
        try:
            case = ports.lock_case(case_id)
        except Case.DoesNotExist:
            return None
        round_ = (
            ScrutinyRound.objects.filter(
                case=case, stage=RoundStage.SCRUTINY, decision=RoundDecision.SENT_BACK
            )
            .order_by("-created_at")
            .first()
        )
        if round_ is None:
            return None
        flag = round_.flags.filter(
            status=FlagStatus.RESPONDED, target_type=FlagTarget.OATH, target_ref=str(oath_id)
        ).first()
        if flag is None:
            return None
        latest = flag.responses.order_by("-responded_at", "-created_at").first()
        if latest is None or latest.kind != ResponseKind.WILL_RERECORD:
            return None
        return ScrutinyFlagResponse.objects.create(
            flag=flag,
            kind=ResponseKind.RERECORDED,
            responded_by=actor,
            responded_at=timezone.now(),
        )


def _raised_flag(round_, flag_id):
    flag = round_.flags.filter(pk=flag_id, status__in=UNRESOLVED).first()
    if flag is None:
        raise NotFound("Flag not found.")
    return flag


def explain(case_id, flag_id, actor, note):
    """Answer a raised flag without changing anything; the court sees it as contested.

    For an oath this keeps it as filed: it is not recorded again at signing.
    """
    note = (note or "").strip()
    if not note:
        raise BusinessError(errors.EXPLANATION_REQUIRED, field="note")
    with transaction.atomic():
        _case, round_ = _correction_round(case_id)
        flag = _raised_flag(round_, flag_id)
        return _respond(flag, actor, ResponseKind.EXPLAINED, note=note)


def will_rerecord(case_id, flag_id, actor):
    """Answer a flagged oath: its complainant records it again at signing (``SCR-18``, ``OTH-5``).

    Nothing is recorded now; the oath can only be recorded at re-signing,
    after the correction is submitted. Any other flag is refused ``E09023``.
    Giving this or *explain* again switches the answer; the latest stands.
    """
    with transaction.atomic():
        _case, round_ = _correction_round(case_id)
        flag = _raised_flag(round_, flag_id)
        if flag.target_type != FlagTarget.OATH:
            raise BusinessError(errors.RERECORD_NOT_FOR_TARGET)
        return _respond(flag, actor, ResponseKind.WILL_RERECORD)


def submit_correction(case_id, actor):
    """Send the corrected case on to be signed again (#5.3).

    ``apps.cases`` clears every earlier signature, so all signers sign the
    corrected filing (``LIFE-13``). After a scrutiny send back every flag must
    be answered (``E09022``, with the ids); a date marked by the chain is
    answered when its source is. After a registration send back at least one
    change is needed (``E09012``). The filing must still be complete (``E07005``).

    Cases asks again at signing only for the oaths the filer chose to record
    again (``WILL_RERECORD``); an oath kept as filed carries over.
    """
    with transaction.atomic():
        case, round_ = _correction_round(case_id)
        scope = ports.correction_scope(case) or {}
        oaths_to_record = []
        if scope.get("mode") == "ALL":
            if not scope.get("changed"):
                raise BusinessError(errors.NOTHING_TO_RESUBMIT)
        else:
            unanswered = unanswered_flags(round_)
            if unanswered:
                ids = ", ".join(str(flag.pk) for flag in unanswered)
                raise BusinessError(
                    errors.FLAGS_UNANSWERED,
                    f"Answer every flag before resubmitting. {len(unanswered)} not answered: {ids}.",
                )
            oaths_to_record = _oaths_to_record(round_)
        ports.send_to_signing(case, oaths_to_record)
    return case


def _oaths_to_record(round_):
    """Return the oath ids whose flag in ``round_`` is answered ``WILL_RERECORD`` (#5.3)."""
    flags = round_.flags.filter(
        status=FlagStatus.RESPONDED, target_type=FlagTarget.OATH
    ).prefetch_related("responses")
    return [
        flag.target_ref
        for flag in flags.order_by("created_at")
        if (answer := latest_answer(flag)) and answer.kind == ResponseKind.WILL_RERECORD
    ]


def unanswered_flags(round_):
    """Return the flags ``round_`` sent back that are not answered, oldest first (#5.3).

    A date marked by the chain is answered when its source is: the filing's
    own date-order checks make the filer fix any that no longer fits.
    """
    flags = {
        flag.pk: flag for flag in round_.flags.filter(status__in=UNRESOLVED).order_by("created_at")
    }

    def answered(flag):
        if flag.status == FlagStatus.RESPONDED:
            return True
        source = flags.get(flag.auto_marked_by_id)
        return source is not None and answered(source)

    return [flag for flag in flags.values() if not answered(flag)]
