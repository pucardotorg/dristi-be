"""AES encryption/decryption of SBIePay packets (spec 0043 #7).

The scheme follows the guide's Python integration kit ("Python Code is provided
below for reference")::

    concatePipe = message + "|" + result.hexdigest()   # SHA-256 checksum appended
    padded      = pad(concatePipe.encode("UTF-8"))      # PKCS#7
    iv          = os.urandom(AES.block_size)            # 16 random bytes
    cipher      = AES.new(key.encode("UTF-8"), AES.MODE_CBC, iv)
    return base64.b64encode(iv + cipher.encrypt(padded))

The guide prints only part of that function, so what ``result`` hashes, how
``pad`` pads, and whether a checksum is used at all are **assumptions** that must
be confirmed against the kit's test vectors at onboarding (spec 0043 #7.1, Q-1).
They are kept in this one module so that confirming them changes nothing else.

``cryptography`` is used (already a dependency through e-GRAS); the SBI Java jar
and PHP kit are not vendored. AES-CBC is *not* authenticated — a successful
decryption does not prove integrity — so a decrypted response stays an untrusted
hint and the authoritative outcome always comes from DV (spec 0043 #5.3).
"""

import base64
import binascii
import hashlib
import os
import re

from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

# AES block/IV size and the SHA-256 checksum length (64 hex characters).
IV_LENGTH = 16
_BLOCK_BITS = 128
_CHECKSUM_RE = re.compile(r"^[0-9a-fA-F]{64}$")
# AES keys are 128, 192 or 256 bits.
VALID_KEY_LENGTHS = (16, 24, 32)


class SBIePayCryptoError(Exception):
    """A packet could not be decrypted, unpadded, decoded or checksum-matched.

    The key is never included in the message, so the error text is safe to log.
    """


def _sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def encrypt(packet: str, key: bytes, *, add_checksum: bool = True, iv: bytes | None = None) -> str:
    """Encrypt a plaintext packet to the base64 ``iv || ciphertext`` wire value.

    A fresh random IV is used per call (``iv`` is only for test vectors), so the
    same packet yields a different ciphertext each time — deterministic at the
    packet level, not the wire level (spec 0043 #7.2). When ``add_checksum`` is
    set the SHA-256 hex of the packet is appended as ``packet|<checksum>`` before
    padding, as the kit does.
    """

    plaintext = f"{packet}|{_sha256_hex(packet)}" if add_checksum else packet
    iv = iv if iv is not None else os.urandom(IV_LENGTH)
    padder = padding.PKCS7(_BLOCK_BITS).padder()
    padded = padder.update(plaintext.encode("utf-8")) + padder.finalize()
    encryptor = Cipher(algorithms.AES(key), modes.CBC(iv)).encryptor()
    ciphertext = encryptor.update(padded) + encryptor.finalize()
    return base64.b64encode(iv + ciphertext).decode("ascii")


def decrypt(wire_value: str, key: bytes) -> str:
    """Decrypt a base64 ``iv || ciphertext`` wire value back to the packet.

    Reverses :func:`encrypt`. When the decrypted text ends in ``|<64 hex chars>``
    the trailing checksum is verified and stripped; a mismatch raises. With no
    trailing checksum the text is returned as is (spec 0043 #7.1, Q-1). Any
    malformed, truncated, tampered or wrong-key input raises
    :class:`SBIePayCryptoError`.
    """

    try:
        blob = base64.b64decode(wire_value or "", validate=True)
    except (binascii.Error, ValueError) as exc:
        raise SBIePayCryptoError("The SBIePay packet is not valid base64.") from exc

    if len(blob) <= IV_LENGTH or (len(blob) - IV_LENGTH) % IV_LENGTH != 0:
        raise SBIePayCryptoError("The SBIePay packet is not a whole number of AES blocks.")

    iv, ciphertext = blob[:IV_LENGTH], blob[IV_LENGTH:]
    decryptor = Cipher(algorithms.AES(key), modes.CBC(iv)).decryptor()
    padded = decryptor.update(ciphertext) + decryptor.finalize()

    unpadder = padding.PKCS7(_BLOCK_BITS).unpadder()
    try:
        plaintext = (unpadder.update(padded) + unpadder.finalize()).decode("utf-8")
    except (ValueError, UnicodeDecodeError) as exc:
        raise SBIePayCryptoError(
            "The SBIePay packet could not be decrypted (bad key or tampered)."
        ) from exc

    return _strip_checksum(plaintext)


def _strip_checksum(plaintext: str) -> str:
    """Verify and remove a trailing ``|<sha256-hex>`` checksum when present."""

    head, separator, tail = plaintext.rpartition("|")
    if separator and _CHECKSUM_RE.match(tail):
        if _sha256_hex(head).lower() != tail.lower():
            raise SBIePayCryptoError("The SBIePay packet checksum did not match.")
        return head
    return plaintext
