"""Browser / push callback parsing tests (spec 0043 #5, #17)."""

import pytest

from addon.sbiepay_payment_gateway import constants
from addon.sbiepay_payment_gateway.callback_parser import parse
from apps.payments.providers.base import ProviderCallbackMalformed, ProviderOutcome

from .base import ORDER_NUMBER, encrypt_browser, make_config


def test_browser_enc_data_is_untrusted():
    callback = parse(
        {constants.CALLBACK_ENC_DATA: encrypt_browser(), constants.CALLBACK_MERCHANT_ID: "1000020"},
        make_config(),
    )
    assert callback.trusted is False
    assert callback.status.provider_payment_id == ORDER_NUMBER
    assert callback.status.outcome == ProviderOutcome.SUCCESS
    assert callback.status.provider_reference == "2011578958428"


def test_push_resp_data_is_read_when_enc_data_absent():
    callback = parse(
        {constants.CALLBACK_PUSH_DATA: encrypt_browser(status="PENDING")}, make_config()
    )
    assert callback.trusted is False
    assert callback.status.outcome == ProviderOutcome.PENDING


def test_fail_hint_maps_to_failed():
    callback = parse({constants.CALLBACK_ENC_DATA: encrypt_browser(status="FAIL")}, make_config())
    assert callback.status.outcome == ProviderOutcome.FAILED
    assert callback.status.failure_code == constants.SBIEPAY_PAYMENT_FAILED


def test_missing_cipher_raises():
    with pytest.raises(ProviderCallbackMalformed) as caught:
        parse({constants.CALLBACK_MERCHANT_ID: "1000020"}, make_config())
    assert caught.value.code == constants.SBIEPAY_CALLBACK_MALFORMED


def test_foreign_merchant_id_raises():
    with pytest.raises(ProviderCallbackMalformed) as caught:
        parse(
            {constants.CALLBACK_ENC_DATA: encrypt_browser(), constants.CALLBACK_MERCHANT_ID: "999"},
            make_config(),
        )
    assert caught.value.code == constants.SBIEPAY_MERCHANT_MISMATCH


def test_undecryptable_raises_decrypt_failed():
    with pytest.raises(ProviderCallbackMalformed) as caught:
        parse({constants.CALLBACK_ENC_DATA: "not-decryptable"}, make_config())
    assert caught.value.code == constants.SBIEPAY_RESPONSE_DECRYPT_FAILED


def test_wrong_key_response_is_uncorrelatable():
    # Encrypted with a different key: decryption fails, so it cannot be correlated.
    forged = encrypt_browser(key=b"0123456789abcdef01234567")
    with pytest.raises(ProviderCallbackMalformed) as caught:
        parse({constants.CALLBACK_ENC_DATA: forged}, make_config())
    assert caught.value.code == constants.SBIEPAY_RESPONSE_DECRYPT_FAILED
