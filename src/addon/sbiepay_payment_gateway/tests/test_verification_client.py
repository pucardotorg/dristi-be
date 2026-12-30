"""Double Verification HTTP client tests (spec 0043 #6.1, #17)."""

from unittest import mock

import pytest
import requests

from addon.sbiepay_payment_gateway import constants, crypto, verification_client
from addon.sbiepay_payment_gateway.status_mapper import map_records
from apps.payments.providers.base import ProviderOutcome, ProviderTransientError

from .base import MERCHANT_ID, ORDER_NUMBER, TEST_KEY, dv_response, make_config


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
        records = verification_client.fetch_record(make_config(), provider_payment_id=ORDER_NUMBER)
    assert len(records) == 1
    record = records[0]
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
        records = verification_client.fetch_record(make_config(), provider_payment_id=ORDER_NUMBER)
    assert records[0].status == "SUCCESS"
    assert records[0].order_number == ORDER_NUMBER


# --- M1: a no-record reply must map to NOT_FOUND, not stick transient --------
@pytest.mark.parametrize(
    "body",
    [
        "NO RECORDS FOUND",
        "|NO RECORDS FOUND|",
        "1000020||NO RECORDS FOUND|||||",
        "No Record Found",
    ],
)
def test_no_records_reply_maps_to_not_found(body):
    with mock_post(text=body):
        records = verification_client.fetch_record(make_config(), provider_payment_id=ORDER_NUMBER)
    status = map_records(records, provider_payment_id=ORDER_NUMBER, merchant_id=MERCHANT_ID)
    assert status.outcome == ProviderOutcome.NOT_FOUND


# --- M2: a real FAIL record is never mistaken for a request error ------------
def test_fail_record_with_error_like_description_is_not_rejected():
    body = dv_response(status="FAIL", status_description="Invalid request from bank")
    with mock_post(text=body):
        records = verification_client.fetch_record(make_config(), provider_payment_id=ORDER_NUMBER)
    assert records[0].status == "FAIL"
    status = map_records(records, provider_payment_id=ORDER_NUMBER, merchant_id=MERCHANT_ID)
    assert status.outcome == ProviderOutcome.FAILED
    assert status.failure_code == constants.SBIEPAY_PAYMENT_FAILED


def test_bare_error_message_is_still_rejected():
    for message in ("Invalid Merchant Id", "No valid merchant packet", "Invalid ATRN"):
        with mock_post(text=message):
            with pytest.raises(ProviderTransientError) as caught:
                verification_client.fetch_record(make_config(), provider_payment_id=ORDER_NUMBER)
        assert caught.value.code == constants.SBIEPAY_VERIFY_REJECTED


# --- N2: several records for one order; a success wins, order-independent -----
@pytest.mark.parametrize("order", ["abort_first", "success_first"])
def test_multiple_records_success_wins_regardless_of_order(order):
    abort = dv_response(status="ABORT", status_description="Session expired")
    success = dv_response(status="SUCCESS")
    body = f"{abort}\n{success}" if order == "abort_first" else f"{success}\n{abort}"
    with mock_post(text=body):
        records = verification_client.fetch_record(make_config(), provider_payment_id=ORDER_NUMBER)
    assert len(records) == 2
    status = map_records(records, provider_payment_id=ORDER_NUMBER, merchant_id=MERCHANT_ID)
    assert status.outcome == ProviderOutcome.SUCCESS
    assert status.provider_reference == "2011578958428"


def test_multiple_records_fail_does_not_override_pending():
    fail = dv_response(status="FAIL")
    pending = dv_response(status="BOOKED", status_description="Awaiting bank")
    with mock_post(text=f"{fail}\n{pending}"):
        records = verification_client.fetch_record(make_config(), provider_payment_id=ORDER_NUMBER)
    status = map_records(records, provider_payment_id=ORDER_NUMBER, merchant_id=MERCHANT_ID)
    assert status.outcome == ProviderOutcome.PENDING
