"""Payer-requested confirmation of an e-GRAS payment (spec 0017 #9.9, spec 0022 #6).

``confirm`` changes the payment's status only on the answer of e-GRAS's own
status lookup (by our ``Applicationnumber``); e-GRAS HTTP is replaced by a
mocked ``requests.post`` returning canned ``GrnDetails`` documents.
"""

from decimal import Decimal
from unittest import mock

import pytest
import requests
from django.urls import reverse
from rest_framework.test import APIClient

from addon.egras_payment_gateway import constants
from apps.payments.enums import DemandStatus, PaymentStatus
from apps.payments.models import Payment
from apps.payments.services import PaymentService
from apps.payments.tests.helpers import item_ids

from .test_flow import grn_xml, mock_verify, pay, redirect_status

pytestmark = pytest.mark.django_db


@pytest.fixture
def api(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


@pytest.fixture
def payment(egras, raise_demand, user):
    """A PENDING e-GRAS payment of 100 whose callback never landed."""

    return pay(raise_demand(), user=user).payment


def confirm(api, payment):
    return api.post(reverse("payments-payment-confirm", kwargs={"payment_id": payment.pk}))


def test_confirm_verifies_with_egras_before_crediting(api, payment):
    with mock_verify(grn_xml()) as post:
        response = confirm(api, payment)

    assert response.status_code == 200, response.content
    assert response.json()["status"] == PaymentStatus.SUCCESS
    assert response.json()["provider_reference"] == "1231234"
    # One server-to-server lookup, at the verify URL, by our own application number.
    post.assert_called_once()
    assert post.call_args.args[0] == "https://egras.invalid/grnstatus"
    envelope = post.call_args.kwargs["data"].decode()
    assert payment.provider_payment_id in envelope
    assert "DRI" in envelope  # EGRAS_DEPT_CODE
    payment.refresh_from_db()
    assert payment.status == PaymentStatus.SUCCESS
    assert payment.metadata["provider"]["cin"] == "CIN123"
    assert payment.demand.status == DemandStatus.PAID


def test_nothing_changes_without_asking_egras(api, payment):
    """No verification answer, no status change: the outcome is only ever e-GRAS's."""
    with mock.patch.object(requests, "post", side_effect=requests.Timeout("slow")) as post:
        response = confirm(api, payment)

    post.assert_called_once()
    assert response.status_code == 200
    assert response.json()["status"] == PaymentStatus.PENDING
    payment.refresh_from_db()
    assert payment.status == PaymentStatus.PENDING
    assert payment.demand.paid_amount == Decimal("0.00")
    assert payment.last_polled_at is not None  # the poller does not re-check at once
    assert payment.poll_count == 0  # nor does it back off further


def test_egras_pending_stays_pending(api, payment):
    with mock_verify(grn_xml(status="Pending")):
        assert confirm(api, payment).json()["status"] == PaymentStatus.PENDING
    payment.refresh_from_db()
    assert payment.demand.paid_amount == Decimal("0.00")


def test_egras_failure_fails_the_payment(api, payment):
    with mock_verify(grn_xml(status="Failure")):
        body = confirm(api, payment).json()
    assert body["status"] == PaymentStatus.FAILED
    assert body["failure_code"] == constants.EGRAS_PAYMENT_FAILED


def test_egras_amount_mismatch_is_flagged_never_credited(api, payment):
    with mock_verify(grn_xml(amount="1")):
        body = confirm(api, payment).json()
    assert body["status"] == PaymentStatus.PENDING
    assert body["needs_reconciliation"] is True
    payment.refresh_from_db()
    assert payment.demand.paid_amount == Decimal("0.00")


def test_a_finished_payment_is_not_looked_up_again(api, payment):
    with mock_verify(grn_xml()):
        confirm(api, payment)
    Payment.objects.filter(pk=payment.pk).update(last_polled_at=None)

    with mock_verify(grn_xml(status="Failure")) as post:
        assert confirm(api, payment).json()["status"] == PaymentStatus.SUCCESS
    post.assert_not_called()


def test_undecryptable_callback_then_confirm_credits(api, payment):
    """The UAT case: ``payRes`` cannot be decrypted, the browser lands on UNKNOWN."""
    url = reverse("payments-provider-callback", kwargs={"provider": "egras"})
    with mock_verify(grn_xml()) as post:
        response = APIClient(enforce_csrf_checks=True).post(url, {"payRes": "bm90LWEtYmxvYg=="})
        assert redirect_status(response) == "UNKNOWN"
        post.assert_not_called()
        payment.refresh_from_db()
        assert payment.status == PaymentStatus.PENDING

        assert confirm(api, payment).json()["status"] == PaymentStatus.SUCCESS
        post.assert_called_once()


def test_batch_confirm_is_one_lookup_for_every_payment(egras, raise_demand, user, api):
    demands = [raise_demand(reference_id=f"order-{n}") for n in range(2)]
    collection = PaymentService.create_batch(
        selections=[{"demand": d, "demand_item_ids": item_ids(d)} for d in demands],
        client_request_id="batch",
        provider_options={"bank": "SBI"},
        actor=user,
    )
    url = reverse("payments-batch-confirm", kwargs={"batch_id": collection.batch_id})
    with mock_verify(grn_xml(amount="200")) as post:
        response = api.post(url)

    assert response.status_code == 200, response.content
    post.assert_called_once()
    assert collection.payments[0].provider_payment_id in post.call_args.kwargs["data"].decode()
    assert {p["status"] for p in response.json()["payments"]} == {PaymentStatus.SUCCESS}
    assert set(Payment.objects.values_list("status", flat=True)) == {PaymentStatus.SUCCESS}
