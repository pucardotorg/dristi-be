"""Startup validation of the payment provider settings (spec 0017 #9.3).

Run before ``runserver``, ``migrate`` and every management command, so a
misconfigured deployment fails at boot rather than on a payer's first click.
"""

from urllib.parse import urlsplit

from django.conf import settings
from django.core.checks import Error, register

from . import conf
from .providers import registry
from .providers.base import ConfirmationMode, PaymentProvider, ProviderNotConfigured

POSITIVE_INT_SETTINGS = (
    "PAYMENT_STATUS_POLL_INTERVAL_SECONDS",
    "PAYMENT_STATUS_POLL_MAX_INTERVAL_SECONDS",
    "PAYMENT_STATUS_POLL_BATCH_SIZE",
    "PAYMENT_BATCH_MAX_DEMANDS",
    "PAYMENT_CONFIRM_MIN_INTERVAL_SECONDS",
)


def is_production_settings() -> bool:
    """Whether the process runs on the production settings module."""

    return str(getattr(settings, "SETTINGS_MODULE", "")).endswith("production")


@register()
def check_payment_settings(app_configs, **kwargs):
    """Validate the provider registry, the default provider and the production guards."""

    messages = []

    for name in POSITIVE_INT_SETTINGS:
        value = getattr(settings, name, None)
        if value is None:
            continue
        if isinstance(value, bool) or not isinstance(value, int) or value < 1:
            messages.append(
                Error(
                    f"{name} must be an integer of at least 1, got {value!r}.",
                    id=f"payments.E001.{name}",
                )
            )

    providers = conf.providers()
    for name in providers:
        try:
            adapter = registry.get(name)
        except ProviderNotConfigured as exc:
            messages.append(
                Error(
                    str(exc),
                    hint=f"PAYMENT_PROVIDERS[{name!r}] must name an importable "
                    "PaymentProvider subclass whose `name` is the same key.",
                    id="payments.E002",
                )
            )
            continue
        messages.extend(_check_attested_provider(name, adapter))

    default = conf.default_provider()
    if default and default not in providers:
        messages.append(
            Error(
                f"PAYMENT_DEFAULT_PROVIDER {default!r} is not a key of PAYMENT_PROVIDERS.",
                id="payments.E003",
            )
        )

    selectable = conf.selectable_providers()
    for name in selectable:
        if name not in providers:
            messages.append(
                Error(
                    f"PAYMENT_SELECTABLE_PROVIDERS names {name!r}, which is not a key of "
                    "PAYMENT_PROVIDERS.",
                    id="payments.E008",
                )
            )
    if selectable and default and default not in selectable:
        messages.append(
            Error(
                f"PAYMENT_SELECTABLE_PROVIDERS must include PAYMENT_DEFAULT_PROVIDER {default!r}.",
                hint="A payer who names no provider gets the default; it must be selectable.",
                id="payments.E009",
            )
        )

    redirect_url = conf.ui_redirect_url()
    try:
        redirect = urlsplit(redirect_url)
        scheme, host = redirect.scheme, redirect.hostname
    except ValueError:  # e.g. an unmatched IPv6 bracket: report it, don't crash the checks
        scheme, host = "", None
    usable_redirect = scheme in ("http", "https") and bool(host)
    if redirect_url and not usable_redirect:
        messages.append(
            Error(
                "PAYMENT_UI_REDIRECT_URL must be an absolute http(s) URL with a host.",
                id="payments.E004",
            )
        )

    if is_production_settings():
        if any(path == conf.MOCK_PROVIDER_PATH for path in providers.values()):
            messages.append(
                Error(
                    "The mock payment provider must not be registered in production.",
                    hint="Remove it from PAYMENT_PROVIDERS.",
                    id="payments.E005",
                )
            )
        # Checked whatever the default provider is: payments still pending at a
        # provider that is no longer the default keep getting callbacks, and the
        # callback appends their id and status to this URL.
        # An unusable URL is already reported as E004 above.
        if usable_redirect and scheme != "https":
            messages.append(
                Error(
                    "PAYMENT_UI_REDIRECT_URL must be an https:// URL in production.",
                    id="payments.E006",
                )
            )
        if default and not redirect_url:
            messages.append(
                Error(
                    "PAYMENT_UI_REDIRECT_URL is required in production once "
                    "PAYMENT_DEFAULT_PROVIDER is set.",
                    id="payments.E007",
                )
            )

    return messages


def _check_attested_provider(name: str, adapter: PaymentProvider) -> list[Error]:
    """An ``ATTESTED`` provider overrides ``attest`` and offers a method (spec 0032 #4.1)."""

    if adapter.confirmation != ConfirmationMode.ATTESTED:
        return []
    overrides = all(
        getattr(type(adapter), method) is not getattr(PaymentProvider, method)
        for method in ("attest", "attestation_methods")
    )
    try:
        methods = adapter.attestation_methods() if overrides else []
    except Exception:  # noqa: BLE001 - report a broken provider, never crash the checks
        methods = []
    if overrides and methods:
        return []
    return [
        Error(
            f"Payment provider {name!r} is ATTESTED but does not override attest() and "
            "attestation_methods(), or offers no collection method.",
            id="payments.E010",
        )
    ]
