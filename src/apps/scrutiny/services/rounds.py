"""Rounds and the decisions that close them (spec 0024 #4, #6).

Each decision locks the open round, checks the actor's court action at the
round's establishment (spec 0029 #10.1), then locks the case and moves it, in
one transaction (#9.4). Access is read when the action is taken, never
snapshotted (#2.2).
"""

import logging
import uuid

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.api.errors import BusinessError
from apps.cases.models import CaseStatus
from apps.organizations import access
from apps.organizations import selectors as court

from .. import court_actions as actions
from .. import errors, ports
from ..checks import routing
from ..enums import FlagStatus, FlagTarget, RoundDecision, RoundStage, RoutingReason
from ..models import ScrutinyFlag, ScrutinyRound
from ..selectors import prefilled_courtroom

logger = logging.getLogger(__name__)

# The duty each stage's Start belongs to: any one of its actions (spec 0029 #3.3).
STAGE_ACTIONS = {
    RoundStage.SCRUTINY: actions.SCRUTINY_STAGE,
    RoundStage.REGISTRATION: actions.REGISTRATION_STAGE,
}
# Sent to the filer and not yet resolved; carried into the next round (#4.1).
UNRESOLVED = (FlagStatus.RAISED, FlagStatus.RESPONDED)


def open_round(case, visit_id=None, routing_reason=""):
    """Open the round for the stage ``case`` has just entered (#4.1), or return the open one.

    Numbered by visit of that stage. A scrutiny round after a send back is
    ``RESUBMITTED``; a registration round keeps the courtroom and type chosen
    at Forward. Every unresolved flag of the previous round is carried over as
    a draft, and the correction scope is closed. Returns None when the case is
    in no stage.

    Raises ``SCRUTINY_NOT_CONFIGURED`` when the deployment names no
    establishment, so the transition that moved the case rolls back instead of
    leaving it in a stage with no round, where nobody can see or act on it.
    """
    stage = ports.STATUS_STAGE.get(case.status)
    if stage is None:
        return None
    with transaction.atomic():
        current = ScrutinyRound.objects.filter(case=case, decision="").first()
        if current is not None:
            return current
        previous = ScrutinyRound.objects.filter(case=case).order_by("-created_at").first()
        if previous is not None:
            establishment_id = previous.establishment_id
        else:
            # The ROUTING rule names it once, at the first round (#2.5).
            routed = routing.establishment_for(case)
            establishment_id = routed.pk if routed else None
        if establishment_id is None:
            logger.error(
                "event=SCRUTINY_ROUND_NOT_OPENED case=%s reason=the routing rule named no active establishment",
                case.pk,
            )
            raise BusinessError(errors.SCRUTINY_NOT_CONFIGURED)
        fields = {}
        if stage == RoundStage.REGISTRATION and previous is not None:
            fields = {
                "courtroom_id": previous.courtroom_id,
                "registration_type": previous.registration_type,
            }
        elif previous is not None and previous.decision == RoundDecision.SENT_BACK:
            routing_reason = RoutingReason.RESUBMITTED
        round_ = ScrutinyRound.objects.create(
            case=case,
            stage=stage,
            number=ScrutinyRound.objects.filter(case=case, stage=stage).count() + 1,
            visit_id=visit_id or uuid.uuid4(),
            establishment_id=establishment_id,
            routing_reason=routing_reason,
            **fields,
        )
        if previous is not None:
            _carry_forward(previous, round_)
        ports.place_case(case, establishment_id)
        ports.close_correction(case)
    return round_


def _carry_forward(previous, round_):
    """Copy each unresolved flag of ``previous`` into ``round_`` as a draft; mark it ``CARRIED``.

    Unresolved: raised or responded, or a carried draft that travelled with a
    forwarded case. Date-chain and field–document links are kept between copies.
    """
    carried = list(
        previous.flags.filter(
            Q(status__in=UNRESOLVED) | Q(status=FlagStatus.DRAFT, carried_from__isnull=False)
        ).order_by("created_at")
    )
    copies = {}
    for flag in carried:
        copies[flag.pk] = ScrutinyFlag.objects.create(
            round=round_,
            target_type=flag.target_type,
            target_ref=flag.target_ref,
            target_label=flag.target_label,
            section_id=flag.section_id,
            reason_code=flag.reason_code,
            note=flag.note,
            value_at_flag=flag.value_at_flag,
            carried_from=flag,
            status=FlagStatus.DRAFT,
        )
        flag.status = FlagStatus.CARRIED
        flag.save()
    for flag in carried:
        copy = copies[flag.pk]
        copy.auto_marked_by = copies.get(flag.auto_marked_by_id)
        copy.linked_flag = copies.get(flag.linked_flag_id)
        if copy.auto_marked_by or copy.linked_flag:
            copy.save()


def lock_open_round(case_id, stage):
    """Return the case's open round of ``stage``, locked; ``E09001`` when there is none."""
    round_ = (
        ScrutinyRound.objects.select_for_update()
        .select_related("case")
        .filter(case_id=case_id, decision="")
        .first()
    )
    if round_ is None or round_.stage != stage:
        raise BusinessError(errors.ROUND_NOT_OPEN)
    return round_


