"""Startup validation of the PDF settings (spec 0016 #15).

``pdf.W001`` reads templates, so it runs only with ``check --database``.
"""

from django.conf import settings
from django.core.checks import Error, Tags, Warning, register
from django.db import DatabaseError

POSITIVE_INT_SETTINGS = (
    "PDF_EXTERNAL_API_TIMEOUT_SECONDS",
    "PDF_IMAGE_DOWNLOAD_TIMEOUT_SECONDS",
    "PDF_IMAGE_MAX_BYTES",
    "PDF_MAX_RECORDS_PER_DOCUMENT",
    "PDF_BULK_MAX_PARALLEL_CHUNKS",
    "PDF_SYNC_RENDER_TIMEOUT_SECONDS",
    "PDF_CONFIG_CACHE_TIMEOUT_SECONDS",
    "PDF_LOCALIZATION_CACHE_TIMEOUT_SECONDS",
    "PDF_SIGNATURE_CONTAINER_BYTES",
    "PDF_MAX_SIGN_INPUT_BYTES",
    "PDF_MAX_REQUEST_DATA_BYTES",
    "PDF_EXTERNAL_API_MAX_CALLS_PER_JOB",
    "PDF_TASK_TIME_LIMIT_MS",
)
NON_NEGATIVE_INT_SETTINGS = (
    "PDF_EXTERNAL_API_MAX_RETRIES",
    "PDF_JOB_MAX_RETRIES",
    "PDF_RETRY_DELAY_BASE_SECONDS",
    "PDF_RETRY_DELAY_MAX_SECONDS",
)


def _int_error(name, minimum):
    value = getattr(settings, name, None)
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        return Error(
            f"{name} must be an integer of at least {minimum}, got {value!r}.",
            hint=f"Set {name} in settings or the environment.",
            id=f"pdf.E001.{name}",
        )
    return None


@register()
def check_pdf_settings(app_configs, **kwargs):
    """Validate PDF numeric settings and the signing hash algorithm."""
    from .services.signing import SUPPORTED_HASH_ALGORITHMS

    errors = [_int_error(name, 1) for name in POSITIVE_INT_SETTINGS]
    errors += [_int_error(name, 0) for name in NON_NEGATIVE_INT_SETTINGS]
    errors = [error for error in errors if error is not None]

    algorithm = str(getattr(settings, "PDF_SIGNATURE_HASH_ALGORITHM", "")).upper().replace("-", "")
    if algorithm not in SUPPORTED_HASH_ALGORITHMS:
        errors.append(
            Error(
                "PDF_SIGNATURE_HASH_ALGORITHM must be one of "
                f"{', '.join(sorted(SUPPORTED_HASH_ALGORITHMS))}.",
                id="pdf.E002",
            )
        )
    container = getattr(settings, "PDF_SIGNATURE_CONTAINER_BYTES", 0)
    if isinstance(container, int) and not isinstance(container, bool) and container < 4096:
        errors.append(
            Error(
                "PDF_SIGNATURE_CONTAINER_BYTES must be at least 4096 to hold a PKCS#7 blob.",
                id="pdf.E003",
            )
        )
    credentials = getattr(settings, "PDF_SERVICE_CREDENTIALS", {})
    if not isinstance(credentials, dict) or not all(
        isinstance(headers, dict) for headers in credentials.values()
    ):
        errors.append(
            Error(
                "PDF_SERVICE_CREDENTIALS must map names to header dictionaries.",
                id="pdf.E004",
            )
        )
    return errors


def is_production_settings() -> bool:
    """Whether the process runs on the production settings module."""
    return str(getattr(settings, "SETTINGS_MODULE", "")).endswith("production")


@register(Tags.database)
def check_api_image_hosts(app_configs, databases=None, **kwargs):
    """Warn when an API template fetches image URLs from any host (spec 0016 "Access", PD-4)."""
    if not databases or not is_production_settings() or settings.PDF_FETCH_ALLOWED_HOSTS:
        return []
    from .models import PDFTemplateVersion
    from .services.validation import fetches_image_urls

    try:
        versions = list(
            PDFTemplateVersion.objects.filter(
                is_active=True, template__is_active=True, template__api_enabled=True
            ).values_list("template__key", "data_config")
        )
    except DatabaseError:
        return []
    keys = sorted(key for key, data_config in versions if fetches_image_urls(data_config))
    if not keys:
        return []
    return [
        Warning(
            f"PDF templates on the API fetch image URLs from any host: {', '.join(keys)}.",
            hint="Set PDF_FETCH_ALLOWED_HOSTS, or turn api_enabled off for these templates.",
            id="pdf.W001",
        )
    ]
