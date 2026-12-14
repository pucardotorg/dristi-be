"""Double Verification HTTP client tests (spec 0043 #6.1, #17)."""

from unittest import mock

import pytest
import requests

from addon.sbiepay_payment_gateway import constants, crypto, verification_client
from apps.payments.providers.base import ProviderTransientError

from .base import ORDER_NUMBER, TEST_KEY, dv_response, make_config


def mock_post(*, text="", status_code=200, ok=True):
    response = mock.Mock(spec=requests.Response)
    response.text = text
    response.status_code = status_code
    response.ok = ok
    return mock.patch.object(requests, "post", return_value=response)


def test_request_body_blank_atrn_and_amount():
    config = make_config()
    with mock_post(text=dv_response()) as post:
        verification_client.fetch_record(config, provider_payment_id=ORDER_NUMBER)
    _, kwargs = post.call_args
    data = kwargs["data"]
    assert data[constants.DV_QUERY_REQUEST] == f"|{config.merchant_id}|{ORDER_NUMBER}|"
    assert data[constants.DV_AGGREGATOR_ID] == "SBIEPAY"
    assert data[constants.DV_MERCHANT_ID_PARAM] == config.merchant_id
    assert kwargs["timeout"] == config.timeout
    assert kwargs["verify"] == config.verify_ssl


def test_parses_plain_response():
    with mock_post(text=dv_response(status="SUCCESS")):
        record = verification_client.fetch_record(make_config(), provider_payment_id=ORDER_NUMBER)
    assert record.status == "SUCCESS"
    assert record.order_number == ORDER_NUMBER
    assert record.atrn == "2011578958428"
    assert record.amount == "775.00"
    assert record.status_description == "Payment Success"


def test_timeout_raises_transient():
    with mock.patch.object(requests, "post", side_effect=requests.Timeout):
        with pytest.raises(ProviderTransientError) as caught:
            verification_client.fetch_record(make_config(), provider_payment_id=ORDER_NUMBER)
    assert caught.value.code == constants.SBIEPAY_VERIFY_TIMEOUT


def test_connection_error_raises_transient():
    with mock.patch.object(requests, "post", side_effect=requests.ConnectionError):
        with pytest.raises(ProviderTransientError) as caught:
            verification_client.fetch_record(make_config(), provider_payment_id=ORDER_NUMBER)
    assert caught.value.code == constants.SBIEPAY_VERIFY_UNAVAILABLE


def test_non_2xx_raises_transient():
    with mock_post(text="error", status_code=503, ok=False):
        with pytest.raises(ProviderTransientError) as caught:
            verification_client.fetch_record(make_config(), provider_payment_id=ORDER_NUMBER)
    assert caught.value.code == constants.SBIEPAY_VERIFY_UNAVAILABLE


def test_error_message_body_is_rejected():
    with mock_post(text="Invalid Merchant Id"):
        with pytest.raises(ProviderTransientError) as caught:
            verification_client.fetch_record(make_config(), provider_payment_id=ORDER_NUMBER)
    assert caught.value.code == constants.SBIEPAY_VERIFY_REJECTED


def test_unparsable_body_raises_malformed():
    with mock_post(text="garbage-no-pipes"):
        with pytest.raises(ProviderTransientError) as caught:
            verification_client.fetch_record(make_config(), provider_payment_id=ORDER_NUMBER)
    assert caught.value.code == constants.SBIEPAY_VERIFY_MALFORMED


def test_encrypted_body_fallback():
    # Some environments return the DV response encrypted; the plain parse fails,
    # so it is decrypted with the same key (spec 0043 #6.1).
    encrypted = crypto.encrypt(dv_response(status="SUCCESS"), TEST_KEY)
    with mock_post(text=encrypted):
        record = verification_client.fetch_record(make_config(), provider_payment_id=ORDER_NUMBER)
    assert record.status == "SUCCESS"
    assert record.order_number == ORDER_NUMBER
