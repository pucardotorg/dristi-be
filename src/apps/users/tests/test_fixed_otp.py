"""OTP_FIXED_CODE_ENABLED and OTP_FIXED_CODE: a fixed one-time code for demos and automation."""

import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

from django.conf import settings
from django.core.cache import cache
from django.test import SimpleTestCase, override_settings
from django.urls import reverse
from rest_framework import status

from apps.users.models import RegistrationStatus, Role, User
from apps.users.services.checks import check_fixed_otp_code
from apps.users.services.otp import (
    Purpose,
    ResendTooSoonError,
    issue_otp,
    verify_and_consume_otp,
)

from .base import MOBILE, PASSWORD, OTPTestCase

FIXED = "123456"
SRC_ROOT = Path(__file__).resolve().parents[3]

fixed_code = override_settings(OTP_FIXED_CODE_ENABLED=True, OTP_FIXED_CODE=FIXED)


class RandomCodeTests(OTPTestCase):
    """With the setting empty nothing changes."""

    def test_codes_are_random_and_sent(self):
        with patch("apps.users.services.otp._send_sms") as send:
            issue_otp(MOBILE, Purpose.LOGIN)
        send.assert_called_once()
        self.assertFalse(verify_and_consume_otp(MOBILE, FIXED, Purpose.LOGIN))

    @override_settings(OTP_FIXED_CODE=FIXED)
    def test_a_code_without_the_flag_is_ignored(self):
        with patch("apps.users.services.otp._send_sms") as send:
            issue_otp(MOBILE, Purpose.LOGIN)
        send.assert_called_once()
        self.assertFalse(verify_and_consume_otp(MOBILE, FIXED, Purpose.LOGIN))


@fixed_code
class FixedCodeTests(OTPTestCase):
    """The fixed code replaces the random one and no SMS goes out."""

    def issue(self, purpose=Purpose.LOGIN):
        with patch("apps.users.services.otp._send_sms") as send:
            issue_otp(MOBILE, purpose)
        return send

    def test_the_fixed_code_verifies_and_no_sms_is_sent(self):
        self.issue().assert_not_called()
        self.assertTrue(verify_and_consume_otp(MOBILE, FIXED, Purpose.LOGIN))

    def test_it_is_single_use(self):
        self.issue()
        self.assertTrue(verify_and_consume_otp(MOBILE, FIXED, Purpose.LOGIN))
        self.assertFalse(verify_and_consume_otp(MOBILE, FIXED, Purpose.LOGIN))

    def test_it_must_be_requested_first(self):
        self.assertFalse(verify_and_consume_otp(MOBILE, FIXED, Purpose.LOGIN))

    def test_it_expires(self):
        self.issue()
        cache.delete(f"otp:code:{Purpose.LOGIN}:{MOBILE}")  # what the TTL does
        self.assertFalse(verify_and_consume_otp(MOBILE, FIXED, Purpose.LOGIN))

    def test_the_attempt_limit_still_destroys_it(self):
        self.issue()
        for _ in range(settings.OTP_MAX_ATTEMPTS):
            self.assertFalse(verify_and_consume_otp(MOBILE, "000000", Purpose.LOGIN))
        self.assertFalse(verify_and_consume_otp(MOBILE, FIXED, Purpose.LOGIN))

    def test_the_cooldown_still_applies(self):
        self.issue()
        with self.assertRaises(ResendTooSoonError):
            self.issue(Purpose.REGISTER)

    def test_a_purpose_left_out_stays_random_and_sent(self):
        send = self.issue(Purpose.PASSWORD_RESET)
        send.assert_called_once()
        self.assertNotEqual(send.call_args[0][1], FIXED)
        self.assertFalse(verify_and_consume_otp(MOBILE, FIXED, Purpose.PASSWORD_RESET))

    def test_a_paper_signature_confirmation_still_sends_its_link(self):
        """Its SMS carries the confirm link, which appears nowhere else."""
        send = self.issue(Purpose.CASE_SIGN_CONFIRM)
        send.assert_called_once()
        self.assertFalse(verify_and_consume_otp(MOBILE, FIXED, Purpose.CASE_SIGN_CONFIRM))


