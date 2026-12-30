"""End-to-end SBIePay flow through 0017's payment APIs, with SBIePay mocked.

Create → redirect form, forged callback staying pending, browser/push →
Double Verification → success, a cross-demand batch, and the failure paths.
SBIePay HTTP (the DV call) is replaced by a mocked ``requests.post`` returning a
canned plain DV string; browser/push responses are built with the test key.
"""

from datetime import timedelta
from decimal import Decimal
from unittest import mock
from urllib.parse import parse_qs, urlparse

import pytest
import requests
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from addon.sbiepay_payment_gateway import constants
from apps.api.errors import BusinessError
from apps.payments import errors as payments_errors
from apps.payments.enums import ChargeType, DemandItemStatus, PaymentStatus
from apps.payments.models import Payment
from apps.payments.providers.base import ActionKind
from apps.payments.services import PaymentService
from apps.payments.tests.helpers import item_ids

from .base import MERCHANT_ID, TEST_KEY, dv_response, encrypt_browser

pytestmark = pytest.mark.django_db


def mock_dv(text):
    response = mock.Mock(spec=requests.Response)
    response.text = text
    response.status_code = 200
    response.ok = True
    return mock.patch.object(requests, "post", return_value=response)


def browser_callback(order_number, *, status="SUCCESS", merch_id=MERCHANT_ID, key=TEST_KEY):
    """Post the browser's encData form to the public callback endpoint."""

    client = APIClient(enforce_csrf_checks=True)
    url = reverse("payments-provider-callback", kwargs={"provider": "sbiepay"})
    enc = encrypt_browser(order_number=order_number, status=status, key=key)
    return client.post(url, {"encData": enc, "merchIdVal": merch_id})


def server_push(order_number, *, status="SUCCESS"):
    """Post the server's pushRespData form to the push endpoint."""

    client = APIClient(enforce_csrf_checks=True)
    url = reverse("payments-provider-push", kwargs={"provider": "sbiepay"})
    enc = encrypt_browser(order_number=order_number, status=status)
    return client.post(url, {"pushRespData": enc, "merchIdVal": MERCHANT_ID})


def redirect_status(response):
    assert response.status_code == 302, response.content
    query = parse_qs(urlparse(response["Location"]).query)
    return query.get("status", [""])[0]


def pay(demand, *, user):
    return PaymentService.create_payment(
        demand=demand,
        demand_item_ids=item_ids(demand),
        client_request_id="k",
        actor=user,
    )


def test_create_payment_returns_sbiepay_redirect_form(sbiepay, raise_demand, user):
    collection = pay(raise_demand(), user=user)
    payment, action = collection.payment, collection.action

    assert action.kind == ActionKind.REDIRECT_FORM
    assert action.url == "https://sbiepay.invalid/secure/AggregatorHostedListener"
    assert payment.provider == "sbiepay"
    assert payment.status == PaymentStatus.PENDING
    assert payment.provider_payment_id.startswith("DR")
    assert len(payment.provider_payment_id) == len("DR") + 32
    assert constants.FIELD_ENCRYPT_TRANS in action.form_fields
    assert action.form_fields[constants.FIELD_MERCHANT_ID] == MERCHANT_ID


def test_idempotent_replay_returns_same_order_and_equivalent_packet(sbiepay, raise_demand, user):
    from addon.sbiepay_payment_gateway import crypto

    demand = raise_demand()
    first = pay(demand, user=user)
    # A replay of the same client_request_id returns the same pending payment.
    second = PaymentService.create_payment(
        demand=demand, demand_item_ids=item_ids(demand), client_request_id="k", actor=user
    )
    assert first.payment.provider_payment_id == second.payment.provider_payment_id
    f1 = first.action.form_fields[constants.FIELD_ENCRYPT_TRANS]
    f2 = second.action.form_fields[constants.FIELD_ENCRYPT_TRANS]
    assert crypto.decrypt(f1, TEST_KEY) == crypto.decrypt(f2, TEST_KEY)


