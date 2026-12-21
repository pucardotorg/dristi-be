"""DV status → ProviderStatus mapping tests (spec 0043 #6.3, #17)."""

from decimal import Decimal

import pytest

from addon.sbiepay_payment_gateway import constants, status_mapper
from addon.sbiepay_payment_gateway.status_mapper import DVRecord, map_record, map_records
from apps.payments.providers.base import ProviderOutcome

from .base import MERCHANT_ID, ORDER_NUMBER


def record(**overrides) -> DVRecord:
    base = {
        "merchant_id": MERCHANT_ID,
        "atrn": "2011578958428",
        "status": "SUCCESS",
        "country": "IN",
        "currency": "INR",
        "other_details": "^DRISTI^PAY-1^",
        "order_number": ORDER_NUMBER,
        "amount": "775.00",
        "status_description": "Payment Success",
        "bank_code": "sbiepay",
        "bank_reference": "202116676766687",
        "transaction_date": "2026-10-15 19:44:00",
        "pay_mode": "UPI",
        "cin": "10000202026101500074",
        "fee": "4.50",
        "gst": "0.81",
    }
    base.update(overrides)
    return DVRecord(**base)


def mapped(**overrides):
    return map_record(
        record(**overrides), provider_payment_id=ORDER_NUMBER, merchant_id=MERCHANT_ID
    )


def test_success_credits_with_receipt():
    status = mapped()
    assert status.outcome == ProviderOutcome.SUCCESS
    assert status.amount == Decimal("775.00")
    assert status.provider_reference == "2011578958428"
    assert status.paid_at is not None
    assert status.paid_at.tzinfo == constants.IST
    assert status.metadata["cin"] == "10000202026101500074"
    assert status.metadata["fee"] == "4.50" and status.metadata["gst"] == "0.81"


@pytest.mark.parametrize(
    "description",
    [
        "Payment Success",
        "Payment In Clearing",
        "Payment Sighted",
        "Transaction Settled",
        "Transaction Paid Out",
    ],
)
def test_all_success_descriptions_credit(description):
    status = mapped(status="SUCCESS", status_description=description)
    assert status.outcome == ProviderOutcome.SUCCESS


def test_success_as_a_description_status_value():
    status = mapped(status="Transaction Paid Out")
    assert status.outcome == ProviderOutcome.SUCCESS


def test_success_without_atrn_is_pending_incomplete():
    status = mapped(atrn="")
    assert status.outcome == ProviderOutcome.PENDING
    assert status.failure_code == constants.SBIEPAY_SUCCESS_INCOMPLETE


def test_success_with_unparsable_amount_is_pending_incomplete():
    status = mapped(amount="notnum")
    assert status.outcome == ProviderOutcome.PENDING
    assert status.failure_code == constants.SBIEPAY_SUCCESS_INCOMPLETE


def test_fail_is_failed():
    status = mapped(status="FAIL")
    assert status.outcome == ProviderOutcome.FAILED
    assert status.failure_code == constants.SBIEPAY_PAYMENT_FAILED


def test_expired_is_failed():
    status = mapped(status="EXPIRED")
    assert status.outcome == ProviderOutcome.FAILED
    assert status.failure_code == constants.SBIEPAY_EXPIRED


def test_abort_is_not_found():
    status = mapped(status="ABORT")
    assert status.outcome == ProviderOutcome.NOT_FOUND
    assert status.failure_code == constants.SBIEPAY_ABORTED


def test_no_records_found_is_not_found():
    status = mapped(status="NO RECORDS FOUND")
    assert status.outcome == ProviderOutcome.NOT_FOUND


@pytest.mark.parametrize("status_text", ["PENDING", "BOOKED", "INPROGRESS"])
def test_pending_vocabulary_is_pending(status_text):
    status = mapped(status=status_text)
    assert status.outcome == ProviderOutcome.PENDING
    assert status.failure_code == ""


@pytest.mark.parametrize("status_text", ["CANCELLED", "REFUND"])
def test_reversed_is_failed_and_flagged(status_text):
    status = mapped(status=status_text)
    assert status.outcome == ProviderOutcome.FAILED
    assert status.failure_code == constants.SBIEPAY_REVERSED
    assert status.reconciliation_code == constants.SBIEPAY_REVERSED


@pytest.mark.parametrize("status_text", ["CLOSED", "SOMETHING_NEW"])
def test_unknown_status_is_pending(status_text):
    status = mapped(status=status_text)
    assert status.outcome == ProviderOutcome.PENDING
    assert status.failure_code == constants.SBIEPAY_UNKNOWN_STATUS


# --- N1: a record for a different order/merchant never applies its outcome ---
def test_success_for_a_different_order_is_record_mismatch():
    status = mapped(order_number="DR" + "F" * 32)
    assert status.outcome == ProviderOutcome.PENDING
    assert status.failure_code == constants.SBIEPAY_RECORD_MISMATCH


def test_success_for_a_different_merchant_is_record_mismatch():
    status = mapped(merchant_id="9999999")
    assert status.outcome == ProviderOutcome.PENDING
    assert status.failure_code == constants.SBIEPAY_RECORD_MISMATCH


@pytest.mark.parametrize("status_text", ["FAIL", "REFUND", "ABORT"])
def test_non_success_for_a_different_order_never_fails_our_payment(status_text):
    status = mapped(status=status_text, order_number="DR" + "A" * 32)
    assert status.outcome == ProviderOutcome.PENDING
    assert status.failure_code == constants.SBIEPAY_RECORD_MISMATCH
    assert status.reconciliation_code == ""


# --- N3: a SUCCESS in a non-INR currency is never credited -------------------
def test_success_in_foreign_currency_is_incomplete():
    status = mapped(currency="USD")
    assert status.outcome == ProviderOutcome.PENDING
    assert status.failure_code == constants.SBIEPAY_SUCCESS_INCOMPLETE


def test_coarse_outcome_for_hints():
    assert status_mapper.coarse_outcome("SUCCESS") == ProviderOutcome.SUCCESS
    assert status_mapper.coarse_outcome("FAIL") == ProviderOutcome.FAILED
    assert status_mapper.coarse_outcome("BOOKED") == ProviderOutcome.PENDING


# --- N2: map_records picks the winning outcome across several records --------
def test_map_records_success_wins_over_abort():
    records = [record(status="ABORT"), record(status="SUCCESS")]
    status = map_records(records, provider_payment_id=ORDER_NUMBER, merchant_id=MERCHANT_ID)
    assert status.outcome == ProviderOutcome.SUCCESS


def test_map_records_pending_beats_failed():
    records = [record(status="FAIL"), record(status="BOOKED")]
    status = map_records(records, provider_payment_id=ORDER_NUMBER, merchant_id=MERCHANT_ID)
    assert status.outcome == ProviderOutcome.PENDING


def test_map_records_single_fail():
    status = map_records(
        [record(status="FAIL")], provider_payment_id=ORDER_NUMBER, merchant_id=MERCHANT_ID
    )
    assert status.outcome == ProviderOutcome.FAILED
    assert status.failure_code == constants.SBIEPAY_PAYMENT_FAILED
