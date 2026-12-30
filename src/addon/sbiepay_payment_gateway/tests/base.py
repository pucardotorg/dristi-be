"""Shared helpers and fixtures for the SBIePay payment gateway addon tests."""

import os
import tempfile
from datetime import datetime
from decimal import Decimal
from uuid import UUID, uuid4

from django.test import override_settings

from addon.sbiepay_payment_gateway import constants, crypto
from addon.sbiepay_payment_gateway.config import SBIePayConfig
from apps.payments.providers.base import ChargeLine, InitiationRequest, Payer

# A valid AES-192 key, written as 24 UTF-8 characters (``text`` format), as the
# SBI kit uses it (spec 0043 #7.1). The decoded key is the 24 bytes themselves.
TEST_KEY_TEXT = "KHohdmJKjnAQ4NahuaoQBw=="
TEST_KEY = TEST_KEY_TEXT.encode("utf-8")

MERCHANT_ID = "1000020"
ORDER_PREFIX = "DR"
RETURN_URL = "https://dristi.invalid/api/v1/payments/providers/sbiepay/_callback"
PUSH_URL = "https://dristi.invalid/api/v1/payments/providers/sbiepay/_push"
PAYMENT_URL = "https://sbiepay.invalid/secure/AggregatorHostedListener"
VERIFY_URL = "https://sbiepay.invalid/payagg/statusQuery/getStatusQuery"

# A deterministic reference whose hex gives a stable order number across tests.
REFERENCE = UUID("0f9d3a6c1b2e4f5a7b8c9d0e1f2a3b4c")
ORDER_NUMBER = f"{ORDER_PREFIX}{REFERENCE.hex.upper()}"


def write_key_file(text: str = TEST_KEY_TEXT) -> str:
    """Write a key to a temporary file and return its path (``text`` format)."""

    fd, path = tempfile.mkstemp(suffix=".key")
    with os.fdopen(fd, "w") as handle:
        handle.write(text)
    return path


KEY_FILE = write_key_file()

# A complete, valid SBIePay configuration. Individual tests override one value to
# exercise a single mode.
VALID_SETTINGS = {
    "PAYMENT_PROVIDERS": {
        "mock": "apps.payments.providers.mock.MockPaymentProvider",
        constants.PROVIDER_NAME: constants.PROVIDER_PATH,
    },
    "SBIEPAY_MERCHANT_ID": MERCHANT_ID,
    "SBIEPAY_KEY_PATH": KEY_FILE,
    "SBIEPAY_KEY_FORMAT": "text",
    "SBIEPAY_PAYMENT_URL": PAYMENT_URL,
    "SBIEPAY_VERIFY_URL": VERIFY_URL,
    "SBIEPAY_RETURN_URL": RETURN_URL,
    "SBIEPAY_PUSH_URL": PUSH_URL,
    "SBIEPAY_ORDER_PREFIX": ORDER_PREFIX,
}


class SBIePaySettingsMixin:
    """Points the addon at a complete, valid SBIePay configuration."""

    def configure(self, **overrides):
        settings = {**VALID_SETTINGS, **overrides}
        patcher = override_settings(**settings)
        patcher.enable()
        self.addCleanup(patcher.disable)
        return settings


def make_config(**overrides) -> SBIePayConfig:
    """A complete, valid :class:`SBIePayConfig` for the pure-function tests."""

    base = {
        "merchant_id": MERCHANT_ID,
        "key_path": KEY_FILE,
        "key_format": "text",
        "payment_url": PAYMENT_URL,
        "verify_url": VERIFY_URL,
        "return_url": RETURN_URL,
        "push_url": PUSH_URL,
        "order_prefix": ORDER_PREFIX,
    }
    base.update(overrides)
    return SBIePayConfig(**base)


def make_payer(**overrides) -> Payer:
    fields = {
        "name": "Ravi Kumar",
        "email": "ravi@example.com",
        "phone": "9876543210",
        "address": "12 MG Road",
        "city": "Kochi",
        "pincode": "682001",
    }
    fields.update(overrides)
    return Payer(**fields)


def make_line(
    amount, *, charge_type="COURT_FEE", account_head="", demand_number="DMD-1"
) -> ChargeLine:
    return ChargeLine(
        payment_id=uuid4(),
        demand_number=demand_number,
        demand_item_id=uuid4(),
        charge_type=charge_type,
        account_head=account_head,
        description=charge_type,
        amount=Decimal(amount),
    )


def make_request(
    lines, *, reference=None, payer=None, options=None, initiated_at=None, **overrides
):
    """An :class:`InitiationRequest` whose amount defaults to the line sum."""

    lines = tuple(lines)
    amount = overrides.pop("amount", sum((line.amount for line in lines), Decimal(0)))
    demand_numbers = overrides.pop(
        "demand_numbers", tuple(dict.fromkeys(line.demand_number for line in lines))
    )
    return InitiationRequest(
        reference=reference or REFERENCE,
        payment_numbers=overrides.pop("payment_numbers", ("PAY-1",)),
        demand_numbers=demand_numbers,
        lines=lines,
        amount=amount,
        currency=overrides.pop("currency", "INR"),
        payer=payer or make_payer(),
        initiated_at=initiated_at or datetime(2026, 10, 12, 9, 0, tzinfo=constants.IST),
        options=options if options is not None else {},
    )


def browser_response(
    *,
    order_number=ORDER_NUMBER,
    atrn="2011578958428",
    status="SUCCESS",
    amount="775.00",
    merchant_id=MERCHANT_ID,
    pay_mode="UPI",
    cin="10000202026101500074",
    reason="",
    bank_code="sbiepay",
    bank_reference="202116676766687",
    transaction_date="2026-10-15 19:44:00",
    fee_gst="4.50^0.81",
    extra_refs="",
) -> str:
    """A browser/push response plaintext (spec 0043 #5.1 layout)."""

    fields = [
        order_number,
        atrn,
        status,
        amount,
        "INR",
        pay_mode,
        "^DRISTI^PAY-1^",
        reason,
        bank_code,
        bank_reference,
        transaction_date,
        "IN",
        cin,
        merchant_id,
        fee_gst,
    ]
    body = "|".join(fields)
    return f"{body}|{extra_refs}" if extra_refs else body


def dv_response(
    *,
    order_number=ORDER_NUMBER,
    atrn="2011578958428",
    status="SUCCESS",
    amount="775.00",
    status_description="Payment Success",
    merchant_id=MERCHANT_ID,
    pay_mode="UPI",
    cin="10000202026101500074",
    bank_code="sbiepay",
    bank_reference="202116676766687",
    transaction_date="2026-10-15 19:44:00",
    fee_gst="4.50^0.81",
) -> str:
    """A Double Verification response plaintext (spec 0043 #6.2 layout)."""

    fields = [
        merchant_id,
        atrn,
        status,
        "IN",
        "INR",
        "^DRISTI^PAY-1^",
        order_number,
        amount,
        status_description,
        bank_code,
        bank_reference,
        transaction_date,
        pay_mode,
        cin,
        merchant_id,  # the second MerchantID
        fee_gst,
    ]
    return "|".join(fields)


def encrypt_browser(key=TEST_KEY, **overrides) -> str:
    """A base64 ``encData`` value carrying the browser response."""

    return crypto.encrypt(browser_response(**overrides), key)