def test_forged_callback_wrong_key_stays_pending(sbiepay, raise_demand, user):
    """A response encrypted with another key cannot be correlated (spec 0043 #5.2)."""
    payment = pay(raise_demand(), user=user).payment
    forged = APIClient(enforce_csrf_checks=True).post(
        reverse("payments-provider-callback", kwargs={"provider": "sbiepay"}),
        {"encData": encrypt_browser(order_number=payment.provider_payment_id, key=b"0" * 24)},
    )
    assert redirect_status(forged) == "UNKNOWN"
    payment.refresh_from_db()
    assert payment.status == PaymentStatus.PENDING


def test_browser_success_with_dv_booked_stays_pending_then_succeeds(sbiepay, raise_demand, user):
    """A browser SUCCESS is not trusted: DV still BOOKED keeps it pending (spec 0043 #5.3)."""
    payment = pay(raise_demand(), user=user).payment
    order = payment.provider_payment_id

    with mock_dv(dv_response(order_number=order, status="BOOKED")):
        assert redirect_status(browser_callback(order)) == PaymentStatus.PENDING
    payment.refresh_from_db()
    assert payment.status == PaymentStatus.PENDING

    # The poller (another verify) later sees SUCCESS.
    with mock_dv(dv_response(order_number=order, status="SUCCESS")):
        assert redirect_status(browser_callback(order)) == PaymentStatus.SUCCESS
    payment.refresh_from_db()
    assert payment.status == PaymentStatus.SUCCESS
    assert payment.provider_reference == "2011578958428"
    assert payment.metadata["provider"]["cin"] == "10000202026101500074"
    assert payment.metadata["provider"]["pay_mode"] == "UPI"
    assert payment.metadata["provider"]["fee"] == "4.50"


def test_browser_then_push_credits_once(sbiepay, raise_demand, user):
    payment = pay(raise_demand(), user=user).payment
    order = payment.provider_payment_id

    with mock_dv(dv_response(order_number=order)):
        assert redirect_status(browser_callback(order)) == PaymentStatus.SUCCESS
    with mock_dv(dv_response(order_number=order)):
        push = server_push(order)
    assert push.status_code == 200
    assert push.content == b"OK"

    payment.refresh_from_db()
    assert payment.status == PaymentStatus.SUCCESS
    assert payment.demand.paid_amount == Decimal("775.00")


def test_push_only_succeeds(sbiepay, raise_demand, user):
    """Browser tab closed: the server push alone resolves the payment."""
    payment = pay(raise_demand(), user=user).payment
    order = payment.provider_payment_id

    with mock_dv(dv_response(order_number=order)):
        push = server_push(order)
    assert push.status_code == 200 and push.content == b"OK"

    payment.refresh_from_db()
    assert payment.status == PaymentStatus.SUCCESS
    assert payment.provider_reference == "2011578958428"
    assert payment.metadata["provider"]["cin"] == "10000202026101500074"


def test_batch_is_one_transaction_and_one_verification(sbiepay, raise_demand, user):
    demands = [raise_demand(reference_id=f"order-{n}") for n in range(3)]
    collection = PaymentService.create_batch(
        selections=[{"demand": d, "demand_item_ids": item_ids(d)} for d in demands],
        client_request_id="batch",
        actor=user,
    )
    order_numbers = {p.provider_payment_id for p in collection.payments}
    assert len(order_numbers) == 1  # one SBIePay transaction for the batch
    order = order_numbers.pop()

    with mock_dv(dv_response(order_number=order, amount="2325.00")) as post:
        assert redirect_status(browser_callback(order)) == PaymentStatus.SUCCESS
        assert post.call_count == 1  # one DV call for all three payments

    for payment in collection.payments:
        payment.refresh_from_db()
        assert payment.status == PaymentStatus.SUCCESS


def test_fail_status_fails_and_frees_items(sbiepay, raise_demand, user):
    payment = pay(raise_demand(), user=user).payment
    order = payment.provider_payment_id

    with mock_dv(dv_response(order_number=order, status="FAIL")):
        assert redirect_status(browser_callback(order, status="FAIL")) == PaymentStatus.FAILED

    payment.refresh_from_db()
    assert payment.status == PaymentStatus.FAILED
    assert payment.failure_code == constants.SBIEPAY_PAYMENT_FAILED
    # The item is payable again (back to UNPAID) after the attempt fails.
    assert [i.status for i in payment.demand.items.all()] == [DemandItemStatus.UNPAID]


