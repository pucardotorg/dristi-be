"""Startup validation of the registration settings.

Django runs registered checks before runserver, migrate and every management
command, so a misconfigured value stops the process instead of surfacing as an
open rate limit in production.
"""

from django.conf import settings
from django.core.checks import Error, Warning, register

# Settings that must each be an integer of at least 1.
POSITIVE_INT_SETTINGS = (
    "OTP_RESEND_COOLDOWN_SECONDS",
    "OTP_TTL_SECONDS",
    "OTP_LENGTH",
    "OTP_MAX_ATTEMPTS",
    "PASSWORD_RESET_WINDOW_SECONDS",
    "CURRENT_TERMS_VERSION",
)


def check_positive_int_setting(name):
    """Return an Error if the named setting is not an int of at least 1, else None."""
    value = getattr(settings, name, None)
    # bool is a subclass of int, and True would pass a naive check.
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        return Error(
            f"{name} must be an integer of at least 1, got {value!r}.",
            hint=f"Set {name} in settings or the environment.",
            id=f"users.E001.{name}",
        )
    return None


@register()
def check_registration_settings(app_configs, **kwargs):
    """Validate the OTP and terms settings."""
    results = (check_positive_int_setting(name) for name in POSITIVE_INT_SETTINGS)
    return [error for error in results if error is not None]


@register()
def check_fixed_otp_code(app_configs, **kwargs):
    """Validate the fixed OTP when it is enabled, refuse it off the allow-list, and warn.

    production.py also raises on it, for the processes that run no checks;
    this check covers any settings module and reports the format errors.
    """
    if not settings.OTP_FIXED_CODE_ENABLED:
        return []
    code = settings.OTP_FIXED_CODE

    messages = []
    length = settings.OTP_LENGTH
    if not (isinstance(code, str) and code.isascii() and code.isdigit() and len(code) == length):
        messages.append(
            Error(
                f"OTP_FIXED_CODE must be exactly {length} digits (OTP_LENGTH) "
                "while OTP_FIXED_CODE_ENABLED is on.",
                hint="Set it to a code like 123456, or turn OTP_FIXED_CODE_ENABLED off.",
                id="users.E002",
            )
        )
    allowed = settings.OTP_FIXED_CODE_ALLOWED_ENVS
    if str(settings.DEPLOYMENT_ENV).strip().lower() not in allowed:
        messages.append(
            Error(
                f"OTP_FIXED_CODE_ENABLED is not allowed when DEPLOYMENT_ENV is "
                f"{settings.DEPLOYMENT_ENV!r}: it signs anyone in as any number.",
                hint=f"Turn it off, or set DEPLOYMENT_ENV to one of {', '.join(allowed)}.",
                id="users.E004",
            )
        )
    messages.append(
        Warning(
            "OTP_FIXED_CODE_ENABLED is on: registration and sign-in codes are fixed "
            "and no SMS is sent for them.",
            hint="Demo and audit deployments only.",
            id="users.W001",
        )
    )
    return messages
