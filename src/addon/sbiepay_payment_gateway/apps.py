"""SBIePay payment gateway addon app configuration (spec 0043 #1)."""

from django.apps import AppConfig


class SBIePayPaymentGatewayConfig(AppConfig):
    """Installed only so the addon can register system checks.

    It contributes no models, migrations, URLs, admin, middleware or
    ``errors.py``. The explicit ``label`` keeps the app registry key short and
    stable even though the dotted ``name`` lives under ``addon``.
    """

    name = "addon.sbiepay_payment_gateway"
    label = "sbiepay_payment_gateway"
    verbose_name = "SBIePay Payment Gateway"

    def ready(self):
        """Register the addon's system checks and the config-cache reset."""

        from . import (
            checks,  # noqa: F401
            config,  # noqa: F401
        )
