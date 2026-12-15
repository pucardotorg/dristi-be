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
from apps.workflows.enums import ReferenceType, TaskStatus
from apps.workflows.models import CaseTask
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


@receiver(mobile_verified, dispatch_uid="cases_link_signatory")
def link_signatory(sender, user, mobile_number, **kwargs):
    """Link ``user`` to the signatories the filer entered ``mobile_number`` for (spec 0041 #7).

    Only where a signature is actually being waited for: an active complainant
    or PoA holder (including an institution's representative) whose person has
    no account, whose primary mobile on the case is this number, and who holds
    a live Sign task on a case pending signature. A deleted draft, a case
    already filed, or a party no round is asking to sign is never linked, so a
    mistyped number does not hand a stranger the filing (spec 0040 A-1, A-4).
    The accused and witnesses are never matched.

    Matches are taken oldest Sign task first, so which one is linked when the
    user matches several is deterministic. ``Person.user`` is one-to-one: once
    the user owns a person, every other match is skipped and logged (D8) — the
    mobile match still shows them their tasks.
    """
    from apps.parties.models import Person, VerificationLevel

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
    live_sign_task = CaseTask.objects.filter(
        case_id=OuterRef("case_id"),
        task__task_key=sign_tasks.TASK_KEY,
        reference_type=ReferenceType.CASE_PARTICIPANT,
        reference_id=OuterRef("pk"),
        status__in=(TaskStatus.OPEN, TaskStatus.ARCHIVED),
    )
    participants = (
        CaseParticipant.objects.active()
        .filter(
            pk__in=candidate_ids,
            role__in=FILING_SIDE_ROLES,
            person__user__isnull=True,
            case__status=CaseStatus.PENDING_SIGN,
        )
        .annotate(
            primary_mobile=Subquery(primary_mobile),
            task_opened_at=Subquery(live_sign_task.order_by("created_at").values("created_at")[:1]),
        )
        .filter(primary_mobile=mobile_number, task_opened_at__isnull=False)
        .select_related("person", "case")
        .order_by("task_opened_at", "pk")
    )
    with transaction.atomic():
        for participant in participants:
            # Re-read: one person can be a party on several of the matched
            # cases, and an earlier iteration may have linked it already.
            person = Person.objects.filter(pk=participant.person_id).first()
            if person is None:
                continue
            if person.user_id == user.pk:
                pass
            elif person.user_id is not None or (
                Person.objects.filter(user=user).exclude(pk=person.pk).exists()
            ):
                logger.info(
                    "event=SIGNATORY_LINK_SKIPPED user=%s person=%s reason=already_linked",
                    user.pk,
                    person.pk,
                )
            else:
                person.user = user
                person.verification_level = VerificationLevel.VERIFIED
                person.save(update_fields=["user", "verification_level", "updated_at"])
            sign_tasks.refresh_sign_task_users(participant.case, participant.pk)
            pay_tasks.refresh_pay_task_users(participant.case)
