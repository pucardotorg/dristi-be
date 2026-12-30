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


@pytest.mark.skip(reason="Q-1: awaiting SBI kit vectors")
def test_kit_published_vectors():
    """Known-answer test against the SBI integration kit (spec 0043 #7.1, #17, Q-1).

    The tests above only prove our code round-trips its *own* output. The kit's
    checksum input, padding and key encoding are still assumptions, and if any is
    wrong every redirect fails at SBI. This placeholder keeps the gap visible:
    before enabling ``sbiepay`` in any environment, fill in the kit's published
    sample and un-skip. The kit sample shows::

        plainText     = "hello"
        encrptionKey  = "KHohdmJKjnAQ4NahuaoQBw=="   # text format, AES-192
        checksumType  = "SHA256"

    but prints no expected ciphertext, so the known-answer value must be captured
    from a run of the kit (or supplied by SBI) during onboarding:

        KIT_KEY        = "KHohdmJKjnAQ4NahuaoQBw=="
        KIT_PLAINTEXT  = "hello"
        KIT_CIPHERTEXT = "<base64 from the SBI kit>"

        assert crypto.decrypt(KIT_CIPHERTEXT, KIT_KEY.encode("utf-8")) == KIT_PLAINTEXT
    """

    raise AssertionError("Fill in the SBI kit's known-answer vector (Q-1).")
