"""Shared base settings for all environments.

Environment-specific settings live in:
  - config.settings.local     (development)
  - config.settings.test      (CI / unit tests)
  - config.settings.production (production)
"""

from pathlib import Path

import environ
from django.core.exceptions import ImproperlyConfigured

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent.parent

# Read environment variables from a .env file in development / test.
env = environ.Env(
    DEBUG=(bool, False),
    ALLOWED_HOSTS=(list, []),
    CSRF_TRUSTED_ORIGINS=(list, []),
    CORS_ALLOWED_ORIGINS=(list, []),
)

# Version information (commit SHA injected at Docker build time).
from .version import GIT_COMMIT_SHA  # noqa: E402,F401

# Environment-specific modules are responsible for loading .env files.


# ---------------------------------------------------------------------------
# Core Django settings
# ---------------------------------------------------------------------------
INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # Third-party
    "rest_framework",
    "drf_spectacular",
    "corsheaders",
    "django_dramatiq",
    "dramatiq_crontab",
    "health_check",
    "simple_history",
    "cachalot",
    # Project apps
    "apps.core",
    "apps.users",
    "apps.dristi_requests",
    "apps.api",
    "apps.messaging",
    "apps.organizations",
    "apps.locations",
    "apps.files",
    "apps.cms",
    "apps.pdf",
    "apps.address",
    "apps.parties",
    "apps.cases",
    "apps.workflows",
    "apps.scrutiny",
    "apps.payments",
    "apps.hearings",
    "apps.applications",
    "apps.orders",
    "apps.notifications",
    # Addons
    "addon.cdac_sms_gateway",
    "apps.esign",
    "addon.cdac_esign",
    "addon.dsc_esign",
    "addon.egras_payment_gateway",
    "addon.offline_payment",
    "addon.sbiepay_payment_gateway",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "simple_history.middleware.HistoryRequestMiddleware",
]

ROOT_URLCONF = "config.urls"

# Deployment-time stable-release flag for the court hearings and orders APIs.
# When disabled, their models and migrations remain installed, but their URLs
# are not registered and therefore stay out of OpenAPI. Restart web processes
# after changing this value.
FF_ALPHA_RELEASE = env.bool("FF_ALPHA_RELEASE", default=False)

# Serve the OpenAPI schema (/api/schema/) and Swagger UI (/api/docs/). When
# disabled, both routes return 404. Restart web processes after changing it.
API_DOCS_ENABLED = env.bool("API_DOCS_ENABLED", default=False)

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"


# ---------------------------------------------------------------------------
# Database
# ---------------------------------------------------------------------------
DATABASES = {
    "default": env.db(
        var="DATABASE_URL",
        default="postgres://dristi:secret@localhost:5432/dristi",
    ),
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"


# ---------------------------------------------------------------------------
# Authentication
# ---------------------------------------------------------------------------
AUTH_USER_MODEL = "users.User"

# Django tries each backend in order until one returns a user, so mobile+password
# and mobile+OTP are one authenticate() call from the caller's side.
AUTHENTICATION_BACKENDS = [
    "django.contrib.auth.backends.ModelBackend",  # mobile + password
    "apps.users.services.backend.OTPBackend",  # mobile + OTP
]

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
        # The default list is username/first_name/last_name/email, and this
        # User has none of the first three. Left at the default the validator
        # compares against nothing and silently passes everything.
        "OPTIONS": {"user_attributes": ("name", "email", "mobile_number")},
    },
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]


# ---------------------------------------------------------------------------
# Simple History
# ---------------------------------------------------------------------------
# Disable admin revert to prevent accidental restoration of historical records.
SIMPLE_HISTORY_REVERT_DISABLED = True


# ---------------------------------------------------------------------------
# Internationalization
# ---------------------------------------------------------------------------
LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True


STORAGES = {
    "default": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
    },
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage",
    },
}


# ---------------------------------------------------------------------------
# Static / media files
# ---------------------------------------------------------------------------
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"


# ---------------------------------------------------------------------------
# S3-compatible media storage (optional)
# ---------------------------------------------------------------------------
S3_API_ENDPOINT = env("S3_API_ENDPOINT", default=None)
S3_BUCKET = env("S3_BUCKET", default=None)
S3_ACCESS_KEY = env("S3_ACCESS_KEY", default=None)
S3_SECRET_KEY = env("S3_SECRET_KEY", default=None)

if all([S3_API_ENDPOINT, S3_BUCKET, S3_ACCESS_KEY, S3_SECRET_KEY]):
    STORAGES["default"] = {
        "BACKEND": "storages.backends.s3boto3.S3Boto3Storage",
        "OPTIONS": {
            "bucket_name": S3_BUCKET,
            "endpoint_url": S3_API_ENDPOINT,
            "access_key": S3_ACCESS_KEY,
            "secret_key": S3_SECRET_KEY,
            "signature_version": "s3v4",
            "default_acl": "private",
            "querystring_auth": True,
            "location": "media",
        },
    }


# ---------------------------------------------------------------------------
# File storage module (apps.files)
# ---------------------------------------------------------------------------
# apps.files writes content through the "files" storage alias, which follows
# the default backend: the local filesystem in development, and the
# S3-compatible bucket above once S3_* is configured.
STORAGES["files"] = STORAGES["default"]

FILE_MAX_SIZE_BYTES = env.int("FILE_MAX_SIZE_BYTES", default=15 * 1024 * 1024)
FILE_MAX_COUNT_PER_UPLOAD = env.int("FILE_MAX_COUNT_PER_UPLOAD", default=10)
FILE_MAX_READ_BYTES = env.int("FILE_MAX_READ_BYTES", default=FILE_MAX_SIZE_BYTES)
# User that background/system uploads are attributed to (spec 0014 #10): the
# system account's email, mobile number, or primary key.
FILE_SYSTEM_USER_ID = env("FILE_SYSTEM_USER_ID", default="")


