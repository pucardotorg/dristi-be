"""Error codes and the standard error response (spec 0000 section 9).

Every error an API returns is rendered as::

    {"errors": [{"code": "E01001", "message": "Invalid or expired code."}], "meta": {...}}

``code`` is a stable, registered identifier clients branch on; ``message`` is the
human-readable text and may vary (it can carry the offending value). Errors
tied to one request field also carry ``field``.

Codes are ``E`` + a two-digit domain + a three-digit sequence. Each domain app
declares its own in ``<app>/errors.py``; ``ApiConfig.ready()`` imports those
modules so the full catalogue is known before the first request or schema
build.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass

from django.core.exceptions import NON_FIELD_ERRORS, ImproperlyConfigured, RequestDataTooBig
from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from django.core.exceptions import ValidationError as DjangoValidationError
from django.http import Http404, JsonResponse
from django.views import defaults
from rest_framework import exceptions
from rest_framework.fields import get_error_detail
from rest_framework.settings import api_settings

from .meta import build_response_meta

ERROR_CODE_PATTERN = re.compile(r"^E(\d{2})\d{3}$")

# Two-digit domain prefix -> owning app. Allocate a new prefix here before an
# app defines its first code, so two apps can never claim the same range.
DOMAINS = {
    "00": "common",
    "01": "users",
    "02": "dristi_requests",
    "03": "esign",
    "04": "pdf",
    "05": "address",
    "06": "payments",
    "07": "cases",
    "08": "workflows",
    "09": "scrutiny",
    "10": "hearings",
    "11": "core",
    "12": "processes",
    "13": "applications",
    "14": "orders",
}


@dataclass(frozen=True)
class ErrorCode:
    """A registered error: its code, default message and HTTP status."""

    code: str
    message: str
    status: int

    @property
    def domain(self) -> str:
        """Return the owning domain, derived from the code's prefix."""
        return DOMAINS[self.code[1:3]]

    def validation_error(self, detail=None) -> exceptions.ValidationError:
        """Return a DRF ``ValidationError`` carrying this code.

        For serializer ``validate``/``validate_<field>`` methods, where DRF
        only collects ``ValidationError``: there it attributes the error to the
        field being validated, which ``BusinessError`` cannot do. ``detail``
        defaults to this code's message and may be a string, list or dict::

            raise errors.EMAIL_TAKEN.validation_error()
            raise errors.INVALID_DOCUMENTS.validation_error({"documents": problems})
        """
        return exceptions.ValidationError(
            self.message if detail is None else detail, code=self.code
        )

    def example(self, message: str | None = None, *, field: str | None = None) -> ErrorExample:
        """Describe how this code appears in a response, for ``error_responses()``.

        ``message`` is the message the endpoint actually sends, when it is more
        specific than the default; ``field`` the request field it is reported on.
        """
        return ErrorExample(self, message or self.message, field)

    def __str__(self) -> str:
        return self.code


@dataclass(frozen=True)
class ErrorExample:
    """An error code as one endpoint reports it: its message and optional field."""

    error: ErrorCode
    message: str
    field: str | None = None


_REGISTRY: dict[str, ErrorCode] = {}


def define(code: str, message: str, *, status: int = 400) -> ErrorCode:
    """Register and return an error code.

    Raises ``ImproperlyConfigured`` at import time for a malformed code, an
    unallocated domain prefix or a code already taken, so a clash fails the
    build rather than silently reusing a number clients already rely on.
    """
    match = ERROR_CODE_PATTERN.match(code)
    if match is None:
        raise ImproperlyConfigured(f"Error code {code!r} must match E<domain:2><seq:3>.")
    if match.group(1) not in DOMAINS:
        raise ImproperlyConfigured(f"Error code {code!r} uses unallocated domain prefix.")
    if code in _REGISTRY:
        raise ImproperlyConfigured(f"Error code {code} is already defined.")

    error = ErrorCode(code=code, message=message, status=status)
    _REGISTRY[code] = error
    return error


