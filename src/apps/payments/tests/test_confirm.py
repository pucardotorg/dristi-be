"""Payer-requested confirmation (spec 0017 #9.9).

``POST /payments/{id}/confirm/`` and ``POST /batches/{batch_id}/confirm/`` ask
the payment's provider for the outcome now. Error tests assert the code and
field, never the message (spec 0000 #13).
"""

import uuid
from datetime import timedelta
from unittest.mock import patch

import pytest
from django.core.cache import cache
from django.urls import reverse
from django.utils import timezone
from drf_spectacular.generators import SchemaGenerator
from rest_framework.test import APIClient

from apps.api import errors as api_errors
from apps.payments import errors
from apps.payments.enums import DemandStatus, PaymentStatus
from apps.payments.models import Payment
from apps.payments.providers.base import ProviderOutcome, ProviderTransientError
from apps.payments.services import PaymentService, polling

from .fakes import FakeAttestedProvider, FakeProvider, status
from .helpers import assert_error, item, item_ids

pytestmark = pytest.mark.django_db

DEMAND_TOTAL = "37.50"  # the default demand: three 12.50 process fees


def confirm_url(payment):
    return reverse("payments-payment-confirm", kwargs={"payment_id": payment.pk})


def batch_confirm_url(batch_id):
    return reverse("payments-batch-confirm", kwargs={"batch_id": batch_id})


