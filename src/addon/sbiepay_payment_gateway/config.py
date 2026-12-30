"""SBIePay configuration loading (spec 0043 #11).

One deployment uses one SBIePay merchant id, so the settings are flat
``SBIEPAY_*`` values read from the environment into a frozen, cached
:class:`SBIePayConfig`. The only credential is the Merchant Encryption Key
(MEK); the config holds just its *path*, and the key bytes are loaded on demand
and never logged, so nothing in the config needs redacting (``__repr__`` is
overridden defensively). The cache is cleared automatically when a ``SBIEPAY_*``
setting changes, which keeps tests honest, as ``EGRASConfig`` does in spec 0022.
"""

import base64
import binascii
import re
from dataclasses import dataclass, field
from datetime import timedelta
from functools import lru_cache

from django.conf import settings
from django.core.signals import setting_changed
from django.dispatch import receiver

from . import constants
from .crypto import VALID_KEY_LENGTHS

# Required settings as ``(setting_name, attribute)`` pairs (spec 0043 #11.2).
REQUIRED_SETTINGS = (
    ("SBIEPAY_MERCHANT_ID", "merchant_id"),
    ("SBIEPAY_KEY_PATH", "key_path"),
    ("SBIEPAY_PAYMENT_URL", "payment_url"),
    ("SBIEPAY_VERIFY_URL", "verify_url"),
    ("SBIEPAY_RETURN_URL", "return_url"),
)

HTTPS_URL = re.compile(r"^https://\S+$")
PREFIX_RE = re.compile(r"^[A-Za-z0-9]{1,4}$")
# No spaces in a merchant id, which is at most 20 characters (spec 0043 #4.3).
MERCHANT_ID_RE = re.compile(r"^\S{1,20}$")
# A clean account identifier reuses the Other Details character set (#4.4).
ACCOUNT_IDENTIFIER_RE = re.compile(r"^[A-Za-z0-9_.@/ ,:'-]+$")

# BOOKED turns EXPIRED on the 7th day, so a shorter horizon would fail live
# payments (spec 0043 #6.4).
MIN_PENDING_HORIZON_DAYS = 7

# The SBI UAT host must never be paired with production traffic (spec 0043 #11.3).
UAT_HOST_MARKER = "sbiuat"

# The generic endpoints ``apps.payments`` registers for this provider
# (spec 0017 #9.6, spec 0043 #10); the return and push URLs must point at them.
CALLBACK_PATH_SUFFIX = f"/providers/{constants.PROVIDER_NAME}/_callback"
PUSH_PATH_SUFFIX = f"/providers/{constants.PROVIDER_NAME}/_push"

KEY_FORMATS = ("text", "base64")


