"""System-check tests (spec 0043 #11.3, #17)."""

from django.test import SimpleTestCase, override_settings

from addon.sbiepay_payment_gateway import config
from addon.sbiepay_payment_gateway.checks import check_sbiepay_configuration

from .base import VALID_SETTINGS, write_key_file


def ids(messages):
    return {message.id for message in messages}


class ChecksTests(SimpleTestCase):
    def tearDown(self):
        config.reset_config_cache()

    def run_checks(self, **overrides):
        with override_settings(**{**VALID_SETTINGS, **overrides}):
            config.reset_config_cache()
            return check_sbiepay_configuration(None)

    def test_silent_when_not_registered(self):
        with override_settings(
            PAYMENT_PROVIDERS={"mock": "apps.payments.providers.mock.MockPaymentProvider"}
        ):
            config.reset_config_cache()
            assert check_sbiepay_configuration(None) == []

    def test_valid_configuration_passes(self):
        assert self.run_checks() == []

    def test_missing_merchant_id_is_error(self):
        assert "sbiepay_payment_gateway.E002" in ids(self.run_checks(SBIEPAY_MERCHANT_ID=""))

    def test_missing_key_is_error(self):
        messages = self.run_checks(SBIEPAY_KEY_PATH="")
        assert any(m.id.startswith("sbiepay_payment_gateway.E") for m in messages)

    def test_bad_key_file_is_error(self):
        bad = write_key_file("short")
        assert "sbiepay_payment_gateway.E003" in ids(self.run_checks(SBIEPAY_KEY_PATH=bad))

    def test_bad_return_url_is_error(self):
        assert "sbiepay_payment_gateway.E004" in ids(
            self.run_checks(SBIEPAY_RETURN_URL="https://x/wrong")
        )

    def test_short_pending_horizon_is_error(self):
        assert "sbiepay_payment_gateway.E006" in ids(self.run_checks(SBIEPAY_PENDING_HORIZON=5))

    def test_multi_account_without_coverage_warns(self):
        messages = self.run_checks(
            SBIEPAY_MULTI_ACCOUNT_ENABLED=True, SBIEPAY_ACCOUNT_MAP={"COURT_FEE": "ACCT"}
        )
        assert "sbiepay_payment_gateway.W001" in ids(messages)

    def test_production_rejects_disabled_ssl(self):
        messages = self.run_checks(
            SETTINGS_MODULE="config.settings.production", SBIEPAY_VERIFY_SSL=False
        )
        assert "sbiepay_payment_gateway.E008" in ids(messages)

    def test_production_rejects_uat_host(self):
        uat = "https://test.epay.sbiuat.bank.in/secure/AggregatorHostedListener"
        messages = self.run_checks(
            SETTINGS_MODULE="config.settings.production", SBIEPAY_PAYMENT_URL=uat
        )
        assert "sbiepay_payment_gateway.E009" in ids(messages)
