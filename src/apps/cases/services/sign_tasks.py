"""The e-filing Sign task, wired to the task store (spec 0041 #5).

``apps.cases`` opens, completes and expires its own Sign tasks in the
transaction of the filing action that caused them; no task ever moves a case
(§20.1). Users are resolved from a slot the way ``signing.signer_q`` matches a
signer: the participant's own account when linked, else every active account
whose mobile is the participant's number on the case (spec 0041 #5.3).
"""

import logging

from django.conf import settings

from apps.messaging.tasks import enqueue_sms
from apps.users.models import Role, User
from apps.workflows.enums import CaseSide, ClosedReason, ReferenceType, TaskStatus
from apps.workflows.models import CaseTask
from apps.workflows.services.tasks import TaskService, court_today

from ..models import CaseContact, ContactType, SigningOption
from .signing import (
    ADVOCATE,
    PARTICIPANT,
    advocate_user_ids,
    package_round,
    required_signatories,
)

logger = logging.getLogger(__name__)

TASK_KEY = "sign_complaint"
SIGNING_SMS = "CASE_FILING_SIGNATURE_PENDING_SMS"

_REFERENCE_TYPE = {
    PARTICIPANT: ReferenceType.CASE_PARTICIPANT,
    ADVOCATE: ReferenceType.ADVOCATE,
}


def _reference(slot):
    """The task reference of ``slot`` (spec 0041 #5.1, spec 0044 #10).

    A participant slot, or an advocate slot keyed by the advocate
    (``PER_ADVOCATE``), names that id; an advocate slot per representation
    (``PER_REPRESENTATION``) names the representation, so one advocate's two
    slots keep two tasks.
    """
    if slot.kind == ADVOCATE and slot.key != slot.advocate_id:
        return (ReferenceType.REPRESENTATION, slot.key)
    return (_REFERENCE_TYPE[slot.kind], slot.key)


def _primary_mobile(participant_id):
    """The participant's first mobile number on the case (``signer_q``'s rule)."""
    return (
        CaseContact.objects.active()
        .filter(case_participant_id=participant_id, contact_type=ContactType.MOBILE_NUMBER)
        .order_by("ordinal")
        .values_list("value", flat=True)
        .first()
    )


def may_act(users):
    """Leave out accounts that may never act on a filing task.

    A clerk cannot sign or act for a party (``ROLE-08``, spec 0041 #5.3, #5.4),
    and a deactivated account acts on nothing.
    """
    return users.filter(is_active=True).exclude(role=Role.CLERK)


def participant_users(case, participant_id):
    """The accounts that may act as an active participant (spec 0041 #5.3).

    Their own account when their person is linked; else every active account
    whose mobile equals the participant's primary number on the case; else none
    yet. Never a clerk.
    """
    participant = (
        case.participants.active().select_related("person").filter(pk=participant_id).first()
    )
    if participant is None:
        return []
    if participant.person_id and participant.person.user_id:
        return list(may_act(User.objects.filter(pk=participant.person.user_id)))
    mobile = _primary_mobile(participant_id)
    if not mobile:
        return []
    return list(may_act(User.objects.filter(mobile_number=mobile)).order_by("pk"))


def slot_users(case, slot):
    """The accounts that may act on ``slot`` (spec 0041 #5.3, spec 0044 #10).

    An advocate slot's advocate, by their own account only, while it is
    active, approved and not a clerk's (``ROLE-07``, ``ROLE-08``).
    """
    if slot.kind == ADVOCATE:
        user_id = advocate_user_ids([slot]).get(slot.key)
        return list(User.objects.filter(pk=user_id)) if user_id else []
    return participant_users(case, slot.key)


def refresh_sign_task_users(case, participant_id):
    """Re-resolve the users of a participant's live Sign task (spec 0041 #7).

    Called when an account verifies a signatory's number by OTP, so the task
    shows for them.
    An archived task is still live (#2.4) and is refreshed too. Returns the
    task, or ``None`` when there is none.
    """
    task = CaseTask.objects.filter(
        case=case,
        task__task_key=TASK_KEY,
        reference_type=ReferenceType.CASE_PARTICIPANT,
        reference_id=participant_id,
        status__in=(TaskStatus.OPEN, TaskStatus.ARCHIVED),
    ).first()
    if task is None:
        return None
    return TaskService.set_users(task, participant_users(case, participant_id))


def case_name(case):
    """The case's "A v. B" title, for a task name (spec 0041 #5.1, #5.4)."""
    from .. import selectors

    summary = selectors.task_case_summaries([case.pk]).get(case.pk)
    return summary.title if summary else str(case.pk)


