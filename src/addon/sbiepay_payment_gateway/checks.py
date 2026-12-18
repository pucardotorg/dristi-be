"""Django system checks for the SBIePay configuration (spec 0043 #11.3).

Every check is silent when the addon is installed but SBIePay is not a
registered payment provider, so local and CI environments need no SBIePay
credentials.
"""

from django.core.checks import Error, Warning, register

from apps.payments.checks import is_production_settings
from apps.payments.enums import ChargeType

from .config import (
    UAT_HOST_MARKER,
    SBIePayKeyError,
    is_active_provider,
    load_config_key,
    resolve_config,
)

_CODE_IDS = {
    "SBIEPAY_MERCHANT_ID": "sbiepay_payment_gateway.E002",
    "SBIEPAY_KEY_PATH": "sbiepay_payment_gateway.E003",
    "SBIEPAY_KEY_FORMAT": "sbiepay_payment_gateway.E003",
    "SBIEPAY_PAYMENT_URL": "sbiepay_payment_gateway.E004",
    "SBIEPAY_VERIFY_URL": "sbiepay_payment_gateway.E004",
    "SBIEPAY_RETURN_URL": "sbiepay_payment_gateway.E004",
    "SBIEPAY_PUSH_URL": "sbiepay_payment_gateway.E004",
    "SBIEPAY_ORDER_PREFIX": "sbiepay_payment_gateway.E005",
    "SBIEPAY_PENDING_HORIZON": "sbiepay_payment_gateway.E006",
    "SBIEPAY_ACCOUNT_MAP": "sbiepay_payment_gateway.E007",
}


@register()
def check_sbiepay_configuration(app_configs, **kwargs):
    """Validate the SBIePay settings when this addon is the active provider."""

    if not is_active_provider():
        return []

    config = resolve_config()

    messages = [
        Error(message, id=_CODE_IDS.get(setting_name, "sbiepay_payment_gateway.E001"))
        for setting_name, message in config.validate()
    ]

    messages.extend(_check_key(config))
    messages.extend(_check_charge_type_coverage(config))
    messages.extend(_check_production_guards(config))

    return messages


def _check_key(config):
    """The MEK file exists, is readable and decodes to a valid AES length (#7.1).

    Without a readable key no SBIePay packet can be built or decrypted, so a
    missing or invalid key is always an error when SBIePay is registered.
    """

    if not config.key_path:
        return []  # already reported as a required-setting error by validate()
    try:
        load_config_key(config)
    except SBIePayKeyError as exc:
        return [Error(str(exc), id="sbiepay_payment_gateway.E003")]
    return []


def _check_charge_type_coverage(config):
    """Warn about charge types with no settlement-account mapping (spec 0043 #11.3).

    Only when multi-account is on: a charge whose account is unmapped fails at
    payment time with ``SBIEPAY_ACCOUNT_UNMAPPED``. Surfacing it at deploy time
    turns a payer-facing failure into an operator task. Mappings may also be
    keyed by ``account_head``, which cannot be enumerated here, so this is a
    warning.
    """

    if not config.multi_account_enabled:
        return []
    mapped = set(config.account_map or {})
    missing = [charge.value for charge in ChargeType if charge.value not in mapped]
    if not missing:
        return []
    return [
        Warning(
            "SBIEPAY_ACCOUNT_MAP has no entry for charge types: "
            + ", ".join(sorted(missing))
            + ". Charges on an unmapped settlement account will fail at payment time "
            "unless their account_head is mapped instead.",
            id="sbiepay_payment_gateway.W001",
        )
    ]


def _check_production_guards(config):
    """TLS verification on and no UAT host in production (spec 0043 #11.3, #15)."""

    if not is_production_settings():
        return []

    messages = []
    if not config.verify_ssl:
        messages.append(
            Error(
                "SBIEPAY_VERIFY_SSL must be enabled in production; Double Verification is "
                "the only proof a payment was collected.",
                id="sbiepay_payment_gateway.E008",
            )
        )
    for setting_name, value in (
        ("SBIEPAY_PAYMENT_URL", config.payment_url),
        ("SBIEPAY_VERIFY_URL", config.verify_url),
    ):
        if value and UAT_HOST_MARKER in value:
            messages.append(
                Error(
                    f"{setting_name} points at the SBI UAT host ({UAT_HOST_MARKER!r}); "
                    "a UAT key must never be paired with production traffic.",
                    id="sbiepay_payment_gateway.E009",
                )
            )
    return messages