# ---------------------------------------------------------------------------
# PDF service (apps.pdf, spec 0016)
# ---------------------------------------------------------------------------
PDF_EXTERNAL_API_TIMEOUT_SECONDS = env.int("PDF_EXTERNAL_API_TIMEOUT_SECONDS", default=10)
PDF_EXTERNAL_API_MAX_RETRIES = env.int("PDF_EXTERNAL_API_MAX_RETRIES", default=2)
# Upper bound on distinct external API calls one document may make.
PDF_EXTERNAL_API_MAX_CALLS_PER_JOB = env.int("PDF_EXTERNAL_API_MAX_CALLS_PER_JOB", default=20)
PDF_IMAGE_DOWNLOAD_TIMEOUT_SECONDS = env.int("PDF_IMAGE_DOWNLOAD_TIMEOUT_SECONDS", default=10)
PDF_IMAGE_MAX_BYTES = env.int("PDF_IMAGE_MAX_BYTES", default=5 * 1024 * 1024)
# Hosts external API and image URLs may point at; empty allows any host.
PDF_FETCH_ALLOWED_HOSTS = env.list("PDF_FETCH_ALLOWED_HOSTS", default=[])
PDF_MAX_RECORDS_PER_DOCUMENT = env.int("PDF_MAX_RECORDS_PER_DOCUMENT", default=100)
PDF_BULK_MAX_PARALLEL_CHUNKS = env.int("PDF_BULK_MAX_PARALLEL_CHUNKS", default=4)
PDF_SYNC_RENDER_TIMEOUT_SECONDS = env.int("PDF_SYNC_RENDER_TIMEOUT_SECONDS", default=10)
PDF_MAX_REQUEST_DATA_BYTES = env.int("PDF_MAX_REQUEST_DATA_BYTES", default=2 * 1024 * 1024)
PDF_CONFIG_CACHE_TIMEOUT_SECONDS = env.int("PDF_CONFIG_CACHE_TIMEOUT_SECONDS", default=3600)
PDF_LOCALIZATION_BASE_URL = env("PDF_LOCALIZATION_BASE_URL", default="")
PDF_LOCALIZATION_CACHE_TIMEOUT_SECONDS = env.int(
    "PDF_LOCALIZATION_CACHE_TIMEOUT_SECONDS", default=3600
)
# Job-level retries for transient failures, with exponential backoff.
PDF_JOB_MAX_RETRIES = env.int("PDF_JOB_MAX_RETRIES", default=3)
PDF_RETRY_DELAY_BASE_SECONDS = env.int("PDF_RETRY_DELAY_BASE_SECONDS", default=30)
PDF_RETRY_DELAY_MAX_SECONDS = env.int("PDF_RETRY_DELAY_MAX_SECONDS", default=900)
PDF_TASK_TIME_LIMIT_MS = env.int("PDF_TASK_TIME_LIMIT_MS", default=600000)
# Signing primitives consumed by eSign (spec 0016 #14).
PDF_SIGNATURE_CONTAINER_BYTES = env.int("PDF_SIGNATURE_CONTAINER_BYTES", default=16384)
PDF_SIGNATURE_HASH_ALGORITHM = env("PDF_SIGNATURE_HASH_ALGORITHM", default="SHA256")
# Service credentials external API mappings may reference by name, e.g.
# {"hrms": {"Authorization": "Bearer ..."}}. Configure in code or via the
# environment-specific settings module; never stored on jobs.
PDF_SERVICE_CREDENTIALS = {}
# Tenant (state code) the e-filing complaint PDF is rendered for (apps.cases).
CASE_PDF_TENANT_ID = env("CASE_PDF_TENANT_ID", default="kl")


# ---------------------------------------------------------------------------
# Django REST Framework
# ---------------------------------------------------------------------------
REST_FRAMEWORK = {
    # Registration and login are cookie-based. TokenAuthentication is the
    # intended second mechanism but is not yet wired — see spec 0000 section 6.3.
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.SessionAuthentication",
    ],
    # Gates are defaults so that forgetting to think about access on a new
    # endpoint fails closed. Endpoints reachable earlier opt out explicitly.
    #
    # IsAuthenticated looks redundant — IsAuthenticatedAndRegistered checks
    # authentication too — but it is not. DRF stops at the first permission
    # that fails and reports that one's message. Listed first, an anonymous
    # caller is told their credentials are missing; drop it and they are told
    # their registration is incomplete, which is wrong and sends the client to
    # the wrong screen. Keep both, in this order.
    #
    # IsNotAwaitingApproval comes after it, for the same reason: it is only
    # meaningful for a signed-in, registered account. It keeps an advocate or
    # clerk whose registration is awaiting approval, or was not approved, out
    # of everything except the endpoints that serve that state (login, and the
    # resubmission of a rejected registration).
    #
    # HasAcceptedCurrentTerms comes last: an unfinished account accepts the
    # terms inside the wizard, so it must be told to finish registering, and a
    # rejected one must resubmit before re-accepting would get it anywhere.
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
        "apps.users.services.permissions.IsAuthenticatedAndRegistered",
        "apps.users.services.permissions.IsNotAwaitingApproval",
        "apps.users.services.permissions.HasAcceptedCurrentTerms",
    ],
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 20,
    "DEFAULT_RENDERER_CLASSES": [
        "apps.api.renderers.MetaJSONRenderer",
    ],
    # Documents `meta` on every response and per-operation error examples — spec 0000 section 10.
    "DEFAULT_SCHEMA_CLASS": "apps.api.schema.ApiAutoSchema",
    # Renders every error as {"errors": [{"code", "message", "field"?}]} — spec 0000 section 9.
    "EXCEPTION_HANDLER": "apps.api.errors.api_exception_handler",
}

SPECTACULAR_SETTINGS = {
    "TITLE": "Dristi API",
    "DESCRIPTION": "OpenAPI schema for Dristi Django REST APIs.",
    "VERSION": "1.0.0",
    # Several models expose a ``status`` field with different choice sets;
    # name each enum explicitly so drf-spectacular does not fall back to
    # hash-suffixed names (drf_spectacular.W001).
    "ENUM_NAME_OVERRIDES": {
        "RequestStatusEnum": "apps.dristi_requests.models.Request.Status",
        "RequestApprovalStatusEnum": "apps.dristi_requests.models.RequestApproval.Status",
        # drf-spectacular names an enum after its field. Scrutiny's round also has a
        # `decision` field, and when two serializers share a field name with different
        # choices, both enums get renamed. Both are pinned so neither name changes.
        "DecisionEnum": "apps.dristi_requests.models.RequestApproval.DECISIONS",
        "CaseStatusEnum": "apps.cases.models.CaseStatus",
        "ParticipantRoleEnum": "apps.cases.models.ParticipantRole",
        "UserRoleEnum": "apps.users.models.Role",
        "PartyEntityTypeEnum": "apps.parties.models.EntityType",
        "ESignEntityTypeEnum": "apps.esign.constants.EntityType",
        "GenderEnum": "apps.parties.models.Gender",
        "ScrutinyFlagStatusEnum": "apps.scrutiny.enums.FlagStatus",
        "ScrutinyRoundStageEnum": "apps.scrutiny.enums.RoundStage",
        "ScrutinyListStageEnum": "apps.scrutiny.selectors.LIST_STAGES",
        # Pinned with DecisionEnum above: both have a `decision` field.
        "RoundDecisionEnum": "apps.scrutiny.enums.RoundDecision",
        "DemandStatusEnum": "apps.payments.enums.DemandStatus",
        "DemandItemStatusEnum": "apps.payments.enums.DemandItemStatus",
        "HearingStatusEnum": "apps.hearings.enums.HearingStatus",
        "RescheduleReasonEnum": "apps.hearings.enums.RescheduleReason",
        "BulkRescheduleStatusEnum": "apps.hearings.enums.BulkRescheduleStatus",
        # Hearings also has `mode`, `reason_code` and side fields; scrutiny's
        # existing names are pinned so they do not change.
        "HearingModeEnum": "apps.hearings.enums.HearingMode",
        "BulkModeEnum": "apps.hearings.enums.BulkMode",
        "HearingSideEnum": "apps.hearings.enums.Side",
        # A witness's side and the side of a hearing's party share these two values.
        "PartySideEnum": "apps.cases.models.WitnessSide",
        "FilingWitnessSideEnum": "apps.cases.models.FILING_WITNESS_SIDES",
        "ReasonCodeEnum": "apps.scrutiny.enums.DocumentIssue",
        # A signing slot's kind (spec 0044 #8.1); other serializers have a `kind` too.
        "SigningSlotKindEnum": "apps.cases.services.signing.SLOT_KINDS",
        # A flag response's `kind` and a flag's direct `answers` share these values.
        "FlagResponseKindEnum": "apps.scrutiny.enums.ResponseKind",
        "ModeEnum": [("MARKED", "MARKED"), ("ALL", "ALL")],
        "PaymentStatusEnum": "apps.payments.enums.PaymentStatus",
        # A physical upload's `reason` and scrutiny's paper upload `reason` share these
        # choices; pinned to the name the enum already had, so it does not change.
        "PhysicalUploadRequestReasonEnum": "apps.cases.models.PhysicalSignReason",
        # The registration summary's party type and notice mode, named for what they are
        # rather than after the generic `type` and `mode` fields.
        "PartyTypeEnum": [("INDIVIDUAL", "INDIVIDUAL"), ("INSTITUTION", "INSTITUTION")],
        "ModeOfServiceEnum": "apps.cases.services.case_types.ModeOfService",
        # Hearings and payments each have an `allowed_actions` choice list; the
        # hearing's existing name is pinned so it does not change.
        "AllowedActionsEnum": "apps.hearings.serializers.ACTIONS",
        "DemandAllowedActionsEnum": "apps.payments.access.DEMAND_ACTIONS",
        "PaymentAllowedActionsEnum": "apps.payments.access.PAYMENT_ACTIONS",
        "CollectionAllowedActionsEnum": "apps.payments.access.COLLECTION_ACTIONS",
        # Otherwise named after the generic `supports` field.
        "LanguageSupportEnum": "apps.core.models.Language.LanguageSupport",
    },
    "POSTPROCESSING_HOOKS": [
        "drf_spectacular.hooks.postprocess_schema_enums",
        # Error response schema and the error code catalogue — spec 0000 section 10.
        "apps.api.schema.error_schema_hook",
    ],
}