def _open_slot_task(case, slot, title):
    """Open (idempotently) the Sign task for one slot."""
    return TaskService.open(
        case=case,
        task_key=TASK_KEY,
        users=slot_users(case, slot),
        reference=_reference(slot),
        due_date=court_today(),
        context={"case_id": str(case.pk), "case_name": title, "slot_label": slot.label},
        side=CaseSide.COMPLAINANT,
    )


def open_sign_tasks(case):
    """Open one ``sign_complaint`` per required slot at submit (spec 0041 #5.2).

    Digital signing only: a paper case opens *Record oath* tasks instead (not
    built yet), so no Sign tasks and no e-sign SMS go out for it (``SIG-11``).
    The package's stored slots are authoritative once it is built; see
    ``reconcile_sign_tasks``. Idempotent per slot, so safe to call again.
    """
    if case.signing_option == SigningOption.PHYSICAL:
        return []
    title = case_name(case)
    # The advocates' slots too, under the state's rule as it stands now; the
    # package freezes it when built, and ``reconcile_sign_tasks`` then aligns.
    return [_open_slot_task(case, slot, title) for slot in required_signatories(case)]


def reconcile_sign_tasks(case, package):
    """Make the open Sign tasks match the round's package slots (spec 0041 #3).

    The open package's stored slots decide the round, so when it is built we
    expire any open Sign task for a slot it no longer has and open one for a
    slot it gained — an admin edit between submit and package build can't leave
    a task that can never complete, or a slot with no task. A paper case has no
    Sign tasks, so any lingering one is expired.
    """
    if case.signing_option == SigningOption.PHYSICAL:
        return expire_sign_tasks(case, ClosedReason.NO_LONGER_RELEVANT)
    slots, _, state = package_round(package)
    # Compared by (reference type, id) across every slot kind, so a task for a
    # slot the package still needs is never expired here.
    slots = [slot for slot in slots if slot.key not in state.not_needed]
    wanted = {_reference(slot) for slot in slots}
    actionable = CaseTask.objects.filter(
        case=case, task__task_key=TASK_KEY, status__in=(TaskStatus.OPEN, TaskStatus.ARCHIVED)
    )
    for task in actionable:
        if (task.reference_type, task.reference_id) not in wanted:
            TaskService.expire_for(
                case=case,
                task_key=TASK_KEY,
                reference=(task.reference_type, task.reference_id),
                reason=ClosedReason.NO_LONGER_RELEVANT,
            )
    title = case_name(case)
    return [_open_slot_task(case, slot, title) for slot in slots if slot.key not in state.signed]


def complete_sign_task(case, slot, actor=None):
    """Complete the Sign task of a slot that has just signed (spec 0041 #5.2)."""
    return TaskService.complete_for(
        case=case, task_key=TASK_KEY, reference=_reference(slot), actor=actor
    )


def expire_not_needed(case, slots):
    """Expire the Sign tasks of advocate ``slots`` another signature made redundant.

    The master table closes the task when "the signature is no longer needed
    (another advocate signed for the litigant they represent)" (spec 0041 D11).
    """
    for slot in slots:
        TaskService.expire_for(
            case=case,
            task_key=TASK_KEY,
            reference=_reference(slot),
            reason=ClosedReason.NO_LONGER_RELEVANT,
        )


def expire_sign_tasks(case, reason):
    """Expire every open Sign task of ``case`` with ``reason`` (spec 0041 #5.2)."""
    return TaskService.expire_for(case=case, task_key=TASK_KEY, reason=reason)


def send_signing_sms(task):
    """Text the signatory that the case file awaits them (spec 0041 #8, ``SIG-11``).

    Only when the slot has a mobile number, with the link to the login/sign
    route. Not to the filer for their own slot: they have just sent the case
    for signing themselves. A messaging failure is logged and never fails the
    transition (spec 0009); one SMS per opened task, so a new round sends again.
    """
    if task.reference_type == ReferenceType.CASE_PARTICIPANT:
        mobile = _primary_mobile(task.reference_id)
    else:
        # An advocate's task: their own account's number. Advocates record no
        # oath, so always the *without oath* SMS (SIG-11).
        mobile = (
            task.task_users.values_list("user__mobile_number", flat=True).order_by("pk").first()
        )
    if not mobile:
        return
    filer_mobile = (
        User.objects.filter(pk=task.case.created_by_id)
        .values_list("mobile_number", flat=True)
        .first()
    )
    if mobile == filer_mobile:
        return
    link = settings.FRONTEND_URL.rstrip("/") + task.link
    try:
        enqueue_sms(
            message_key=SIGNING_SMS,
            recipient={"phone_number": mobile},
            context={"link": link},
            correlation_id=str(task.case_id),
        )
    except Exception:
        logger.exception("event=SIGNING_SMS_FAILED task=%s", task.pk)
