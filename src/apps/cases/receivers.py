"""Signal receivers of the cases module.

``apps.payments`` announces each successful payment (spec 0017 #14); the case
acts only on a demand it raised itself, found by the demand id it stored
(``FilingDemand``), never by the demand's references.

``apps.users`` announces each OTP mobile verification (spec 0041 #7); the case
refreshes the users of the live Sign and Pay tasks of the parties the filer
entered that number for, so the new account sees and can act on them. It binds
no person record.
"""

import logging

from django.db import transaction
from django.db.models import OuterRef, Subquery
from django.dispatch import receiver

from apps.payments.signals import payment_completed
from apps.users.signals import mobile_verified
from apps.workflows.signals import task_opened

from .models import (
    FILING_SIDE_ROLES,
    CaseContact,
    CaseParticipant,
    CaseStatus,
    ContactType,
)
from .services import fees, pay_tasks, sign_tasks

logger = logging.getLogger(__name__)


@receiver(payment_completed, dispatch_uid="cases_file_on_payment")
def file_on_payment(sender, payment, demand, items, demand_paid, **kwargs):
    """File the case once its filing bill is paid in full (efiling ``LIFE``, §4)."""
    fees.on_payment_completed(demand.pk, demand_paid)


@receiver(task_opened, dispatch_uid="cases_signing_sms")
def signing_sms_on_task_opened(sender, task, **kwargs):
    """Send the pending-signature SMS when a Sign task opens (spec 0041 #8)."""
    if task.task.task_key == sign_tasks.TASK_KEY:
        sign_tasks.send_signing_sms(task)


@receiver(mobile_verified, dispatch_uid="cases_refresh_task_users")
def refresh_task_users(sender, user, mobile_number, **kwargs):
    """Show ``user`` the live tasks of the parties the filer entered ``mobile_number`` for.

    An OTP proves the phone, not who holds it, so nothing is bound: the
    person's ``user`` and ``verification_level`` are left as they are (D7). A
    number the filer typed may be an advocate's or a clerk's, entered for a
    client without a phone; binding it would turn that account into the
    litigant for good. The mobile match (``signing.signer_q``, spec 0041 #5.3)
    already lets the holder of the number see, sign and pay; claiming the
    person record is a separate, explicit step.

    What this does is refresh the users of every live (open or archived) Sign
    and Pay task of each active complainant or PoA holder whose primary mobile
    is this number and whose person has no account yet, whatever the case's
    state: a Sign task while ``PENDING_SIGN``, a Pay task while
    ``PENDING_PAYMENT``. Task users never include a clerk (``ROLE-08``). The
    accused and witnesses are never matched. A deleted case is skipped.
    """
    # Start from the contacts with this number (a narrow lookup), then keep the
    # participants for whom it is the primary number.
    candidate_ids = (
        CaseContact.objects.active()
        .filter(contact_type=ContactType.MOBILE_NUMBER, value=mobile_number)
        .values("case_participant_id")
    )
    primary_mobile = (
        CaseContact.objects.active()
        .filter(case_participant=OuterRef("pk"), contact_type=ContactType.MOBILE_NUMBER)
        .order_by("ordinal")
        .values("value")[:1]
    )
    participants = (
        CaseParticipant.objects.active()
        .filter(pk__in=candidate_ids, role__in=FILING_SIDE_ROLES, person__user__isnull=True)
        .exclude(case__status=CaseStatus.DELETED)
        .annotate(primary_mobile=Subquery(primary_mobile))
        .filter(primary_mobile=mobile_number)
        .select_related("case")
        .order_by("case_id", "pk")
    )
    refreshed_cases = set()
    with transaction.atomic():
        for participant in participants:
            sign_tasks.refresh_sign_task_users(participant.case, participant.pk)
            if participant.case_id not in refreshed_cases:
                pay_tasks.refresh_pay_task_users(participant.case)
                refreshed_cases.add(participant.case_id)
