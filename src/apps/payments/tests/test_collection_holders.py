"""The collection desk's court actions and ``payments.W001`` (spec 0017 Access PY-1, PY-8)."""

import pytest
from django.core.checks import WARNING

from apps.organizations import court_actions as registry_of_actions
from apps.organizations.enums import CourtLevel
from apps.organizations.models import Organization
from apps.organizations.tests.court_factories import (
    assign,
    make_courtroom,
    make_establishment,
    make_role,
)
from apps.organizations.tests.court_factories import make_user as make_staff
from apps.payments import court_actions
from apps.payments.checks import check_collection_holders
from apps.payments.providers import registry

pytestmark = pytest.mark.django_db


FAKE_PATH = "apps.payments.tests.fakes.FakeProvider"
ATTESTED_PATH = "apps.payments.tests.fakes.FakeAttestedProvider"


def warnings():
    return [message.id for message in check_collection_holders(None, databases=["default"])]


class TestCourtActions:
    def test_the_four_actions_are_declared_at_the_establishment(self):
        codes = {
            "payments.view_collections",
            "payments.record_collection",
            "payments.record_late_collection",
            "payments.cancel_collection",
        }
        assert {action.code for action in court_actions.ALL} == codes
        for code in codes:
            action = registry_of_actions.get(code)
            assert action is not None, code
            assert action.level == CourtLevel.ESTABLISHMENT
            assert action.group == "Fee collector"
            assert not action.scoped


class TestW001:
    @pytest.fixture(autouse=True)
    def providers(self, settings):
        """A gateway default; each test registers the attested provider its own way."""
        settings.PAYMENT_PROVIDERS = {"fake": FAKE_PATH}
        settings.PAYMENT_DEFAULT_PROVIDER = "fake"
        settings.PAYMENT_SELECTABLE_PROVIDERS = []
        registry.reset_cache()
        return settings

    def register(self, settings, *, default=False, selectable=False):
        settings.PAYMENT_PROVIDERS = {"fake": FAKE_PATH, "counter": ATTESTED_PATH}
        if default:
            settings.PAYMENT_DEFAULT_PROVIDER = "counter"
        if selectable:
            settings.PAYMENT_SELECTABLE_PROVIDERS = ["fake", "counter"]
        registry.reset_cache()

    def test_silent_without_an_attested_provider(self):
        assert warnings() == []

    def test_reported_when_the_attested_provider_is_selectable(self, settings):
        self.register(settings, selectable=True)
        assert warnings() == ["payments.W001"]

    def test_reported_when_it_is_only_the_default(self, settings):
        self.register(settings, default=True)
        assert warnings() == ["payments.W001"]

    def test_reported_when_it_is_only_kept_registered(self, settings):
        """Being wound down: no new requests, but pending ones still need recording."""
        self.register(settings)
        assert warnings() == ["payments.W001"]

    def test_silent_once_an_employee_holds_record_collection(self, settings):
        self.register(settings, selectable=True)
        establishment = make_establishment("EST_A")
        assign(make_staff(), establishment, make_role("FEE_COLLECTOR", court_actions.ALL))
        assert warnings() == []

    def test_a_holder_through_a_courtroom_role_counts(self, settings):
        """An establishment action held through a courtroom role applies at its establishment."""
        self.register(settings, selectable=True)
        courtroom = make_courtroom("EST_A_CR1", make_establishment("EST_A"))
        assign(make_staff(), courtroom, make_role("CLERK", [court_actions.RECORD_COLLECTION]))
        assert warnings() == []

    def test_view_only_holders_do_not_count(self, settings):
        self.register(settings, selectable=True)
        role = make_role("VIEWER", [court_actions.VIEW_COLLECTIONS])
        assign(make_staff(), make_establishment("EST_A"), role)
        assert warnings() == ["payments.W001"]

    def test_a_holder_at_an_inactive_establishment_does_not_count(self, settings):
        self.register(settings, selectable=True)
        establishment = make_establishment("EST_A")
        assign(make_staff(), establishment, make_role("FEE_COLLECTOR", court_actions.ALL))
        Organization.objects.filter(pk=establishment.pk).update(is_active=False)
        assert warnings() == ["payments.W001"]

    def test_an_inactive_holder_does_not_count(self, settings):
        self.register(settings, selectable=True)
        staff = make_staff()
        assign(staff, make_establishment("EST_A"), make_role("FEE_COLLECTOR", court_actions.ALL))
        type(staff).objects.filter(pk=staff.pk).update(is_active=False)
        assert warnings() == ["payments.W001"]

    def test_a_warning_run_only_with_the_database_checks(self, settings):
        """A warning never blocks a deploy; without ``--database`` it reads nothing."""
        self.register(settings, selectable=True)
        (message,) = check_collection_holders(None, databases=["default"])
        assert message.level == WARNING
        assert check_collection_holders(None, databases=None) == []
