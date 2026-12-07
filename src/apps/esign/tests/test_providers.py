"""Provider contract, registry and mock-provider tests (spec 0015 #3)."""

import base64
import uuid
from datetime import timedelta

from django.test import SimpleTestCase, override_settings
from django.utils import timezone

from apps.esign.exceptions import ESignCallbackMalformed, ESignProviderNotConfigured
from apps.esign.models import ESignTransaction
from apps.esign.providers import get_provider, reset_provider_cache
from apps.esign.providers.base import ESignProvider
from apps.esign.providers.mock import MockESignProvider


class NotAProvider:
    """Deliberately not an :class:`ESignProvider`."""


class NamelessProvider(ESignProvider):
    """A provider that forgot to declare a name."""

    name = ""

    def build_initiation(self, transaction, document_hash):
        """Unused."""

    def parse_response(self, payload):
        """Unused."""

    def verify_response(self, payload):
        """Unused."""


class RegistryTests(SimpleTestCase):
    """``ESIGN_PROVIDER`` resolution."""

    def setUp(self):
        """Start from a cold cache so each setting is really resolved."""
        reset_provider_cache()
        self.addCleanup(reset_provider_cache)

    def test_default_is_the_mock_provider(self):
        """Local and CI need no ESP credentials."""
        self.assertIsInstance(get_provider(), MockESignProvider)

    def test_provider_is_cached(self):
        """The dotted path is resolved once."""
        self.assertIs(get_provider(), get_provider())

    @override_settings(ESIGN_PROVIDER="")
    def test_unset_provider_is_rejected(self):
        """An unset provider is a configuration error, not a silent no-op."""
        with self.assertRaises(ESignProviderNotConfigured):
            get_provider()

    @override_settings(ESIGN_PROVIDER="apps.esign.providers.nope.Missing")
    def test_unimportable_provider_is_rejected(self):
        """An unimportable path is reported as a configuration error."""
        with self.assertRaises(ESignProviderNotConfigured):
            get_provider()

    @override_settings(ESIGN_PROVIDER="apps.esign.tests.test_providers.NotAProvider")
    def test_non_provider_class_is_rejected(self):
        """Only ESignProvider subclasses may be configured."""
        with self.assertRaises(ESignProviderNotConfigured):
            get_provider()

    @override_settings(ESIGN_PROVIDER="apps.esign.tests.test_providers.NamelessProvider")
    def test_provider_without_a_name_is_rejected(self):
        """The name is persisted on every transaction, so it is required."""
        with self.assertRaises(ESignProviderNotConfigured):
            get_provider()


class CallbackProviderResolutionTests(SimpleTestCase):
    """A broken registration must not break the anonymous callback (spec 0038 #4.5)."""

    def setUp(self):
        reset_provider_cache()
        self.addCleanup(reset_provider_cache)

    @override_settings(
        ESIGN_PROVIDERS={
            "mock": "apps.esign.providers.mock.MockESignProvider",
            "dsc": "addon.dsc_esign.provider.Missing",  # broken on purpose
        },
        ESIGN_DEFAULT_PROVIDER="mock",
    )
    def test_broken_entry_is_skipped_not_fatal(self):
        """The single healthy CALLBACK provider is returned; the bad one is skipped."""
        from apps.esign.providers import get_callback_provider

        self.assertIsInstance(get_callback_provider(), MockESignProvider)

    @override_settings(
        ESIGN_PROVIDERS={
            "mock": "apps.esign.providers.mock.MockESignProvider",
            "dsc": "addon.dsc_esign.provider.DSCESignProvider",
        },
        ESIGN_DEFAULT_PROVIDER="mock",
    )
    def test_dsc_is_not_a_callback_provider(self):
        """Only the CALLBACK provider is eligible; DSC is CLIENT_SIGNATURE."""
        from apps.esign.providers import get_callback_provider

        self.assertIsInstance(get_callback_provider(), MockESignProvider)


class SecondCallbackProvider(MockESignProvider):
    """A second CALLBACK provider, to exercise the single-callback rule."""

    name = "mock2"


MOCK = "apps.esign.providers.mock.MockESignProvider"
DSC = "addon.dsc_esign.provider.DSCESignProvider"
MOCK2 = "apps.esign.tests.test_providers.SecondCallbackProvider"


