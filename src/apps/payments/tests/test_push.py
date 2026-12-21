"""The generic server-to-server push endpoint (spec 0043 #10).

It shares the callback handler's verify-then-apply path but answers a server, not
a browser: always ``200 text/plain "OK"`` once accepted, with ``404`` for an
unknown provider and ``413`` over the body-size limit. It names no gateway.
"""

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.payments.enums import DemandStatus, PaymentStatus
from apps.payments.services import PaymentService

from .fakes import FakeProvider, status
from .helpers import item_ids

pytestmark = pytest.mark.django_db


def push_url(provider="fake"):
    return reverse("payments-provider-push", kwargs={"provider": provider})


def post(payload, provider="fake", **extra):
    client = APIClient(enforce_csrf_checks=True)
    return client.post(push_url(provider), payload, **extra)


@pytest.fixture
def payment(raise_demand, user, fake_provider):
    demand = raise_demand()
    return PaymentService.create_payment(
        demand=demand, demand_item_ids=item_ids(demand), client_request_id="k", actor=user
    ).payment


def test_push_verifies_and_applies_then_answers_ok(payment):
    FakeProvider.statuses = {
        payment.provider_payment_id: status(payment.provider_payment_id, "SUCCESS", "37.50")
    }
    response = post({"id": payment.provider_payment_id, "outcome": "PENDING"})
    assert response.status_code == 200
    assert response.content == b"OK"
    assert response["Content-Type"].startswith("text/plain")
    payment.refresh_from_db()
    assert payment.status == PaymentStatus.SUCCESS
    assert payment.demand.status == DemandStatus.PAID


def test_push_for_an_unknown_order_answers_ok_and_writes_nothing(payment):
    response = post({"id": "FAKE-does-not-exist", "outcome": "SUCCESS"})
    assert response.status_code == 200 and response.content == b"OK"
    payment.refresh_from_db()
    assert payment.status == PaymentStatus.PENDING


def test_malformed_push_answers_ok(payment):
    # FakeProvider.parse_callback raises ProviderCallbackMalformed without an id.
    response = post({"outcome": "SUCCESS"})
    assert response.status_code == 200 and response.content == b"OK"
    payment.refresh_from_db()
    assert payment.status == PaymentStatus.PENDING


def test_transient_verification_failure_answers_ok(payment):
    from apps.payments.providers.base import ProviderTransientError

    FakeProvider.fetch_error = ProviderTransientError("FAKE_TIMEOUT", "down")
    response = post({"id": payment.provider_payment_id, "outcome": "PENDING"})
    assert response.status_code == 200 and response.content == b"OK"
    payment.refresh_from_db()
    assert payment.status == PaymentStatus.PENDING


def test_unknown_provider_is_404(fake_provider):
    assert post({"id": "x"}, provider="nope").status_code == 404


def test_oversized_push_is_413(payment, settings):
    settings.PAYMENT_CALLBACK_MAX_BODY_BYTES = 10
    response = post(
        {"id": payment.provider_payment_id, "outcome": "SUCCESS"},
        HTTP_CONTENT_LENGTH="100000",
    )
    assert response.status_code == 413


def test_trusted_push_is_applied_without_a_fetch(payment):
    FakeProvider.trusted = True
    response = post({"id": payment.provider_payment_id, "outcome": "SUCCESS", "amount": "37.50"})
    assert response.status_code == 200 and response.content == b"OK"
    payment.refresh_from_db()
    assert payment.status == PaymentStatus.SUCCESS
    assert FakeProvider.fetch_calls == []