@dataclass(frozen=True)
class SBIePayConfig:
    """Immutable snapshot of the SBIePay configuration."""

    merchant_id: str = ""
    # Path to the file holding the Merchant Encryption Key, and its encoding:
    # ``text`` (UTF-8 bytes of the issued string, as the kit does) or ``base64``
    # (spec 0043 #7.1, Q-1). The decoded key must be 16/24/32 bytes.
    key_path: str = ""
    key_format: str = "text"
    payment_url: str = ""
    verify_url: str = ""
    return_url: str = ""
    push_url: str = ""
    paymode: str = constants.DEFAULT_PAYMODE
    order_prefix: str = "DR"
    multi_account_enabled: bool = False
    # account_head or charge_type -> SBIePay settlement-account identifier (#4.5).
    account_map: dict = field(default_factory=dict)
    timeout: int = 15
    verify_ssl: bool = True
    pending_horizon: timedelta = timedelta(days=8)
    not_found_grace: timedelta = timedelta(hours=2)
    enabled: bool = True

    def __repr__(self) -> str:  # defensive: never leak the key path in a traceback
        return (
            f"SBIePayConfig(merchant_id={self.merchant_id!r}, "
            f"multi_account_enabled={self.multi_account_enabled!r}, enabled={self.enabled!r})"
        )

    @property
    def order_number_length(self) -> int:
        """The exact Merchant Order Number length: prefix + 32 hex characters."""

        return len(self.order_prefix) + constants.ORDER_NUMBER_BODY_LENGTH

    def validate(self) -> list[tuple[str, str]]:
        """Return ``(setting_name, message)`` configuration problems (spec 0043 #11.3)."""

        problems = []
        for setting_name, attribute in REQUIRED_SETTINGS:
            if not getattr(self, attribute):
                problems.append((setting_name, f"{setting_name} is required."))

        if self.merchant_id and not MERCHANT_ID_RE.match(self.merchant_id):
            problems.append(
                (
                    "SBIEPAY_MERCHANT_ID",
                    "SBIEPAY_MERCHANT_ID must be at most 20 characters with no spaces.",
                )
            )

        problems.extend(self._validate_urls())

        if not PREFIX_RE.match(self.order_prefix or ""):
            problems.append(
                (
                    "SBIEPAY_ORDER_PREFIX",
                    "SBIEPAY_ORDER_PREFIX must be 1-4 alphanumeric characters.",
                )
            )

        if self.pending_horizon < timedelta(days=MIN_PENDING_HORIZON_DAYS):
            problems.append(
                (
                    "SBIEPAY_PENDING_HORIZON",
                    f"SBIEPAY_PENDING_HORIZON must be at least {MIN_PENDING_HORIZON_DAYS} days; "
                    "SBIePay only declares a BOOKED transaction EXPIRED on the 7th day.",
                )
            )

        problems.extend(self._validate_accounts())
        return problems

    def _validate_urls(self):
        for setting_name, value in (
            ("SBIEPAY_PAYMENT_URL", self.payment_url),
            ("SBIEPAY_VERIFY_URL", self.verify_url),
            ("SBIEPAY_RETURN_URL", self.return_url),
            ("SBIEPAY_PUSH_URL", self.push_url),
        ):
            if value and not HTTPS_URL.match(value):
                yield (setting_name, f"{setting_name} must be an absolute https:// URL.")

        if self.return_url:
            if len(self.return_url) > 200:
                yield ("SBIEPAY_RETURN_URL", "SBIEPAY_RETURN_URL must be at most 200 characters.")
            if not self.return_url.endswith(CALLBACK_PATH_SUFFIX):
                yield (
                    "SBIEPAY_RETURN_URL",
                    f"SBIEPAY_RETURN_URL must end with {CALLBACK_PATH_SUFFIX!r} so SBIePay "
                    "returns the browser to the payments callback endpoint.",
                )
        if self.push_url and not self.push_url.endswith(PUSH_PATH_SUFFIX):
            yield (
                "SBIEPAY_PUSH_URL",
                f"SBIEPAY_PUSH_URL must end with {PUSH_PATH_SUFFIX!r}.",
            )

    def _validate_accounts(self):
        if (self.key_format or "").lower() not in KEY_FORMATS:
            yield (
                "SBIEPAY_KEY_FORMAT",
                f"SBIEPAY_KEY_FORMAT must be one of {', '.join(KEY_FORMATS)}.",
            )

        if not self.multi_account_enabled:
            return

        if not self.account_map:
            yield (
                "SBIEPAY_ACCOUNT_MAP",
                "SBIEPAY_ACCOUNT_MAP must be a non-empty JSON object when "
                "SBIEPAY_MULTI_ACCOUNT_ENABLED is on.",
            )
            return

        for key, identifier in self.account_map.items():
            text = str(identifier)
            if (
                not ACCOUNT_IDENTIFIER_RE.match(text)
                or len(text) > constants.MAX_ACCOUNT_IDENTIFIER
            ):
                yield (
                    "SBIEPAY_ACCOUNT_MAP",
                    f"SBIEPAY_ACCOUNT_MAP[{key!r}] = {identifier!r} is not a clean account "
                    f"identifier of at most {constants.MAX_ACCOUNT_IDENTIFIER} characters.",
                )