def get_error(code: str | None) -> ErrorCode | None:
    """Return the registered error for ``code``, if any."""
    return _REGISTRY.get(code) if code else None


def all_errors() -> list[ErrorCode]:
    """Return every registered error, ordered by code."""
    return sorted(_REGISTRY.values(), key=lambda error: error.code)


# ---------------------------------------------------------------------------
# Common codes (domain 00)
# ---------------------------------------------------------------------------
# E00001-E00099: field validation. Mapped from DRF's built-in error codes, so
# plain serializer validation needs no extra wiring.
INVALID = define("E00001", "Invalid value.")
REQUIRED = define("E00002", "This field is required.")
NULL = define("E00003", "This field may not be null.")
BLANK = define("E00004", "This field may not be blank.")
INVALID_CHOICE = define("E00005", "Not a valid choice.")
MAX_LENGTH = define("E00006", "Value is too long.")
MIN_LENGTH = define("E00007", "Value is too short.")
MAX_VALUE = define("E00008", "Value is too large.")
MIN_VALUE = define("E00009", "Value is too small.")
UNIQUE = define("E00010", "Value must be unique.")
DOES_NOT_EXIST = define("E00011", "Referenced object does not exist.")
INCORRECT_TYPE = define("E00012", "Value has the wrong type.")
EMPTY = define("E00013", "This field may not be empty.")
TOO_MANY_DIGITS = define("E00014", "Number has too many digits.")

# E00100-E00199: request-level failures raised by DRF itself.
SERVER_ERROR = define("E00100", "A server error occurred.", status=500)
MALFORMED_REQUEST = define("E00101", "Malformed request.")
NOT_AUTHENTICATED = define("E00102", "Authentication credentials were not provided.", status=401)
AUTHENTICATION_FAILED = define("E00103", "Incorrect authentication credentials.", status=401)
PERMISSION_DENIED = define(
    "E00104", "You do not have permission to perform this action.", status=403
)
NOT_FOUND = define("E00105", "Not found.", status=404)
METHOD_NOT_ALLOWED = define("E00106", "Method not allowed.", status=405)
NOT_ACCEPTABLE = define("E00107", "Could not satisfy the request Accept header.", status=406)
CONFLICT = define("E00108", "The request conflicts with the current state.", status=409)
UNSUPPORTED_MEDIA_TYPE = define("E00109", "Unsupported media type in request.", status=415)
THROTTLED = define("E00110", "Request was throttled.", status=429)
REQUEST_TOO_LARGE = define("E00111", "Request is too large.", status=413)

# DRF's own error codes (ErrorDetail.code) -> registered code.
DRF_CODE_MAP: dict[str, ErrorCode] = {
    "invalid": INVALID,
    "required": REQUIRED,
    "null": NULL,
    "blank": BLANK,
    "invalid_choice": INVALID_CHOICE,
    "max_length": MAX_LENGTH,
    "min_length": MIN_LENGTH,
    "max_value": MAX_VALUE,
    "min_value": MIN_VALUE,
    "unique": UNIQUE,
    "does_not_exist": DOES_NOT_EXIST,
    "incorrect_type": INCORRECT_TYPE,
    "not_a_list": INCORRECT_TYPE,
    "not_a_dict": INCORRECT_TYPE,
    "empty": EMPTY,
    "max_digits": TOO_MANY_DIGITS,
    "max_decimal_places": TOO_MANY_DIGITS,
    "max_whole_digits": TOO_MANY_DIGITS,
    "error": SERVER_ERROR,
    "parse_error": MALFORMED_REQUEST,
    "not_authenticated": NOT_AUTHENTICATED,
    "authentication_failed": AUTHENTICATION_FAILED,
    "permission_denied": PERMISSION_DENIED,
    "not_found": NOT_FOUND,
    "method_not_allowed": METHOD_NOT_ALLOWED,
    "not_acceptable": NOT_ACCEPTABLE,
    "unsupported_media_type": UNSUPPORTED_MEDIA_TYPE,
    "throttled": THROTTLED,
}

