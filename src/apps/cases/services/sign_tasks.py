"""The e-filing Sign task, wired to the task store (spec 0041 #5).

``apps.cases`` opens, completes and expires its own Sign tasks in the
transaction of the filing action that caused them; no task ever moves a case
(§20.1). Users are resolved from a slot the way ``signing.signer_q`` matches a
signer: the participant's own account when linked, else every active account
whose mobile is the participant's number on the case (spec 0041 #5.3).
"""

from django.utils import timezone

from apps.users.models import User
from apps.workflows.enums import CaseSide, ReferenceType, TaskStatus
from apps.workflows.models import CaseTask
from apps.workflows.services.tasks import TaskService

from ..models import CaseContact, ContactType
from .signing import ADVOCATE, PARTICIPANT, required_signatories

TASK_KEY = "sign_complaint"

_REFERENCE_TYPE = {
    PARTICIPANT: ReferenceType.CASE_PARTICIPANT,
    ADVOCATE: ReferenceType.ADVOCATE,
}


def _primary_mobile(participant_id):
    """The participant's first mobile number on the case (``signer_q``'s rule)."""
    return (
        CaseContact.objects.active()
        .filter(case_participant_id=participant_id, contact_type=ContactType.MOBILE_NUMBER)
        .order_by("ordinal")
        .values_list("value", flat=True)
        .first()
    )


def participant_users(case, participant_id):
    """The accounts that may act as a participant (spec 0041 #5.3).

    Their own account when their person is linked; else every active account
    whose mobile equals the participant's primary number on the case; else none
    yet.
    """
    participant = (
        case.participants.select_related("person").filter(pk=participant_id).first()
    )
    if participant is None:
        return []
    if participant.person_id and participant.person.user_id:
        return [participant.person.user]
    mobile = _primary_mobile(participant_id)
    if not mobile:
        return []
    return list(User.objects.filter(mobile_number=mobile, is_active=True))


def slot_users(case, slot):
    """The accounts that may act on ``slot``. Advocate slots land with step 4."""
    if slot.kind != PARTICIPANT:
        return []
    return participant_users(case, slot.key)


def refresh_sign_task_users(case, participant_id):
    """Re-resolve the users of a participant's open Sign task (spec 0041 #7).

    Called when an account is linked to a signatory, so the task shows for them.
    Returns the task, or ``None`` when there is no open one.
    """
    task = CaseTask.objects.filter(
        case=case,
        task__task_key=TASK_KEY,
        reference_type=ReferenceType.CASE_PARTICIPANT,
        reference_id=participant_id,
        status=TaskStatus.OPEN,
    ).first()
    if task is None:
        return None
    return TaskService.set_users(task, participant_users(case, participant_id))


def _case_name(case):
    """The case's "A v. B" title, for the task name (spec 0041 #5.1)."""
    from .. import selectors

    summary = selectors.task_case_summaries([case.pk]).get(case.pk)
    return summary.title if summary else str(case.pk)


def open_sign_tasks(case):
    """Open one ``sign_complaint`` per required slot of the round (spec 0041 #5.2).

    Idempotent per slot while open, so it is safe to call again for a round
    that already has its tasks. Runs in the caller's transaction.
    """
    case_name = _case_name(case)
    today = timezone.localdate()
    tasks = []
    for slot in required_signatories(case):
        tasks.append(
            TaskService.open(
                case=case,
                task_key=TASK_KEY,
                users=slot_users(case, slot),
                reference=(_REFERENCE_TYPE[slot.kind], slot.key),
                due_date=today,
                context={
                    "case_id": str(case.pk),
                    "case_name": case_name,
                    "slot_label": slot.label,
                },
                side=CaseSide.COMPLAINANT,
            )
        )
    return tasks


def complete_sign_task(case, participant_id, actor=None):
    """Complete the Sign task of a participant who has just signed (spec 0041 #5.2)."""
    return TaskService.complete_for(
        case=case,
        task_key=TASK_KEY,
        reference=(ReferenceType.CASE_PARTICIPANT, participant_id),
        actor=actor,
    )


def expire_sign_tasks(case, reason):
    """Expire every open Sign task of ``case`` with ``reason`` (spec 0041 #5.2)."""
    return TaskService.expire_for(case=case, task_key=TASK_KEY, reason=reason)
