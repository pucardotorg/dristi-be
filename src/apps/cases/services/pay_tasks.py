"""The Complete payment task, wired to the task store (spec 0041 #5.4).

One task per filing bill raised, so the task and the bill can never disagree.
``apps.cases.services.fees`` opens it when the bill is raised, completes it when
the bill is paid, and expires it when the bill is cancelled — each in the
transaction of that action. Its users are the whole complainant side, all able
to act: anyone on the case may pay (spec 0017 #13).
"""

from apps.users.models import User
from apps.workflows.enums import CaseSide, ClosedReason, ReferenceType, TaskStatus
from apps.workflows.models import CaseTask
from apps.workflows.services.tasks import TaskService, court_today

from ..access import filing_side_participant_q, live_representation_q
from ..models import ParticipantRole, Representation
from .sign_tasks import case_name, may_act, participant_users

TASK_KEY = "pay_case_filing"


def pay_task_users(case):
    """Every account on the complainant side (spec 0041 #5.4).

    The filer; each live complainant and each PoA holder acting for one (a
    complainant who gave a PoA included — D9 changes only who signs), resolved
    as in #5.3 (``access.filing_side_participant_q``); and each live advocate
    of a complainant. Never a clerk, the accused side or a witness.
    """
    candidates = set()
    if case.created_by_id:
        candidates.add(case.created_by_id)
    for participant in case.participants.filter(filing_side_participant_q()):
        candidates.update(account.pk for account in participant_users(case, participant.pk))
    candidates.update(
        Representation.objects.filter(
            live_representation_q(),
            case=case,
            case_participant__role=ParticipantRole.COMPLAINANT,
            advocate__user__isnull=False,
        ).values_list("advocate__user_id", flat=True)
    )
    # A clerk who created the draft, or a deactivated account, is not a user.
    return list(may_act(User.objects.filter(pk__in=candidates)).order_by("pk"))


def _reference(filing_demand):
    return (ReferenceType.FILING_DEMAND, filing_demand.pk)


def open_pay_task(case, filing_demand):
    """Open the Complete payment task for a newly raised bill (spec 0041 #5.4)."""
    return TaskService.open(
        case=case,
        task_key=TASK_KEY,
        users=pay_task_users(case),
        reference=_reference(filing_demand),
        due_date=court_today(),
        context={
            "case_id": str(case.pk),
            "case_name": case_name(case),
            # The frontend pays this demand through /payments/demands/{id}/payments/.
            "demand_id": str(filing_demand.demand_id),
        },
        side=CaseSide.COMPLAINANT,
    )


def complete_pay_task(case, filing_demand):
    """Complete the task of a bill just paid in full; no actor (the notice has none)."""
    return TaskService.complete_for(
        case=case, task_key=TASK_KEY, reference=_reference(filing_demand)
    )


def expire_pay_task(case, filing_demand):
    """Expire the task of a bill that was cancelled (spec 0041 #5.4)."""
    return TaskService.expire_for(
        case=case,
        task_key=TASK_KEY,
        reference=_reference(filing_demand),
        reason=ClosedReason.NO_LONGER_RELEVANT,
    )


def refresh_pay_task_users(case):
    """Re-resolve the live payment task's users when an account verifies a number (spec 0041 #7)."""
    # An archived task is still live (#2.4), so it is refreshed too.
    task = CaseTask.objects.filter(
        case=case,
        task__task_key=TASK_KEY,
        status__in=(TaskStatus.OPEN, TaskStatus.ARCHIVED),
    ).first()
    if task is None:
        return None
    return TaskService.set_users(task, pay_task_users(case))