# Last resort for an exception whose code is neither registered nor a DRF
# built-in: pick by status so the client still gets the right category. A
# status not listed here falls back by class (see resolve_error), so a client
# error is never reported with a server-error code.
STATUS_FALLBACK: dict[int, ErrorCode] = {
    400: INVALID,
    401: NOT_AUTHENTICATED,
    403: PERMISSION_DENIED,
    404: NOT_FOUND,
    405: METHOD_NOT_ALLOWED,
    406: NOT_ACCEPTABLE,
    409: CONFLICT,
    413: REQUEST_TOO_LARGE,
    415: UNSUPPORTED_MEDIA_TYPE,
    429: THROTTLED,
}


class BusinessError(exceptions.APIException):
    """A business-rule failure carrying a registered error code.

    Raise from views and services. The status comes from the error code.
    ``message`` overrides the default message, typically to include specifics;
    ``field`` attributes the error to one request field. Inside serializer
    validation use ``ErrorCode.validation_error()`` instead::

        raise BusinessError(errors.OTP_INVALID)
        raise BusinessError(errors.EMAIL_TAKEN, field="email")
    """

    def __init__(self, error: ErrorCode, message: str | None = None, *, field: str | None = None):
        self.error = error
        self.status_code = error.status
        if message is None:
            message = error.message
        super().__init__(detail={field: [message]} if field else message, code=error.code)


def resolve_error(code: str | None, status_code: int) -> ErrorCode:
    """Return the registered error for a DRF error-detail code.

    Tries, in order: a registered code, a DRF built-in code, the common code
    for the exact status, then the status class — ``E00001`` for any other
    4xx (422 …), ``E00100`` for everything else.
    """
    return (
        get_error(code)
        or DRF_CODE_MAP.get(code or "")
        or STATUS_FALLBACK.get(status_code)
        or (INVALID if 400 <= status_code < 500 else SERVER_ERROR)
    )


def error_items(exc: exceptions.APIException, *, field: str | None = None) -> list[dict]:
    """Flatten an APIException's detail into standard error items.

    ``field`` prefixes every field path, for errors raised while handling one
    element of a larger payload. Never empty: a detail with no messages (for
    example ``ValidationError({})``) still yields one item for its status, so
    ``errors`` always tells the client something.
    """
    items = list(_flatten(exc.detail, field, exc.status_code))
    if not items:
        error = resolve_error(None, exc.status_code)
        items = [
            {"code": error.code, "message": error.message, **({"field": field} if field else {})}
        ]
    if data := getattr(exc, "error_data", None):
        items[0]["data"] = data
    return items


def error_body(*errors: ErrorCode) -> dict:
    """Return a complete error body, ``meta`` included, for non-DRF responses."""
    return {
        "errors": [{"code": error.code, "message": error.message} for error in errors],
        "meta": build_response_meta(),
    }


def _flatten(detail, field: str | None, status_code: int) -> Iterator[dict]:
    if isinstance(detail, dict):
        for key, value in detail.items():
            yield from _flatten(value, _join(field, key), status_code)
    elif isinstance(detail, list):
        for index, value in enumerate(detail):
            # A list of messages belongs to the field itself; a list of
            # objects (many=True) is addressed element by element.
            child = _join(field, index) if isinstance(value, dict | list) else field
            yield from _flatten(value, child, status_code)
    else:
        error = resolve_error(getattr(detail, "code", None), status_code)
        item = {"code": error.code, "message": str(detail)}
        if field:
            item["field"] = field
        yield item