# ---------------------------------------------------------------------------
# Registration (spec 0005)
# ---------------------------------------------------------------------------
# Incremented by one each time new terms are published. An account whose
# terms_version_accepted is lower than this must re-accept.
CURRENT_TERMS_VERSION = env.int("CURRENT_TERMS_VERSION", default=1)

OTP_LENGTH = env.int("OTP_LENGTH", default=6)
OTP_TTL_SECONDS = env.int("OTP_TTL_SECONDS", default=300)

# Minimum gap between two codes sent to the same number. An operational dial:
# it trades SMS cost and abuse resistance against how long a user whose first
# message never arrived has to wait. Validated at startup by
# apps.users.services.checks.
OTP_RESEND_COOLDOWN_SECONDS = env.int("OTP_RESEND_COOLDOWN_SECONDS", default=30)

# Wrong guesses allowed against one code before it is destroyed and a new one
# must be requested.
OTP_MAX_ATTEMPTS = env.int("OTP_MAX_ATTEMPTS", default=5)

# Which deployment this is (production, staging, demo, ...). Every deployment
# runs the production settings, so this is what tells real production apart;
# production.py treats an unset or blank value as "production".
DEPLOYMENT_ENV = env("DEPLOYMENT_ENV", default="local")

# A fixed one-time code for demos, audits and automation, where no real phone
# receives the SMS. With OTP_FIXED_CODE_ENABLED on, every registration and
# sign-in code is OTP_FIXED_CODE and no SMS is sent; the TTL, cooldown, attempt
# limit and single use still apply. Other codes stay random and sent. It lets
# anyone sign in as any mobile number, so startup refuses it unless
# DEPLOYMENT_ENV is one of OTP_FIXED_CODE_ALLOWED_ENVS
# (apps.users.services.checks). Off by default.
OTP_FIXED_CODE_ENABLED = env.bool("OTP_FIXED_CODE_ENABLED", default=False)
OTP_FIXED_CODE = env("OTP_FIXED_CODE", default="")
# An allow-list, not a deny-list, so prod, prd or production-kerala are refused
# too. Not read from the environment: widening it is a code change.
OTP_FIXED_CODE_ALLOWED_ENVS = ("local", "test", "demo", "staging")

# How long a verified password-reset code lets the session set a new password.
PASSWORD_RESET_WINDOW_SECONDS = env.int("PASSWORD_RESET_WINDOW_SECONDS", default=600)

# Per-user rate of GET /advocates/?search= (finding an advocate to add to a
# case); blank disables it. Limits scraping the list of advocates.
ADVOCATE_SEARCH_THROTTLE_RATE = env("ADVOCATE_SEARCH_THROTTLE_RATE", default="60/min")


# ---------------------------------------------------------------------------
# Cache (Redis)
# ---------------------------------------------------------------------------
CACHES = {
    "default": env.cache(
        var="CACHE_REDIS_URL",
        default="redis://localhost:6379/1",
    ),
}

CACHE_ENABLED = env.bool("CACHE_ENABLED", default=True)
CACHE_KEY_PREFIX = env("CACHE_KEY_PREFIX", default="dristi")
CACHES["default"]["KEY_PREFIX"] = CACHE_KEY_PREFIX

if not CACHE_ENABLED:
    CACHES["default"] = {"BACKEND": "django.core.cache.backends.dummy.DummyCache"}

# Short-lived state that is the only copy of its data, such as case draft
# sessions (spec 0021 §2.2). Kept apart from "default" so CACHE_ENABLED, a
# cache.clear() or a FLUSHDB of the query cache cannot drop it; use its own
# Redis database, on a server whose maxmemory-policy does not evict keys.
# apps.cases.checks refuses a dummy backend here.
CACHES["state"] = env.cache(var="STATE_CACHE_REDIS_URL", default="redis://localhost:6379/3")
CACHES["state"]["KEY_PREFIX"] = CACHE_KEY_PREFIX

# ---------------------------------------------------------------------------
# django-cachalot (automatic ORM query caching, Redis-backed)
# ---------------------------------------------------------------------------
CACHALOT_ENABLED = env.bool("CACHALOT_ENABLED", default=CACHE_ENABLED)
CACHALOT_CACHE = "default"
CACHALOT_TIMEOUT = env.int("CACHALOT_TIMEOUT", default=120)

# Phase 1: allow-list only low-churn, non-user-scoped reference data.
CACHALOT_ONLY_CACHABLE_APPS = ("locations", "cms")
# Cachalot unions these with the app allow-list. List the table rather than the
# core app so AdditionalAttribute and the history tables stay uncached.
CACHALOT_ONLY_CACHABLE_TABLES = (
    "core_configuration",
    "core_publicconfiguration",
    "core_businessrule",
    # Reference table edited in admin (spec 0023 #11.8).
    "hearings_hearingpurpose",
    "core_language",
    # Reference tables edited in admin (spec 0039 #12.6).
    "orders_ordertype",
    "orders_orderitemtype",
    "orders_orderitemtype_suggested_for_purposes",
    "orders_orderitemcombinationrule",
    "orders_orderitemcombinationrule_item_types",
)
CACHALOT_UNCACHABLE_TABLES = (
    "users_user",
    "authtoken_token",
    "django_session",
    # Signing status is read straight after it is written and changes under a
    # lock; a cached read would report a stale outcome (spec 0015 #6.2).
    "esign_esigntransaction",
)