def client_for(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def without_meta(body):
    """A response body without its per-response ``meta`` (it carries a timestamp)."""

    return {key: value for key, value in body.items() if key != "meta"}


def answer(payment, outcome=ProviderOutcome.SUCCESS, amount=DEMAND_TOTAL, **extra):
    """Script the fake provider's verdict for ``payment``'s transaction."""

    FakeProvider.statuses[payment.provider_payment_id] = status(
        payment.provider_payment_id, outcome, amount=amount, **extra
    )


@pytest.fixture
def payment(raise_demand, user, fake_provider):
    """A PENDING payment at the fake provider whose callback never came."""

    demand = raise_demand()
    return PaymentService.create_payment(
        demand=demand, demand_item_ids=item_ids(demand), client_request_id="k", actor=user
    ).payment


@pytest.fixture
def batch(raise_demand, user, fake_provider):
    """Two PENDING payments sharing one batch and one provider transaction."""

    demands = [raise_demand([item(unit_amount="10.00")]) for _ in range(2)]
    return PaymentService.create_batch(
        selections=[{"demand": d, "demand_item_ids": item_ids(d)} for d in demands],
        client_request_id="b",
        actor=user,
    ).payments


class TestConfirmPayment:
    def test_applies_the_providers_success(self, api, payment):
        answer(payment)
        response = api.post(confirm_url(payment))
        assert response.status_code == 200, response.content
        body = response.json()
        assert "meta" in body
        assert body["status"] == PaymentStatus.SUCCESS
        assert body["provider_reference"] == "RCPT-1"
        assert FakeProvider.fetch_calls == [payment.provider_payment_id]
        payment.refresh_from_db()
        assert payment.status == PaymentStatus.SUCCESS
        assert payment.demand.status == DemandStatus.PAID

    def test_response_is_the_get_shape(self, api, payment):
        answer(payment)
        body = api.post(confirm_url(payment)).json()
        detail = api.get(reverse("payments-payment-detail", kwargs={"payment_id": payment.pk}))
        assert without_meta(body) == without_meta(detail.json())

    def test_records_when_it_was_checked_not_a_poll(self, api, payment):
        """``poll_count`` is the poller's backoff exponent; confirm leaves it alone."""
        answer(payment, ProviderOutcome.PENDING, amount=None)
        before = timezone.now()
        assert api.post(confirm_url(payment)).json()["status"] == PaymentStatus.PENDING
        payment.refresh_from_db()
        assert payment.poll_count == 0
        assert payment.last_polled_at >= before

    def test_poller_waits_one_interval_after_a_confirm(self, api, payment, settings):
        """The poller does not re-check at once, nor back off further (spec 0017 #9.7)."""
        settings.PAYMENT_STATUS_POLL_INTERVAL_SECONDS = 60
        answer(payment, ProviderOutcome.PENDING, amount=None)
        api.post(confirm_url(payment))
        payment.refresh_from_db()
        assert polling.next_poll_at(payment) == payment.last_polled_at + timedelta(seconds=60)
        assert polling.due_payments(now=payment.last_polled_at + timedelta(seconds=59)) == []
        assert polling.due_payments(now=payment.last_polled_at + timedelta(seconds=61)) == [payment]

    def test_repeated_confirms_do_not_delay_the_poller(self, payment, user, settings):
        """A payer refreshing the return page while e-GRAS says Pending, then leaving.

        Five confirms 30 s apart must not push the poller's next check out by
        2**5 intervals: the late success is still picked up one interval later.
        """
        settings.PAYMENT_STATUS_POLL_INTERVAL_SECONDS = 300
        settings.PAYMENT_STATUS_POLL_MAX_INTERVAL_SECONDS = 21600
        settings.PAYMENT_CONFIRM_MIN_INTERVAL_SECONDS = 30
        answer(payment, ProviderOutcome.PENDING, amount=None)
        last = None
        for n in range(5):
            last = payment.initiated_at + timedelta(minutes=2, seconds=30 * n)
            with patch("django.utils.timezone.now", return_value=last):
                assert PaymentService.request_status_check(payment, actor=user) is True
        payment.refresh_from_db()
        assert payment.poll_count == 0
        assert polling.next_poll_at(payment) == last + timedelta(minutes=5)

        answer(payment)  # the bank settles after the payer has left
        assert polling.poll_pending_payments(now=last + timedelta(minutes=5, seconds=1)) == 1
        payment.refresh_from_db()
        assert payment.status == PaymentStatus.SUCCESS

    def test_provider_failure_fails_the_payment(self, api, payment):
        answer(payment, ProviderOutcome.FAILED, amount=None)
        body = api.post(confirm_url(payment)).json()
        assert body["status"] == PaymentStatus.FAILED
        assert body["failure_code"] == "FAKE_FAILED"

    def test_amount_mismatch_is_flagged_never_credited(self, api, payment):
        answer(payment, amount="1.00")
        body = api.post(confirm_url(payment)).json()
        assert body["status"] == PaymentStatus.PENDING
        assert body["needs_reconciliation"] is True
        payment.refresh_from_db()
        assert payment.demand.status == DemandStatus.RAISED

    def test_body_cannot_forge_an_outcome(self, api, payment):
        """The outcome is only ever the provider's (spec 0017 #9.9)."""
        answer(payment, ProviderOutcome.PENDING, amount=None)
        body = {"status": "SUCCESS", "outcome": "SUCCESS", "amount": DEMAND_TOTAL}
        response = api.post(confirm_url(payment), body, format="json")
        assert response.json()["status"] == PaymentStatus.PENDING
        payment.refresh_from_db()
        assert payment.status == PaymentStatus.PENDING

    def test_get_is_not_allowed(self, api, payment):
        assert_error(api.get(confirm_url(payment)), api_errors.METHOD_NOT_ALLOWED)


class TestNoProviderCall:
    @pytest.mark.parametrize("terminal", ["SUCCESS", "FAILED", "CANCELLED"])
    def test_terminal_payment_is_returned_as_is(self, api, payment, terminal):
        if terminal == "SUCCESS":
            PaymentService.confirm_payment(payment)
        elif terminal == "FAILED":
            PaymentService.fail_payment(payment, failure_code="X")
        else:
            PaymentService.cancel_payment(payment)
        FakeProvider.fetch_calls.clear()

        response = api.post(confirm_url(payment))
        assert response.status_code == 200
        assert response.json()["status"] == terminal
        assert FakeProvider.fetch_calls == []
        payment.refresh_from_db()
        assert payment.poll_count == 0

    def test_initiated_payment_is_returned_as_is(self, api, raise_demand, user, no_provider):
        demand = raise_demand()
        payment = PaymentService.create_payment(
            demand=demand, demand_item_ids=item_ids(demand), client_request_id="k", actor=user
        ).payment
        response = api.post(confirm_url(payment))
        assert response.status_code == 200
        assert response.json()["status"] == PaymentStatus.INITIATED
        payment.refresh_from_db()
        assert payment.poll_count == 0 and payment.last_polled_at is None

    def test_recently_checked_is_not_checked_again(self, api, payment, settings):
        settings.PAYMENT_CONFIRM_MIN_INTERVAL_SECONDS = 30
        answer(payment, ProviderOutcome.PENDING, amount=None)
        api.post(confirm_url(payment))
        answer(payment)
        response = api.post(confirm_url(payment))
        assert response.status_code == 200
        assert response.json()["status"] == PaymentStatus.PENDING
        assert FakeProvider.fetch_calls == [payment.provider_payment_id]

    def test_checked_again_once_the_interval_has_passed(self, api, payment, settings):
        settings.PAYMENT_CONFIRM_MIN_INTERVAL_SECONDS = 30
        answer(payment, ProviderOutcome.PENDING, amount=None)
        api.post(confirm_url(payment))
        Payment.objects.filter(pk=payment.pk).update(
            last_polled_at=timezone.now() - timedelta(seconds=31)
        )
        answer(payment)
        assert api.post(confirm_url(payment)).json()["status"] == PaymentStatus.SUCCESS
        assert len(FakeProvider.fetch_calls) == 2

    def test_a_recent_poll_counts_too(self, api, payment):
        """The interval applies whoever checked last, the poller included."""
        polling.poll_one(payment)
        answer(payment)
        assert api.post(confirm_url(payment)).json()["status"] == PaymentStatus.PENDING
        assert len(FakeProvider.fetch_calls) == 1

    def test_only_one_of_two_immediate_checks_asks_the_provider(self, payment, user):
        answer(payment, ProviderOutcome.PENDING, amount=None)
        assert PaymentService.request_status_check(payment, actor=user) is True
        assert PaymentService.request_status_check(payment, actor=user) is False
        assert FakeProvider.fetch_calls == [payment.provider_payment_id]


class TestProviderTrouble:
    def test_outage_leaves_it_pending_for_the_poller(self, api, payment):
        FakeProvider.fetch_error = ProviderTransientError("DOWN")
        response = api.post(confirm_url(payment))
        assert response.status_code == 200
        assert response.json()["status"] == PaymentStatus.PENDING
        payment.refresh_from_db()
        assert payment.last_polled_at is not None and payment.poll_count == 0

    def test_provider_bug_leaves_it_pending(self, api, payment):
        FakeProvider.fetch_error = RuntimeError("bug")
        response = api.post(confirm_url(payment))
        assert response.status_code == 200
        assert response.json()["status"] == PaymentStatus.PENDING

    def test_provider_no_longer_registered(self, api, payment, settings):
        from apps.payments.providers import registry

        settings.PAYMENT_PROVIDERS = {"mock": "apps.payments.providers.mock.MockPaymentProvider"}
        settings.PAYMENT_DEFAULT_PROVIDER = "mock"
        registry.reset_cache()
        response = api.post(confirm_url(payment))
        assert response.status_code == 200
        assert response.json()["status"] == PaymentStatus.PENDING

    def test_attested_provider_is_never_asked(self, api, raise_demand, user, settings):
        """Only a recorded collection completes an attested payment (spec 0032 #4.1)."""
        from apps.payments.providers import registry

        settings.PAYMENT_PROVIDERS = {"counter": "apps.payments.tests.fakes.FakeAttestedProvider"}
        settings.PAYMENT_DEFAULT_PROVIDER = "counter"
        registry.reset_cache()
        demand = raise_demand([item(unit_amount="1.00")])
        payment = PaymentService.create_payment(
            demand=demand, demand_item_ids=item_ids(demand), client_request_id="k", actor=user
        ).payment
        FakeAttestedProvider.fetch_outcome = ProviderOutcome.SUCCESS

        assert api.post(confirm_url(payment)).json()["status"] == PaymentStatus.PENDING
        assert FakeAttestedProvider.fetch_calls == []
        payment.refresh_from_db()
        assert payment.poll_count == 0 and payment.last_polled_at is None


class TestConfirmAccess:
    def test_someone_else_on_the_case_gets_not_payment_creator(self, payment, make_user, involve):
        party = make_user("Co-complainant")
        involve(party, payment.demand.case_id)
        answer(payment)
        assert_error(client_for(party).post(confirm_url(payment)), errors.NOT_PAYMENT_CREATOR)
        assert FakeProvider.fetch_calls == []
        payment.refresh_from_db()
        assert payment.status == PaymentStatus.PENDING and payment.poll_count == 0

    def test_outsider_gets_not_found(self, payment, other_user):
        assert_error(client_for(other_user).post(confirm_url(payment)), api_errors.NOT_FOUND)
        assert FakeProvider.fetch_calls == []

    def test_unknown_payment(self, api, fake_provider):
        url = reverse("payments-payment-confirm", kwargs={"payment_id": uuid.uuid4()})
        assert_error(api.post(url), api_errors.NOT_FOUND)

    def test_anonymous(self, payment):
        response = APIClient().post(confirm_url(payment))
        assert response.status_code in (401, 403)
        assert [e["code"] for e in response.json()["errors"]] == [api_errors.NOT_AUTHENTICATED.code]
        assert FakeProvider.fetch_calls == []

    def test_throttled_per_user(self, api, payment, settings):
        settings.PAYMENT_CONFIRM_THROTTLE_RATE = "2/min"
        cache.clear()
        try:
            assert api.post(confirm_url(payment)).status_code == 200
            assert api.post(confirm_url(payment)).status_code == 200
            assert_error(api.post(confirm_url(payment)), api_errors.THROTTLED)
        finally:
            cache.clear()


class TestConfirmBatch:
    def test_applies_the_outcome_to_every_payment(self, api, batch):
        FakeProvider.statuses[batch[0].provider_payment_id] = status(
            batch[0].provider_payment_id, amount="20.00"
        )
        response = api.post(batch_confirm_url(batch[0].batch_id))
        assert response.status_code == 200, response.content
        body = response.json()
        assert body["batch_id"] == str(batch[0].batch_id)
        assert body["status"] == PaymentStatus.SUCCESS
        assert body["provider_action"] is None
        assert {p["status"] for p in body["payments"]} == {PaymentStatus.SUCCESS}
        assert len(FakeProvider.fetch_calls) == 1

    def test_response_is_the_get_shape(self, api, batch):
        body = api.post(batch_confirm_url(batch[0].batch_id)).json()
        detail = api.get(reverse("payments-batch-detail", kwargs={"batch_id": batch[0].batch_id}))
        assert without_meta(body) == without_meta(detail.json())

    def test_records_the_check_on_every_payment(self, api, batch):
        api.post(batch_confirm_url(batch[0].batch_id))
        checked = set(Payment.objects.values_list("last_polled_at", "poll_count"))
        assert len(checked) == 1
        [(last_polled_at, poll_count)] = checked
        assert last_polled_at is not None and poll_count == 0

    def test_terminal_batch_is_returned_as_is(self, api, batch):
        PaymentService.cancel_payment(batch[0])
        response = api.post(batch_confirm_url(batch[0].batch_id))
        assert response.json()["status"] == PaymentStatus.CANCELLED
        assert FakeProvider.fetch_calls == []

    def test_someone_else_on_the_case_gets_not_payment_creator(self, batch, make_user, involve):
        party = make_user("Co-complainant")
        for payment in batch:
            involve(party, payment.demand.case_id)
        response = client_for(party).post(batch_confirm_url(batch[0].batch_id))
        assert_error(response, errors.NOT_PAYMENT_CREATOR)
        assert FakeProvider.fetch_calls == []

    def test_outsider_gets_not_found(self, batch, other_user):
        response = client_for(other_user).post(batch_confirm_url(batch[0].batch_id))
        assert_error(response, api_errors.NOT_FOUND)

    def test_unknown_batch(self, api, fake_provider):
        assert_error(api.post(batch_confirm_url(uuid.uuid4())), api_errors.NOT_FOUND)

    def test_throttled_per_user(self, api, batch, settings):
        settings.PAYMENT_CONFIRM_THROTTLE_RATE = "1/min"
        cache.clear()
        try:
            assert api.post(batch_confirm_url(batch[0].batch_id)).status_code == 200
            response = api.post(batch_confirm_url(batch[0].batch_id))
            assert_error(response, api_errors.THROTTLED)
        finally:
            cache.clear()


def test_the_throttle_is_shared_across_both_endpoints(api, payment, batch, settings):
    """One budget per user, whichever confirm endpoint is called."""
    settings.PAYMENT_CONFIRM_THROTTLE_RATE = "1/min"
    cache.clear()
    try:
        assert api.post(confirm_url(payment)).status_code == 200
        assert_error(api.post(batch_confirm_url(batch[0].batch_id)), api_errors.THROTTLED)
    finally:
        cache.clear()


def test_schema_documents_both_endpoints():
    paths = SchemaGenerator().get_schema(request=None, public=True)["paths"]
    for path in (
        "/api/v1/payments/payments/{payment_id}/confirm/",
        "/api/v1/payments/batches/{batch_id}/confirm/",
    ):
        operation = paths[path]["post"]
        assert operation["tags"] == ["payments"], path
        assert "requestBody" not in operation, path
        responses = str(operation["responses"])
        for code in ("E06017", "E00105", "E00110"):
            assert code in responses, (path, code)
    assert "Payment" in str(paths["/api/v1/payments/payments/{payment_id}/confirm/"]["post"])
    assert "Batch" in str(paths["/api/v1/payments/batches/{batch_id}/confirm/"]["post"])


def test_minimum_interval_must_be_positive(settings):
    from apps.payments.checks import check_payment_settings

    settings.PAYMENT_CONFIRM_MIN_INTERVAL_SECONDS = 0
    ids = {message.id for message in check_payment_settings(None)}
    assert "payments.E001.PAYMENT_CONFIRM_MIN_INTERVAL_SECONDS" in ids
