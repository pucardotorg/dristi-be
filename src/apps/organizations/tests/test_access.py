"""Access matrix for the organization API (spec 0008 "Access", spec 0040 #10).

Organizations are reference data: no row depends on a case, so every column
reads every route and is refused every write. Reads opt out of the default
gates with ``IsAuthenticatedOrReadOnly`` (court pickers and prefill before
sign-up), so the callers those gates stop read too, anonymous ones included.
"""

import itertools
from types import SimpleNamespace

import pytest
from django.conf import settings
from rest_framework.settings import api_settings
from rest_framework.test import APIClient

from apps.api import errors as api_errors
from apps.locations.tests.factories import make_hierarchy
from apps.organizations.models import OrganizationType
from apps.organizations.tests.court_factories import (
    assign,
    make_establishment,
    make_role,
)
from apps.organizations.tests.court_factories import make_user as make_employee_user
from apps.organizations.tests.factories import make_organization
from apps.users.models import (
    AdvocateProfile,
    ApprovalStatus,
    ClerkProfile,
    RegistrationStatus,
    Role,
    User,
)

from . import court_actions as actions

pytestmark = pytest.mark.django_db

BASE = "/api/v1/organizations"
WRITE_METHODS = ("post", "put", "patch", "delete")

_numbers = itertools.count(1)


@pytest.fixture
def orgs():
    """A three-level hierarchy with jurisdictions, as in spec 0008 section 8."""
    india, bihar, patna = make_hierarchy()
    root = make_organization(
        code="SUPREME_COURT_INDIA",
        organization_type=OrganizationType.SUPREME_COURT,
        jurisdictions=[india],
    )
    high = make_organization(
        code="PATNA_HIGH_COURT",
        organization_type=OrganizationType.HIGH_COURT,
        parent=root,
        jurisdictions=[bihar],
    )
    district = make_organization(
        code="PATNA_DISTRICT_COURT",
        organization_type=OrganizationType.DISTRICT_COURT,
        parent=high,
        jurisdictions=[patna],
    )
    return SimpleNamespace(root=root, high=high, district=district)


@pytest.fixture
def routes(orgs):
    """Every route of the Read row: by id and by ``code/{code}``."""
    return [
        f"{BASE}/",
        f"{BASE}/{orgs.high.id}/",
        f"{BASE}/code/{orgs.high.code}/",
        f"{BASE}/{orgs.root.id}/children/",
        f"{BASE}/code/{orgs.root.code}/children/",
        f"{BASE}/{orgs.district.id}/ancestors/",
        f"{BASE}/code/{orgs.district.code}/ancestors/",
        f"{BASE}/{orgs.high.id}/jurisdictions/",
        f"{BASE}/code/{orgs.high.code}/jurisdictions/",
    ]


def make_citizen(role=Role.LITIGANT, **fields):
    """A self-registered account, past every default gate unless told otherwise."""
    fields.setdefault("registration_status", RegistrationStatus.COMPLETE)
    fields.setdefault("terms_version_accepted", settings.CURRENT_TERMS_VERSION)
    return User.objects.create_user(
        mobile_number=f"+91920000{next(_numbers):04d}",
        name=fields.pop("name", "Citizen"),
        role=role,
        **fields,
    )


def make_advocate(status=ApprovalStatus.ACCEPTED):
    user = make_citizen(Role.ADVOCATE, name="Advocate")
    AdvocateProfile.objects.create(
        user=user,
        name="Advocate",
        bar_registration_id=f"KA/{next(_numbers)}/2020",
        approval_status=status,
    )
    return user


def make_clerk():
    user = make_citizen(Role.CLERK, name="Clerk")
    ClerkProfile.objects.create(
        user=user,
        name="Clerk",
        clerk_registration_number=f"CLK/{next(_numbers)}",
        approval_status=ApprovalStatus.ACCEPTED,
    )
    return user


def make_court_user():
    """A court employee allowed an action at an establishment (the Court column)."""
    user = make_employee_user()
    establishment = make_establishment(f"EST_{next(_numbers)}")
    assign(user, establishment, make_role(f"ROLE_{next(_numbers)}", [actions.FLAG]))
    return user


