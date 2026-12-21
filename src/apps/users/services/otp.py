"""Issue, cooldown and single-use verification of one-time codes (spec 0005).

The OTP is a credential, not input: it is never logged, never returned, and is
destroyed the moment it is used.
"""

import hashlib
import hmac
import logging
import secrets
import time
from datetime import datetime, timedelta

from django.conf import settings
from django.core.cache import cache
from django.utils import timezone

from apps.messaging.tasks import enqueue_sms

logger = logging.getLogger(__name__)

_DIGITS = "0123456789"


class Purpose:
    """What a code was issued for. Part of the cache key, so the two never mix."""

    REGISTER = "register"
    LOGIN = "login"
    PASSWORD_RESET = "password_reset"
    # A signatory confirming a physically signed filing (efiling SIG-05). Not
    # in CHOICES: the public OTP endpoint never issues it; apps.cases does.
    CASE_SIGN_CONFIRM = "case_sign_confirm"

    CHOICES = (REGISTER, LOGIN, PASSWORD_RESET)


MESSAGE_KEYS = {
    Purpose.REGISTER: "ACCOUNT_REGISTRATION_OTP_SMS",
    Purpose.LOGIN: "ACCOUNT_LOGIN_OTP_SMS",
    Purpose.PASSWORD_RESET: "ACCOUNT_PASSWORD_RESET_OTP_SMS",
    Purpose.CASE_SIGN_CONFIRM: "CASE_FILING_MOBILE_VERIFICATION_OTP_SMS",
}


class ResendTooSoonError(Exception):
    """A code was already sent inside the cooldown window."""

    def __init__(self, retry_after: int):
        self.retry_after = retry_after
        super().__init__(f"Resend allowed in {retry_after}s.")


# `scope` names what a code is for beyond its purpose (a case's signed copy,
# say), so a code issued for one thing cannot be used for another.
def _code_key(purpose: str, mobile_number: str, scope: str = "") -> str:
    return (
        f"otp:code:{purpose}:{scope}:{mobile_number}"
        if scope
        else (f"otp:code:{purpose}:{mobile_number}")
    )


# Not keyed by purpose: alternating register and login would otherwise give a
# number two windows. `_code_key` keeps it, so a register code stays useless
# for login.
def _cooldown_key(mobile_number: str) -> str:
    return f"otp:cooldown:{mobile_number}"


def _attempts_key(purpose: str, mobile_number: str, scope: str = "") -> str:
    return (
        f"otp:attempts:{purpose}:{scope}:{mobile_number}"
        if scope
        else (f"otp:attempts:{purpose}:{mobile_number}")
    )


def _digest(code: str) -> str:
    """Return the keyed digest of a code. The cache never holds the code itself."""
    return hmac.new(
        settings.SECRET_KEY.encode(),
        code.encode(),
        hashlib.sha256,
    ).hexdigest()


# Only registration and sign-in. The others stay random and sent: a signed
# copy's confirmation SMS carries the confirm link, which appears nowhere else.
FIXED_CODE_PURPOSES = (Purpose.REGISTER, Purpose.LOGIN)


def fixed_code_for(purpose: str) -> str:
    """Return `OTP_FIXED_CODE` if it is enabled and `purpose` may use it, else "".

    "" means a random code. Demo, audit and automation deployments only;
    startup refuses it elsewhere (`apps.users.services.checks`).
    """
    if not settings.OTP_FIXED_CODE_ENABLED or purpose not in FIXED_CODE_PURPOSES:
        return ""
    return settings.OTP_FIXED_CODE