def test_browser_fail_but_dv_success_credits(sbiepay, raise_demand, user):
    """A browser FAIL ("earlier transaction was successful") loses to DV SUCCESS."""
    payment = pay(raise_demand(), user=user).payment
    order = payment.provider_payment_id

    with mock_dv(dv_response(order_number=order, status="SUCCESS")):
        assert redirect_status(browser_callback(order, status="FAIL")) == PaymentStatus.SUCCESS
    payment.refresh_from_db()
    assert payment.status == PaymentStatus.SUCCESS


def test_abort_stays_pending_within_grace_then_fails(sbiepay, raise_demand, user):
    payment = pay(raise_demand(), user=user).payment
    order = payment.provider_payment_id

    with mock_dv(dv_response(order_number=order, status="ABORT")):
        assert redirect_status(browser_callback(order)) == PaymentStatus.PENDING
    payment.refresh_from_db()
    assert payment.status == PaymentStatus.PENDING

    # Age the payment past the two-hour not-found grace.
    Payment.objects.filter(pk=payment.pk).update(initiated_at=timezone.now() - timedelta(hours=3))
    with mock_dv(dv_response(order_number=order, status="ABORT")):
        assert redirect_status(browser_callback(order)) == PaymentStatus.FAILED
    payment.refresh_from_db()
    assert payment.status == PaymentStatus.FAILED


def test_refund_while_pending_fails_and_flags(sbiepay, raise_demand, user):
    payment = pay(raise_demand(), user=user).payment
    order = payment.provider_payment_id

    with mock_dv(dv_response(order_number=order, status="REFUND")):
        assert redirect_status(browser_callback(order)) == PaymentStatus.FAILED
    payment.refresh_from_db()
    assert payment.status == PaymentStatus.FAILED
    assert payment.failure_code == constants.SBIEPAY_REVERSED
    assert payment.needs_reconciliation


def test_dv_amount_mismatch_is_not_credited(sbiepay, raise_demand, user):
    payment = pay(raise_demand(), user=user).payment
    order = payment.provider_payment_id

    with mock_dv(dv_response(order_number=order, amount="700.00")):
        browser_callback(order)
    payment.refresh_from_db()
    assert payment.status != PaymentStatus.SUCCESS
    assert payment.needs_reconciliation
    assert payment.demand.paid_amount == Decimal("0.00")


def test_fractional_amount_is_posted_without_rounding(sbiepay, raise_demand, user):
    from addon.sbiepay_payment_gateway import crypto

    collection = pay(raise_demand(amount="12.50"), user=user)
    packet = crypto.decrypt(collection.action.form_fields[constants.FIELD_ENCRYPT_TRANS], TEST_KEY)
    assert packet.split("|")[4] == "12.50"

    order = collection.payment.provider_payment_id
    with mock_dv(dv_response(order_number=order, amount="12.50")):
        assert redirect_status(browser_callback(order)) == PaymentStatus.SUCCESS


def test_unmapped_charge_with_multi_account_is_rejected(sbiepay, raise_demand, user, settings):
    settings.SBIEPAY_MULTI_ACCOUNT_ENABLED = True
    settings.SBIEPAY_ACCOUNT_MAP = {"COMPLAINT_FEE": "ACCT-OTHER"}
    from apps.payments.providers import registry

    registry.reset_cache()

    demand = raise_demand(charge_type=ChargeType.APPLICATION_FEE)
    with pytest.raises(BusinessError) as caught:
        pay(demand, user=user)
    assert caught.value.error is payments_errors.PROVIDER_REJECTED
    payment = Payment.objects.get(demand=demand)
    assert payment.status == PaymentStatus.FAILED
    assert payment.failure_code == constants.SBIEPAY_ACCOUNT_UNMAPPED
