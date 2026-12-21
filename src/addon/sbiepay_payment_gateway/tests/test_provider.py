"""Provider-level config/key error handling (spec 0043 #8, #14, #17).

These guard the review findings that a missing/unreadable key or invalid config
must surface as the spec's coded errors, not as an unknown 503 on initiate or a
stack trace on every poll.
"""

from unittest import mock

import pytest
import requests
from django.test import SimpleTestCase, override_settings

from addon.sbiepay_payment_gateway import config as sbi_config
from addon.sbiepay_payment_gateway import constants
from addon.sbiepay_payment_gateway.provider import SBIePayPaymentProvider
from apps.payments.providers.base import ProviderPermanentError, ProviderTransientError

from .base import VALID_SETTINGS, make_line, make_request, write_key_file


class InitiateConfigTests(SimpleTestCase):
    def tearDown(self):
        sbi_config.reset_config_cache()

    def _initiate(self, **overrides):
        with override_settings(**{**VALID_SETTINGS, **overrides}):
            sbi_config.reset_config_cache()
            return SBIePayPaymentProvider().initiate(make_request([make_line("775.00")]))

    def test_valid_config_initiates(self):
        built = self._initiate()
        assert constants.FIELD_ENCRYPT_TRANS in built.action.form_fields

    def test_missing_key_is_permanent_invalid_configuration(self):
        with self.assertRaises(ProviderPermanentError) as caught:
            self._initiate(SBIEPAY_KEY_PATH="")
        assert caught.exception.code == constants.SBIEPAY_INVALID_CONFIGURATION

    def test_unreadable_key_is_permanent_invalid_configuration(self):
        # Set but decodes to the wrong AES length: validate() passes, load fails.
        short_key = write_key_file("short")
        with self.assertRaises(ProviderPermanentError) as caught:
            self._initiate(SBIEPAY_KEY_PATH=short_key)
        assert caught.exception.code == constants.SBIEPAY_INVALID_CONFIGURATION

    def test_invalid_url_is_permanent_invalid_configuration(self):
        with self.assertRaises(ProviderPermanentError) as caught:
            self._initiate(SBIEPAY_RETURN_URL="https://example.com/wrong")
        assert caught.exception.code == constants.SBIEPAY_INVALID_CONFIGURATION


class FetchStatusKeyErrorTests(SimpleTestCase):
    def tearDown(self):
        sbi_config.reset_config_cache()

    def test_key_error_during_verify_is_transient(self):
        # A non-record body forces the decrypt fallback, where an unreadable key
        # must raise ProviderTransientError (poller keeps the payment alive), not
        # a bare SBIePayKeyError/stack trace.
        short_key = write_key_file("short")
        response = mock.Mock(spec=requests.Response)
        response.text = "unparseable-body-not-a-record"
        response.status_code = 200
        response.ok = True
        with override_settings(**{**VALID_SETTINGS, "SBIEPAY_KEY_PATH": short_key}):
            sbi_config.reset_config_cache()
            with mock.patch.object(requests, "post", return_value=response):
                with pytest.raises(ProviderTransientError) as caught:
                    SBIePayPaymentProvider().fetch_status(provider_payment_id="DR" + "0" * 32)
        assert caught.value.code == constants.SBIEPAY_VERIFY_UNAVAILABLE
