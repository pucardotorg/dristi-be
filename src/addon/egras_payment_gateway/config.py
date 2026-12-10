"""e-GRAS configuration loading (spec 0022 #9).

One deployment serves one state and collects into one department, so the
settings are flat ``EGRAS_*`` values read from the environment into a frozen,
cached :class:`EGRASConfig`. The only credential is the symmetric key used to
decrypt the callback (#5.4); the config holds just its *path*, and the key bytes
are loaded on demand and never logged, so nothing in the config needs redacting
(payer data is masked in logs instead, #11). The cache is cleared automatically
when an ``EGRAS_*`` setting changes, which keeps tests honest, as ``CDACConfig``
does in spec 0013.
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

# Required settings as ``(setting_name, attribute)`` pairs (spec 0022 #9.2).
REQUIRED_SETTINGS = (
    ("EGRAS_PAYMENT_URL", "payment_url"),
    ("EGRAS_VERIFY_URL", "verify_url"),
    ("EGRAS_RETURN_URL", "return_url"),
    ("EGRAS_DEPT_CODE", "dept_code"),
    ("EGRAS_DTO", "dto"),
    ("EGRAS_STO", "sto"),
    ("EGRAS_DDO", "ddo"),
    ("EGRAS_SCHEME_MAP", "scheme_map"),
    ("EGRAS_BANK_OPTIONS", "bank_options"),
)

HTTPS_URL = re.compile(r"^https://\S+$")
PREFIX_RE = re.compile(r"^[A-Za-z0-9]{1,2}$")

# e-GRAS marks a transaction failed on the 8th day when the bank never reports,
# so a provider horizon shorter than this would fail live payments (#6.4).
MIN_PENDING_HORIZON_DAYS = 8

# The generic callback path ``apps.payments`` registers for this provider
# (spec 0017 #9.6); ``EGRAS_RETURN_URL`` must point at it.
CALLBACK_PATH_SUFFIX = f"/providers/{constants.PROVIDER_NAME}/_callback"


@dataclass(frozen=True)
class BankOption:
    """One NIC-issued bank/UPI choice offered to the payer (spec 0022 #4.6)."""

    code: str
    label: str
    group: str = ""


@dataclass(frozen=True)
class EGRASConfig:
    """Immutable snapshot of the e-GRAS configuration."""

    payment_url: str = ""
    verify_url: str = ""
    return_url: str = ""
    dept_code: str = ""
    dto: str = ""
    sto: str = ""
    ddo: str = ""
    office_name: str = ""
    # Path to the shared symmetric key NIC issues for decrypting the encrypted
    # callback (payRes), and the format it is stored in (raw bytes, or base64/hex
    # text); the decoded key must be 16/24/32 bytes (spec 0022 #5.4).
    response_key_path: str = ""
    response_key_format: str = "raw"
    user_id: str = "guest"
    scheme_map: dict = field(default_factory=dict)
    # One head until NIC confirms the field names of the second and later heads
    # (spec 0022 #16 Q-3); see ``constants.scheme_name_field``.
    max_schemes: int = 1
    # account_head or charge_type -> ``IFSC-AccountNumber``, for money credited
    # straight to a bank account as an e-GRAS service charge (spec 0022 #4.3.1).
    service_account_map: dict = field(default_factory=dict)
    bank_options: tuple[BankOption, ...] = ()
    default_bank: str = ""
    application_prefix: str = "DR"
    remarks_template: str = "Dristi {demand_numbers}"
    payer_fallback_city: str = "NA"
    payer_fallback_address: str = "NA"
    payer_fallback_pincode: str = "000000"
    timeout: int = 15
    verify_ssl: bool = True
    pending_horizon: timedelta = timedelta(days=9)
    not_found_grace: timedelta = timedelta(hours=2)
    enabled: bool = True

    @property
    def effective_office_name(self) -> str:
        """``EGRAS_OFFICE_NAME`` if set, else the 8-char ``DTO + STO + DDO``."""

        return self.office_name or f"{self.dto}{self.sto}{self.ddo}"

    def validate(self) -> list[tuple[str, str]]:
        """Return ``(setting_name, message)`` configuration problems (#9.3)."""

        problems = []
        for setting_name, attribute in REQUIRED_SETTINGS:
            if not getattr(self, attribute):
                problems.append((setting_name, f"{setting_name} is required."))

        for setting_name, value in (
            ("EGRAS_PAYMENT_URL", self.payment_url),
            ("EGRAS_VERIFY_URL", self.verify_url),
            ("EGRAS_RETURN_URL", self.return_url),
        ):
            if value and not HTTPS_URL.match(value):
                problems.append((setting_name, f"{setting_name} must be an absolute https:// URL."))

        if self.return_url and not self.return_url.endswith(CALLBACK_PATH_SUFFIX):
            problems.append(
                (
                    "EGRAS_RETURN_URL",
                    f"EGRAS_RETURN_URL must end with {CALLBACK_PATH_SUFFIX!r} so e-GRAS "
                    "returns the browser to the payments callback endpoint.",
                )
            )

        problems.extend(self._validate_office_codes())
        problems.extend(self._validate_schemes())
        problems.extend(self._validate_banks())

        if not PREFIX_RE.match(self.application_prefix or ""):
            problems.append(
                (
                    "EGRAS_APPLICATION_PREFIX",
                    "EGRAS_APPLICATION_PREFIX must be 1-2 alphanumeric characters.",
                )
            )

        if self.pending_horizon < timedelta(days=MIN_PENDING_HORIZON_DAYS):
            problems.append(
                (
                    "EGRAS_PENDING_HORIZON",
                    f"EGRAS_PENDING_HORIZON must be at least {MIN_PENDING_HORIZON_DAYS} days; "
                    "e-GRAS only declares failure on the 8th day.",
                )
            )

        return problems

    def _validate_office_codes(self):
        for setting_name, value, length, digits in (
            ("EGRAS_DTO", self.dto, 2, True),
            ("EGRAS_STO", self.sto, 2, True),
            ("EGRAS_DDO", self.ddo, 4, False),
            ("EGRAS_DEPT_CODE", self.dept_code, 3, False),
        ):
            if not value:
                continue
            if len(value) != length or (digits and not value.isdigit()):
                kind = f"{length} digits" if digits else f"{length} characters"
                yield (setting_name, f"{setting_name} must be {kind}.")

        # The default office name is DTO+STO+DDO (8 chars), but NIC may issue a
        # shorter explicit value — the v3.6 sample posts a 5-char Officename.
        # So accept up to 8 characters rather than requiring exactly 8.
        office = self.effective_office_name
        if office and len(office) > 8:
            yield (
                "EGRAS_OFFICE_NAME",
                "The office name (EGRAS_OFFICE_NAME, else DTO+STO+DDO) must be at most 8 characters.",
            )

    def _validate_schemes(self):
        for key, code in (self.scheme_map or {}).items():
            if not constants.SCHEME_CODE_RE.match(str(code)):
                yield (
                    "EGRAS_SCHEME_MAP",
                    f"EGRAS_SCHEME_MAP[{key!r}] = {code!r} is not a 17-character scheme code "
                    "(NNNN-NN-NNN-NN-NN).",
                )
        if isinstance(self.max_schemes, bool) or not isinstance(self.max_schemes, int):
            yield ("EGRAS_MAX_SCHEMES", "EGRAS_MAX_SCHEMES must be an integer.")
        elif not 1 <= self.max_schemes <= constants.MAX_GOVERNMENT_SCHEMES:
            yield (
                "EGRAS_MAX_SCHEMES",
                f"EGRAS_MAX_SCHEMES must be between 1 and {constants.MAX_GOVERNMENT_SCHEMES} "
                "(the e-GRAS government-charge slots).",
            )
        yield from self._validate_service_accounts()

    def _validate_service_accounts(self):
        accounts = self.service_account_map or {}
        for key, account in accounts.items():
            if not constants.SERVICE_ACCOUNT_RE.match(str(account)):
                yield (
                    "EGRAS_SERVICE_ACCOUNT_MAP",
                    f"EGRAS_SERVICE_ACCOUNT_MAP[{key!r}] = {account!r} is not "
                    "'IFSC-AccountNumber' (e.g. PUNB0098810-0988102100001192).",
                )
        overlap = sorted(set(accounts) & set(self.scheme_map or {}))
        if overlap:
            yield (
                "EGRAS_SERVICE_ACCOUNT_MAP",
                "EGRAS_SERVICE_ACCOUNT_MAP and EGRAS_SCHEME_MAP both map "
                + ", ".join(map(repr, overlap))
                + "; a charge must go to exactly one destination.",
            )
        distinct = {str(account) for account in accounts.values()}
        if len(distinct) > constants.MAX_SERVICE_ACCOUNTS:
            yield (
                "EGRAS_SERVICE_ACCOUNT_MAP",
                f"EGRAS_SERVICE_ACCOUNT_MAP names {len(distinct)} accounts; e-GRAS has "
                f"{constants.MAX_SERVICE_ACCOUNTS} service-charge slots.",
            )

    def _validate_banks(self):
        codes = [bank.code for bank in self.bank_options]
        if len(codes) != len(set(codes)):
            yield ("EGRAS_BANK_OPTIONS", "EGRAS_BANK_OPTIONS codes must be unique.")
        if self.default_bank and self.default_bank not in codes:
            yield (
                "EGRAS_DEFAULT_BANK",
                "EGRAS_DEFAULT_BANK must be one of the EGRAS_BANK_OPTIONS codes.",
            )


def _bank_options(raw) -> tuple[BankOption, ...]:
    """Coerce the JSON ``EGRAS_BANK_OPTIONS`` list into ``BankOption``s."""

    options = []
    for entry in raw or ():
        if isinstance(entry, BankOption):
            options.append(entry)
        else:
            options.append(
                BankOption(
                    code=str(entry.get("code", "")),
                    label=str(entry.get("label", "")),
                    group=str(entry.get("group", "")),
                )
            )
    return tuple(options)


@lru_cache(maxsize=1)
def resolve_config() -> EGRASConfig:
    """Load the e-GRAS configuration from Django settings, cached."""

    def get(name, default):
        return getattr(settings, name, default)

    return EGRASConfig(
        payment_url=get("EGRAS_PAYMENT_URL", ""),
        verify_url=get("EGRAS_VERIFY_URL", ""),
        return_url=get("EGRAS_RETURN_URL", ""),
        dept_code=get("EGRAS_DEPT_CODE", ""),
        dto=get("EGRAS_DTO", ""),
        sto=get("EGRAS_STO", ""),
        ddo=get("EGRAS_DDO", ""),
        office_name=get("EGRAS_OFFICE_NAME", ""),
        response_key_path=get("EGRAS_RESPONSE_KEY_PATH", ""),
        response_key_format=get("EGRAS_RESPONSE_KEY_FORMAT", "") or "raw",
        user_id=get("EGRAS_USER_ID", "") or "guest",
        scheme_map=dict(get("EGRAS_SCHEME_MAP", {}) or {}),
        max_schemes=int(get("EGRAS_MAX_SCHEMES", 1)),
        service_account_map=dict(get("EGRAS_SERVICE_ACCOUNT_MAP", {}) or {}),
        bank_options=_bank_options(get("EGRAS_BANK_OPTIONS", ())),
        default_bank=get("EGRAS_DEFAULT_BANK", ""),
        application_prefix=get("EGRAS_APPLICATION_PREFIX", "") or "DR",
        remarks_template=get("EGRAS_REMARKS_TEMPLATE", "") or "Dristi {demand_numbers}",
        payer_fallback_city=get("EGRAS_PAYER_FALLBACK_CITY", "") or "NA",
        payer_fallback_address=get("EGRAS_PAYER_FALLBACK_ADDRESS", "") or "NA",
        payer_fallback_pincode=get("EGRAS_PAYER_FALLBACK_PINCODE", "") or "000000",
        timeout=int(get("EGRAS_TIMEOUT", 15)),
        verify_ssl=bool(get("EGRAS_VERIFY_SSL", True)),
        pending_horizon=timedelta(days=int(get("EGRAS_PENDING_HORIZON", 9))),
        not_found_grace=timedelta(hours=int(get("EGRAS_NOT_FOUND_GRACE", 2))),
        enabled=bool(get("EGRAS_ENABLED", True)),
    )


class EGRASKeyError(Exception):
    """The encrypted-callback key is missing, unreadable or the wrong length."""


# AES keys are 128, 192 or 256 bits.
_VALID_KEY_LENGTHS = (16, 24, 32)
KEY_FORMATS = ("raw", "base64", "hex")


def _decode_key(raw: bytes, key_format: str) -> bytes:
    """Decode the key file's bytes per ``key_format`` (spec 0022 #5.4).

    NIC's reference reads the key as raw bytes, but a key saved as base64 or hex
    *text* would otherwise pass the length check while not being the real key —
    every callback would then silently fail to decrypt. So the format is
    explicit; text formats are whitespace-trimmed (a stray trailing newline is
    common and harmless), while raw bytes are used exactly as read.
    """

    key_format = (key_format or "raw").lower()
    if key_format == "raw":
        return raw
    if key_format not in KEY_FORMATS:
        raise EGRASKeyError(
            f"EGRAS_RESPONSE_KEY_FORMAT {key_format!r} is not one of {', '.join(KEY_FORMATS)}."
        )
    try:
        text = raw.decode("ascii").strip()
    except UnicodeDecodeError as exc:
        raise EGRASKeyError(f"The e-GRAS response key is not {key_format} text.") from exc
    try:
        return (
            base64.b64decode(text, validate=True) if key_format == "base64" else bytes.fromhex(text)
        )
    except (binascii.Error, ValueError) as exc:
        raise EGRASKeyError(f"The e-GRAS response key is not valid {key_format}: {exc}") from exc


@lru_cache(maxsize=4)
def load_response_key(path: str, key_format: str = "raw") -> bytes:
    """Read, decode and cache the shared symmetric key used to decrypt ``payRes``.

    Raises :class:`EGRASKeyError` when the path is empty, the file cannot be
    read, the content cannot be decoded in ``key_format``, or the decoded key is
    not a valid AES length.
    """

    if not path:
        raise EGRASKeyError("EGRAS_RESPONSE_KEY_PATH is not configured.")
    try:
        with open(path, "rb") as handle:
            raw = handle.read()
    except OSError as exc:
        raise EGRASKeyError(f"The e-GRAS response key file could not be read: {exc}") from exc

    key = _decode_key(raw, key_format)
    if len(key) not in _VALID_KEY_LENGTHS:
        raise EGRASKeyError(
            f"The e-GRAS response key must decode to 16, 24 or 32 bytes, got {len(key)}."
        )
    return key


def reset_config_cache() -> None:
    """Clear the cached configuration (needed when overriding settings)."""

    resolve_config.cache_clear()
    load_response_key.cache_clear()


@receiver(setting_changed)
def _reset_config_cache_on_setting_change(sender, setting, **kwargs):
    """Auto-clear the cache when an ``EGRAS_*`` setting changes (e.g. in tests)."""

    if setting.startswith("EGRAS_"):
        reset_config_cache()


def is_active_provider() -> bool:
    """Whether e-GRAS is a registered payment provider (spec 0022 #9.3).

    When it is not registered the system checks stay silent, so local and CI
    environments need no e-GRAS codes.
    """

    from apps.payments import conf as payments_conf

    return constants.PROVIDER_NAME in payments_conf.providers()
