"""End-to-end e-GRAS flow through 0017's payment APIs, with e-GRAS mocked.

Covers create → redirect form, forged callback staying pending, callback →
verification → success, a cross-demand batch, and the permanent-failure paths
(unmapped charge, invalid bank). e-GRAS HTTP is replaced by a mocked
``requests.post`` returning canned ``GrnDetails`` documents.
"""

from decimal import Decimal
from unittest import mock
from urllib.parse import parse_qs, urlparse

import pytest
import requests
from django.urls import reverse
from rest_framework.test import APIClient

from addon.egras_payment_gateway import constants
from apps.api.errors import BusinessError
from apps.payments import errors as payments_errors
from apps.payments.enums import ChargeType, DemandItemStatus, PaymentStatus
from apps.payments.models import Payment
from apps.payments.providers.base import ActionKind
from apps.payments.services import PaymentService
from apps.payments.tests.helpers import item_ids

from .base import RESPONSE_FIELDS, encrypt_pay_res

pytestmark = pytest.mark.django_db


def grn_xml(
    status="Successfull", *, grn="1231234", cin="CIN123", amount="100", bankdate="12/10/2026"
):
    return (
        f"<GrnDetails><GRN>{grn}</GRN><Amount>{amount}</Amount>"
        f"<Status>{status}</Status><CIN>{cin}</CIN><Bankdate>{bankdate}</Bankdate></GrnDetails>"
    ).encode()


def mock_verify(content):
    response = mock.Mock(spec=requests.Response)
    response.content = content
    response.status_code = 200
    response.ok = True
    return mock.patch.object(requests, "post", return_value=response)


def callback(provider_payment_id, status_text="Success"):
    """Post the browser's return-URL form to the public callback endpoint."""

    client = APIClient(enforce_csrf_checks=True)
    url = reverse("payments-provider-callback", kwargs={"provider": "egras"})
    return client.post(
        url, {"Applicationnumber": provider_payment_id, "status": status_text, "GRN": "1231234"}
    )


def redirect_status(response):
    assert response.status_code == 302, response.content
    query = parse_qs(urlparse(response["Location"]).query)
    return query.get("status", [""])[0]


def pay(demand, *, user, bank="SBI"):
    return PaymentService.create_payment(
        demand=demand,
        demand_item_ids=item_ids(demand),
        client_request_id="k",
        provider_options={"bank": bank},
        actor=user,
    )


def test_create_payment_returns_egras_redirect_form(egras, raise_demand, user):
    collection = pay(raise_demand(), user=user)
    payment = collection.payment
    action = collection.action

    assert action.kind == ActionKind.REDIRECT_FORM
    assert action.url == "https://egras.invalid/echallan"
    assert payment.provider == "egras"
    assert payment.status == PaymentStatus.PENDING
    assert payment.provider_payment_id.startswith("DR")
    form = action.form_fields
    assert form[constants.FIELD_APPLICATION_NUMBER] == payment.provider_payment_id
    assert form[constants.FIELD_TOTAL_AMOUNT] == "100"
    assert form[constants.scheme_name_field(1)] == "0030-01-501-01-00"
    assert form[constants.FIELD_UURL].endswith("/providers/egras/_callback")


def test_callback_verifies_to_success(egras, raise_demand, user):
    payment = pay(raise_demand(), user=user).payment

    with mock_verify(grn_xml()):
        assert redirect_status(callback(payment.provider_payment_id)) == PaymentStatus.SUCCESS

    payment.refresh_from_db()
    assert payment.status == PaymentStatus.SUCCESS
    assert payment.provider_reference == "1231234"
    assert payment.metadata["provider"]["cin"] == "CIN123"
    assert [i.status for i in payment.demand.items.all()] == [DemandItemStatus.PAID]


def test_encrypted_callback_verifies_to_success(egras, raise_demand, user):
    """The v3.7 encrypted payRes callback decrypts, then verifies as usual (#5.4)."""
    key = egras  # the fixture returns the response key
    payment = pay(raise_demand(), user=user).payment

    fields = {**RESPONSE_FIELDS, "Applicationnumber": payment.provider_payment_id}
    pay_res = encrypt_pay_res(fields, key)
    url = reverse("payments-provider-callback", kwargs={"provider": "egras"})
    with mock_verify(grn_xml()):
        response = APIClient(enforce_csrf_checks=True).post(url, {"payRes": pay_res})
        assert redirect_status(response) == PaymentStatus.SUCCESS

    payment.refresh_from_db()
    assert payment.status == PaymentStatus.SUCCESS
    assert payment.provider_reference == "1231234"


