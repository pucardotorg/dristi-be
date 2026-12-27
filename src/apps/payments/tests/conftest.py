"""Shared fixtures for the payments suite."""

import itertools

import pytest
from django.conf import settings
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from apps.cases.models import Case, CaseParticipant, CaseType, ParticipantRole
from apps.parties.models import Person
from apps.payments import court_actions
from apps.payments.enums import ReferenceType
from apps.payments.providers import registry
from apps.payments.services import DemandService

from .fakes import FakeAttestedProvider, FakeProvider
from .helpers import item

FAKE_PATH = "apps.payments.tests.fakes.FakeProvider"
ATTESTED_PATH = "apps.payments.tests.fakes.FakeAttestedProvider"
MOCK_PATH = "apps.payments.providers.mock.MockPaymentProvider"

_mobile = itertools.count(1)


@pytest.fixture(autouse=True)
def fresh_providers():
    """Each test resolves providers from its own settings and a clean fake."""

    registry.reset_cache()
    FakeProvider.reset()
    FakeAttestedProvider.reset()
    yield
    registry.reset_cache()
    FakeProvider.reset()
    FakeAttestedProvider.reset()


@pytest.fixture
def make_user(db):
    """Create accounts that have finished registration."""

    from apps.users.models import RegistrationStatus, Role

    def factory(name="Payer", **extra):
        # Registered and on the current terms: both are default API gates.
        extra.setdefault("terms_version_accepted", settings.CURRENT_TERMS_VERSION)
        return get_user_model().objects.create_user(
            mobile_number=f"+9198{next(_mobile):08d}",
            name=name,
            email=extra.pop("email", None),
            role=Role.LITIGANT.value,
            registration_status=RegistrationStatus.COMPLETE.value,
            **extra,
        )

    return factory


@pytest.fixture
def user(make_user):
    """The signed-in payer."""

    return make_user("Anjali Menon", email="anjali@example.com")


@pytest.fixture
def other_user(make_user):
    """Someone with no connection to the caller's demands."""

    return make_user("Outsider")


@pytest.fixture
def api(user):
    """An API client signed in as ``user``."""

    client = APIClient()
    client.force_authenticate(user=user)
    return client


@pytest.fixture
def make_case(user):
    """Create cases; by default filed by ``user``, who is then involved in them."""

    def factory(created_by=None):
        return Case.objects.create(created_by=created_by or user, case_type=CaseType.CHEQUE_BOUNCE)

    return factory


@pytest.fixture
def case_id(make_case):
    """The case demands are raised on, filed by ``user``."""

    return make_case().pk


@pytest.fixture
def involve(db):
    """Put a user on a case as a participant (complainant by default)."""

    def factory(user, case_id, role=ParticipantRole.COMPLAINANT):
        person = Person.objects.filter(user=user).first() or Person.objects.create(
            name=user.name or "Party", user=user
        )
        ordinal = CaseParticipant.objects.filter(case_id=case_id, role=role).count() + 1
        return CaseParticipant.objects.create(
            case_id=case_id,
            person=person,
            role=role,
            ordinal=ordinal,
            name_at_filing=person.name,
            # Recorded for an accused, and only for one (a database rule).
            resides_within_jurisdiction=True if role == ParticipantRole.ACCUSED else None,
        )

    return factory


@pytest.fixture
def raise_demand(user, case_id):
    """Raise a demand in-process, by default three 12.50 process fees."""

    def factory(items=None, *, actor=None, case=None, **kwargs):
        actor = actor or user
        return DemandService.raise_demand(
            case=case or case_id,
            reference_type=kwargs.pop("reference_type", ReferenceType.ORDER),
            reference_id=kwargs.pop("reference_id", "order-77"),
            items=items
            or [
                item(reference_type=ReferenceType.SUMMONS, reference_id="summons-1"),
                item(reference_type=ReferenceType.SUMMONS, reference_id="summons-2"),
                item(reference_type=ReferenceType.WARRANT, reference_id="warrant-1"),
            ],
            user_id=kwargs.pop("user_id", actor.pk),
            actor=actor,
            **kwargs,
        )

    return factory


@pytest.fixture
def no_provider(settings):
    """No default provider: payments stay INITIATED (spec 0017 #9.3)."""

    settings.PAYMENT_DEFAULT_PROVIDER = ""
    registry.reset_cache()


@pytest.fixture
def fake_provider(settings):
    """The scriptable fake provider as the default; the mock stays registered."""

    settings.PAYMENT_PROVIDERS = {"fake": FAKE_PATH, "mock": MOCK_PATH}
    settings.PAYMENT_DEFAULT_PROVIDER = "fake"
    registry.reset_cache()
    return FakeProvider


@pytest.fixture
def attested_provider(settings):
    """The fake gateway (default) and the fake attested provider, both selectable."""

    settings.PAYMENT_PROVIDERS = {"fake": FAKE_PATH, "counter": ATTESTED_PATH, "mock": MOCK_PATH}
    settings.PAYMENT_DEFAULT_PROVIDER = "fake"
    settings.PAYMENT_SELECTABLE_PROVIDERS = ["fake", "counter"]
    registry.reset_cache()
    return FakeAttestedProvider


@pytest.fixture
def establishment(db):
    """The court establishment the collection desk works at in these tests."""

    from apps.organizations.tests.court_factories import make_establishment

    return make_establishment("PAY_EST", name="Payments establishment")


@pytest.fixture
def make_staff(db):
    """Create court employees' accounts: only they hold court roles (spec 0042 #5)."""

    def factory(name="Clerk", *, is_staff=False, is_superuser=False):
        staff = get_user_model().objects.create_employee(
            f"+9197{next(_mobile):08d}",
            "x",
            name=name,
            terms_version_accepted=settings.CURRENT_TERMS_VERSION,
        )
        if is_staff or is_superuser:
            staff.is_staff = is_staff or is_superuser
            staff.is_superuser = is_superuser
            staff.save(update_fields=["is_staff", "is_superuser"])
        return staff

    return factory


@pytest.fixture
def grant(establishment):
    """Give an employee collection court actions at an establishment (spec 0017 Access).

    A role holding ``actions`` is assigned at ``at`` (the ``establishment``
    fixture by default). Returns a fresh instance, with no memoised grants.
    """

    from apps.organizations.tests.court_factories import assign, make_role

    roles = itertools.count(1)

    def factory(user, *actions, at=None):
        role = make_role(f"PAY_ROLE_{next(roles)}", actions)
        assign(user, at or establishment, role)
        return type(user).objects.get(pk=user.pk)

    return factory


@pytest.fixture
def clerk(make_staff, grant):
    """Court staff who may view, record, late-record and cancel collections."""

    return grant(make_staff("Suresh K"), *court_actions.ALL)
