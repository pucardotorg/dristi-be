"""Signal receivers of the cases module.

``apps.payments`` announces each successful payment (spec 0017 #14); the case
acts only on a demand it raised itself, found by the demand id it stored
(``FilingDemand``), never by the demand's references.

``apps.users`` announces each OTP mobile verification (spec 0041 #7); the case
links the account to the signatory the filer entered that number for, and
shows them their Sign task.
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


@receiver(mobile_verified, dispatch_uid="cases_link_signatory")
def link_signatory(sender, user, mobile_number, **kwargs):
    """Link ``user`` to the signatories the filer entered ``mobile_number`` for (spec 0041 #7).

    The active complainants and PoA holders (including an institution's
    representative) whose person has no account and whose primary mobile on the
    case is this number. The accused and witnesses are never matched. The
    person already owning an account is skipped and logged — ``Person.user`` is
    one-to-one and merging is out of scope (D8); the mobile match still shows
    the task. Each linked signatory's open Sign task has its users refreshed.
    """
    from apps.parties.models import Person, VerificationLevel

    primary_mobile = (
        CaseContact.objects.active()
        .filter(case_participant=OuterRef("pk"), contact_type=ContactType.MOBILE_NUMBER)
        .order_by("ordinal")
        .values("value")[:1]
    )
    participants = (
        CaseParticipant.objects.active()
        .filter(role__in=FILING_SIDE_ROLES, person__user__isnull=True)
        .annotate(primary_mobile=Subquery(primary_mobile))
        .filter(primary_mobile=mobile_number)
        .select_related("person", "case")
    )
    with transaction.atomic():
        for participant in participants:
            person = participant.person
            if person is None:
                continue
            if Person.objects.filter(user=user).exclude(pk=person.pk).exists():
                logger.info(
                    "event=SIGNATORY_LINK_SKIPPED user=%s person=%s reason=user_owns_a_person",
                    user.pk,
                    person.pk,
                )
            elif person.user_id is None:
                person.user = user
                person.verification_level = VerificationLevel.VERIFIED
                person.save(update_fields=["user", "verification_level", "updated_at"])
            sign_tasks.refresh_sign_task_users(participant.case, participant.pk)
            pay_tasks.refresh_pay_task_users(participant.case)