class MultiProviderRegistryTests(SimpleTestCase):
    """``ESIGN_PROVIDERS`` / ``ESIGN_DEFAULT_PROVIDER`` resolution (spec 0038 #4)."""

    def setUp(self):
        reset_provider_cache()
        self.addCleanup(reset_provider_cache)

    @override_settings(ESIGN_PROVIDERS={"mock": MOCK, "dsc": DSC}, ESIGN_DEFAULT_PROVIDER="")
    def test_names_lists_the_registry(self):
        from apps.esign.providers import names

        self.assertEqual(names(), ["mock", "dsc"])

    @override_settings(ESIGN_PROVIDERS={}, ESIGN_PROVIDER=MOCK)
    def test_deprecated_alias_is_registered_under_the_class_name(self):
        from apps.esign.providers import get, names

        self.assertEqual(names(), ["mock"])
        self.assertIsInstance(get("mock"), MockESignProvider)

    @override_settings(ESIGN_PROVIDERS={"mock": MOCK, "dsc": DSC}, ESIGN_DEFAULT_PROVIDER="dsc")
    def test_default_provider_is_chosen_by_name(self):
        from addon.dsc_esign.provider import DSCESignProvider
        from apps.esign.providers import get_default

        self.assertIsInstance(get_default(), DSCESignProvider)

    @override_settings(ESIGN_PROVIDERS={"dsc": DSC}, ESIGN_DEFAULT_PROVIDER="")
    def test_a_single_registered_provider_is_the_default(self):
        from addon.dsc_esign.provider import DSCESignProvider
        from apps.esign.providers import get_default

        self.assertIsInstance(get_default(), DSCESignProvider)

    @override_settings(ESIGN_PROVIDERS={"mock": MOCK, "dsc": DSC}, ESIGN_DEFAULT_PROVIDER="")
    def test_several_providers_require_a_default(self):
        from apps.esign.providers import get_default

        with self.assertRaises(ESignProviderNotConfigured):
            get_default()

    @override_settings(ESIGN_PROVIDERS={"mock": MOCK}, ESIGN_DEFAULT_PROVIDER="")
    def test_unregistered_name_is_rejected(self):
        from apps.esign.providers import get

        for name in ("dsc", ""):
            with self.subTest(name=name), self.assertRaises(ESignProviderNotConfigured):
                get(name)

    @override_settings(ESIGN_PROVIDERS={"cdac": MOCK})
    def test_registry_key_must_match_the_declared_name(self):
        """Rows store the name, so a mislabelled entry would misroute work in flight."""
        from apps.esign.providers import get

        with self.assertRaises(ESignProviderNotConfigured):
            get("cdac")

    @override_settings(ESIGN_PROVIDERS={"mock": MOCK, "dsc": DSC})
    def test_instances_are_cached_per_name(self):
        from apps.esign.providers import get

        self.assertIs(get("dsc"), get("dsc"))
        self.assertIsNot(get("dsc"), get("mock"))

    @override_settings(ESIGN_PROVIDERS={"dsc": DSC}, ESIGN_DEFAULT_PROVIDER="dsc")
    def test_no_callback_provider_is_a_configuration_error(self):
        from apps.esign.providers import get_callback_provider

        with self.assertRaises(ESignProviderNotConfigured):
            get_callback_provider()

    @override_settings(
        ESIGN_PROVIDERS={"mock": MOCK, "mock2": MOCK2}, ESIGN_DEFAULT_PROVIDER="mock"
    )
    def test_two_callback_providers_are_ambiguous(self):
        from apps.esign.providers import get_callback_provider

        with self.assertRaises(ESignProviderNotConfigured):
            get_callback_provider()

    def test_base_provider_refuses_client_signatures(self):
        """A CALLBACK provider can never be completed via ``_complete``."""
        with self.assertRaises(NotImplementedError):
            MockESignProvider().verify_client_signature(None, b"")


class RegistrySystemCheckTests(SimpleTestCase):
    """``manage.py check`` validates the whole registry (spec 0038 #11.1)."""

    def setUp(self):
        reset_provider_cache()
        self.addCleanup(reset_provider_cache)

    def _ids(self):
        from apps.esign.checks import _check_registry

        return [message.id for message in _check_registry()]

    @override_settings(ESIGN_PROVIDERS={"mock": MOCK, "dsc": DSC})
    def test_healthy_registry_passes(self):
        self.assertEqual(self._ids(), [])

    @override_settings(ESIGN_PROVIDERS={"mock": MOCK, "dsc": "addon.dsc_esign.provider.Missing"})
    def test_unresolvable_entry_is_reported(self):
        self.assertEqual(self._ids(), ["esign.E002"])

    @override_settings(ESIGN_PROVIDERS={"mock": MOCK, "mock2": MOCK2})
    def test_two_callback_providers_are_reported(self):
        self.assertEqual(self._ids(), ["esign.E008"])


class MockProviderTests(SimpleTestCase):
    """The provider used locally and in CI."""

    def setUp(self):
        """Build an unsaved transaction the provider can read."""
        self.provider = MockESignProvider()
        self.transaction = ESignTransaction(
            id=uuid.uuid4(),
            module="orders",
            provider="mock",
            source_file_id="source-1",
            expires_at=timezone.now() + timedelta(seconds=900),
        )

    def test_initiation_carries_the_transaction_id_and_hash(self):
        """The form fields are opaque to the UI but correlate to the row."""
        initiation = self.provider.build_initiation(self.transaction, "abc123")

        self.assertEqual(initiation.provider_transaction_id, f"orders-{self.transaction.pk}")
        self.assertEqual(initiation.form_fields["aspTxnID"], initiation.provider_transaction_id)
        decoded = base64.b64decode(initiation.form_fields["eSignRequest"]).decode()
        self.assertEqual(decoded, f"{initiation.provider_transaction_id}:abc123")

    def test_successful_response_is_parsed(self):
        """A status of 1 with a signature is a success."""
        parsed = self.provider.parse_response(
            {"txn": "orders-1", "status": "1", "signature": "Zm9v", "certificate": "Y2VydA=="}
        )
        self.assertTrue(parsed.success)
        self.assertEqual(parsed.signature, "Zm9v")
        self.assertEqual(parsed.signer_certificate, "Y2VydA==")
        self.assertEqual(parsed.error_code, "")

    def test_failed_response_is_parsed(self):
        """Any other status is a failure carrying the ESP's code."""
        parsed = self.provider.parse_response(
            {"txn": "orders-1", "status": "0", "errCode": "E1", "errMsg": "cancelled"}
        )
        self.assertFalse(parsed.success)
        self.assertEqual(parsed.error_code, "E1")
        self.assertEqual(parsed.error_message, "cancelled")

    def test_payload_without_a_transaction_id_is_malformed(self):
        """A callback that correlates to nothing cannot be processed."""
        with self.assertRaises(ESignCallbackMalformed):
            self.provider.parse_response({"status": "1", "signature": "Zm9v"})

    def test_verification_is_a_no_op(self):
        """The mock ESP signs nothing; production checks refuse to use it."""
        self.assertIsNone(self.provider.verify_response({"txn": "orders-1"}))