# ---------------------------------------------------------------------------
# Business rules (spec 0019)
# ---------------------------------------------------------------------------
# Wall-clock guard on one rule evaluation, in seconds.
RULES_EVALUATION_TIMEOUT_SECONDS = env.float("RULES_EVALUATION_TIMEOUT_SECONDS", default=2.0)
# Upper bound on the UTF-8 size of a stored rule_expression (JDM documents included).
RULES_MAX_EXPRESSION_BYTES = env.int("RULES_MAX_EXPRESSION_BYTES", default=262144)
# Per-process, per-engine cap on rule evaluations in flight, including timed-out
# GoRules calls still finishing in the background; beyond it evaluations fail fast.
RULES_MAX_CONCURRENT_EVALUATIONS = env.int("RULES_MAX_CONCURRENT_EVALUATIONS", default=16)
# Require a passing sample evaluation (dry run) before admin saves a rule.
RULES_ADMIN_DRY_RUN_REQUIRED = env.bool("RULES_ADMIN_DRY_RUN_REQUIRED", default=True)
# A non-positive value would make every evaluation (or every save) fail, so
# refuse to start instead.
for _name in (
    "RULES_EVALUATION_TIMEOUT_SECONDS",
    "RULES_MAX_EXPRESSION_BYTES",
    "RULES_MAX_CONCURRENT_EVALUATIONS",
):
    if globals()[_name] <= 0:
        raise ImproperlyConfigured(f"{_name} must be greater than 0.")
del _name


# ---------------------------------------------------------------------------
# Dramatiq (Redis broker)
# ---------------------------------------------------------------------------
DRAMATIQ_BROKER = {
    "BROKER": "dramatiq.brokers.redis.RedisBroker",
    "OPTIONS": {
        "url": env("DRAMATIQ_BROKER_URL", default="redis://localhost:6379/2"),
    },
    "MIDDLEWARE": [
        "dramatiq.middleware.AgeLimit",
        "dramatiq.middleware.TimeLimit",
        "dramatiq.middleware.Callbacks",
        "dramatiq.middleware.Retries",
        "django_dramatiq.middleware.DbConnectionsMiddleware",
        "django_dramatiq.middleware.AdminMiddleware",
    ],
}

DRAMATIQ_TASKS_DATABASE = "default"

# Scheduler lock (spec 0026): only the instance holding it fires schedules.
DRAMATIQ_CRONTAB = {
    "REDIS_URL": env("DRAMATIQ_BROKER_URL", default="redis://localhost:6379/2"),
}


# ---------------------------------------------------------------------------
# Messaging
# ---------------------------------------------------------------------------
MESSAGING_TEMPLATE_ENGINE = env("MESSAGING_TEMPLATE_ENGINE", default="jinja2")
# Sender classes can be overridden or extended via MESSAGING_SENDERS.
# Built-in defaults are email/sms/push; external Django apps can register
# custom channels by providing a BaseMessageSender subclass import path.
# Default mapping (uncomment and edit to override):
# MESSAGING_SENDERS = {
#     "email": "apps.messaging.senders.email.EmailSender",
#     "sms": "apps.messaging.senders.sms.SMSSender",
#     "push": "apps.messaging.senders.push.PushSender",
# }
MESSAGING_SENDERS = {}
# Concrete delivery backends for each channel (used by ConfiguredBackendSender).
# Defaults ship with the built-in SMTP email and dummy SMS backends.
MESSAGING_BACKENDS = {
    "email": "apps.messaging.senders.email.SMTPEmailBackend",
    "sms": "addon.cdac_sms_gateway.backend.CDACSMSBackend",
}
MESSAGING_DUMMY_SMS_ENDPOINT = env("MESSAGING_DUMMY_SMS_ENDPOINT", default=None)
MESSAGING_DUMMY_SMS_TIMEOUT = env.int("MESSAGING_DUMMY_SMS_TIMEOUT", default=30)
MESSAGING_EMAIL_BACKEND = env("MESSAGING_EMAIL_BACKEND", default="django")
MESSAGING_EMAIL_HOST = env("MESSAGING_EMAIL_HOST", default=None)
MESSAGING_EMAIL_PORT = env.int("MESSAGING_EMAIL_PORT", default=587)
MESSAGING_EMAIL_HOST_USER = env("MESSAGING_EMAIL_HOST_USER", default=None)
MESSAGING_EMAIL_HOST_PASSWORD = env("MESSAGING_EMAIL_HOST_PASSWORD", default=None)
MESSAGING_EMAIL_USE_TLS = env.bool("MESSAGING_EMAIL_USE_TLS", default=True)
MESSAGING_EMAIL_USE_SSL = env.bool("MESSAGING_EMAIL_USE_SSL", default=False)
MESSAGING_EMAIL_DEFAULT_FROM = env("MESSAGING_EMAIL_DEFAULT_FROM", default=None)
MESSAGING_EMAIL_TIMEOUT = env.int("MESSAGING_EMAIL_TIMEOUT", default=30)
MESSAGING_RETRY_DELAY_BASE = env.int("MESSAGING_RETRY_DELAY_BASE", default=60)
MESSAGING_RETRY_DELAY_MAX = env.int("MESSAGING_RETRY_DELAY_MAX", default=3600)
# Dramatiq time limit (milliseconds) for the send_message actor. Must stay
# greater than any gateway HTTP timeout so a network hang surfaces as a clean
# transient failure instead of a worker kill.
MESSAGING_TASK_TIME_LIMIT = env.int("MESSAGING_TASK_TIME_LIMIT", default=600000)


# ---------------------------------------------------------------------------
# In-app notifications (spec 0031)
# ---------------------------------------------------------------------------
NOTIFICATIONS_REDIS_URL = env(
    "NOTIFICATIONS_REDIS_URL",
    default="redis://localhost:6379/4",
)
# Dotted path to the event-bus implementation. Code-level setting; tests use
# the in-memory bus.
NOTIFICATIONS_EVENT_BUS = "apps.notifications.bus.RedisStreamBus"
NOTIFICATIONS_STREAM_PREFIX = env(
    "NOTIFICATIONS_STREAM_PREFIX",
    default="dristi:notifications",
)
# Redis socket timeouts (seconds). The read timeout must exceed the SSE
# heartbeat so a healthy blocking XREAD returns before the socket times out; a
# dead connection then raises instead of hanging a stream thread forever.
NOTIFICATIONS_REDIS_SOCKET_CONNECT_TIMEOUT = env.int(
    "NOTIFICATIONS_REDIS_SOCKET_CONNECT_TIMEOUT", default=5
)
NOTIFICATIONS_REDIS_SOCKET_TIMEOUT = env.int("NOTIFICATIONS_REDIS_SOCKET_TIMEOUT", default=20)
# Approximate number of entries retained per user for Last-Event-ID replay.
NOTIFICATIONS_STREAM_MAXLEN = env.int("NOTIFICATIONS_STREAM_MAXLEN", default=1000)
# Replay tail lifetime, refreshed on every publish (7 days by default).
NOTIFICATIONS_STREAM_TTL_SECONDS = env.int(
    "NOTIFICATIONS_STREAM_TTL_SECONDS", default=7 * 24 * 60 * 60
)
# Comment frame interval; must stay below proxy/load-balancer idle timeouts.
NOTIFICATIONS_SSE_HEARTBEAT_SECONDS = env.int("NOTIFICATIONS_SSE_HEARTBEAT_SECONDS", default=15)
NOTIFICATIONS_SSE_RETRY_MS = env.int("NOTIFICATIONS_SSE_RETRY_MS", default=3000)
# Bounds a single SSE connection; browsers reconnect and resume.
NOTIFICATIONS_SSE_MAX_DURATION_SECONDS = env.int(
    "NOTIFICATIONS_SSE_MAX_DURATION_SECONDS", default=1800
)
# Max entries read from the stream per XREAD.
NOTIFICATIONS_SSE_READ_COUNT = env.int("NOTIFICATIONS_SSE_READ_COUNT", default=100)
NOTIFICATIONS_TASK_TIME_LIMIT = env.int("NOTIFICATIONS_TASK_TIME_LIMIT", default=60000)