def require(actor, round_, action):
    """Refuse ``actor`` unless allowed ``action`` at the round's establishment (``E09008``)."""
    access.require(actor, action, round_.establishment_id, error=errors.ROLE_REQUIRED)


def lock_case(case_id, expected_version=None):
    """Lock the case after its round (#9.4); ``412 E08005`` when ``If-Match`` is stale."""
    case = ports.lock_case(case_id)
    if expected_version is not None and expected_version != ports.workflow_version(case):
        raise BusinessError(ports.WORKFLOW_STALE)
    return case


def unresolved_count(round_):
    """Return how many flags of the open round are still unresolved: its carried drafts."""
    return round_.flags.filter(status=FlagStatus.DRAFT, carried_from__isnull=False).count()


def start(case_id, actor, stage):
    """Record who first started the stage's open round (#4.2). Repeat calls change nothing."""
    with transaction.atomic():
        round_ = lock_open_round(case_id, stage)
        access.require_any(
            actor, STAGE_ACTIONS[stage], round_.establishment_id, error=errors.ROLE_REQUIRED
        )
        if round_.started_by_id is None:
            round_.started_by, round_.started_at = actor, timezone.now()
            round_.save()
    return round_


def send_back(case_id, actor, *, expected_version=None):
    """Raise every draft flag and send the case to the filer for correction (#4.3)."""
    with transaction.atomic():
        round_ = lock_open_round(case_id, RoundStage.SCRUTINY)
        require(actor, round_, actions.SEND_BACK)
        case = lock_case(case_id, expected_version)
        drafts = list(round_.flags.filter(status=FlagStatus.DRAFT))
        if not drafts:
            raise BusinessError(errors.NOTHING_TO_SEND_BACK)
        for flag in drafts:
            flag.status = FlagStatus.RAISED
            flag.save()
        ports.open_for_correction(case, _marked_scope(case, drafts), round_.id)
        _decide(round_, actor, RoundDecision.SENT_BACK)
        ports.move_case(case, CaseStatus.PENDING_CORRECTION)
    return round_


def _marked_scope(case, flags):
    """Return what a scrutiny send back opens: the flagged targets and the delay fields (#5.1).

    A party is written whole, so a field flag on one opens that party's record
    (``records``: ``ACC[1]``), or, for an advocate, the ``ADV`` section. Adding
    or removing a party still needs a flag on its section.
    """

    def targets(target_type):
        return [flag.target_ref for flag in flags if flag.target_type == target_type]

    party_flags = [
        flag
        for flag in flags
        if flag.target_type == FlagTarget.FIELD and flag.section_id in ports.PARTY_SECTIONS
    ]
    records = [
        f"{flag.section_id}[{ports.split_ref(flag.target_ref)[1]}]"
        for flag in party_flags
        if flag.section_id in ports.RECORD_SECTIONS
    ]
    party_sections = [
        flag.section_id for flag in party_flags if flag.section_id not in ports.RECORD_SECTIONS
    ]
    return {
        "mode": "MARKED",
        "fields": targets(FlagTarget.FIELD),
        "sections": list(dict.fromkeys(targets(FlagTarget.SECTION) + party_sections)),
        "records": list(dict.fromkeys(records)),
        "documents": targets(FlagTarget.DOCUMENT),
        "oaths": targets(FlagTarget.OATH),
        "required": _delay_fields(case),
    }


def _delay_fields(case):
    # Required whether or not they were flagged (REF-05, REF-06).
    return list(ports.DELAY_FIELDS) if ports.delay_alert(case) else []


def forward(
    case_id,
    actor,
    *,
    courtroom_id=None,
    registration_type="",
    acknowledge_open_items=False,
    expected_version=None,
):
    """Forward the case to the Case registerer (#4.4); for someone not allowed to register here."""
    return _decide_at_scrutiny(
        case_id,
        actor,
        False,
        courtroom_id,
        registration_type,
        acknowledge_open_items,
        expected_version,
    )


def register_at_scrutiny(
    case_id,
    actor,
    *,
    courtroom_id=None,
    registration_type="",
    acknowledge_open_items=False,
    expected_version=None,
):
    """Register the case at Scrutiny (#4.4); for someone allowed both to forward and to register."""
    return _decide_at_scrutiny(
        case_id,
        actor,
        True,
        courtroom_id,
        registration_type,
        acknowledge_open_items,
        expected_version,
    )


