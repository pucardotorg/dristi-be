"""Configuration loading and validation tests (spec 0043 #11, #17)."""

import base64
from datetime import timedelta

import pytest
from django.test import SimpleTestCase, override_settings

from addon.sbiepay_payment_gateway import config
from addon.sbiepay_payment_gateway.config import (
    SBIePayKeyError,
    load_key,
    resolve_config,
)

from .base import KEY_FILE, TEST_KEY_TEXT, make_config, write_key_file


class ResolveConfigTests(SimpleTestCase):
    def tearDown(self):
        config.reset_config_cache()

    @override_settings(
        SBIEPAY_MERCHANT_ID="1000020",
        SBIEPAY_KEY_PATH="/tmp/x.key",
        SBIEPAY_PAYMENT_URL="https://x/secure/AggregatorHostedListener",
        SBIEPAY_VERIFY_URL="https://x/payagg/statusQuery/getStatusQuery",
        SBIEPAY_RETURN_URL="https://x/api/v1/payments/providers/sbiepay/_callback",
    )
    def test_defaults(self):
        cfg = resolve_config()
        assert cfg.merchant_id == "1000020"
        assert cfg.paymode == "NB"
        assert cfg.order_prefix == "DR"
        assert cfg.multi_account_enabled is False
        assert cfg.pending_horizon == timedelta(days=8)
        assert cfg.not_found_grace == timedelta(hours=2)
        assert cfg.enabled is True

    def test_repr_hides_key_material(self):
        cfg = make_config()
        assert "key_path" not in repr(cfg)
        assert KEY_FILE not in repr(cfg)


class ValidateTests(SimpleTestCase):
    def _problems(self, **overrides):
        return {name for name, _ in make_config(**overrides).validate()}

    def test_valid_config_has_no_problems(self):
        assert make_config().validate() == []

    def test_missing_required(self):
        assert "SBIEPAY_MERCHANT_ID" in self._problems(merchant_id="")
        assert "SBIEPAY_KEY_PATH" in self._problems(key_path="")
        assert "SBIEPAY_PAYMENT_URL" in self._problems(payment_url="")

    def test_merchant_id_with_space(self):
        assert "SBIEPAY_MERCHANT_ID" in self._problems(merchant_id="100 020")

    def test_non_https_url(self):
        assert "SBIEPAY_PAYMENT_URL" in self._problems(payment_url="http://x/y")

    def test_return_url_must_end_with_callback_path(self):
        assert "SBIEPAY_RETURN_URL" in self._problems(return_url="https://x/elsewhere")

    def test_return_url_length(self):
        long_url = "https://x/" + "a" * 200 + "/api/v1/payments/providers/sbiepay/_callback"
        assert "SBIEPAY_RETURN_URL" in self._problems(return_url=long_url)

    def test_push_url_must_end_with_push_path(self):
        assert "SBIEPAY_PUSH_URL" in self._problems(push_url="https://x/wrong")

    def test_bad_order_prefix(self):
        assert "SBIEPAY_ORDER_PREFIX" in self._problems(order_prefix="TOOLONG")
        assert "SBIEPAY_ORDER_PREFIX" in self._problems(order_prefix="D!")

    def test_pending_horizon_minimum(self):
        assert "SBIEPAY_PENDING_HORIZON" in self._problems(pending_horizon=timedelta(days=6))

    def test_bad_key_format(self):
        assert "SBIEPAY_KEY_FORMAT" in self._problems(key_format="rot13")

    def test_multi_account_requires_map(self):
        assert "SBIEPAY_ACCOUNT_MAP" in self._problems(multi_account_enabled=True, account_map={})

    def test_multi_account_identifier_cleanliness(self):
        assert "SBIEPAY_ACCOUNT_MAP" in self._problems(
            multi_account_enabled=True, account_map={"COURT_FEE": "bad|id"}
        )


class LoadKeyTests(SimpleTestCase):
    def tearDown(self):
        load_key.cache_clear()

    def test_text_format_uses_utf8_bytes(self):
        key = load_key(KEY_FILE, "text")
        assert key == TEST_KEY_TEXT.encode("utf-8")
        assert len(key) in (16, 24, 32)

    def test_base64_format(self):
        raw = b"0123456789abcdef"  # 16 bytes -> AES-128
        path = write_key_file(base64.b64encode(raw).decode())
        assert load_key(path, "base64") == raw

    def test_missing_path_raises(self):
        with pytest.raises(SBIePayKeyError):
            load_key("", "text")

    def test_unreadable_path_raises(self):
        with pytest.raises(SBIePayKeyError):
            load_key("/nonexistent/key.file", "text")

    def test_wrong_length_raises(self):
        path = write_key_file("tooshort")  # 8 bytes
        with pytest.raises(SBIePayKeyError):
            load_key(path, "text")

    def test_bad_base64_raises(self):
        path = write_key_file("not base64 !!")
        with pytest.raises(SBIePayKeyError):
            load_key(path, "base64")


class IsActiveProviderTests(SimpleTestCase):
    def tearDown(self):
        config.reset_config_cache()

    @override_settings(
        PAYMENT_PROVIDERS={"mock": "apps.payments.providers.mock.MockPaymentProvider"}
    )
    def test_not_active_when_unregistered(self):
        assert config.is_active_provider() is False

    @override_settings(
        PAYMENT_PROVIDERS={
            "sbiepay": "addon.sbiepay_payment_gateway.provider.SBIePayPaymentProvider"
        }
    )
    def test_active_when_registered(self):
        assert config.is_active_provider() is True