# ---------------------------------------------------------------------------
# CDAC SMS gateway addon (addon.cdac_sms_gateway)
# ---------------------------------------------------------------------------
# Remove this block, the INSTALLED_APPS entry, and the MESSAGING_BACKENDS["sms"]
# entry to drop the integration entirely.
CDAC_SMS_URL = env("CDAC_SMS_URL", default="")
CDAC_SMS_USERNAME = env("CDAC_SMS_USERNAME", default="")
CDAC_SMS_PASSWORD = env("CDAC_SMS_PASSWORD", default="")
CDAC_SMS_SENDER_ID = env("CDAC_SMS_SENDER_ID", default="")
CDAC_SMS_SECURE_KEY = env("CDAC_SMS_SECURE_KEY", default="")
CDAC_SMS_TEMPLATE_ID = env("CDAC_SMS_TEMPLATE_ID", default="")
CDAC_SMS_MOBILE_PREFIX = env("CDAC_SMS_MOBILE_PREFIX", default="")
CDAC_SMS_ENABLED = env.bool("CDAC_SMS_ENABLED", default=True)
CDAC_SMS_TIMEOUT = env.int("CDAC_SMS_TIMEOUT", default=30)
CDAC_SMS_VERIFY_SSL = env.bool("CDAC_SMS_VERIFY_SSL", default=True)
CDAC_SMS_SUCCESS_CODES = env.list("CDAC_SMS_SUCCESS_CODES", cast=int, default=[200, 201, 202])
CDAC_SMS_ERROR_CODES = env.list("CDAC_SMS_ERROR_CODES", cast=int, default=[])
CDAC_SMS_VERIFY_RESPONSE = env.bool("CDAC_SMS_VERIFY_RESPONSE", default=False)
CDAC_SMS_VERIFY_RESPONSE_CONTAINS = env("CDAC_SMS_VERIFY_RESPONSE_CONTAINS", default="")
CDAC_SMS_PRINT_RESPONSE = env.bool("CDAC_SMS_PRINT_RESPONSE", default=True)
CDAC_SMS_WHITELIST_NUMBERS = env.list("CDAC_SMS_WHITELIST_NUMBERS", default=[])
CDAC_SMS_BLACKLIST_NUMBERS = env.list("CDAC_SMS_BLACKLIST_NUMBERS", default=[])
CDAC_SMS_USE_DEFAULT_NUMBER = env.bool("CDAC_SMS_USE_DEFAULT_NUMBER", default=False)
CDAC_SMS_DEFAULT_NUMBER = env("CDAC_SMS_DEFAULT_NUMBER", default="")


# ---------------------------------------------------------------------------
# eSign (spec 0015)
# ---------------------------------------------------------------------------
# Providers are a name -> dotted-path registry so several methods (C-DAC, DSC)
# can run together (spec 0038 #4). ESIGN_DEFAULT_PROVIDER is used when a caller
# does not name a signing_method. Like payments (spec 0017 #9.3), the registry is
# built from the environment in config.settings.production against a map of
# available providers; here ESIGN_PROVIDERS stays empty so the deprecated single
# ESIGN_PROVIDER alias drives local/CI on the mock provider.
ESIGN_PROVIDERS = {}
ESIGN_DEFAULT_PROVIDER = env("ESIGN_DEFAULT_PROVIDER", default="")
# Names registered besides the default, resolved by the environment modules
# against _AVAILABLE_ESIGN_PROVIDERS (so a provider keeps resolving for in-flight
# transactions after the default moves).
ESIGN_REGISTERED_PROVIDERS = [
    name.strip() for name in env.list("ESIGN_REGISTERED_PROVIDERS", default=[]) if name.strip()
]
ESIGN_PROVIDER = env("ESIGN_PROVIDER", default="apps.esign.providers.mock.MockESignProvider")
# Allow-list of signing methods offered to callers; empty means every registered
# provider (per-state signingMethods, SGM-05, narrows this further).
ESIGN_ENABLED_METHODS = [
    name.strip() for name in env.list("ESIGN_ENABLED_METHODS", default=[]) if name.strip()
]
# Largest client-supplied PKCS#7 accepted at _complete (spec 0038 #6.3).
ESIGN_MAX_CLIENT_SIGNATURE_BYTES = env.int("ESIGN_MAX_CLIENT_SIGNATURE_BYTES", default=262144)
ESIGN_ENABLED = env.bool("ESIGN_ENABLED", default=True)
ESIGN_TRANSACTION_TTL = env.int("ESIGN_TRANSACTION_TTL", default=900)
ESIGN_CALLBACK_GRACE_PERIOD = env.int("ESIGN_CALLBACK_GRACE_PERIOD", default=300)
ESIGN_SIGNING_STUCK_TIMEOUT = env.int("ESIGN_SIGNING_STUCK_TIMEOUT", default=300)
ESIGN_MAX_ATTEMPTS = env.int("ESIGN_MAX_ATTEMPTS", default=3)
# Seconds a signer waits before starting again over their own abandoned
# PENDING attempt (closed the ESP window). 0 lets them restart at once.
ESIGN_RESTART_COOLDOWN_SECONDS = env.int("ESIGN_RESTART_COOLDOWN_SECONDS", default=30)
ESIGN_PLACEHOLDER_RETENTION = env.int("ESIGN_PLACEHOLDER_RETENTION", default=7)
# Taking the redirect target from the request would make a public endpoint an
# open redirect, so it is server-side configuration only.
ESIGN_UI_REDIRECT_URL = env("ESIGN_UI_REDIRECT_URL", default="")
# The frontend's base URL, for links sent by SMS (e.g. where a signatory
# confirms a physically signed filing: {FRONTEND_URL}/cases/{case_id}/physical-sign).
FRONTEND_URL = env("FRONTEND_URL", default="http://localhost:3000")
ESIGN_CALLBACK_THROTTLE_RATE = env("ESIGN_CALLBACK_THROTTLE_RATE", default="60/min")
ESIGN_CALLBACK_MAX_BODY_BYTES = env.int("ESIGN_CALLBACK_MAX_BODY_BYTES", default=262144)
# Actor recorded against uploads made on the callback leg, which has no
# authenticated request user, when the transaction has no signer.
ESIGN_SYSTEM_ACTOR_ID = env("ESIGN_SYSTEM_ACTOR_ID", default="system")
# Who may sign each EntityType is registered in code by its owning app
# (apps.esign.permissions), never configured per deployment (spec 0015 ES-4).


