"""Transaction-packet / form-field tests (spec 0043 #4, #17)."""

from decimal import Decimal

import pytest

from addon.sbiepay_payment_gateway import constants, crypto, request_builder
from apps.payments.providers.base import ProviderPermanentError

from .base import ORDER_NUMBER, TEST_KEY, make_config, make_line, make_request


def decrypt_trans(form):
    return crypto.decrypt(form[constants.FIELD_ENCRYPT_TRANS], TEST_KEY)


def test_order_number_is_prefixed_full_uuid_hex():
    built = request_builder.build_request(make_request([make_line("775.00")]), make_config())
    assert built.provider_payment_id == ORDER_NUMBER
    assert len(built.provider_payment_id) == len("DR") + 32


def test_transaction_packet_fields_and_order():
    config = make_config()
    built = request_builder.build_request(make_request([make_line("775.00")]), config)
    packet = decrypt_trans(built.form_fields)
    parts = packet.split("|")
    assert parts[0] == config.merchant_id
    assert parts[1] == "DOM"
    assert parts[2] == "IN"
    assert parts[3] == "INR"
    assert parts[4] == "775.00"
    assert parts[5].startswith("^DRISTI^")
    assert parts[6] == config.return_url  # Success URL
    assert parts[7] == config.return_url  # Fail URL — the same endpoint
    assert parts[8] == "SBIEPAY"
    assert parts[9] == ORDER_NUMBER
    assert parts[10] == "NA"
    assert parts[11] == "NB"
    assert parts[12] == "ONLINE"
    assert parts[13] == "ONLINE"


def test_merch_id_is_sent_plain():
    built = request_builder.build_request(make_request([make_line("775.00")]), make_config())
    assert built.form_fields[constants.FIELD_MERCHANT_ID] == "1000020"


def test_paise_carried_never_rounded():
    built = request_builder.build_request(make_request([make_line("12.50")]), make_config())
    assert decrypt_trans(built.form_fields).split("|")[4] == "12.50"


def test_three_decimal_amount_is_rejected():
    request = make_request([make_line("10.00")], amount=Decimal("12.509"))
    with pytest.raises(ProviderPermanentError) as caught:
        request_builder.build_request(request, make_config())
    assert caught.value.code == constants.SBIEPAY_AMOUNT_INVALID


def test_wrong_currency_is_rejected():
    request = make_request([make_line("10.00")], currency="USD")
    with pytest.raises(ProviderPermanentError) as caught:
        request_builder.build_request(request, make_config())
    assert caught.value.code == constants.SBIEPAY_UNSUPPORTED_CURRENCY


def test_deterministic_packet_on_replay_only_iv_differs():
    request = make_request([make_line("775.00")])
    config = make_config()
    first = request_builder.build_request(request, config)
    second = request_builder.build_request(request, config)
    assert first.provider_payment_id == second.provider_payment_id
    assert (
        first.form_fields[constants.FIELD_ENCRYPT_TRANS]
        != second.form_fields[constants.FIELD_ENCRYPT_TRANS]
    )
    assert decrypt_trans(first.form_fields) == decrypt_trans(second.form_fields)


def test_no_multi_account_field_when_disabled():
    built = request_builder.build_request(make_request([make_line("775.00")]), make_config())
    assert constants.FIELD_MULTI_ACCOUNT not in built.form_fields
    assert built.metadata["multi_account"] is False


def test_multi_account_field_when_enabled():
    config = make_config(multi_account_enabled=True, account_map={"COURT_FEE": "ACCT-COURT"})
    built = request_builder.build_request(make_request([make_line("775.00")]), config)
    assert constants.FIELD_MULTI_ACCOUNT in built.form_fields
    account_packet = crypto.decrypt(built.form_fields[constants.FIELD_MULTI_ACCOUNT], TEST_KEY)
    assert account_packet == "775.00|INR|ACCT-COURT"
    assert built.metadata["accounts"] == [{"identifier": "ACCT-COURT", "amount": "775.00"}]


def test_batch_uses_batch_reference_label():
    request = make_request(
        [make_line("100.00", demand_number="DMD-1"), make_line("200.00", demand_number="DMD-2")],
        payment_numbers=("PAY-1", "PAY-2"),
    )
    built = request_builder.build_request(request, make_config())
    other = decrypt_trans(built.form_fields).split("|")[5]
    assert other.startswith("^DRISTI^BATCH-")
    assert "DMD-1" in other and "DMD-2" in other
