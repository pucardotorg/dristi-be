"""SBIePay status vocabulary → normalised ``ProviderStatus`` (spec 0043 #6.3).

Unknown vocabulary maps to ``PENDING``, never ``FAILED`` (spec 0017 #9.2 rule 5):
failing early risks money taken with no credit. The amount comparison against
the Dristi payment happens in ``apps.payments`` (0017 #9.5) — the provider only
reports what SBIePay says it collected.
"""

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation

from apps.payments.providers.base import ProviderOutcome, ProviderStatus

from . import constants

logger = logging.getLogger(constants.LOGGER_NAME)

# Selection order when DV returns several records for one order (spec 0043 Q-7,
# mirroring e-GRAS 0022 #6.3): a collected payment (SUCCESS) always wins, and a
# payment that may still complete (PENDING, then NOT_FOUND) is never overridden
# by a FAILED record — so money that is in, or on its way, is never marked failed.
_OUTCOME_PRIORITY = {
    ProviderOutcome.SUCCESS: 3,
    ProviderOutcome.PENDING: 2,
    ProviderOutcome.NOT_FOUND: 1,
    ProviderOutcome.FAILED: 0,
}


@dataclass(frozen=True)
class DVRecord:
    """The parsed fields of a Double Verification response (spec 0043 #6.2)."""

    merchant_id: str
    atrn: str
    status: str
    country: str
    currency: str
    other_details: str
    order_number: str
    amount: str
    status_description: str
    bank_code: str
    bank_reference: str
    transaction_date: str
    pay_mode: str
    cin: str
    fee: str
    gst: str


def coarse_outcome(status_text: str) -> ProviderOutcome:
    """Best-effort outcome for a browser/push hint (selects a payment only, #5.2)."""

    normalised = (status_text or "").strip().lower()
    if normalised in constants.STATUS_SUCCESS:
        return ProviderOutcome.SUCCESS
    if normalised in constants.STATUS_FAIL:
        return ProviderOutcome.FAILED
    return ProviderOutcome.PENDING


def _decimal(value: str) -> Decimal | None:
    try:
        return Decimal((value or "").strip())
    except InvalidOperation:
        return None


def _paid_at(transaction_date: str) -> datetime | None:
    """``YYYY-MM-DD HH:MM:SS`` read as IST, or ``None`` when unparsable."""

    try:
        naive = datetime.strptime((transaction_date or "").strip(), constants.DV_DATE_FORMAT)
    except ValueError:
        return None
    return naive.replace(tzinfo=constants.IST)


