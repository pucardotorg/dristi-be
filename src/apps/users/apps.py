"""Users app configuration."""

import logging

from django.apps import AppConfig
from django.conf import settings


class UsersConfig(AppConfig):
    """Users app config."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.users"
    verbose_name = "Users"

    def ready(self):
        """Register the settings checks and request hooks once the registry is populated."""
        from . import hooks  # noqa: F401
        from .services import checks  # noqa: F401

        # Every process logs it, gunicorn and the workers included (they run
        # no system checks), so nobody mistakes this for a deployment with SMS.
        if settings.OTP_FIXED_CODE_ENABLED:
            logging.getLogger(__name__).warning(
                "OTP_FIXED_CODE_ENABLED is on: one-time codes for %s are fixed and not sent by SMS.",
                ", ".join(settings.OTP_FIXED_CODE_PURPOSES) or "no purpose",
            )