# The access table's columns. No row depends on a case relationship, so each
# party column is a registered account of that kind with no case at all.
COLUMNS = {
    "filing_side": make_citizen,
    "complainants_advocate": make_advocate,
    "accused_side": make_citizen,
    "accused_advocate": make_advocate,
    "clerk": make_clerk,
    "court": make_court_user,
}

# The callers the read opt-out exists for: each is stopped by a default gate.
GATED = {
    "registration_unfinished": lambda: make_citizen(
        registration_status=RegistrationStatus.PENDING_PROFILE
    ),
    "awaiting_approval": lambda: make_advocate(status=ApprovalStatus.PENDING),
    "terms_not_accepted": lambda: make_citizen(terms_version_accepted=None),
}


def client_for(user):
    client = APIClient()
    if user is not None:
        client.force_authenticate(user)
    return client


def error_code(response):
    return response.json()["errors"][0]["code"]


def passes_default_gates(user):
    request = SimpleNamespace(user=user)
    return all(
        cls().has_permission(request, None) for cls in api_settings.DEFAULT_PERMISSION_CLASSES
    )


@pytest.mark.parametrize("make", GATED.values(), ids=GATED.keys())
def test_gated_callers_are_stopped_by_the_default_gates(make):
    """Guards the fixtures: without the opt-out these callers could not read."""
    assert not passes_default_gates(make())


@pytest.mark.parametrize("make", COLUMNS.values(), ids=COLUMNS.keys())
def test_columns_pass_the_default_gates(make):
    assert passes_default_gates(make())


@pytest.mark.parametrize(
    "make",
    [*COLUMNS.values(), *GATED.values(), lambda: None],
    ids=[*COLUMNS.keys(), *GATED.keys(), "anonymous"],
)
def test_every_caller_reads_every_route(make, routes):
    client = client_for(make())
    for route in routes:
        response = client.get(route)
        assert response.status_code == 200, route


@pytest.mark.parametrize("make", COLUMNS.values(), ids=COLUMNS.keys())
def test_signed_in_writes_are_not_allowed(make, routes):
    client = client_for(make())
    for route in routes:
        for method in WRITE_METHODS:
            response = getattr(client, method)(route, {"code": "NEW_ORG"}, format="json")
            assert response.status_code == 405, (method, route)
            assert error_code(response) == api_errors.METHOD_NOT_ALLOWED.code, (method, route)


def test_anonymous_writes_are_not_authenticated(routes):
    """Session authentication sends no ``WWW-Authenticate`` header, so 403, not 401."""
    client = client_for(None)
    for route in routes:
        for method in WRITE_METHODS:
            response = getattr(client, method)(route, {"code": "NEW_ORG"}, format="json")
            assert response.status_code == 403, (method, route)
            assert error_code(response) == api_errors.NOT_AUTHENTICATED.code, (method, route)


@pytest.mark.parametrize("anonymous", [False, True], ids=["signed_in", "anonymous"])
def test_unknown_organization_is_not_found(anonymous, orgs):
    client = client_for(None if anonymous else make_citizen())
    missing_id = "00000000-0000-0000-0000-000000000000"
    for route in [
        f"{BASE}/{missing_id}/",
        f"{BASE}/{missing_id}/children/",
        f"{BASE}/{missing_id}/ancestors/",
        f"{BASE}/{missing_id}/jurisdictions/",
        f"{BASE}/code/NO_SUCH_CODE/",
        f"{BASE}/code/NO_SUCH_CODE/children/",
        f"{BASE}/code/NO_SUCH_CODE/ancestors/",
        f"{BASE}/code/NO_SUCH_CODE/jurisdictions/",
    ]:
        response = client.get(route)
        assert response.status_code == 404, route
        assert error_code(response) == api_errors.NOT_FOUND.code, route


@pytest.mark.parametrize(
    ("params", "code", "field"),
    [
        ({"organization_type": "XX"}, api_errors.INVALID_CHOICE.code, "organization_type"),
        ({"parent_id": "not-a-uuid"}, api_errors.INVALID.code, "parent_id"),
        ({"is_active": "maybe"}, api_errors.INVALID.code, "is_active"),
    ],
    ids=["organization_type", "parent_id", "is_active"],
)
def test_invalid_filters_are_refused(params, code, field, orgs):
    response = client_for(None).get(f"{BASE}/", params)
    assert response.status_code == 400
    [error] = response.json()["errors"]
    assert (error["code"], error.get("field")) == (code, field)