def test_forged_success_callback_stays_pending(egras, raise_demand, user):
    """The browser claims success, but verification is the only truth (spec 0022 #5.3)."""
    payment = pay(raise_demand(), user=user).payment

    with mock_verify(grn_xml(status="Pending")):
        assert redirect_status(callback(payment.provider_payment_id)) == PaymentStatus.PENDING

    payment.refresh_from_db()
    assert payment.status == PaymentStatus.PENDING
    assert payment.demand.paid_amount == Decimal("0.00")


def test_batch_of_three_is_one_transaction_and_one_verification(egras, raise_demand, user):
    demands = [raise_demand(reference_id=f"order-{n}") for n in range(3)]
    collection = PaymentService.create_batch(
        selections=[{"demand": d, "demand_item_ids": item_ids(d)} for d in demands],
        client_request_id="batch",
        provider_options={"bank": "SBI"},
        actor=user,
    )

    provider_payment_ids = {p.provider_payment_id for p in collection.payments}
    assert len(provider_payment_ids) == 1  # one e-GRAS transaction for the batch
    provider_payment_id = provider_payment_ids.pop()

    with mock_verify(grn_xml(amount="300")) as post:
        assert redirect_status(callback(provider_payment_id)) == PaymentStatus.SUCCESS
        assert post.call_count == 1  # one verification for all three payments

    for payment in collection.payments:
        payment.refresh_from_db()
        assert payment.status == PaymentStatus.SUCCESS


def test_unmapped_charge_is_rejected(egras, raise_demand, user):
    demand = raise_demand(charge_type=ChargeType.APPLICATION_FEE)
    with pytest.raises(BusinessError) as caught:
        pay(demand, user=user)

    assert caught.value.error is payments_errors.PROVIDER_REJECTED
    payment = Payment.objects.get(demand=demand)
    assert payment.status == PaymentStatus.FAILED
    assert payment.failure_code == constants.EGRAS_SCHEME_UNMAPPED


def test_invalid_bank_is_rejected_on_the_option_field(egras, raise_demand, user):
    with pytest.raises(BusinessError) as caught:
        pay(raise_demand(), user=user, bank="HDFC")

    assert caught.value.error is payments_errors.PROVIDER_OPTION_INVALID
    assert "provider_options.bank" in caught.value.detail


def test_failure_status_fails_the_payment(egras, raise_demand, user):
    payment = pay(raise_demand(), user=user).payment

    with mock_verify(grn_xml(status="Failure")):
        assert (
            redirect_status(callback(payment.provider_payment_id, "Failure"))
            == PaymentStatus.FAILED
        )

    payment.refresh_from_db()
    assert payment.status == PaymentStatus.FAILED
    assert payment.failure_code == constants.EGRAS_PAYMENT_FAILED


def two_successes():
    return (
        b"<ArrayOfGrnDetails>"
        + grn_xml(grn="111", cin="CIN1")
        + grn_xml(grn="222", cin="CIN2")
        + b"</ArrayOfGrnDetails>"
    )


def test_double_payment_is_credited_once_and_flagged(egras, raise_demand, user):
    """Two successful GRNs for one application number: one credit, one operator flag."""
    payment = pay(raise_demand(), user=user).payment

    with mock_verify(two_successes()):
        assert redirect_status(callback(payment.provider_payment_id)) == PaymentStatus.SUCCESS

    payment.refresh_from_db()
    assert payment.status == PaymentStatus.SUCCESS
    assert payment.demand.paid_amount == Decimal("100.00")
    assert payment.needs_reconciliation
    assert payment.metadata["reconciliation"]["provider_code"] == "EGRAS_MULTIPLE_SUCCESS"
    assert payment.metadata["provider"]["success_grns"] == ["111", "222"]


def test_double_payment_seen_after_confirmation_is_flagged(egras, raise_demand, user):
    payment = pay(raise_demand(), user=user).payment
    with mock_verify(grn_xml(grn="111")):
        callback(payment.provider_payment_id)

    with mock_verify(two_successes()):
        assert redirect_status(callback(payment.provider_payment_id)) == PaymentStatus.SUCCESS

    payment.refresh_from_db()
    assert payment.demand.paid_amount == Decimal("100.00")
    assert payment.needs_reconciliation


AWF_ACCOUNT = "PUNB0098810-0988102100001192"


@pytest.fixture
def egras_with_awf(egras, settings):
    """e-GRAS with the Advocate Welfare Fund credited to its bank account (#4.3.1)."""

    settings.EGRAS_SERVICE_ACCOUNT_MAP = {ChargeType.ADVOCATE_WELFARE_FUND: AWF_ACCOUNT}
    return egras