# ---------------------------------------------------------------------------
# Payments (spec 0017)
# ---------------------------------------------------------------------------
# Provider name -> dotted path, resolved lazily. A provider addon (e.g. e-GRAS,
# spec 0022) is added here and selected with PAYMENT_DEFAULT_PROVIDER; payments
# already in flight keep routing to the provider that started them.
PAYMENT_PROVIDERS = {"mock": "apps.payments.providers.mock.MockPaymentProvider"}
# Provider for NEW payments only. Empty: payments stay INITIATED for an
# operator or internal service to confirm.
PAYMENT_DEFAULT_PROVIDER = env("PAYMENT_DEFAULT_PROVIDER", default="")
# Names registered besides the default, read by the environment modules. A
# provider stays here while payments are pending at it, so their callbacks and
# polls still resolve after the default is cleared or moved (spec 0022 #8).
PAYMENT_REGISTERED_PROVIDERS = [
    name.strip() for name in env.list("PAYMENT_REGISTERED_PROVIDERS", default=[]) if name.strip()
]
# Ordered names a payer may choose for a NEW payment (spec 0032 #4.2); empty
# means "the default only". The environment modules register every name here.
PAYMENT_SELECTABLE_PROVIDERS = [
    name.strip() for name in env.list("PAYMENT_SELECTABLE_PROVIDERS", default=[]) if name.strip()
]
# Per-user rate of failed collection-desk lookups (spec 0032 #15); blank disables it.
PAYMENT_COLLECTION_LOOKUP_THROTTLE_RATE = env(
    "PAYMENT_COLLECTION_LOOKUP_THROTTLE_RATE", default="120/min"
)
PAYMENT_DEFAULT_CURRENCY = env("PAYMENT_DEFAULT_CURRENCY", default="INR")
# Where the provider callback sends the browser. Server-side only: taking it
# from the request would make the public callback an open redirect.
PAYMENT_UI_REDIRECT_URL = env("PAYMENT_UI_REDIRECT_URL", default="")
PAYMENT_CALLBACK_THROTTLE_RATE = env("PAYMENT_CALLBACK_THROTTLE_RATE", default="60/min")
# Rate of the generic server-to-server push endpoint (spec 0043 #10). Pushes
# come from a few gateway IPs, so this is higher than the per-IP callback rate.
PAYMENT_PUSH_THROTTLE_RATE = env("PAYMENT_PUSH_THROTTLE_RATE", default="600/min")
PAYMENT_CALLBACK_MAX_BODY_BYTES = env.int("PAYMENT_CALLBACK_MAX_BODY_BYTES", default=65536)
PAYMENT_STATUS_POLL_INTERVAL_SECONDS = env.int("PAYMENT_STATUS_POLL_INTERVAL_SECONDS", default=300)
PAYMENT_STATUS_POLL_MAX_INTERVAL_SECONDS = env.int(
    "PAYMENT_STATUS_POLL_MAX_INTERVAL_SECONDS", default=21600
)
PAYMENT_STATUS_POLL_BATCH_SIZE = env.int("PAYMENT_STATUS_POLL_BATCH_SIZE", default=200)
PAYMENT_BATCH_MAX_DEMANDS = env.int("PAYMENT_BATCH_MAX_DEMANDS", default=50)
# Payer-requested status checks (POST .../confirm/): a per-user rate (blank
# disables it) and the least time between two provider calls for one payment.
PAYMENT_CONFIRM_THROTTLE_RATE = env("PAYMENT_CONFIRM_THROTTLE_RATE", default="10/min")
PAYMENT_CONFIRM_MIN_INTERVAL_SECONDS = env.int("PAYMENT_CONFIRM_MIN_INTERVAL_SECONDS", default=30)
# Origin the mock provider's form posts back to (the API's own origin); empty
# posts to a relative path. Unused by real providers.
PAYMENT_MOCK_CALLBACK_BASE_URL = env("PAYMENT_MOCK_CALLBACK_BASE_URL", default="")


# ---------------------------------------------------------------------------
# CDAC eSign addon (spec 0015 #11)
# ---------------------------------------------------------------------------
# Delete this block plus the INSTALLED_APPS entry and the ESIGN_PROVIDER value
# to remove the integration entirely.
CDAC_ESIGN_URL = env("CDAC_ESIGN_URL", default="")
CDAC_ESIGN_ASP_ID = env("CDAC_ESIGN_ASP_ID", default="")
CDAC_ESIGN_RESPONSE_URL = env("CDAC_ESIGN_RESPONSE_URL", default="")
CDAC_ESIGN_KEYSTORE_PATH = env("CDAC_ESIGN_KEYSTORE_PATH", default="")
CDAC_ESIGN_KEYSTORE_PASSWORD = env("CDAC_ESIGN_KEYSTORE_PASSWORD", default="")
CDAC_ESIGN_RESPONSE_CERT = env("CDAC_ESIGN_RESPONSE_CERT", default="")
CDAC_ESIGN_VERSION = env("CDAC_ESIGN_VERSION", default="2.1")
CDAC_ESIGN_AUTH_MODE = env("CDAC_ESIGN_AUTH_MODE", default="1")
CDAC_ESIGN_HASH_ALGORITHM = env("CDAC_ESIGN_HASH_ALGORITHM", default="SHA256")
CDAC_ESIGN_EKYC_ID_TYPE = env("CDAC_ESIGN_EKYC_ID_TYPE", default="A")
CDAC_ESIGN_CONSENT = env("CDAC_ESIGN_CONSENT", default="Y")
CDAC_ESIGN_TXN_TEMPLATE = env("CDAC_ESIGN_TXN_TEMPLATE", default="{module}-{transaction_id}")
CDAC_ESIGN_RESPONSE_MAX_SKEW = env.int("CDAC_ESIGN_RESPONSE_MAX_SKEW", default=900)
CDAC_ESIGN_VERIFY_RESPONSE_SIGNATURE = env.bool(
    "CDAC_ESIGN_VERIFY_RESPONSE_SIGNATURE", default=True
)
# C-DAC signs eSign 2.1 responses with RSA-SHA1; accept them only when set.
CDAC_ESIGN_ALLOW_SHA1_RESPONSE = env.bool("CDAC_ESIGN_ALLOW_SHA1_RESPONSE", default=False)
CDAC_ESIGN_RESPONSE_FIELD = env("CDAC_ESIGN_RESPONSE_FIELD", default="")


