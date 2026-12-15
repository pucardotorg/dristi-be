"""Server-to-server Double Verification (DV) status lookup (spec 0043 #6.1).

The only authoritative outcome of an SBIePay payment comes from this HTTPS form
POST, always by our *own* Merchant Order Number — never by a callback-supplied
ATRN, which a forged callback could point at someone else's successful receipt.
The lookup leaves ATRN and amount blank (``|MID|Order|``); the amount is compared
in ``apps.payments`` (0017 #9.5). The response is a plain pipe-separated string;
if an environment returns it encrypted, it is decrypted with the same key before
parsing, decided by trying the plain parse first (never by a setting).
"""

import logging
import time

import requests

from apps.payments.providers.base import ProviderTransientError

from . import constants, packets
from .config import SBIePayConfig, load_config_key
from .crypto import SBIePayCryptoError, decrypt
from .status_mapper import DVRecord

logger = logging.getLogger(constants.LOGGER_NAME)


def fetch_record(config: SBIePayConfig, *, provider_payment_id: str) -> DVRecord:
    """Query DV by our order number and return the parsed record (spec 0043 #6.1).

    Raises :class:`ProviderTransientError` on timeout, connection failure, a
    non-2xx response, a request-error body or an unparsable reply, so the poller
    retries rather than the payment failing on a broken answer.
    """

    data = {
        constants.DV_QUERY_REQUEST: f"|{config.merchant_id}|{provider_payment_id}|",
        constants.DV_AGGREGATOR_ID: constants.AGGREGATOR_ID,
        constants.DV_MERCHANT_ID_PARAM: config.merchant_id,
    }
    logger.info(
        "event=%s provider_payment_id=%s", constants.EVENT_VERIFY_REQUEST, provider_payment_id
    )

    started = time.monotonic()
    try:
        response = requests.post(
            config.verify_url,
            data=data,
            timeout=config.timeout,
            verify=config.verify_ssl,
        )
    except requests.Timeout as exc:
        raise ProviderTransientError(
            constants.SBIEPAY_VERIFY_TIMEOUT, "The SBIePay status service timed out."
        ) from exc
    except requests.RequestException as exc:
        raise ProviderTransientError(
            constants.SBIEPAY_VERIFY_UNAVAILABLE, "The SBIePay status service is unreachable."
        ) from exc

    latency_ms = int((time.monotonic() - started) * 1000)
    if not response.ok:
        raise ProviderTransientError(
            constants.SBIEPAY_VERIFY_UNAVAILABLE,
            f"The SBIePay status service returned HTTP {response.status_code}.",
        )

    body = (response.text or "").strip()
    record = _parse(body, config, provider_payment_id)

    logger.info(
        "event=%s provider_payment_id=%s sbiepay_status=%r description=%r atrn=%s amount=%s "
        "latency_ms=%d",
        constants.EVENT_VERIFY_RESPONSE,
        provider_payment_id,
        record.status,
        record.status_description,
        record.atrn,
        record.amount,
        latency_ms,
    )
    return record


def _reject_error_body(body: str, provider_payment_id: str) -> None:
    """Raise if the body *is* one of SBIePay's request-error messages (spec 0043 #6.1).

    Matched on the whole stripped body (exact or ``startswith``), never as a
    substring, and only after a record parse has failed — otherwise a real
    ``FAIL`` record whose free-text status description happens to contain, say,
    "invalid request" would be mistaken for a request error and never fail.
    """

    stripped = body.strip().lower()
    if any(stripped == message or stripped.startswith(message) for message in VERIFY_ERRORS):
        logger.error(
            "event=%s provider_payment_id=%s body=%r",
            constants.SBIEPAY_VERIFY_REJECTED,
            provider_payment_id,
            body[:200],
        )
        raise ProviderTransientError(
            constants.SBIEPAY_VERIFY_REJECTED,
            "SBIePay rejected the Double Verification request (configuration or allow-list).",
        )


# Request-error messages, lower-cased once for matching.
VERIFY_ERRORS = tuple(message.lower() for message in constants.VERIFY_ERROR_MESSAGES)


def _match_no_records(text: str) -> str | None:
    """The matched ``NO RECORDS FOUND`` text, if the body is a no-record reply.

    SBI's no-record reply is short and need not fill the record layout, so it is
    recognised before the field-count check: an abandoned payment must map to
    ``NOT_FOUND`` (and the ``not_found_grace`` path), not get stuck transient for
    the whole pending horizon (spec 0043 #6.3; exact UAT format is Q-1/#6.2).
    """

    stripped = (text or "").strip()
    for candidate in (stripped, *(field.strip() for field in stripped.split("|"))):
        if candidate.lower() in constants.STATUS_NO_RECORDS:
            return candidate
    return None


def _no_record(status: str) -> DVRecord:
    """A record carrying only a no-record status, which maps to ``NOT_FOUND``."""

    return DVRecord(
        merchant_id="",
        atrn="",
        status=status,
        country="",
        currency="",
        other_details="",
        order_number="",
        amount="",
        status_description="",
        bank_code="",
        bank_reference="",
        transaction_date="",
        pay_mode="",
        cin="",
        fee="",
        gst="",
    )


def _parse(body: str, config: SBIePayConfig, provider_payment_id: str) -> DVRecord:
    """Parse the DV body (spec 0043 #6.1).

    Order matters: a full record is parsed first (so a real outcome is never
    mistaken for an error), then a no-record reply, then a request-error body,
    and only then the encrypted-response fallback.
    """

    record = _split(body)
    if record is not None:
        return record

    no_records = _match_no_records(body)
    if no_records is not None:
        return _no_record(no_records)

    _reject_error_body(body, provider_payment_id)

    try:
        plaintext = decrypt(body, load_config_key(config))
    except SBIePayCryptoError as exc:
        raise ProviderTransientError(
            constants.SBIEPAY_VERIFY_MALFORMED, "The SBIePay status response was not parsable."
        ) from exc

    record = _split(plaintext)
    if record is not None:
        return record
    no_records = _match_no_records(plaintext)
    if no_records is not None:
        return _no_record(no_records)
    raise ProviderTransientError(
        constants.SBIEPAY_VERIFY_MALFORMED, "The SBIePay status response was not parsable."
    )


def _split(text: str) -> DVRecord | None:
    """Split a plain DV string into a :class:`DVRecord`, or ``None`` if it cannot."""

    parts = (text or "").split("|")
    if len(parts) < constants.DV_MIN_FIELDS:
        return None

    def at(index: int) -> str:
        return parts[index].strip() if index < len(parts) else ""

    fee, gst = packets.split_fee_gst(at(constants.DV_FEE_GST))
    return DVRecord(
        merchant_id=at(constants.DV_MERCHANT_ID),
        atrn=at(constants.DV_ATRN),
        status=at(constants.DV_STATUS),
        country=at(constants.DV_COUNTRY),
        currency=at(constants.DV_CURRENCY),
        other_details=at(constants.DV_OTHER_DETAILS),
        order_number=at(constants.DV_ORDER_NUMBER),
        amount=at(constants.DV_AMOUNT),
        status_description=at(constants.DV_STATUS_DESCRIPTION),
        bank_code=at(constants.DV_BANK_CODE),
        bank_reference=at(constants.DV_BANK_REFERENCE),
        transaction_date=at(constants.DV_TRANSACTION_DATE),
        pay_mode=at(constants.DV_PAY_MODE),
        cin=at(constants.DV_CIN),
        fee=fee,
        gst=gst,
    )
