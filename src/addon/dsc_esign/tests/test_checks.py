"""DSC eSign system checks (spec 0038 #11.1)."""

from django.test import SimpleTestCase, override_settings

from addon.dsc_esign.checks import check_dsc_esign_configuration
from addon.dsc_esign.constants import PROVIDER_NAME, PROVIDER_PATH

PRODUCTION = "config.settings.production"
REGISTERED = {"ESIGN_PROVIDERS": {PROVIDER_NAME: PROVIDER_PATH}, "ESIGN_PROVIDER": ""}
HEALTHY = {
    **REGISTERED,
    "DSC_ESIGN_AGENT_URL": "http://localhost:1620/sign",
    "DSC_ESIGN_REQUIRE_REGISTERED_CERT": True,
    "DSC_ESIGN_IDENTITY_RESOLVER": "apps.users.dsc.fingerprints",
    "DSC_ESIGN_TRUST_ROOTS": "/etc/dristi/cca-roots.pem",
    "DSC_ESIGN_ALLOW_UNTRUSTED_CERT": False,
}


def _ids(**overrides):
    with override_settings(**{**HEALTHY, **overrides}):
        return [message.id for message in check_dsc_esign_configuration(None)]


class DSCChecksTests(SimpleTestCase):
    """The checks are silent when DSC is unused and strict in production."""

    def test_silent_when_dsc_is_not_registered(self):
        ids = _ids(
            ESIGN_PROVIDERS={"mock": "apps.esign.providers.mock.MockESignProvider"},
            DSC_ESIGN_AGENT_URL="",
        )
        self.assertEqual(ids, [])

    def test_healthy_configuration_passes(self):
        self.assertEqual(_ids(), [])
        self.assertEqual(_ids(SETTINGS_MODULE=PRODUCTION), [])

    def test_missing_agent_url(self):
        self.assertEqual(_ids(DSC_ESIGN_AGENT_URL=""), ["dsc_esign.E001"])

    def test_relative_agent_url(self):
        self.assertEqual(_ids(DSC_ESIGN_AGENT_URL="localhost:1620/sign"), ["dsc_esign.E002"])

    def test_binding_without_resolver_warns_outside_production(self):
        self.assertEqual(_ids(DSC_ESIGN_IDENTITY_RESOLVER=""), ["dsc_esign.W001"])

    def test_binding_without_resolver_fails_in_production(self):
        ids = _ids(DSC_ESIGN_IDENTITY_RESOLVER="", SETTINGS_MODULE=PRODUCTION)
        self.assertEqual(ids, ["dsc_esign.E003"])

    def test_binding_with_resolver_passes(self):
        self.assertEqual(_ids(), [])
        self.assertEqual(_ids(SETTINGS_MODULE=PRODUCTION), [])

    def test_no_binding_warns_outside_production(self):
        """Spec 0015 ES-13: without the binding any CCA-trusted certificate completes."""
        ids = _ids(DSC_ESIGN_REQUIRE_REGISTERED_CERT=False, DSC_ESIGN_IDENTITY_RESOLVER="")
        self.assertEqual(ids, ["dsc_esign.W003"])

    def test_no_binding_fails_in_production(self):
        ids = _ids(
            DSC_ESIGN_REQUIRE_REGISTERED_CERT=False,
            DSC_ESIGN_IDENTITY_RESOLVER="",
            SETTINGS_MODULE=PRODUCTION,
        )
        self.assertEqual(ids, ["dsc_esign.E006"])

    def test_no_binding_is_silent_when_dsc_is_not_registered(self):
        ids = _ids(
            ESIGN_PROVIDERS={"mock": "apps.esign.providers.mock.MockESignProvider"},
            DSC_ESIGN_REQUIRE_REGISTERED_CERT=False,
            SETTINGS_MODULE=PRODUCTION,
        )
        self.assertEqual(ids, [])

    def test_no_trust_roots_warns_outside_production(self):
        self.assertEqual(_ids(DSC_ESIGN_TRUST_ROOTS=""), ["dsc_esign.W002"])

    def test_no_trust_roots_fails_in_production(self):
        self.assertEqual(
            _ids(DSC_ESIGN_TRUST_ROOTS="", SETTINGS_MODULE=PRODUCTION), ["dsc_esign.E004"]
        )

    def test_allow_untrusted_without_roots_is_accepted_outside_production(self):
        self.assertEqual(_ids(DSC_ESIGN_TRUST_ROOTS="", DSC_ESIGN_ALLOW_UNTRUSTED_CERT=True), [])

    def test_allow_untrusted_is_refused_in_production(self):
        ids = _ids(
            DSC_ESIGN_TRUST_ROOTS="",
            DSC_ESIGN_ALLOW_UNTRUSTED_CERT=True,
            SETTINGS_MODULE=PRODUCTION,
        )
        self.assertEqual(ids, ["dsc_esign.E005"])

    def test_registered_through_the_deprecated_alias(self):
        ids = _ids(ESIGN_PROVIDERS={}, ESIGN_PROVIDER=PROVIDER_PATH, DSC_ESIGN_AGENT_URL="")
        self.assertEqual(ids, ["dsc_esign.E001"])