# ---------------------------------------------------------------------------
# DSC eSign addon (addon.dsc_esign, spec 0038 #11)
# ---------------------------------------------------------------------------
# Register it by adding "dsc": "addon.dsc_esign.provider.DSCESignProvider" to
# ESIGN_PROVIDERS. The agent URL is the local pyHanko signing agent the browser
# posts the digest to (returned to the UI as action_url).
DSC_ESIGN_AGENT_URL = env("DSC_ESIGN_AGENT_URL", default="http://localhost:1620/sign")
# Registered-DSC binding (spec 0038 #8.1.4, open question #18.1): off by default
# until the identity source is settled; when on, DSC_ESIGN_IDENTITY_RESOLVER must
# resolve the signer's acceptable certificate fingerprints.
DSC_ESIGN_REQUIRE_REGISTERED_CERT = env.bool("DSC_ESIGN_REQUIRE_REGISTERED_CERT", default=False)
DSC_ESIGN_IDENTITY_RESOLVER = env("DSC_ESIGN_IDENTITY_RESOLVER", default="")
# India CCA trust roots (PEM bundle or directory) for certificate-chain policy
# (spec 0038 #8.1, #18.2). Without it, an untrusted/self-signed certificate is
# refused unless DSC_ESIGN_ALLOW_UNTRUSTED_CERT is explicitly set (never in
# production — a system check enforces it).
DSC_ESIGN_TRUST_ROOTS = env("DSC_ESIGN_TRUST_ROOTS", default="")
DSC_ESIGN_ALLOW_UNTRUSTED_CERT = env.bool("DSC_ESIGN_ALLOW_UNTRUSTED_CERT", default=False)


# ---------------------------------------------------------------------------
# e-GRAS payment provider addon (addon.egras_payment_gateway, spec 0022 #9)
# ---------------------------------------------------------------------------
# Remove this block, the INSTALLED_APPS entry, and the PAYMENT_PROVIDERS["egras"]
# entry to remove the integration entirely; apps.payments keeps working on the
# mock provider. The addon's system checks require every value below only when
# "egras" is selected in PAYMENT_PROVIDERS, so local/CI need no e-GRAS codes.
EGRAS_PAYMENT_URL = env("EGRAS_PAYMENT_URL", default="")
EGRAS_VERIFY_URL = env("EGRAS_VERIFY_URL", default="")
EGRAS_RETURN_URL = env("EGRAS_RETURN_URL", default="")
EGRAS_DEPT_CODE = env("EGRAS_DEPT_CODE", default="")
EGRAS_DTO = env("EGRAS_DTO", default="")
EGRAS_STO = env("EGRAS_STO", default="")
EGRAS_DDO = env("EGRAS_DDO", default="")
EGRAS_OFFICE_NAME = env("EGRAS_OFFICE_NAME", default="")
# Path to the NIC-issued key file for decrypting the encrypted callback (payRes),
# and how the file stores the key: raw bytes (default), or base64/hex text.
EGRAS_RESPONSE_KEY_PATH = env("EGRAS_RESPONSE_KEY_PATH", default="")
EGRAS_RESPONSE_KEY_FORMAT = env("EGRAS_RESPONSE_KEY_FORMAT", default="raw")
EGRAS_USER_ID = env("EGRAS_USER_ID", default="guest")
# JSON object: account_head or charge_type -> 17-character scheme code.
EGRAS_SCHEME_MAP = env.json("EGRAS_SCHEME_MAP", default={})
# 1 until NIC confirms the SCHEMENAME2… field names (spec 0022 #16, Q-3).
EGRAS_MAX_SCHEMES = env.int("EGRAS_MAX_SCHEMES", default=1)
# JSON object: account_head or charge_type -> "IFSC-AccountNumber", for money
# credited straight to a bank account as an e-GRAS service charge
# (SCHEMENAME5..9 / FEEAMOUNT6..10, at most 5 accounts; spec 0022 #4.3.1).
EGRAS_SERVICE_ACCOUNT_MAP = env.json("EGRAS_SERVICE_ACCOUNT_MAP", default={})
# JSON list of {code, label, group} issued by NIC.
EGRAS_BANK_OPTIONS = env.json("EGRAS_BANK_OPTIONS", default=[])
EGRAS_DEFAULT_BANK = env("EGRAS_DEFAULT_BANK", default="")
EGRAS_APPLICATION_PREFIX = env("EGRAS_APPLICATION_PREFIX", default="DR")
EGRAS_REMARKS_TEMPLATE = env("EGRAS_REMARKS_TEMPLATE", default="Dristi {demand_numbers}")
EGRAS_PAYER_FALLBACK_CITY = env("EGRAS_PAYER_FALLBACK_CITY", default="NA")
EGRAS_PAYER_FALLBACK_ADDRESS = env("EGRAS_PAYER_FALLBACK_ADDRESS", default="NA")
EGRAS_PAYER_FALLBACK_PINCODE = env("EGRAS_PAYER_FALLBACK_PINCODE", default="000000")
EGRAS_TIMEOUT = env.int("EGRAS_TIMEOUT", default=15)
EGRAS_VERIFY_SSL = env.bool("EGRAS_VERIFY_SSL", default=True)
EGRAS_PENDING_HORIZON = env.int("EGRAS_PENDING_HORIZON", default=9)
EGRAS_NOT_FOUND_GRACE = env.int("EGRAS_NOT_FOUND_GRACE", default=2)
EGRAS_ENABLED = env.bool("EGRAS_ENABLED", default=True)


# ---------------------------------------------------------------------------
# SBIePay payment provider addon (addon.sbiepay_payment_gateway, spec 0043 #11)
# ---------------------------------------------------------------------------
# Remove this block, the INSTALLED_APPS entry, and the PAYMENT_PROVIDERS["sbiepay"]
# entry (plus "sbiepay" in PAYMENT_SELECTABLE_PROVIDERS) to remove the integration
# entirely; apps.payments keeps working on the remaining providers. The addon's
# system checks require every value below only when "sbiepay" is selected in
# PAYMENT_PROVIDERS, so local/CI need no SBIePay credentials.
SBIEPAY_MERCHANT_ID = env("SBIEPAY_MERCHANT_ID", default="")
# Path to the file holding the SBI-issued Merchant Encryption Key (a mounted
# secret, never in .env), and how the file stores it: "text" (UTF-8 bytes of the
# issued string, as the SBI kit does) or "base64" (spec 0043 #7.1, Q-1).
SBIEPAY_KEY_PATH = env("SBIEPAY_KEY_PATH", default="")
SBIEPAY_KEY_FORMAT = env("SBIEPAY_KEY_FORMAT", default="text")
# .../secure/AggregatorHostedListener and .../payagg/statusQuery/getStatusQuery,
# per environment; case-sensitive.
SBIEPAY_PAYMENT_URL = env("SBIEPAY_PAYMENT_URL", default="")
SBIEPAY_VERIFY_URL = env("SBIEPAY_VERIFY_URL", default="")
# Absolute https URL of the callback endpoint, <= 200 chars; sent as Success and
# Fail URL. The push URL is only validated here (SBI configures it on its side).
SBIEPAY_RETURN_URL = env("SBIEPAY_RETURN_URL", default="")
SBIEPAY_PUSH_URL = env("SBIEPAY_PUSH_URL", default="")
SBIEPAY_PAYMODE = env("SBIEPAY_PAYMODE", default="NB")
SBIEPAY_ORDER_PREFIX = env("SBIEPAY_ORDER_PREFIX", default="DR")
# Settle one transaction into several merchant accounts (spec 0043 #4.5): off by
# default. When on, SBIEPAY_ACCOUNT_MAP is a JSON object mapping account_head or
# charge_type to an SBIePay settlement-account identifier (<= 100 chars).
SBIEPAY_MULTI_ACCOUNT_ENABLED = env.bool("SBIEPAY_MULTI_ACCOUNT_ENABLED", default=False)
SBIEPAY_ACCOUNT_MAP = env.json("SBIEPAY_ACCOUNT_MAP", default={})
SBIEPAY_TIMEOUT = env.int("SBIEPAY_TIMEOUT", default=15)
SBIEPAY_VERIFY_SSL = env.bool("SBIEPAY_VERIFY_SSL", default=True)
# pending_horizon must be >= 7 days (BOOKED turns EXPIRED on the 7th day).
SBIEPAY_PENDING_HORIZON = env.int("SBIEPAY_PENDING_HORIZON", default=8)
SBIEPAY_NOT_FOUND_GRACE = env.int("SBIEPAY_NOT_FOUND_GRACE", default=2)
# Kill switch: initiate raises SBIEPAY_DISABLED for new payments; replay,
# callbacks, push and DV keep working (spec 0043 #9).
SBIEPAY_ENABLED = env.bool("SBIEPAY_ENABLED", default=True)


