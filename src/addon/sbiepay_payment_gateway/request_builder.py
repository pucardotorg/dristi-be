"""Build the SBIePay redirect form from an initiation request (spec 0043 #4).

``build_request`` makes no network call: it only encrypts and assembles form
fields, so it can fail only permanently (configuration, amount, account mapping)
and is deterministic at the packet level — the same request always yields the
same order number and the same plaintext Transaction (and Multiaccount) packet.
Only the random IV, and therefore the ciphertext, differs on a replay
(spec 0043 #7.2).
"""

import logging
import re
from dataclasses import dataclass
from uuid import UUID

from apps.payments.providers.base import InitiationRequest, ProviderPermanentError

from . import accounts, constants, crypto, packets
from .config import SBIePayConfig, load_config_key

logger = logging.getLogger(constants.LOGGER_NAME)

_NON_DIGIT = re.compile(r"\D")


@dataclass(frozen=True)
class SBIePayRequest:
    """The assembled SBIePay request: the order number, form and metadata."""

    provider_payment_id: str
    form_fields: dict[str, str]
    metadata: dict


def order_number(reference: UUID, prefix: str) -> str:
    """Deterministic Merchant Order Number from the reference (spec 0043 #4.4).

    ``prefix`` + the 32-character uppercase hex of the batch/payment id. There is
    no 20-character limit as in e-GRAS, so the full UUID is used and no
    truncation collisions are possible.
    """

    return f"{prefix}{reference.hex.upper()}"


def _reference_label(request: InitiationRequest) -> str:
    """The traceability token in Other Details: a payment number, or the batch id."""

    if len(request.payment_numbers) == 1:
        return request.payment_numbers[0]
    return f"BATCH-{request.reference.hex.upper()}"


def _mask_payer(payer) -> str:
    """Name initial and the last four phone digits only (spec 0043 #15, #16)."""

    name = (payer.name or "").strip()
    phone = _NON_DIGIT.sub("", payer.phone or "")
    masked_name = f"{name[0]}***" if name else "-"
    masked_phone = f"****{phone[-4:]}" if len(phone) >= 4 else "-"
    return f"name={masked_name} phone={masked_phone}"


def build_request(request: InitiationRequest, config: SBIePayConfig) -> SBIePayRequest:
    """Assemble the SBIePay redirect form for one collection (spec 0043 #4)."""

    if request.currency != constants.SUPPORTED_CURRENCY:
        raise ProviderPermanentError(
            constants.SBIEPAY_UNSUPPORTED_CURRENCY,
            f"SBIePay collects only {constants.SUPPORTED_CURRENCY}, not {request.currency!r}.",
        )
    try:
        posting_amount = packets.format_amount(request.amount)
    except ValueError as exc:
        raise ProviderPermanentError(constants.SBIEPAY_AMOUNT_INVALID, str(exc)) from exc

    provider_payment_id = order_number(request.reference, config.order_prefix)
    other_details = packets.build_other_details(_reference_label(request), request.demand_numbers)
    key = load_config_key(config)

    transaction_packet = packets.pipe_join(
        [
            config.merchant_id,  # 1 Merchant ID
            constants.OPERATING_MODE,  # 2 Operating Mode (DOM)
            constants.MERCHANT_COUNTRY,  # 3 Merchant Country (IN)
            constants.SUPPORTED_CURRENCY,  # 4 Merchant Currency (INR)
            posting_amount,  # 5 Posting Amount (0.00)
            other_details,  # 6 Other Details
            config.return_url,  # 7 Success URL
            config.return_url,  # 8 Fail URL (the same endpoint)
            constants.AGGREGATOR_ID,  # 9 Aggregator ID (SBIEPAY)
            provider_payment_id,  # 10 Merchant Order Number
            constants.MERCHANT_CUSTOMER_ID,  # 11 Merchant Customer ID (NA)
            config.paymode,  # 12 Paymode
            constants.ACCESS_MEDIUM,  # 13 Access Medium (ONLINE)
            constants.TRANSACTION_SOURCE,  # 14 Transaction Source (ONLINE)
        ]
    )

    form_fields = {
        constants.FIELD_ENCRYPT_TRANS: crypto.encrypt(transaction_packet, key),
        constants.FIELD_MERCHANT_ID: config.merchant_id,
    }
    metadata: dict = {
        "order_number": provider_payment_id,
        "multi_account": config.multi_account_enabled,
    }

    if config.multi_account_enabled:
        account_packet, instructions = accounts.build_account_packet(
            request.lines, account_map=config.account_map, total=request.amount
        )
        form_fields[constants.FIELD_MULTI_ACCOUNT] = crypto.encrypt(account_packet, key)
        metadata["accounts"] = [
            {"identifier": instruction.identifier, "amount": str(instruction.amount)}
            for instruction in instructions
        ]

    logger.info(
        "event=%s provider_payment_id=%s amount=%s paymode=%s multi_account=%s %s",
        constants.EVENT_REQUEST_BUILT,
        provider_payment_id,
        posting_amount,
        config.paymode,
        config.multi_account_enabled,
        _mask_payer(request.payer),
    )
    return SBIePayRequest(
        provider_payment_id=provider_payment_id, form_fields=form_fields, metadata=metadata
    )
