"""OTP issue, consumption and delivery (spec 0005 sections 4.1.3 and 5.1)."""

from datetime import timedelta
from unittest.mock import patch

from django.core.cache import cache
from django.test import override_settings
from django.utils import timezone

from apps.messaging.models import MessageLog, MessageTemplate
from apps.users.services.otp import (
    MESSAGE_KEYS,
    Purpose,
    ResendTooSoonError,
    issue_otp,
    revoke_otp,
    verify_and_consume_otp,
)

from .base import MOBILE, OTPTestCase


class OTPConsumptionTests(OTPTestCase):
    """The code is single-use."""

    def test_code_cannot_be_replayed(self):
        """A verified code is destroyed, so the second attempt fails."""
        with patch("apps.users.services.otp._send_sms") as send:
            issue_otp(MOBILE, Purpose.REGISTER)
        code = send.call_args[0][1]

        self.assertTrue(verify_and_consume_otp(MOBILE, code, Purpose.REGISTER))
        self.assertFalse(verify_and_consume_otp(MOBILE, code, Purpose.REGISTER))

    def test_purposes_do_not_share_codes(self):
        """A register code does not authorise a login."""
        with patch("apps.users.services.otp._send_sms") as send:
            issue_otp(MOBILE, Purpose.REGISTER)
        code = send.call_args[0][1]

        self.assertFalse(verify_and_consume_otp(MOBILE, code, Purpose.LOGIN))

    def test_a_revoked_code_is_refused(self):
        """Revoking destroys only that purpose's code."""
        with patch("apps.users.services.otp._send_sms") as send:
            issue_otp(MOBILE, Purpose.CASE_SIGN_CONFIRM)
        code = send.call_args[0][1]
        cache.set(f"otp:code:{Purpose.LOGIN}:{MOBILE}", "kept")

        revoke_otp(MOBILE, Purpose.CASE_SIGN_CONFIRM)

        self.assertFalse(verify_and_consume_otp(MOBILE, code, Purpose.CASE_SIGN_CONFIRM))
        self.assertEqual(cache.get(f"otp:code:{Purpose.LOGIN}:{MOBILE}"), "kept")
        self.assertIsNone(revoke_otp("", Purpose.CASE_SIGN_CONFIRM))


class OTPScopeTests(OTPTestCase):
    """A code issued for one scope verifies only for that scope."""

    def test_a_scoped_code_verifies_only_in_its_scope(self):
        with patch("apps.users.services.otp._send_sms") as send:
            issue_otp(MOBILE, Purpose.CASE_SIGN_CONFIRM, scope="case-a")
        code = send.call_args[0][1]

        self.assertFalse(verify_and_consume_otp(MOBILE, code, Purpose.CASE_SIGN_CONFIRM))
        self.assertFalse(
            verify_and_consume_otp(MOBILE, code, Purpose.CASE_SIGN_CONFIRM, scope="case-b")
        )
        self.assertTrue(
            verify_and_consume_otp(MOBILE, code, Purpose.CASE_SIGN_CONFIRM, scope="case-a")
        )

    def test_revoking_one_scope_keeps_another(self):
        cache.set(f"otp:code:{Purpose.CASE_SIGN_CONFIRM}:case-b:{MOBILE}", "kept")
        with patch("apps.users.services.otp._send_sms") as send:
            issue_otp(MOBILE, Purpose.CASE_SIGN_CONFIRM, scope="case-a")
        code = send.call_args[0][1]

        revoke_otp(MOBILE, Purpose.CASE_SIGN_CONFIRM, scope="case-a")

        self.assertFalse(
            verify_and_consume_otp(MOBILE, code, Purpose.CASE_SIGN_CONFIRM, scope="case-a")
        )
        self.assertEqual(cache.get(f"otp:code:{Purpose.CASE_SIGN_CONFIRM}:case-b:{MOBILE}"), "kept")


@override_settings(OTP_MAX_ATTEMPTS=3)
class OTPAttemptLimitTests(OTPTestCase):
    """Wrong guesses destroy the code before it can be brute-forced."""

    def issue(self):
        """Issue a login code and return it."""
        with patch("apps.users.services.otp._send_sms") as send:
            issue_otp(MOBILE, Purpose.LOGIN)
        return send.call_args[0][1]

    def guess_wrong(self, times):
        """Submit a code that can never match."""
        for _ in range(times):
            self.assertFalse(verify_and_consume_otp(MOBILE, "wrong", Purpose.LOGIN))

    def test_code_is_destroyed_at_the_limit(self):
        """At the limit, even the right code is refused."""
        code = self.issue()
        self.guess_wrong(3)
        self.assertFalse(verify_and_consume_otp(MOBILE, code, Purpose.LOGIN))

    def test_a_new_code_gets_a_fresh_allowance(self):
        """Issuing again resets the count, so guesses below the limit leave the code usable."""
        self.issue()
        self.guess_wrong(2)
        cache.delete(f"otp:cooldown:{MOBILE}")

        code = self.issue()
        self.guess_wrong(2)
        self.assertTrue(verify_and_consume_otp(MOBILE, code, Purpose.LOGIN))