# ---------------------------------------------------------------------------
# Offline payment provider addon (addon.offline_payment, spec 0032 #13)
# ---------------------------------------------------------------------------
# Remove this block, the INSTALLED_APPS entry, and PAYMENT_PROVIDERS["offline"]
# (plus "offline" in PAYMENT_SELECTABLE_PROVIDERS) to remove the integration;
# apps.payments keeps working on the other providers. The addon's system checks
# run only when "offline" is in PAYMENT_PROVIDERS.
OFFLINE_PAYMENT_ENABLED = env.bool("OFFLINE_PAYMENT_ENABLED", default=True)
OFFLINE_PAYMENT_LABEL = env("OFFLINE_PAYMENT_LABEL", default="Pay at the court counter")
OFFLINE_PAYMENT_REFERENCE_PREFIX = env("OFFLINE_PAYMENT_REFERENCE_PREFIX", default="OFL")
OFFLINE_PAYMENT_VALIDITY_DAYS = env.int("OFFLINE_PAYMENT_VALIDITY_DAYS", default=7)
OFFLINE_PAYMENT_RECORDING_GRACE_HOURS = env.int("OFFLINE_PAYMENT_RECORDING_GRACE_HOURS", default=24)
# Subset of CASH, DEMAND_DRAFT, POS.
OFFLINE_PAYMENT_METHODS = env.list("OFFLINE_PAYMENT_METHODS", default=["CASH", "DEMAND_DRAFT"])
# JSON list of {code, label, address, hours}.
OFFLINE_PAYMENT_COUNTERS = env.json("OFFLINE_PAYMENT_COUNTERS", default=[])
OFFLINE_PAYMENT_DEFAULT_COUNTER = env("OFFLINE_PAYMENT_DEFAULT_COUNTER", default="")
OFFLINE_PAYMENT_INSTRUCTIONS = env(
    "OFFLINE_PAYMENT_INSTRUCTIONS",
    default="Quote the payment reference at the counter and keep the receipt.",
)
# In whose favour a demand draft is drawn; required when DEMAND_DRAFT is enabled.
OFFLINE_PAYMENT_PAYABLE_TO = env("OFFLINE_PAYMENT_PAYABLE_TO", default="")
# Decimal caps; empty means no cap.
OFFLINE_PAYMENT_MAX_AMOUNT = env("OFFLINE_PAYMENT_MAX_AMOUNT", default="")
OFFLINE_PAYMENT_CASH_MAX_AMOUNT = env("OFFLINE_PAYMENT_CASH_MAX_AMOUNT", default="")
# ChargeType values offline may collect; empty allows all.
OFFLINE_PAYMENT_ALLOWED_CHARGE_TYPES = env.list("OFFLINE_PAYMENT_ALLOWED_CHARGE_TYPES", default=[])
OFFLINE_PAYMENT_RECEIPT_PATTERN = env(
    "OFFLINE_PAYMENT_RECEIPT_PATTERN", default=r"^[A-Z0-9][A-Z0-9/-]{0,63}$"
)
OFFLINE_PAYMENT_DD_MAX_AGE_DAYS = env.int("OFFLINE_PAYMENT_DD_MAX_AGE_DAYS", default=90)


# ---------------------------------------------------------------------------
# PDF Service (spec 0016) — signing primitives consumed by apps.esign
# ---------------------------------------------------------------------------
# Declared here because the eSign system checks verify that the algorithm this
# module tells the ESP about is the one the PDF Service digests with.
PDF_SIGNATURE_HASH_ALGORITHM = env("PDF_SIGNATURE_HASH_ALGORITHM", default="SHA256")
PDF_SIGNATURE_CONTAINER_BYTES = env.int("PDF_SIGNATURE_CONTAINER_BYTES", default=16384)
# Keep at or above FILE_MAX_SIZE_BYTES, or an accepted upload cannot be signed.
PDF_MAX_SIGN_INPUT_BYTES = env.int("PDF_MAX_SIGN_INPUT_BYTES", default=20971520)


# ---------------------------------------------------------------------------
# Email
# ---------------------------------------------------------------------------
EMAIL_CONFIG = env.email_url("EMAIL_URL", default="consolemail://")
vars().update(EMAIL_CONFIG)
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", default="noreply@example.com")


# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "standard": {
            "format": "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "standard",
        },
    },
    "root": {
        "handlers": ["console"],
        "level": "INFO",
    },
    "loggers": {
        "django": {
            "handlers": ["console"],
            "level": "INFO",
            "propagate": False,
        },
        "dramatiq": {
            "handlers": ["console"],
            "level": "INFO",
            "propagate": False,
        },
        "cachalot": {
            "handlers": ["console"],
            "level": "INFO",
            "propagate": False,
        },
        "apscheduler.executors.default": {
            "handlers": ["console"],
            "level": "INFO",
            "propagate": False,
        },
        "apps.messaging": {
            "handlers": ["console"],
            "level": "INFO",
            "propagate": False,
        },
        "apps.pdf": {
            "handlers": ["console"],
            "level": "INFO",
            "propagate": False,
        },
        "addon.cdac_sms_gateway": {
            "handlers": ["console"],
            "level": "INFO",
            "propagate": False,
        },
        "addon.egras_payment_gateway": {
            "handlers": ["console"],
            "level": "INFO",
            "propagate": False,
        },
        "addon.offline_payment": {
            "handlers": ["console"],
            "level": "INFO",
            "propagate": False,
        },
    },
}


# ---------------------------------------------------------------------------
# Orders (spec 0039)
# ---------------------------------------------------------------------------
# Formats an order or Roznama number: a dotted path to a callable taking
# ``court_code``, ``series``, ``seq``, ``year`` and ``state`` (spec 0039 #8.3).
ORDERS_NUMBER_FORMATTER = "apps.orders.services.numbering.default_formatter"
# Per-user rates of the live view's poll (GET /orders/{id}/changes/, every 2 s per
# open draft) and of the text autosave (PATCH /orders/{id}/text/); blank disables
# each. Both rebuild the rendered page, so a client looping on them is cut off.
ORDERS_CHANGES_THROTTLE_RATE = env("ORDERS_CHANGES_THROTTLE_RATE", default="120/min")
ORDERS_TEXT_THROTTLE_RATE = env("ORDERS_TEXT_THROTTLE_RATE", default="120/min")