def issue_otp(
    mobile_number: str,
    purpose: str,
    context: dict | None = None,
    *,
    scope: str = "",
    message_key: str | None = None,
) -> datetime:
    """Send a code and return when it expires, or raise `ResendTooSoonError` inside the cooldown.

    A code issued with a `scope` verifies only with the same `scope`. The
    cooldown is per number whatever the scope, so scopes never multiply SMS.
    `message_key` picks the SMS template; by default it follows the purpose
    (`MESSAGE_KEYS`). The template never changes how the code verifies.

    The presence of the cooldown key *is* the cooldown. `cache.add` writes only
    when the key is absent and reports whether it wrote, so the check and the
    claim are one atomic operation and two concurrent taps cannot both send.
    """

    cooldown = settings.OTP_RESEND_COOLDOWN_SECONDS
    key = _cooldown_key(mobile_number)
    retry_at = time.time() + cooldown

    if not cache.add(key, retry_at, timeout=cooldown):
        stored_retry_at = cache.get(key) or time.time()
        raise ResendTooSoonError(max(1, int(round(stored_retry_at - time.time()))))

    fixed = fixed_code_for(purpose)
    code = fixed or "".join(secrets.choice(_DIGITS) for _ in range(settings.OTP_LENGTH))
    expires_at = timezone.now() + timedelta(seconds=settings.OTP_TTL_SECONDS)
    cache.set(
        _code_key(purpose, mobile_number, scope),
        _digest(code),
        timeout=settings.OTP_TTL_SECONDS,
    )
    cache.delete(_attempts_key(purpose, mobile_number, scope))

    if fixed:
        # Nobody's phone gets the demo code; the people using it know it.
        logger.info("Fixed OTP issued for %s (%s); no SMS sent", mobile_number, purpose)
        return expires_at

    extra = {"message_key": message_key} if message_key else {}
    try:
        if context:
            _send_sms(mobile_number, code, purpose, context, **extra)
        else:
            _send_sms(mobile_number, code, purpose, **extra)
    except Exception:
        cache.delete(key)
        raise
    return expires_at


def verify_and_consume_otp(mobile_number: str, otp: str, purpose: str, *, scope: str = "") -> bool:
    """Return True if `otp` is the outstanding code, destroying it in the process.

    Verification without invalidation permits replay, so the two are one step.
    `OTP_MAX_ATTEMPTS` wrong guesses also destroy the code.
    """
    if not (mobile_number and otp):
        return False

    key = _code_key(purpose, mobile_number, scope)
    stored = cache.get(key)
    if not stored:
        return False

    if not hmac.compare_digest(stored, _digest(str(otp))):
        _record_failed_attempt(mobile_number, purpose, scope)
        return False

    # The delete reports whether this caller was the one that removed the key,
    # so a code submitted twice concurrently succeeds at most once.
    return bool(cache.delete(key))


def revoke_otp(mobile_number: str, purpose: str, *, scope: str = "") -> None:
    """Destroy any outstanding code for `mobile_number`, `purpose` and `scope`.

    For when what the code would confirm has changed, so a code sent before
    the change cannot confirm what came after it. The resend cooldown stays.
    """
    if mobile_number:
        cache.delete_many(
            [
                _code_key(purpose, mobile_number, scope),
                _attempts_key(purpose, mobile_number, scope),
            ]
        )


def _record_failed_attempt(mobile_number: str, purpose: str, scope: str = "") -> None:
    """Count a wrong guess atomically, destroying the code at the limit."""
    key = _attempts_key(purpose, mobile_number, scope)
    cache.add(key, 0, timeout=settings.OTP_TTL_SECONDS)
    try:
        failures = cache.incr(key)
    except ValueError:
        # The counter expired between the add and the incr, and the code with it.
        return

    if failures >= settings.OTP_MAX_ATTEMPTS:
        cache.delete_many([_code_key(purpose, mobile_number, scope), key])


def _send_sms(
    mobile_number: str,
    code: str,
    purpose: str,
    context: dict | None = None,
    *,
    message_key: str | None = None,
) -> None:
    """Hand the code to the messaging app for delivery.

    `enqueue_sms` writes a MessageLog row and hands the work to a Dramatiq
    worker, so a slow SMS gateway cannot hold the request open. The code itself
    is never logged here — the rendered message is the messaging app's record.
    """
    enqueue_sms(
        message_key=message_key or MESSAGE_KEYS[purpose],
        recipient={"phone_number": mobile_number},
        context={**(context or {}), "otp": code},
    )
    logger.info("OTP queued for %s (%s)", mobile_number, purpose)
