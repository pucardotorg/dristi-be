"""SBIePay side by side with e-GRAS (spec 0043 #8.1, #17).

Each payment routes by its own ``Payment.provider``; the addons share nothing but
``apps.payments`` and neither knows the other. e-GRAS HTTP is never called here
because its payments are only created, not verified.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from django.core.cache import cache
from django.urls import reverse
from rest_framework.test import APIClient

from addon.egras_payment_gateway import constants as egras_constants
from addon.egras_payment_gateway.tests.base import RESPONSE_KEY_FILE
from addon.sbiepay_payment_gateway import constants
from apps.payments.enums import PaymentStatus
from apps.payments.models import Payment
from apps.payments.providers import registry
from apps.payments.tests.helpers import item_ids

from .base import (
    KEY_FILE,
    MERCHANT_ID,
    PAYMENT_URL,
    PUSH_URL,
    RETURN_URL,
    VERIFY_URL,
    encrypt_browser,
)

pytestmark = pytest.mark.django_db

SRC_ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture
def both(settings):
    """e-GRAS the default, SBIePay selectable next to it."""

    settings.PAYMENT_PROVIDERS = {
        "egras": egras_constants.PROVIDER_PATH,
        "sbiepay": constants.PROVIDER_PATH,
    }
    settings.PAYMENT_DEFAULT_PROVIDER = "egras"
    settings.PAYMENT_SELECTABLE_PROVIDERS = ["egras", "sbiepay"]
    settings.PAYMENT_UI_REDIRECT_URL = "https://app.example.com/payments/return"
    # e-GRAS
    settings.EGRAS_PAYMENT_URL = "https://egras.invalid/echallan"
    settings.EGRAS_VERIFY_URL = "https://egras.invalid/grnstatus"
    settings.EGRAS_RETURN_URL = "https://dristi.invalid/api/v1/payments/providers/egras/_callback"
    settings.EGRAS_DEPT_CODE = "DRI"
    settings.EGRAS_DTO = "01"
    settings.EGRAS_STO = "02"
    settings.EGRAS_DDO = "DDO1"
    settings.EGRAS_SCHEME_MAP = {"COURT_FEE": "0030-01-501-01-00"}
    settings.EGRAS_BANK_OPTIONS = [
        {"code": "SBI", "label": "State Bank of India", "group": "NET_BANKING"}
    ]
    settings.EGRAS_DEFAULT_BANK = "SBI"
    settings.EGRAS_RESPONSE_KEY_PATH = RESPONSE_KEY_FILE
    # SBIePay
    settings.SBIEPAY_MERCHANT_ID = MERCHANT_ID
    settings.SBIEPAY_KEY_PATH = KEY_FILE
    settings.SBIEPAY_KEY_FORMAT = "text"
    settings.SBIEPAY_PAYMENT_URL = PAYMENT_URL
    settings.SBIEPAY_VERIFY_URL = VERIFY_URL
    settings.SBIEPAY_RETURN_URL = RETURN_URL
    settings.SBIEPAY_PUSH_URL = PUSH_URL
    settings.SBIEPAY_ORDER_PREFIX = "DR"
    registry.reset_cache()
    cache.clear()
    yield settings
    cache.clear()


def client_for(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def pay(payer, demand, *, provider=None, options=None):
    body = {
        "client_request_id": f"c-{provider or 'default'}",
        "demand_item_ids": [str(i) for i in item_ids(demand)],
    }
    if provider:
        body["provider"] = provider
    if options:
        body["provider_options"] = options
    return payer.post(
        reverse("payments-demand-payments", kwargs={"demand_id": demand.pk}),
        body,
        format="json",
    )


def test_both_providers_are_listed(both, user):
    body = client_for(user).get(reverse("payments-providers")).json()
    assert body["default"] == "egras"
    names = [p["name"] for p in body["providers"]]
    assert set(names) == {"egras", "sbiepay"}
    sbiepay = next(p for p in body["providers"] if p["name"] == "sbiepay")
    assert sbiepay["label"] == "Pay online (SBIePay)"
    assert sbiepay["options"] == []  # no bank picker for SBIePay (spec 0043 #4.1)


def test_each_payment_routes_to_its_own_provider(both, raise_demand, user):
    payer = client_for(user)
    egras_demand = raise_demand(reference_id="egras-1")
    sbiepay_demand = raise_demand(reference_id="sbiepay-1")

    egras_payment = pay(payer, egras_demand, provider="egras", options={"bank": "SBI"})
    assert egras_payment.status_code == 201, egras_payment.content
    assert egras_payment.json()["provider"] == "egras"

    sbiepay_payment = pay(payer, sbiepay_demand, provider="sbiepay")
    assert sbiepay_payment.status_code == 201, sbiepay_payment.content
    assert sbiepay_payment.json()["provider"] == "sbiepay"


def test_sbiepay_push_never_matches_an_egras_payment(both, raise_demand, user):
    payer = client_for(user)
    demand = raise_demand(reference_id="egras-only")
    created = pay(payer, demand, provider="egras", options={"bank": "SBI"}).json()
    assert created["provider"] == "egras"

    # A valid SBIePay push naming some SBIePay order: it is filtered by
    # provider="sbiepay", so the e-GRAS payment is never touched.
    order = f"DR{'0' * 32}"
    push = APIClient().post(
        reverse("payments-provider-push", kwargs={"provider": "sbiepay"}),
        {"pushRespData": encrypt_browser(order_number=order), "merchIdVal": MERCHANT_ID},
    )
    assert push.status_code == 200 and push.content == b"OK"

    assert Payment.objects.get().status == PaymentStatus.PENDING


def test_sbiepay_label_and_confirmation():
    from addon.sbiepay_payment_gateway.provider import SBIePayPaymentProvider
    from apps.payments.providers.base import ConfirmationMode

    assert SBIePayPaymentProvider.label == "Pay online (SBIePay)"
    assert SBIePayPaymentProvider.confirmation == ConfirmationMode.PROVIDER


def production_providers(**env) -> dict | str:
    environ = {
        **os.environ,
        "SECRET_KEY": "test",
        "ALLOWED_HOSTS": "example.com",
        "PAYMENT_DEFAULT_PROVIDER": "",
        "PAYMENT_REGISTERED_PROVIDERS": "",
        "PAYMENT_SELECTABLE_PROVIDERS": "",
        **env,
    }
    environ.pop("DJANGO_SETTINGS_MODULE", None)
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "import json, config.settings.production as s; print(json.dumps(s.PAYMENT_PROVIDERS))",
        ],
        cwd=SRC_ROOT,
        env=environ,
        capture_output=True,
        text=True,
        timeout=60,
    )
    if result.returncode:
        return result.stderr
    return json.loads(result.stdout.strip().splitlines()[-1])


def test_production_registers_sbiepay():
    providers = production_providers(
        PAYMENT_DEFAULT_PROVIDER="sbiepay", PAYMENT_SELECTABLE_PROVIDERS="sbiepay"
    )
    assert isinstance(providers, dict), providers
    assert providers.get("sbiepay") == constants.PROVIDER_PATH
