"""Browser / push response parsing (spec 0043 #5).

SBIePay delivers the outcome twice for the same transaction: the browser posts
``encData`` to the callback endpoint and SBIePay's server posts ``pushRespData``
to the push endpoint. Both decrypt to the same layout. Nothing here is treated
as proof — ``trusted`` is **always** ``False`` (spec 0043 #5.3): the payload is a
hint that tells ``apps.payments`` *which* payment to verify, never *what*
happened. AES-CBC is not authenticated, SBI mandates DV, and a browser ``FAIL``
can contradict a real success. The authoritative outcome comes only from Double
Verification by our own order number (#6).
"""

import logging
from collections.abc import Mapping

from apps.payments.providers.base import (
    ProviderCallback,
    ProviderCallbackMalformed,
    ProviderOutcome,
    ProviderStatus,
)

from . import constants
from .config import SBIePayConfig, SBIePayKeyError, load_config_key
from .crypto import SBIePayCryptoError, decrypt
from .response_parser import parse_response
from .status_mapper import coarse_outcome

logger = logging.getLogger(constants.LOGGER_NAME)


def parse(payload: Mapping[str, str], config: SBIePayConfig) -> ProviderCallback:
    """Parse a browser or push response into an untrusted ``ProviderCallback``."""

    fields = {str(key): ("" if value is None else str(value)) for key, value in payload.items()}

    enc_data = (fields.get(constants.CALLBACK_ENC_DATA, "") or "").strip()
    push_data = (fields.get(constants.CALLBACK_PUSH_DATA, "") or "").strip()
    cipher = enc_data or push_data
    channel = constants.CHANNEL_BROWSER if enc_data else constants.CHANNEL_PUSH

    if not cipher:
        raise ProviderCallbackMalformed(
            constants.SBIEPAY_CALLBACK_MALFORMED,
            "The SBIePay response carries neither encData nor pushRespData.",
        )

    merchant_id = (fields.get(constants.CALLBACK_MERCHANT_ID, "") or "").strip()
    if merchant_id and merchant_id != config.merchant_id:
        # A response meant for another merchant id (e.g. a UAT response reaching
        # production) is never correlated (spec 0043 #5.2).
        raise ProviderCallbackMalformed(
            constants.SBIEPAY_MERCHANT_MISMATCH,
            "The SBIePay response carries a different merchant id.",
        )

    try:
        plaintext = decrypt(cipher, load_config_key(config))
    except (SBIePayCryptoError, SBIePayKeyError) as exc:
        # Uncorrelatable: apps.payments redirects status=UNKNOWN (or answers the
        # push 200) and the poller resolves the payment by its stored order
        # number (spec 0043 #5.2).
        logger.warning("event=%s reason=%s", constants.SBIEPAY_RESPONSE_DECRYPT_FAILED, exc)
        raise ProviderCallbackMalformed(
            constants.SBIEPAY_RESPONSE_DECRYPT_FAILED,
            "The encrypted SBIePay response could not be decrypted.",
        ) from exc

    response = parse_response(plaintext, config)
    outcome = coarse_outcome(response.status)
    failed = outcome == ProviderOutcome.FAILED

    hint = ProviderStatus(
        provider_payment_id=response.order_number,
        outcome=outcome,
        amount=None,
        provider_reference=response.atrn,
        paid_at=None,
        failure_code=constants.SBIEPAY_PAYMENT_FAILED if failed else "",
        failure_message=constants.FAILURE_MESSAGE if failed else "",
        metadata={
            "cin": response.cin,
            "bank_code": response.bank_code,
            "pay_mode": response.pay_mode,
            "sbiepay_status": response.status,
        },
    )

    logger.info(
        "event=%s channel=%s provider_payment_id=%s hinted_status=%r atrn=%s",
        constants.EVENT_CALLBACK_RECEIVED,
        channel,
        response.order_number,
        response.status,
        response.atrn,
    )
    return ProviderCallback(status=hint, trusted=False)
