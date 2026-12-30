"""Fixtures for the SBIePay flow tests, driving 0017's payment APIs.

These mirror the e-GRAS addon's fixtures and register SBIePay as the default
provider with a complete, valid configuration.
"""

import itertools

import pytest
from django.conf import settings as django_settings
from django.contrib.auth import get_user_model

from addon.sbiepay_payment_gateway import constants
from apps.cases.models import Case, CaseType
from apps.payments.enums import ChargeType, ReferenceType
from apps.payments.providers import registry
from apps.payments.services import DemandService
from apps.payments.tests.helpers import item

from .base import (
    KEY_FILE,
    MERCHANT_ID,
    PAYMENT_URL,
    PUSH_URL,
    RETURN_URL,
    VERIFY_URL,
)

MOCK_PATH = "apps.payments.providers.mock.MockPaymentProvider"
REDIRECT = "https://app.example.com/payments/return"

_mobile = itertools.count(1)


@pytest.fixture(autouse=True)
def fresh_registry():
    """Each test resolves providers from its own settings."""

    registry.reset_cache()
    yield
    registry.reset_cache()


@pytest.fixture
def sbiepay(settings):
    """Register SBIePay as the default provider with a valid configuration."""

    settings.PAYMENT_PROVIDERS = {"mock": MOCK_PATH, "sbiepay": constants.PROVIDER_PATH}
    settings.PAYMENT_DEFAULT_PROVIDER = "sbiepay"
    settings.PAYMENT_UI_REDIRECT_URL = REDIRECT
    settings.SBIEPAY_MERCHANT_ID = MERCHANT_ID
    settings.SBIEPAY_KEY_PATH = KEY_FILE
    settings.SBIEPAY_KEY_FORMAT = "text"
    settings.SBIEPAY_PAYMENT_URL = PAYMENT_URL
    settings.SBIEPAY_VERIFY_URL = VERIFY_URL
    settings.SBIEPAY_RETURN_URL = RETURN_URL
    settings.SBIEPAY_PUSH_URL = PUSH_URL
    settings.SBIEPAY_ORDER_PREFIX = "DR"
    registry.reset_cache()
    return settings


@pytest.fixture
def user(db):
    """The signed-in payer."""

    from apps.users.models import RegistrationStatus, Role

    return get_user_model().objects.create_user(
        mobile_number=f"+9198{next(_mobile):08d}",
        name="Anjali Menon",
        email="anjali@example.com",
        role=Role.LITIGANT.value,
        registration_status=RegistrationStatus.COMPLETE.value,
        terms_version_accepted=django_settings.CURRENT_TERMS_VERSION,
    )


@pytest.fixture
def case_id(user):
    """A real case filed by the payer; raise_demand requires one to exist."""

    return Case.objects.create(created_by=user, case_type=CaseType.CHEQUE_BOUNCE).pk


@pytest.fixture
def raise_demand(user, case_id):
    """Raise a demand of court-fee items."""

    def factory(amount="775.00", *, charge_type=ChargeType.COURT_FEE, reference_id="order-1"):
        return DemandService.raise_demand(
            case=case_id,
            reference_type=ReferenceType.ORDER,
            reference_id=reference_id,
            items=[item(charge_type=charge_type, unit_amount=amount)],
            user_id=user.pk,
            actor=user,
        )

    return factory
