"""Helpers for tests that need a filing bill: the state fee rules, and a paid bill."""

from decimal import Decimal
from io import StringIO

from django.conf import settings
from django.core.management import call_command
from django.db import transaction

from apps.cases.models import FilingDemand, FilingDemandStatus
from apps.core.models import BusinessRule
from apps.payments.enums import ChargeType, ReferenceType
from apps.payments.models import Demand
from apps.payments.services import DemandService, PaymentService

SEED = settings.BASE_DIR.parent / "data" / "seed"
STATES = ("kerala", "gujarat", "punjab_haryana")


def seed_fee_rules(state="kerala"):
    """Load ``state``'s filing fee rules, replacing any loaded before (one state per deployment)."""
    BusinessRule.objects.filter(code__in=("FILING_FEES", "FILING_UPFRONT_PROCESSES")).delete()
    call_command("seed", str(SEED / state / "payments"), "--strict", stdout=StringIO())


def seed_signing_rule(state="kerala"):
    """Load ``state``'s advocate signing rule, replacing any loaded before (spec 0044 #4)."""
    BusinessRule.objects.filter(code="ADVOCATE_SIGNING").delete()
    call_command("seed", str(SEED / state / "signing"), "--strict", stdout=StringIO())


def pay_demand(demand_id, user):
    """Pay every unpaid item of the demand, as a confirmed provider callback would.

    The completion notice runs in-process, as the worker would run it.
    """
    from apps.payments.tasks import notify_payment_completed

    demand = Demand.objects.get(pk=demand_id)
    collection = PaymentService.create_payment(
        demand=demand,
        demand_item_ids=[item.pk for item in demand.items.filter(status="UNPAID")],
        client_request_id=f"test-{demand_id}",
        provider="mock",
        actor=user,
    )
    payment = collection.payment
    PaymentService.confirm_payment(payment)
    notify_payment_completed(str(payment.pk))
    return payment


def record_paid_bill(case, amount="12.50", signing_round=0):
    """Record ``case``'s filing bill as raised and paid, as payment would leave it.

    For a case put straight into PENDING_PAYMENT without its signing flow.
    """
    with transaction.atomic():
        demand = DemandService.raise_demand(
            case=case,
            reference_type=ReferenceType.CASE_FILING,
            reference_id=str(case.pk),
            items=[
                {
                    "charge_type": ChargeType.COURT_FEE,
                    "description": "Court Fee",
                    "unit_amount": Decimal(amount),
                }
            ],
        )
        item = demand.items.get()
        item.status = "PAID"
        item.paid_amount = item.amount
        item.due_amount = Decimal("0.00")
        item.save()
        Demand.objects.filter(pk=demand.pk).update(
            status="PAID", paid_amount=demand.total_amount, due_amount=Decimal("0.00")
        )
        return FilingDemand.objects.create(
            case=case,
            demand_id=demand.pk,
            signing_round=signing_round,
            total_amount=demand.total_amount,
            status=FilingDemandStatus.PAID,
        )