@fixed_code
class FixedCodeApiTests(OTPTestCase):
    """The fixed code registers and signs in through the API, and is never returned."""

    def request(self, purpose):
        with patch("apps.users.services.otp._send_sms") as send:
            response = self.client.post(
                reverse("otp-request"),
                {"mobile_number": MOBILE, "purpose": purpose},
                format="json",
            )
        self.assertEqual(response.status_code, status.HTTP_202_ACCEPTED)
        self.assertNotIn(FIXED, response.content.decode())
        send.assert_not_called()

    def test_it_registers(self):
        self.request(Purpose.REGISTER)
        response = self.client.post(
            reverse("user-create"), {"mobile_number": MOBILE, "otp": FIXED}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertNotIn(FIXED, response.content.decode())

    def test_it_signs_in(self):
        User.objects.create_user(
            mobile_number=MOBILE,
            password=PASSWORD,
            name="Asha Menon",
            role=Role.LITIGANT,
            registration_status=RegistrationStatus.COMPLETE,
            terms_version_accepted=settings.CURRENT_TERMS_VERSION,
        )
        self.request(Purpose.LOGIN)
        response = self.client.post(
            reverse("session"), {"mobile_number": MOBILE, "otp": FIXED}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)


class FixedCodeCheckTests(SimpleTestCase):
    """Startup validates the code and refuses it off the allowed deployments."""

    def ids(self):
        return [message.id for message in check_fixed_otp_code(None)]

    def test_off_is_silent(self):
        self.assertEqual(self.ids(), [])

    @override_settings(OTP_FIXED_CODE="bad")
    def test_a_code_without_the_flag_is_not_checked(self):
        self.assertEqual(self.ids(), [])

    @override_settings(OTP_FIXED_CODE_ENABLED=True, OTP_FIXED_CODE="")
    def test_enabled_needs_a_code(self):
        self.assertIn("users.E002", self.ids())

    @fixed_code
    def test_an_allowed_deployment_only_warns(self):
        for env in ("local", "test", "demo", "staging", " Demo "):
            with self.subTest(env=env), override_settings(DEPLOYMENT_ENV=env):
                self.assertEqual(self.ids(), ["users.W001"])

    @fixed_code
    def test_any_other_deployment_is_refused(self):
        for env in ("production", "prod", "prd", "production-kerala", "uat", ""):
            with self.subTest(env=env), override_settings(DEPLOYMENT_ENV=env):
                self.assertIn("users.E004", self.ids())

    def test_must_be_otp_length_digits(self):
        for code in ("12345", "1234567", "12a456", "１２３４５６", " 12345"):
            with (
                self.subTest(code=code),
                override_settings(OTP_FIXED_CODE_ENABLED=True, OTP_FIXED_CODE=code),
            ):
                self.assertIn("users.E002", self.ids())


def load_production(**env) -> subprocess.CompletedProcess:
    """Import ``config.settings.production`` in a fresh interpreter with ``env``."""
    environ = {**os.environ, "SECRET_KEY": "test", "ALLOWED_HOSTS": "example.com", **env}
    for name in ("DJANGO_SETTINGS_MODULE", "DEPLOYMENT_ENV", "OTP_FIXED_CODE_ENABLED"):
        if name not in env:
            environ.pop(name, None)
    return subprocess.run(
        [sys.executable, "-c", "import config.settings.production"],
        cwd=SRC_ROOT,
        env=environ,
        capture_output=True,
        text=True,
        timeout=60,
    )


class ProductionSettingsTests(SimpleTestCase):
    """The production settings load a fixed code only on the allowed deployments."""

    def test_refused_off_the_allow_list(self):
        for env in (
            {},
            {"DEPLOYMENT_ENV": ""},
            {"DEPLOYMENT_ENV": "Production"},
            {"DEPLOYMENT_ENV": "prod"},
            {"DEPLOYMENT_ENV": "production-kerala"},
        ):
            with self.subTest(env=env):
                result = load_production(OTP_FIXED_CODE_ENABLED="True", OTP_FIXED_CODE=FIXED, **env)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("OTP_FIXED_CODE_ENABLED is only allowed", result.stderr)

    def test_allowed_on_a_demo_deployment(self):
        result = load_production(
            OTP_FIXED_CODE_ENABLED="True", OTP_FIXED_CODE=FIXED, DEPLOYMENT_ENV="demo"
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_production_without_it_loads(self):
        self.assertEqual(load_production().returncode, 0)

    def test_a_code_with_the_flag_off_loads_in_production(self):
        result = load_production(OTP_FIXED_CODE_ENABLED="False", OTP_FIXED_CODE=FIXED)
        self.assertEqual(result.returncode, 0, result.stderr)


class AdminBannerTests(OTPTestCase):
    """A red badge in the admin header while the fixed code is on."""

    def test_the_badge_is_added_to_the_header(self):
        from django.contrib.admin import AdminSite

        from config.urls import mark_fixed_otp

        site = AdminSite()
        mark_fixed_otp(site)

        self.assertIn("OTP FIXED CODE ENABLED", str(site.site_header))
        self.assertIn("Django administration", str(site.site_header))

    def test_no_badge_when_off(self):
        self.client.force_login(User.objects.create_superuser(mobile_number="+919811111111"))

        response = self.client.get(reverse("admin:index"))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertNotContains(response, "OTP FIXED CODE ENABLED")
