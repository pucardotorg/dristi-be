"""The SBIePay payment provider (spec 0043 #8).

This is the only class ``apps.payments`` knows about, and it knows it by its
dotted path in ``PAYMENT_PROVIDERS``. Everything SBIePay specific — the
AES-encrypted redirect packet, the untrusted browser/push responses, the Double
Verification lookup and the status vocabulary — stops here. The provider holds
no state and touches no model: it receives and returns the frozen dataclasses of
the 0017 contract.
"""

from collections.abc import Mapping

from apps.payments.providers.base import (
    ActionKind,
    InitiationRequest,
    PaymentOption,
    PaymentProvider,
    ProviderAction,
    ProviderCallback,
    ProviderInitiation,
    ProviderPermanentError,
    ProviderStatus,
    ProviderTransientError,
)

from . import constants
from .callback_parser import parse
from .config import SBIePayKeyError, resolve_config
from .request_builder import build_request
from .status_mapper import map_records
from .verification_client import fetch_record


class SBIePayPaymentProvider(PaymentProvider):
    """Collect payments through SBIePay's aggregator-hosted page."""

    name = constants.PROVIDER_NAME
    # Pay modes depend on what SBI enables for the merchant, so none are named.
    label = "Pay online (SBIePay)"

    @property
    def pending_horizon(self):
        """BOOKED turns EXPIRED on the 7th day; default eight days (#6.4)."""

        return resolve_config().pending_horizon

    @property
    def not_found_grace(self):
        """How long a missing record may stay ``NOT_FOUND`` before it is final (#6.4)."""

        return resolve_config().not_found_grace

    def list_options(self) -> list[PaymentOption]:
        """No choice is needed before the redirect, so the list is empty (#4.1)."""

        return []

    def initiate(self, request: InitiationRequest) -> ProviderInitiation:
        """Build the SBIePay redirect form. No network call: local and deterministic."""

        config = resolve_config()
        if not request.replay and not config.enabled:
            raise ProviderPermanentError(
                constants.SBIEPAY_DISABLED,
                "SBIePay is disabled; new payments cannot be initiated.",
            )

        # A deployment that skipped ``manage.py check`` must not post a packet
        # with empty URLs or an unreadable key: a configuration problem is a
        # permanent failure (spec 0043 #14, 422 E06014), not an unknown error.
        problems = config.validate()
        if problems:
            raise ProviderPermanentError(
                constants.SBIEPAY_INVALID_CONFIGURATION,
                "; ".join(f"{name}: {message}" for name, message in problems),
            )

        try:
            built = build_request(request, config)
        except SBIePayKeyError as exc:
            raise ProviderPermanentError(
                constants.SBIEPAY_INVALID_CONFIGURATION,
                "The SBIePay Merchant Encryption Key could not be loaded.",
            ) from exc
        return ProviderInitiation(
            provider_payment_id=built.provider_payment_id,
            action=ProviderAction(
                kind=ActionKind.REDIRECT_FORM,
                url=config.payment_url,
                method="POST",
                form_fields=built.form_fields,
            ),
            metadata=built.metadata,
        )

    def fetch_status(self, *, provider_payment_id: str) -> ProviderStatus:
        """Verify the payment by its own order number through Double Verification (#6)."""

        config = resolve_config()
        try:
            records = fetch_record(config, provider_payment_id=provider_payment_id)
        except SBIePayKeyError as exc:
            # Our own key is unreadable: keep the payment alive for the poller
            # (transient) rather than failing money that may have been collected.
            raise ProviderTransientError(
                constants.SBIEPAY_VERIFY_UNAVAILABLE,
                "The SBIePay Merchant Encryption Key could not be loaded for verification.",
            ) from exc
        return map_records(
            records, provider_payment_id=provider_payment_id, merchant_id=config.merchant_id
        )

    def parse_callback(self, payload: Mapping[str, str]) -> ProviderCallback:
        """Parse a browser or push response; ``trusted`` is always ``False`` (#5)."""

        return parse(payload, resolve_config())
