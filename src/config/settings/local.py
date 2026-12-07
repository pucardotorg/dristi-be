"""Development settings."""

import os
from pathlib import Path

import environ
from debug_toolbar.settings import PANELS_DEFAULTS
from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent.parent
environ.Env.read_env(BASE_DIR.parent / ".env")
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.local")

from .base import *  # noqa: E402,F401,F403
from .base import (  # noqa: E402,F401
    ESIGN_DEFAULT_PROVIDER,
    ESIGN_ENABLED_METHODS,
    ESIGN_REGISTERED_PROVIDERS,
    INSTALLED_APPS,
    MESSAGING_BACKENDS,
    MIDDLEWARE,
    PAYMENT_REGISTERED_PROVIDERS,
    PAYMENT_SELECTABLE_PROVIDERS,
    REST_FRAMEWORK,
    STORAGES,
    env,
)

DEBUG = env.bool("DEBUG", default=True)
SECRET_KEY = env("SECRET_KEY", default="local-dev-secret-key-not-for-production")
ALLOWED_HOSTS = env.list("ALLOWED_HOSTS", default=["localhost", "127.0.0.1", "0.0.0.0"])
CSRF_TRUSTED_ORIGINS = env.list(
    "CSRF_TRUSTED_ORIGINS",
    default=["http://localhost:8000", "http://127.0.0.1:8000"],
)
CORS_ALLOWED_ORIGINS = env.list(
    "CORS_ALLOWED_ORIGINS",
    default=["http://localhost:3000", "http://127.0.0.1:3000"],
)
CORS_ALLOW_CREDENTIALS = env.bool("CORS_ALLOW_CREDENTIALS", default=True)

# Development niceties
INSTALLED_APPS += ["django_extensions", "debug_toolbar"]
MIDDLEWARE += ["debug_toolbar.middleware.DebugToolbarMiddleware"]

DEBUG_TOOLBAR_PANELS = [*PANELS_DEFAULTS, "cachalot.panels.CachalotPanel"]

# WhiteNoise is not needed when running the Django development server
MIDDLEWARE = [m for m in MIDDLEWARE if m != "whitenoise.middleware.WhiteNoiseMiddleware"]

INTERNAL_IPS = ["127.0.0.1"]

# Use Django's staticfiles storage in development so collectstatic is not needed
STORAGES["staticfiles"]["BACKEND"] = "django.contrib.staticfiles.storage.StaticFilesStorage"

# Keep the dummy SMS backend locally so no CDAC credentials are required
MESSAGING_BACKENDS = {**MESSAGING_BACKENDS, "sms": "apps.messaging.senders.sms.DummySMSBackend"}

# Keep the mock eSign provider locally so no C-DAC keystore is required
ESIGN_PROVIDER = env("ESIGN_PROVIDER", default="apps.esign.providers.mock.MockESignProvider")

# Opt into several eSign methods locally (spec 0038 #4), as production does:
# e.g. ESIGN_DEFAULT_PROVIDER=cdac, ESIGN_REGISTERED_PROVIDERS=dsc and
# ESIGN_ENABLED_METHODS=cdac,dsc in .env. Leave all empty to keep the single
# ESIGN_PROVIDER above. Only one callback provider (mock or cdac) may be named.
_LOCAL_ESIGN_PROVIDERS = {
    "mock": "apps.esign.providers.mock.MockESignProvider",
    "cdac": "addon.cdac_esign.provider.CDACESignProvider",
    "dsc": "addon.dsc_esign.provider.DSCESignProvider",
}
_wanted_esign = {
    name
    for name in {ESIGN_DEFAULT_PROVIDER, *ESIGN_REGISTERED_PROVIDERS, *ESIGN_ENABLED_METHODS}
    if name
}
if _wanted_esign - set(_LOCAL_ESIGN_PROVIDERS):
    raise ImproperlyConfigured(
        "ESIGN_DEFAULT_PROVIDER / ESIGN_REGISTERED_PROVIDERS / ESIGN_ENABLED_METHODS name "
        f"unknown eSign providers: {sorted(_wanted_esign - set(_LOCAL_ESIGN_PROVIDERS))}."
    )
if _wanted_esign:
    ESIGN_PROVIDERS = {
        name: path for name, path in _LOCAL_ESIGN_PROVIDERS.items() if name in _wanted_esign
    }

# Pay through the mock provider locally so no gateway credentials are required.
# Opt into the e-GRAS addon for local testing by setting
# PAYMENT_DEFAULT_PROVIDER=egras in .env (and the EGRAS_* block), or keep it
# registered after switching back with PAYMENT_REGISTERED_PROVIDERS=egras; the
# addon's system checks then require a full EGRAS_* config.
# The offline addon (spec 0032) is registered the same way when it is the
# default, registered or in PAYMENT_SELECTABLE_PROVIDERS.
PAYMENT_DEFAULT_PROVIDER = env("PAYMENT_DEFAULT_PROVIDER", default="mock")
_LOCAL_ADDON_PROVIDERS = {
    "egras": "addon.egras_payment_gateway.provider.EGRASPaymentProvider",
    "offline": "addon.offline_payment.provider.OfflinePaymentProvider",
}
_wanted_providers = {
    PAYMENT_DEFAULT_PROVIDER,
    *PAYMENT_REGISTERED_PROVIDERS,
    *PAYMENT_SELECTABLE_PROVIDERS,
}
PAYMENT_PROVIDERS = {
    "mock": "apps.payments.providers.mock.MockPaymentProvider",
    **{name: path for name, path in _LOCAL_ADDON_PROVIDERS.items() if name in _wanted_providers},
}
PAYMENT_MOCK_CALLBACK_BASE_URL = env(
    "PAYMENT_MOCK_CALLBACK_BASE_URL", default="http://localhost:8000"
)

# Disable HTTPS-only cookies in development
SESSION_COOKIE_SECURE = False
CSRF_COOKIE_SECURE = False
SECURE_SSL_REDIRECT = False

# Render the browsable API in development
REST_FRAMEWORK["DEFAULT_RENDERER_CLASSES"].append("rest_framework.renderers.BrowsableAPIRenderer")
