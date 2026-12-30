"""Production settings."""

from django.core.exceptions import ImproperlyConfigured

from .base import *  # noqa: F401,F403
from .base import (  # noqa: F401
    CDAC_SMS_USE_DEFAULT_NUMBER,
    CDAC_SMS_VERIFY_SSL,
    ESIGN_DEFAULT_PROVIDER,
    ESIGN_ENABLED_METHODS,
    ESIGN_REGISTERED_PROVIDERS,
    OTP_FIXED_CODE_ALLOWED_ENVS,
    OTP_FIXED_CODE_ENABLED,
    PAYMENT_REGISTERED_PROVIDERS,
    PAYMENT_SELECTABLE_PROVIDERS,
    env,
)

# In production, rely on environment variables injected by Docker / secrets manager.
# Do NOT read .env files by default.

DEBUG = env.bool("DEBUG", default=False)
# Unset or blank is real production, so a deployment that forgets it fails safe.
DEPLOYMENT_ENV = env("DEPLOYMENT_ENV", default="").strip() or "production"
SECRET_KEY = env("SECRET_KEY")
ALLOWED_HOSTS = env.list("ALLOWED_HOSTS")
CSRF_TRUSTED_ORIGINS = env.list("CSRF_TRUSTED_ORIGINS", default=[])
CORS_ALLOWED_ORIGINS = env.list("CORS_ALLOWED_ORIGINS", default=[])
CORS_ALLOW_CREDENTIALS = env.bool("CORS_ALLOW_CREDENTIALS", default=True)

# Security hardening
SECURE_SSL_REDIRECT = env.bool("SECURE_SSL_REDIRECT", default=True)
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SESSION_COOKIE_SECURE = env.bool("SESSION_COOKIE_SECURE", default=True)
CSRF_COOKIE_SECURE = env.bool("CSRF_COOKIE_SECURE", default=True)
SECURE_HSTS_SECONDS = env.int("SECURE_HSTS_SECONDS", default=31536000)
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_BROWSER_XSS_FILTER = True
X_FRAME_OPTIONS = "DENY"


# ---------------------------------------------------------------------------
# Addon guards
# ---------------------------------------------------------------------------
# The CDAC recipient override and disabled TLS verification are test-only
# affordances and must never reach production.
if CDAC_SMS_USE_DEFAULT_NUMBER:
    raise ImproperlyConfigured("CDAC_SMS_USE_DEFAULT_NUMBER must be disabled in production.")
if not CDAC_SMS_VERIFY_SSL:
    raise ImproperlyConfigured("CDAC_SMS_VERIFY_SSL must be enabled in production.")

# A fixed OTP signs anyone in as any mobile number: only on the deployments
# allowed by name. Raised here, not only as a system check, so gunicorn and the
# workers refuse to start too (they do not run checks).
if OTP_FIXED_CODE_ENABLED and DEPLOYMENT_ENV.lower() not in OTP_FIXED_CODE_ALLOWED_ENVS:
    raise ImproperlyConfigured(
        f"OTP_FIXED_CODE_ENABLED is only allowed when DEPLOYMENT_ENV is one of "
        f"{', '.join(OTP_FIXED_CODE_ALLOWED_ENVS)}; it is {DEPLOYMENT_ENV!r}."
    )


# ---------------------------------------------------------------------------
# Payments (spec 0017)
# ---------------------------------------------------------------------------
# The mock provider is never registered in production (a system check enforces
# it). A provider is a settings change (spec 0017 #9), so the gateway is enabled
# from the environment: PAYMENT_DEFAULT_PROVIDER=egras registers e-GRAS for new
# payments and turns on its system checks (which then require the EGRAS_*
# block). To stop new payments, clear the default but keep egras in
# PAYMENT_REGISTERED_PROVIDERS until `payments_provider_usage egras` shows none
# pending, so in-flight payments still verify (spec 0022 #8). Until a deployment
# is onboarded with NIC, leave both empty — no provider is registered, the
# addon's checks stay silent, and the web container boots. Every name in
# PAYMENT_SELECTABLE_PROVIDERS (spec 0032 #4.2), e.g. "egras,offline", is
# registered too.
PAYMENT_DEFAULT_PROVIDER = env("PAYMENT_DEFAULT_PROVIDER", default="")
_AVAILABLE_PAYMENT_PROVIDERS = {
    "egras": "addon.egras_payment_gateway.provider.EGRASPaymentProvider",
    "offline": "addon.offline_payment.provider.OfflinePaymentProvider",
    "sbiepay": "addon.sbiepay_payment_gateway.provider.SBIePayPaymentProvider",
}
_unknown_providers = {*PAYMENT_REGISTERED_PROVIDERS, *PAYMENT_SELECTABLE_PROVIDERS} - set(
    _AVAILABLE_PAYMENT_PROVIDERS
)
if _unknown_providers:
    raise ImproperlyConfigured(
        "PAYMENT_REGISTERED_PROVIDERS / PAYMENT_SELECTABLE_PROVIDERS name unknown providers: "
        f"{sorted(_unknown_providers)}."
    )
# An unknown default is left out here and reported by the payments.E003 check.
PAYMENT_PROVIDERS = {
    name: path
    for name, path in _AVAILABLE_PAYMENT_PROVIDERS.items()
    if name == PAYMENT_DEFAULT_PROVIDER
    or name in PAYMENT_REGISTERED_PROVIDERS
    or name in PAYMENT_SELECTABLE_PROVIDERS
}


# ---------------------------------------------------------------------------
# eSign providers (spec 0038 #4, #11) — configured from the environment, like
# payments. ESIGN_DEFAULT_PROVIDER=cdac keeps Aadhaar e-sign; add "dsc" to
# ESIGN_REGISTERED_PROVIDERS (and ESIGN_ENABLED_METHODS) to offer DSC token
# signing alongside it, with no code change, once the registered-DSC binding is
# on (spec 0038 #18.1; dsc_esign.E006 refuses it before). Leave all empty to
# fall back to the deprecated single ESIGN_PROVIDER. The mock provider is never
# available here.
# ---------------------------------------------------------------------------
_AVAILABLE_ESIGN_PROVIDERS = {
    "cdac": "addon.cdac_esign.provider.CDACESignProvider",
    "dsc": "addon.dsc_esign.provider.DSCESignProvider",
}
_unknown_esign = {
    name
    for name in {ESIGN_DEFAULT_PROVIDER, *ESIGN_REGISTERED_PROVIDERS, *ESIGN_ENABLED_METHODS}
    if name
} - set(_AVAILABLE_ESIGN_PROVIDERS)
if _unknown_esign:
    raise ImproperlyConfigured(
        "ESIGN_DEFAULT_PROVIDER / ESIGN_REGISTERED_PROVIDERS / ESIGN_ENABLED_METHODS name "
        f"unknown eSign providers: {sorted(_unknown_esign)}."
    )
# Only build the registry when something is configured; otherwise leave it empty
# so the deprecated ESIGN_PROVIDER alias still drives a single-provider install.
if ESIGN_DEFAULT_PROVIDER or ESIGN_REGISTERED_PROVIDERS or ESIGN_ENABLED_METHODS:
    ESIGN_PROVIDERS = {
        name: path
        for name, path in _AVAILABLE_ESIGN_PROVIDERS.items()
        if name == ESIGN_DEFAULT_PROVIDER
        or name in ESIGN_REGISTERED_PROVIDERS
        or name in ESIGN_ENABLED_METHODS
    }
