"""Payer-requested confirmation of an offline payment (spec 0017 #9.9, spec 0032 #4.1).

Only a recorded collection completes an offline payment, and its expiry is the
poller's job, so ``confirm`` returns it as it is: no provider call, no write.
"""

from datetime import timedelta
from unittest import mock

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from addon.offline_payment import reference, validity
from addon.offline_payment.config import resolve_config
from addon.offline_payment.provider import OfflinePaymentProvider
from apps.payments.enums import DemandStatus, PaymentStatus
from apps.payments.models import Payment
from apps.payments.tests.helpers import item, item_ids

from .base import frozen_now

pytestmark = pytest.mark.django_db


def client_for(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def offline_body(demand_item_ids, **extra):
    return {
        "provider": "offline",
        "provider_options": {"counter": "EKM-CJM"},
        "demand_item_ids": [str(i) for i in demand_item_ids],
        **extra,
    }


def snapshot(payment_id):
    """What confirm must leave untouched."""

    return Payment.objects.values(
        "status", "poll_count", "last_polled_at", "metadata", "updated_at"
    ).get(pk=payment_id)


@pytest.fixture
def payment(offline, raise_demand, user):
    """A PENDING offline payment created through the API."""

    demand = raise_demand()
    response = client_for(user).post(
        reverse("payments-demand-payments", kwargs={"demand_id": demand.pk}),
        offline_body(item_ids(demand), client_request_id="k"),
        format="json",
    )
    assert response.status_code == 201, response.content
    return Payment.objects.get(pk=response.json()["id"])


def test_confirm_does_nothing_to_a_pending_offline_payment(payment, user):
    before = snapshot(payment.pk)
    with mock.patch.object(OfflinePaymentProvider, "fetch_status") as fetch:
        response = client_for(user).post(
            reverse("payments-payment-confirm", kwargs={"payment_id": payment.pk})
        )
    assert response.status_code == 200, response.content
    assert response.json()["status"] == PaymentStatus.PENDING
    assert response.json()["provider"] == "offline"
    fetch.assert_not_called()
    assert snapshot(payment.pk) == before


def test_confirm_does_not_expire_an_offline_payment(payment, user):
    """Past its validity the poller fails it; a payer's confirm must not."""
    issued_on = reference.parse(payment.provider_payment_id, "OFL").issued_on
    later = validity.expires_at(issued_on, resolve_config()) + timedelta(days=2)
    before = snapshot(payment.pk)
    with frozen_now(later):
        response = client_for(user).post(
            reverse("payments-payment-confirm", kwargs={"payment_id": payment.pk})
        )
    assert response.json()["status"] == PaymentStatus.PENDING
    assert snapshot(payment.pk) == before
    assert payment.demand.items.filter(status="UNPAID").count() == 3


def test_confirm_does_nothing_to_an_offline_batch(offline, raise_demand, user):
    demands = [raise_demand([item()], reference_id=f"o-{n}") for n in range(2)]
    payer = client_for(user)
    created = payer.post(
        reverse("payments-batch-list"),
        {
            "client_request_id": "b",
            "provider": "offline",
            "provider_options": {"counter": "EKM-CJM"},
            "selections": [
                {"demand_id": str(d.pk), "demand_item_ids": [str(i) for i in item_ids(d)]}
                for d in demands
            ],
        },
        format="json",
    )
    assert created.status_code == 201, created.content
    batch_id = created.json()["batch_id"]
    before = list(Payment.objects.order_by("pk").values("status", "poll_count", "last_polled_at"))

    with mock.patch.object(OfflinePaymentProvider, "fetch_status") as fetch:
        response = payer.post(reverse("payments-batch-confirm", kwargs={"batch_id": batch_id}))
    assert response.status_code == 200, response.content
    assert response.json()["status"] == PaymentStatus.PENDING
    fetch.assert_not_called()
    after = list(Payment.objects.order_by("pk").values("status", "poll_count", "last_polled_at"))
    assert after == before
    for demand in demands:
        demand.refresh_from_db()
        assert demand.status == DemandStatus.RAISED