def _join(parent: str | None, key) -> str | None:
    """Build a field path: ``profile.bar_number``, ``documents[0]``."""
    if isinstance(key, int):
        return f"{parent or ''}[{key}]"
    # Errors on the whole object carry no field: DRF files them under
    # NON_FIELD_ERRORS_KEY, Django (a model's clean()) under "__all__".
    if key in (api_settings.NON_FIELD_ERRORS_KEY, NON_FIELD_ERRORS):
        return parent
    return f"{parent}.{key}" if parent else str(key)


def as_api_exception(exc: Exception) -> Exception:
    """Translate Django exceptions into their DRF equivalents.

    404 and 403 mirror DRF's own handler, done up front so the detail keeps
    its error code. Django's ``ValidationError`` goes further than DRF, which
    leaves it to become a 500: models that validate in ``save()`` (for example
    ``BaseExtendableModel``) raise it from any write path, and it is the
    client's input that is wrong. Its messages, field keys and codes are kept.
    """
    if isinstance(exc, Http404):
        return exceptions.NotFound(*exc.args)
    if isinstance(exc, DjangoPermissionDenied):
        return exceptions.PermissionDenied(*exc.args)
    if isinstance(exc, DjangoValidationError):
        return exceptions.ValidationError(detail=get_error_detail(exc))
    return exc


def api_exception_handler(exc, context):
    """Project exception handler: DRF's handling, standard error body.

    DRF's handler still decides status, headers (``WWW-Authenticate``,
    ``Retry-After``) and transaction rollback; only the body is replaced.
    Anything DRF does not handle is left to propagate as a 500.
    """
    # Imported here: rest_framework.views resolves the default permission
    # classes at import time, and those import their error codes from here.
    from rest_framework.views import exception_handler as drf_exception_handler

    exc = as_api_exception(exc)
    response = drf_exception_handler(exc, context)
    if response is None:
        return None

    response.data = {"errors": error_items(exc)}
    return response


# Django-level handlers, wired in config.urls. They cover what never reaches
# DRF's exception handler: an /api/ URL that matches no route, an exception
# Django turns into a 400 (SuspiciousOperation, RequestDataTooBig — reported as
# a 413 — BadRequest, MultiPartParserError) or a 403 (PermissionDenied from
# middleware or a plain Django view), and an unhandled exception (logged by
# Django before the handler runs). While DEBUG is on, Django shows its
# technical pages for 404, 500 and most 400s instead; the 403 handler and the
# multipart 400 still run.
API_PATH_PREFIX = "/api/"


def handler400(request, exception):
    """400 in the standard error shape under /api/, Django's page elsewhere.

    A body over Django's built-in ``DATA_UPLOAD_MAX_MEMORY_SIZE`` setting (left
    at Django's 2.5 MB default) is reported as a 413, not a 400: the request is
    well-formed, only too large, and a client should react differently (send
    less rather than fix its payload).
    """
    if request.path.startswith(API_PATH_PREFIX):
        if isinstance(exception, RequestDataTooBig):
            return JsonResponse(error_body(REQUEST_TOO_LARGE), status=413)
        return JsonResponse(error_body(MALFORMED_REQUEST), status=400)
    return defaults.bad_request(request, exception)


def handler403(request, exception):
    """403 in the standard error shape under /api/, Django's page elsewhere."""
    if request.path.startswith(API_PATH_PREFIX):
        return JsonResponse(error_body(PERMISSION_DENIED), status=403)
    return defaults.permission_denied(request, exception)


def handler404(request, exception):
    """404 in the standard error shape under /api/, Django's page elsewhere."""
    if request.path.startswith(API_PATH_PREFIX):
        return JsonResponse(error_body(NOT_FOUND), status=404)
    return defaults.page_not_found(request, exception)


def handler500(request):
    """500 in the standard error shape under /api/, Django's page elsewhere.

    The message is the generic one: exception details never reach the client.
    """
    if request.path.startswith(API_PATH_PREFIX):
        return JsonResponse(error_body(SERVER_ERROR), status=500)
    return defaults.server_error(request)