class OTPCooldownTests(OTPTestCase):
    """The cooldown spaces out messages that were actually sent."""

    def test_a_failed_send_does_not_start_the_cooldown(self):
        """A send that raises leaves the user free to retry at once.

        The cooldown is claimed before the send so two concurrent taps cannot
        both dispatch. If the send then fails — the queue's database being
        down, say — holding the claim would strand the user for the full
        window having received nothing.
        """
        with patch(
            "apps.users.services.otp._send_sms",
            side_effect=RuntimeError("queue unavailable"),
        ):
            with self.assertRaises(RuntimeError):
                issue_otp(MOBILE, Purpose.REGISTER)

        # The retry succeeds rather than raising ResendTooSoonError.
        with patch("apps.users.services.otp._send_sms") as send:
            issue_otp(MOBILE, Purpose.REGISTER)
        send.assert_called_once()

    def test_alternating_purpose_does_not_bypass_the_cooldown(self):
        """The window belongs to the number, not to the reason for the code."""
        with patch("apps.users.services.otp._send_sms"):
            issue_otp(MOBILE, Purpose.REGISTER)

        with patch("apps.users.services.otp._send_sms") as send:
            with self.assertRaises(ResendTooSoonError):
                issue_otp(MOBILE, Purpose.LOGIN)
        send.assert_not_called()

    def test_a_successful_send_does_start_the_cooldown(self):
        """The failure path must not have disarmed the cooldown generally."""
        with patch("apps.users.services.otp._send_sms"):
            issue_otp(MOBILE, Purpose.REGISTER)

        with patch("apps.users.services.otp._send_sms") as send:
            with self.assertRaises(ResendTooSoonError):
                issue_otp(MOBILE, Purpose.REGISTER)
        send.assert_not_called()


class OTPDeliveryTests(OTPTestCase):
    """Delivery goes through the messaging app, not a local stub.

    These are the only OTP tests that do not patch _send_sms, so they are what
    catches a missing or renamed message template.
    """

    def test_register_code_is_queued_with_the_registration_template(self):
        """A register-purpose code queues an SMS against its own template."""
        issue_otp(MOBILE, Purpose.REGISTER)

        log = MessageLog.objects.get()
        self.assertEqual(log.message_key, "ACCOUNT_REGISTRATION_OTP_SMS")
        self.assertEqual(log.message_type, "sms")
        self.assertEqual(log.recipient, {"phone_number": MOBILE})
        self.assertEqual(log.status, MessageLog.Status.PENDING.value)

    def test_login_code_is_queued_with_the_login_template(self):
        """A login-purpose code uses the template the messaging app ships."""
        issue_otp(MOBILE, Purpose.LOGIN)

        self.assertEqual(MessageLog.objects.get().message_key, "ACCOUNT_LOGIN_OTP_SMS")

    def test_the_code_reaches_the_message_context(self):
        """The context carries the code the cache will verify against."""
        issue_otp(MOBILE, Purpose.REGISTER)

        code = MessageLog.objects.get().context["otp"]
        self.assertTrue(verify_and_consume_otp(MOBILE, code, Purpose.REGISTER))

    def test_every_purpose_has_a_template(self):
        """No purpose can be added without a template to send it with."""
        for purpose in Purpose.CHOICES:
            self.assertIn(purpose, MESSAGE_KEYS)
            self.assertTrue(
                MessageTemplate.objects.filter(
                    message_key=MESSAGE_KEYS[purpose], message_type="sms"
                ).exists(),
                f"No SMS template seeded for purpose {purpose!r}.",
            )


class TemplateAndExpiryTests(OTPTestCase):
    """``issue_otp`` can send another template for the same purpose, and says when it expires."""

    def test_a_message_key_overrides_the_purposes_template(self):
        with patch("apps.users.services.otp.enqueue_sms") as enqueue:
            issue_otp(MOBILE, Purpose.LOGIN, message_key="ACCOUNT_REGISTRATION_OTP_SMS")
        self.assertEqual(enqueue.call_args.kwargs["message_key"], "ACCOUNT_REGISTRATION_OTP_SMS")

    def test_without_a_message_key_the_purpose_decides(self):
        with patch("apps.users.services.otp.enqueue_sms") as enqueue:
            issue_otp(MOBILE, Purpose.LOGIN)
        self.assertEqual(enqueue.call_args.kwargs["message_key"], MESSAGE_KEYS[Purpose.LOGIN])

    @override_settings(OTP_TTL_SECONDS=120)
    def test_returns_when_the_code_expires(self):
        before = timezone.now()
        with patch("apps.users.services.otp._send_sms"):
            expires_at = issue_otp(MOBILE, Purpose.LOGIN)
        self.assertGreaterEqual(expires_at, before + timedelta(seconds=120))
        self.assertLessEqual(expires_at, timezone.now() + timedelta(seconds=120))
