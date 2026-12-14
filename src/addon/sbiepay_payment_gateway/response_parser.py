"""Decrypted browser/push string → :class:`SBIePayResponse` (spec 0043 #5.1).

The browser (``encData``) and push (``pushRespData``) channels carry the same
pipe-separated layout. Fields are read by position; extra trailing fields are
accepted (SBIePay appends ``Ref1…Ref9``). The Merchant ID in the packet and the
order-number shape are validated, because a response meant for another merchant
or a mangled packet must never be correlated to a Dristi payment.
"""

from dataclasses import dataclass

from apps.payments.providers.base import ProviderCallbackMalformed

from . import constants, packets
from .config import SBIePayConfig


@dataclass(frozen=True)
class SBIePayResponse:
    """The parsed fields of a browser/push response (spec 0043 #5.1)."""

    order_number: str
    atrn: str
    status: str
    amount: str
    currency: str
    pay_mode: str
    other_details: str
    reason: str
    bank_code: str
    bank_reference: str
    transaction_date: str
    country: str
    cin: str
    merchant_id: str
    fee: str
    gst: str


def parse_response(plaintext: str, config: SBIePayConfig) -> SBIePayResponse:
    """Split a decrypted response string by position (spec 0043 #5.2).

    Raises :class:`ProviderCallbackMalformed` when there are too few fields, the
    Merchant ID does not match, or the order number has the wrong prefix/length.
    """

    parts = plaintext.split("|")
    if len(parts) < constants.RESPONSE_MIN_FIELDS:
        raise ProviderCallbackMalformed(
            constants.SBIEPAY_CALLBACK_MALFORMED,
            "The SBIePay response has too few fields.",
        )

    def at(index: int) -> str:
        return parts[index].strip()

    order_number = at(constants.RESPONSE_ORDER_NUMBER)
    merchant_id = at(constants.RESPONSE_MERCHANT_ID)

    if merchant_id != config.merchant_id:
        raise ProviderCallbackMalformed(
            constants.SBIEPAY_MERCHANT_MISMATCH,
            "The SBIePay response carries a different merchant id.",
        )
    if not order_number.startswith(config.order_prefix) or (
        len(order_number) != config.order_number_length
    ):
        raise ProviderCallbackMalformed(
            constants.SBIEPAY_CALLBACK_MALFORMED,
            "The SBIePay response order number has the wrong shape.",
        )

    fee, gst = packets.split_fee_gst(at(constants.RESPONSE_FEE_GST))
    return SBIePayResponse(
        order_number=order_number,
        atrn=at(constants.RESPONSE_ATRN),
        status=at(constants.RESPONSE_STATUS),
        amount=at(constants.RESPONSE_AMOUNT),
        currency=at(constants.RESPONSE_CURRENCY),
        pay_mode=at(constants.RESPONSE_PAY_MODE),
        other_details=at(constants.RESPONSE_OTHER_DETAILS),
        reason=at(constants.RESPONSE_REASON),
        bank_code=at(constants.RESPONSE_BANK_CODE),
        bank_reference=at(constants.RESPONSE_BANK_REFERENCE),
        transaction_date=at(constants.RESPONSE_TRANSACTION_DATE),
        country=at(constants.RESPONSE_COUNTRY),
        cin=at(constants.RESPONSE_CIN),
        merchant_id=merchant_id,
        fee=fee,
        gst=gst,
    )