def _decide_at_scrutiny(
    case_id, actor, register, courtroom_id, registration_type, acknowledge, expected_version
):
    with transaction.atomic():
        round_ = lock_open_round(case_id, RoundStage.SCRUTINY)
        # Choosing the courtroom is part of Forward and Register (SCR-16): no action of its own.
        require(actor, round_, actions.FORWARD)
        # Whoever may also register at this establishment registers instead (SCR-11).
        if register != court.can(actor, actions.REGISTER, round_.establishment_id):
            raise BusinessError(errors.ACTION_NOT_FOR_ROLES)
        case = lock_case(case_id, expected_version)
        courtroom = _choose_courtroom(round_, courtroom_id)
        type_code, stored_type = _choose_registration_type(
            round_.establishment_id, registration_type
        )
        open_items = _acknowledged_open_items(round_, acknowledge)
        for flag in round_.flags.filter(status=FlagStatus.DRAFT, carried_from__isnull=True):
            flag.status = FlagStatus.WITHDRAWN
            flag.save()
        ports.set_court(case, courtroom.pk)
        round_.courtroom_id, round_.registration_type = courtroom.pk, stored_type
        decision = RoundDecision.REGISTERED if register else RoundDecision.FORWARDED
        _decide(
            round_,
            actor,
            decision,
            open_items_acknowledged=bool(open_items),
            open_items_at_decision=open_items,
        )
        if register:
            ports.register_case(case, type_code, actor)
        else:
            ports.move_case(case, CaseStatus.PENDING_REGISTRATION)
    return round_


def _choose_courtroom(round_, courtroom_id):
    """Return the courtroom for Forward or Register (``SCR-16``).

    One sent must be an active courtroom of the establishment. Omitted, the
    pre-filled one is used while still active, else the only courtroom.
    """
    rooms = ports.courtrooms(round_.establishment_id)
    if courtroom_id is not None:
        for room in rooms:
            if str(room.pk) == str(courtroom_id):
                return room
    else:
        room = prefilled_courtroom(round_, rooms)
        if room is not None:
            return room
        if len(rooms) == 1:
            return rooms[0]
    raise BusinessError(errors.COURTROOM_REQUIRED, field="courtroom_id")


def _choose_registration_type(establishment_id, code, preselected=""):
    """Return ``(type to number from, type to store on the round)`` (``SCR-13``).

    With one type the choice is not shown and nothing is stored; with several,
    one must be chosen, or kept from Forward when registering.
    """
    types = ports.registration_types(establishment_id)
    code = code or preselected
    if len(types) == 1 and code in ("", types[0].code):
        return types[0].code, ""
    if len(types) > 1 and code in {kind.code for kind in types}:
        return code, code
    raise BusinessError(errors.REGISTRATION_TYPE_REQUIRED, field="registration_type")


def _acknowledged_open_items(round_, acknowledged):
    """Return the round's unresolved items, refusing ``E09006`` unless they are acknowledged."""
    count = unresolved_count(round_)
    if count and not acknowledged:
        raise BusinessError(
            errors.OPEN_ITEMS_NOT_ACKNOWLEDGED,
            f"The case has {count} open item{'s' if count != 1 else ''}; "
            "acknowledge them to continue.",
        )
    return count


def register(
    case_id,
    actor,
    *,
    courtroom_id=None,
    registration_type="",
    acknowledge_open_items=False,
    expected_version=None,
):
    """Register a forwarded case (#6.1): Forward's courtroom and type may be changed; both are final."""
    with transaction.atomic():
        round_ = lock_open_round(case_id, RoundStage.REGISTRATION)
        require(actor, round_, actions.REGISTER)
        case = lock_case(case_id, expected_version)
        courtroom = _choose_courtroom(round_, courtroom_id)
        type_code, stored_type = _choose_registration_type(
            round_.establishment_id, registration_type, preselected=round_.registration_type
        )
        open_items = _acknowledged_open_items(round_, acknowledge_open_items)
        if case.court_id != courtroom.pk:
            ports.set_court(case, courtroom.pk)
        round_.courtroom_id, round_.registration_type = courtroom.pk, stored_type
        _decide(
            round_,
            actor,
            RoundDecision.REGISTERED,
            open_items_acknowledged=bool(open_items),
            open_items_at_decision=open_items,
        )
        ports.register_case(case, type_code, actor)
    return round_


def registration_send_back(case_id, actor, comment, *, expected_version=None):
    """Send a forwarded case to the filer with one comment, everything but the oath open (#6.2)."""
    with transaction.atomic():
        round_ = lock_open_round(case_id, RoundStage.REGISTRATION)
        require(actor, round_, actions.REGISTRATION_SEND_BACK)
        case = lock_case(case_id, expected_version)
        comment = (comment or "").strip()
        if not comment:
            raise BusinessError(errors.SEND_BACK_COMMENT_REQUIRED, field="comment")
        scope = {"mode": "ALL", "required": _delay_fields(case)}
        ports.open_for_correction(case, scope, round_.id)
        _decide(round_, actor, RoundDecision.SENT_BACK, comment=comment)
        ports.move_case(case, CaseStatus.PENDING_CORRECTION)
    return round_


def _decide(round_, actor, decision, **fields):
    round_.decision, round_.decided_by, round_.decided_at = decision, actor, timezone.now()
    for name, value in fields.items():
        setattr(round_, name, value)
    round_.save()