@lru_cache(maxsize=1)
def resolve_config() -> SBIePayConfig:
    """Load the SBIePay configuration from Django settings, cached."""

    def get(name, default):
        return getattr(settings, name, default)

    return SBIePayConfig(
        merchant_id=get("SBIEPAY_MERCHANT_ID", ""),
        key_path=get("SBIEPAY_KEY_PATH", ""),
        key_format=get("SBIEPAY_KEY_FORMAT", "") or "text",
        payment_url=get("SBIEPAY_PAYMENT_URL", ""),
        verify_url=get("SBIEPAY_VERIFY_URL", ""),
        return_url=get("SBIEPAY_RETURN_URL", ""),
        push_url=get("SBIEPAY_PUSH_URL", ""),
        paymode=get("SBIEPAY_PAYMODE", "") or constants.DEFAULT_PAYMODE,
        order_prefix=get("SBIEPAY_ORDER_PREFIX", "") or "DR",
        multi_account_enabled=bool(get("SBIEPAY_MULTI_ACCOUNT_ENABLED", False)),
        account_map=dict(get("SBIEPAY_ACCOUNT_MAP", {}) or {}),
        timeout=int(get("SBIEPAY_TIMEOUT", 15)),
        verify_ssl=bool(get("SBIEPAY_VERIFY_SSL", True)),
        pending_horizon=timedelta(days=int(get("SBIEPAY_PENDING_HORIZON", 8))),
        not_found_grace=timedelta(hours=int(get("SBIEPAY_NOT_FOUND_GRACE", 2))),
        enabled=bool(get("SBIEPAY_ENABLED", True)),
    )


class SBIePayKeyError(Exception):
    """The Merchant Encryption Key is missing, unreadable or the wrong length."""


def _decode_key(raw: bytes, key_format: str) -> bytes:
    """Decode the key file's bytes per ``key_format`` (spec 0043 #7.1).

    ``text`` uses the UTF-8 bytes of the issued key string, as the kit does
    (``key.encode("UTF-8")``); ``base64`` decodes a base64 key. Both are
    whitespace-trimmed (a stray trailing newline is common and harmless).
    """

    key_format = (key_format or "text").lower()
    if key_format not in KEY_FORMATS:
        raise SBIePayKeyError(
            f"SBIEPAY_KEY_FORMAT {key_format!r} is not one of {', '.join(KEY_FORMATS)}."
        )
    try:
        text = raw.decode("utf-8").strip()
    except UnicodeDecodeError as exc:
        raise SBIePayKeyError("The SBIePay key file is not UTF-8 text.") from exc
    if key_format == "text":
        return text.encode("utf-8")
    try:
        return base64.b64decode(text, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise SBIePayKeyError(f"The SBIePay key is not valid base64: {exc}") from exc


@lru_cache(maxsize=4)
def load_key(path: str, key_format: str = "text") -> bytes:
    """Read, decode and cache the Merchant Encryption Key (spec 0043 #7.1).

    Raises :class:`SBIePayKeyError` when the path is empty, the file cannot be
    read, the content cannot be decoded in ``key_format``, or the decoded key is
    not a valid AES length (16/24/32 bytes). The key is never logged or returned
    in an exception message.
    """

    if not path:
        raise SBIePayKeyError("SBIEPAY_KEY_PATH is not configured.")
    try:
        with open(path, "rb") as handle:
            raw = handle.read()
    except OSError as exc:
        raise SBIePayKeyError(f"The SBIePay key file could not be read: {exc}") from exc

    key = _decode_key(raw, key_format)
    if len(key) not in VALID_KEY_LENGTHS:
        raise SBIePayKeyError(f"The SBIePay key must decode to 16, 24 or 32 bytes, got {len(key)}.")
    return key


def load_config_key(config: SBIePayConfig) -> bytes:
    """Convenience: load the key named by ``config``."""

    return load_key(config.key_path, config.key_format)


def reset_config_cache() -> None:
    """Clear the cached configuration and key (needed when overriding settings)."""

    resolve_config.cache_clear()
    load_key.cache_clear()


@receiver(setting_changed)
def _reset_config_cache_on_setting_change(sender, setting, **kwargs):
    """Auto-clear the cache when a ``SBIEPAY_*`` setting changes (e.g. in tests)."""

    if setting.startswith("SBIEPAY_"):
        reset_config_cache()


def is_active_provider() -> bool:
    """Whether SBIePay is a registered payment provider (spec 0043 #11.3).

    When it is not registered the system checks stay silent, so local and CI
    environments need no SBIePay credentials.
    """

    from apps.payments import conf as payments_conf

    return constants.PROVIDER_NAME in payments_conf.providers()