def map_record(record: DVRecord, *, provider_payment_id: str, merchant_id: str) -> ProviderStatus:
    """Map a Double Verification record to a ``ProviderStatus`` (spec 0043 #6.3)."""

    status = (record.status or "").strip().lower()
    amount = _decimal(record.amount)
    metadata = {
        "cin": record.cin,
        "bank_code": record.bank_code,
        "bank_reference": record.bank_reference,
        "pay_mode": record.pay_mode,
        "status_description": record.status_description,
        "fee": record.fee,
        "gst": record.gst,
        "transaction_date": record.transaction_date,
    }

    def build(
        outcome, *, failure_code="", failure_message="", reconciliation_code="", receipt=False
    ):
        return ProviderStatus(
            provider_payment_id=provider_payment_id,
            outcome=outcome,
            amount=amount if receipt else None,
            provider_reference=record.atrn if receipt else "",
            paid_at=_paid_at(record.transaction_date) if receipt else None,
            failure_code=failure_code,
            failure_message=failure_message,
            metadata=metadata,
            reconciliation_code=reconciliation_code,
        )

    # Defence in depth (spec 0043 #6.1): DV is queried by our own order number, so
    # a record naming a different order or merchant is unexpected. Never apply its
    # outcome to our payment — a stray FAIL/REFUND for someone else's order must
    # not fail or flag ours. A bare no-record reply has empty identifiers and is
    # allowed through to the NOT_FOUND row below.
    if (record.order_number and record.order_number != provider_payment_id) or (
        record.merchant_id and record.merchant_id != merchant_id
    ):
        logger.error(
            "event=%s provider_payment_id=%s record_order=%r record_merchant=%r sbiepay_status=%r",
            constants.SBIEPAY_RECORD_MISMATCH,
            provider_payment_id,
            record.order_number,
            record.merchant_id,
            record.status,
        )
        return build(ProviderOutcome.PENDING, failure_code=constants.SBIEPAY_RECORD_MISMATCH)

    if status in constants.STATUS_SUCCESS:
        # Order and merchant are already guaranteed to match (or be empty) above.
        complete = (
            bool(record.atrn)
            and amount is not None
            and record.currency.strip().upper() == constants.SUPPORTED_CURRENCY
        )
        if complete:
            return build(ProviderOutcome.SUCCESS, receipt=True)
        return build(ProviderOutcome.PENDING, failure_code=constants.SBIEPAY_SUCCESS_INCOMPLETE)

    if status in constants.STATUS_FAIL:
        return build(
            ProviderOutcome.FAILED,
            failure_code=constants.SBIEPAY_PAYMENT_FAILED,
            failure_message=constants.FAILURE_MESSAGE,
        )

    if status in constants.STATUS_EXPIRED:
        return build(
            ProviderOutcome.FAILED,
            failure_code=constants.SBIEPAY_EXPIRED,
            failure_message=constants.FAILURE_MESSAGE,
        )

    if status in constants.STATUS_ABORT:
        # No money moved, but the order can still be retried: NOT_FOUND lets the
        # 0017 grace pass so a quick resume is not a late success (spec 0043 #6.3).
        return build(
            ProviderOutcome.NOT_FOUND,
            failure_code=constants.SBIEPAY_ABORTED,
        )

    if status in constants.STATUS_NO_RECORDS:
        return build(ProviderOutcome.NOT_FOUND)

    if status in constants.STATUS_PENDING:
        return build(ProviderOutcome.PENDING)

    if status in constants.STATUS_REVERSED:
        # Money moved and came back through a channel Dristi did not start; the
        # payment fails and is flagged for an operator (spec 0043 #6.3).
        return build(
            ProviderOutcome.FAILED,
            failure_code=constants.SBIEPAY_REVERSED,
            failure_message=constants.FAILURE_MESSAGE,
            reconciliation_code=constants.SBIEPAY_REVERSED,
        )

    logger.warning(
        "event=%s provider_payment_id=%s sbiepay_status=%r description=%r outcome=PENDING",
        constants.SBIEPAY_UNKNOWN_STATUS,
        provider_payment_id,
        record.status,
        record.status_description,
    )
    return build(ProviderOutcome.PENDING, failure_code=constants.SBIEPAY_UNKNOWN_STATUS)


def map_records(
    records: Sequence[DVRecord], *, provider_payment_id: str, merchant_id: str
) -> ProviderStatus:
    """Map one or more DV records to a single ``ProviderStatus`` (spec 0043 #6.3, Q-7).

    SBIePay allows up to three attempts on one order number, so a DV reply may
    carry several records. Each is mapped on its own and the highest-priority
    outcome wins (``SUCCESS`` > ``PENDING`` > ``NOT_FOUND`` > ``FAILED``), so a
    success is credited whatever the line order and a ``FAIL``/``ABORT`` never
    overrides money that is in or on its way. A record for a different order or
    merchant already maps to ``PENDING`` (``SBIEPAY_RECORD_MISMATCH``) and so
    cannot win over a genuine success.
    """

    statuses = [
        map_record(record, provider_payment_id=provider_payment_id, merchant_id=merchant_id)
        for record in records
    ]
    return max(statuses, key=lambda status: _OUTCOME_PRIORITY[status.outcome])
