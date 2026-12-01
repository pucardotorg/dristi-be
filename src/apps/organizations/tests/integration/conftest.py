"""Shared fixtures and helpers for the organizations integration flows (spec 0037).

State is seeded once per module through the product's own ``manage.py seed``
from ``data/*.toml`` — locations first, then the organizations whose
jurisdictions reference them (the production load order). The TOML is parsed
back with ``tomllib`` as the single source of truth for expected values.
Admin beats POST the real change views with a ``force_login`` superuser (§5).
"""

import itertools
import tomllib
from io import StringIO
from pathlib import Path

import pytest
from django.core.management import call_command
from django.test import Client
from django.urls import reverse
from rest_framework.test import APIClient

from apps.locations.models import Location
from apps.organizations.models import Organization
from apps.users.models import User

DATA_DIR = Path(__file__).parent / "data"

# The seeded tree (spec 0008 §8's example data), teardown order: organizations
# deepest-first, then locations deepest-first — both `parent` keys are PROTECT.
ORGANIZATION_CODES = (
    "PATNA_DISTRICT_COURT",
    "BIHAR_JUDICIAL_ACADEMY",
    "PATNA_HIGH_COURT",
    "SUPREME_COURT_INDIA",
)
LOCATION_CODES = ("15999001", "SBIN0001234", "PIN_800001", "PATNA", "BR", "IN")


@pytest.fixture(scope="module")
def seeded_tree(django_db_setup, django_db_blocker):
    """Seed the locations and organizations TOMLs once for the module."""
    with django_db_blocker.unblock():
        call_command(
            "seed",
            str(DATA_DIR / "locations.toml"),
            str(DATA_DIR / "organizations.toml"),
            stdout=StringIO(),
        )
        yield
        for code in ORGANIZATION_CODES:
            Organization.objects.filter(code=code).delete()
        for code in LOCATION_CODES:
            Location.objects.filter(code=code).delete()


def read_seed_rows(name):
    """Parse a data TOML back; it is the source of truth for expected values."""
    with open(DATA_DIR / name, "rb") as handle:
        return tomllib.load(handle)["rows"]


@pytest.fixture
def client():
    """An anonymous API client — the organization reads are public (spec 0008)."""
    return APIClient()


_mobiles = itertools.count(1)


@pytest.fixture
def admin_client(db):
    """A Django test client logged in as a superuser, for real admin POSTs (§5)."""
    superuser = User.objects.create_user(
        mobile_number=f"+9191000003{next(_mobiles):02d}",
        name="Organization Admin",
        password="test-password",
        is_staff=True,
        is_superuser=True,
    )
    client = Client()
    client.force_login(superuser)
    client.user = superuser
    return client


def inline_management_data(organization=None):
    """The management forms of the read-only staff and role inlines (spec 0029 §9.1).

    The admin page always submits these hidden fields; without them Django
    reports the inline formsets as tampered with and re-renders the form.
    """
    counts = {
        "staff_assignments": organization.staff_assignments.count() if organization else 0,
        "role_assignments": organization.role_assignments.count() if organization else 0,
    }
    data = {}
    for prefix, count in counts.items():
        data[f"{prefix}-TOTAL_FORMS"] = str(count)
        data[f"{prefix}-INITIAL_FORMS"] = str(count)
    return data


def organization_form_data(organization, **overrides):
    """The change/add-form POST body for an organization, with overrides.

    ``is_active`` is included only when asked for: an absent key is an
    unchecked checkbox.
    """
    data = {
        **inline_management_data(organization),
        "code": organization.code,
        "organization_type": organization.organization_type,
        "name": organization.name,
        "short_name": organization.short_name,
        "description": organization.description,
        "parent": str(organization.parent_id) if organization.parent_id else "",
        "jurisdictions": [
            str(pk) for pk in organization.jurisdictions.values_list("pk", flat=True)
        ],
    }
    data.update(overrides)
    return data


def deactivate_location(admin_client, location):
    """Switch a location off through the locations admin's real change view."""
    response = admin_client.post(
        reverse("admin:locations_location_change", args=[location.pk]),
        {
            "code": location.code,
            "name": location.name,
            "short_name": location.short_name,
            "location_type": location.location_type,
            "parent": str(location.parent_id) if location.parent_id else "",
        },
    )
    assert response.status_code == 302
