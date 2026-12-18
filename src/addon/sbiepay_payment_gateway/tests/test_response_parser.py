"""Response-string parsing tests (spec 0043 #5.1, #5.2, #17)."""

import pytest

from addon.sbiepay_payment_gateway import constants
from addon.sbiepay_payment_gateway.response_parser import parse_response
from apps.payments.providers.base import ProviderCallbackMalformed

from .base import ORDER_NUMBER, browser_response, make_config


def test_parses_all_fields():
    response = parse_response(browser_response(), make_config())
    assert response.order_number == ORDER_NUMBER
    assert response.atrn == "2011578958428"
    assert response.status == "SUCCESS"
    assert response.amount == "775.00"
    assert response.pay_mode == "UPI"
    assert response.cin == "10000202026101500074"
    assert response.merchant_id == "1000020"
    assert response.fee == "4.50"
    assert response.gst == "0.81"


def test_accepts_extra_trailing_fields():
    response = parse_response(browser_response(extra_refs="R1|R2|R3"), make_config())
    assert response.order_number == ORDER_NUMBER


def test_too_few_fields_raises():
    with pytest.raises(ProviderCallbackMalformed) as caught:
        parse_response("a|b|c", make_config())
    assert caught.value.code == constants.SBIEPAY_CALLBACK_MALFORMED


def test_merchant_mismatch_in_packet_raises():
    with pytest.raises(ProviderCallbackMalformed) as caught:
        parse_response(browser_response(merchant_id="9999999"), make_config())
    assert caught.value.code == constants.SBIEPAY_MERCHANT_MISMATCH


def test_wrong_order_prefix_raises():
    with pytest.raises(ProviderCallbackMalformed) as caught:
        parse_response(browser_response(order_number="XX0F9D3A"), make_config())
    assert caught.value.code == constants.SBIEPAY_CALLBACK_MALFORMED


def test_wrong_order_length_raises():
    with pytest.raises(ProviderCallbackMalformed) as caught:
        parse_response(browser_response(order_number="DRSHORT"), make_config())
    assert caught.value.code == constants.SBIEPAY_CALLBACK_MALFORMED
