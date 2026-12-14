"""AES-CBC encryption/decryption tests (spec 0043 #7, #17)."""

import base64

import pytest

from addon.sbiepay_payment_gateway import crypto

from .base import TEST_KEY

PACKET = "1000020|DOM|IN|INR|775.00|^DRISTI^PAY-1^|SBIEPAY|DR0F9D|NA|NB|ONLINE|ONLINE"


def test_round_trip_with_checksum():
    wire = crypto.encrypt(PACKET, TEST_KEY)
    assert crypto.decrypt(wire, TEST_KEY) == PACKET


def test_round_trip_without_checksum():
    wire = crypto.encrypt(PACKET, TEST_KEY, add_checksum=False)
    assert crypto.decrypt(wire, TEST_KEY) == PACKET


def test_text_key_is_aes_192():
    # The kit's 24-character key string is used as its 24 UTF-8 bytes (AES-192).
    assert len(TEST_KEY) == 24


def test_fresh_random_iv_per_call():
    first = crypto.encrypt(PACKET, TEST_KEY)
    second = crypto.encrypt(PACKET, TEST_KEY)
    assert first != second  # the IV, and so the ciphertext, differ
    assert crypto.decrypt(first, TEST_KEY) == crypto.decrypt(second, TEST_KEY) == PACKET


def test_iv_is_prepended_and_base64():
    iv = b"0123456789abcdef"
    wire = crypto.encrypt(PACKET, TEST_KEY, iv=iv)
    assert base64.b64decode(wire)[:16] == iv


def test_wrong_key_raises():
    wire = crypto.encrypt(PACKET, TEST_KEY)
    with pytest.raises(crypto.SBIePayCryptoError):
        crypto.decrypt(wire, b"wrongkeywrongkey")


def test_truncated_value_raises():
    wire = crypto.encrypt(PACKET, TEST_KEY)
    with pytest.raises(crypto.SBIePayCryptoError):
        crypto.decrypt(wire[:-8], TEST_KEY)


def test_bad_base64_raises():
    with pytest.raises(crypto.SBIePayCryptoError):
        crypto.decrypt("not base64 !!!", TEST_KEY)


def test_checksum_mismatch_raises():
    # Encrypt a packet whose appended checksum is for a different packet.
    tampered = crypto.encrypt(f"{PACKET}|" + "0" * 64, TEST_KEY, add_checksum=False)
    with pytest.raises(crypto.SBIePayCryptoError):
        crypto.decrypt(tampered, TEST_KEY)


def test_key_never_in_exception_text():
    wire = crypto.encrypt(PACKET, TEST_KEY)
    try:
        crypto.decrypt(wire, b"anotherwrongkey!")
    except crypto.SBIePayCryptoError as exc:
        assert "anotherwrongkey" not in str(exc)
        assert TEST_KEY.decode() not in str(exc)