def raise_filing_bill(case, user):
    """A P&H-style filing bill: a government fee plus the AWF, held by the case."""

    from apps.cases.models import FilingDemand
    from apps.payments.enums import ReferenceType
    from apps.payments.services import DemandService
    from apps.payments.tests.helpers import item

    demand = DemandService.raise_demand(
        case=case.pk,
        reference_type=ReferenceType.CASE_FILING,
        reference_id=str(case.pk),
        items=[
            item(charge_type=ChargeType.COURT_FEE, unit_amount="60.00"),
            item(charge_type=ChargeType.ADVOCATE_WELFARE_FUND, unit_amount="50.00"),
        ],
        user_id=user.pk,
    )
    FilingDemand.objects.create(
        case=case, demand_id=demand.pk, signing_round=0, total_amount=demand.total_amount
    )
    return demand


def test_service_charge_rides_on_the_challan(egras_with_awf, user, case_id):
    from apps.cases.models import Case

    demand = raise_filing_bill(Case.objects.get(pk=case_id), user)
    form = pay(demand, user=user).action.form_fields

    assert form["SCHEMENAME"] == "0030-01-501-01-00"
    assert form["FEEAMOUNT1"] == "60"
    assert form["SCHEMENAME5"] == AWF_ACCOUNT
    assert form["FEEAMOUNT6"] == "50"
    assert form[constants.FIELD_SCHEME_COUNT] == "2"
    assert form[constants.FIELD_TOTAL_AMOUNT] == "110"


def test_without_a_service_account_the_awf_bill_is_refused(egras, user, case_id):
    """The welfare fund is no government head: unmapped, the payment fails cleanly."""
    from apps.cases.models import Case

    demand = raise_filing_bill(Case.objects.get(pk=case_id), user)
    with pytest.raises(BusinessError) as caught:
        pay(demand, user=user)

    assert caught.value.error is payments_errors.PROVIDER_REJECTED
    assert Payment.objects.get(demand=demand).failure_code == constants.EGRAS_SCHEME_UNMAPPED


def test_paying_only_the_awf_item_is_refused(egras_with_awf, user, case_id):
    """A challan needs a government head; the AWF alone cannot be posted."""
    from apps.cases.models import Case

    demand = raise_filing_bill(Case.objects.get(pk=case_id), user)
    awf = demand.items.get(charge_type=ChargeType.ADVOCATE_WELFARE_FUND)
    with pytest.raises(BusinessError) as caught:
        PaymentService.create_payment(
            demand=demand, demand_item_ids=[awf.pk], client_request_id="awf", actor=user
        )

    assert caught.value.error is payments_errors.PROVIDER_REJECTED
    assert Payment.objects.get(demand=demand).failure_code == constants.EGRAS_SERVICE_CHARGE_ONLY


@pytest.mark.usefixtures("case_routing")
def test_verified_mixed_payment_files_the_case(egras_with_awf, user, case_id):
    """Signed case → bill with AWF → e-GRAS verifies the full total → case to scrutiny."""
    from apps.cases.models import Case, CaseStatus, FilingDemand, FilingDemandStatus
    from apps.payments.tasks import notify_payment_completed

    case = Case.objects.get(pk=case_id)
    case.status = CaseStatus.PENDING_PAYMENT
    case.save()
    demand = raise_filing_bill(case, user)
    payment = pay(demand, user=user).payment

    with mock_verify(grn_xml(amount="110")):
        assert redirect_status(callback(payment.provider_payment_id)) == PaymentStatus.SUCCESS
    notify_payment_completed(str(payment.pk))  # the worker's job, run in-process

    payment.refresh_from_db()
    case.refresh_from_db()
    assert payment.status == PaymentStatus.SUCCESS
    assert payment.demand.paid_amount == Decimal("110.00")
    assert FilingDemand.objects.get(demand_id=demand.pk).status == FilingDemandStatus.PAID
    assert case.status == CaseStatus.UNDER_SCRUTINY
    assert case.filed_at


def test_verified_amount_without_the_service_charge_is_not_credited(egras_with_awf, user, case_id):
    """e-GRAS reporting only the government part is a mismatch, never a credit."""
    from apps.cases.models import Case

    demand = raise_filing_bill(Case.objects.get(pk=case_id), user)
    payment = pay(demand, user=user).payment

    with mock_verify(grn_xml(amount="60")):
        callback(payment.provider_payment_id)

    payment.refresh_from_db()
    assert payment.status != PaymentStatus.SUCCESS
    assert payment.needs_reconciliation
    assert payment.demand.paid_amount == Decimal("0.00")
