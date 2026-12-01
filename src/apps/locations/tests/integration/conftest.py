"""Shared fixtures and helpers for the locations integration flows (spec 0037).

State is seeded once per module through the product's own ``manage.py seed``
from ``data/*.toml``; the TOML is parsed back with ``tomllib`` as the single
source of truth for expected values. Admin beats POST the real change views
with a ``force_login`` superuser (§5).

``seed_module`` closes its own leaks (spec 0037 §7): the teardown deletes the
seeded locations (children-first, since ``Location.parent`` is PROTECT) and
the two attribute definitions, because suites that run later expect those
tables empty.
"""

import itertools
import tomllib
from contextlib import contextmanager
from io import StringIO
from pathlib import Path

import pytest
from django.conf import settings
from django.contrib.contenttypes.models import ContentType
from django.core.management import call_command
from django.test import Client
from django.urls import reverse
from rest_framework.test import APIClient

from apps.core.models import AdditionalAttribute
from apps.locations.models import Location
from apps.users.models import User

DATA_DIR = Path(__file__).parent / "data"
# The attribute definitions (`address`, `police_district`) the core seed ships.
# The session seed does not load them, so the flows seed them themselves.
ATTRIBUTE_DEFINITIONS = (
    Path(settings.BASE_DIR).parent / "data" / "seed" / "core" / "additional_attributes.toml"
)
ATTRIBUTE_NAMES = ("address", "police_district")


@contextmanager
def seed_module(django_db_blocker, *names):
    """Seed the attribute definitions and the given data TOMLs, committed.

    On exit, delete exactly the locations the TOMLs declare (deepest first)
    and the attribute definitions.
    """
    codes = [row["code"] for name in names for row in read_seed_rows(name)]
    with django_db_blocker.unblock():
        call_command(
            "seed",
            str(ATTRIBUTE_DEFINITIONS),
            *(str(DATA_DIR / name) for name in names),
            stdout=StringIO(),
        )
        try:
            yield
        finally:
            _delete_locations(codes)
            AdditionalAttribute.objects.filter(
                content_type=ContentType.objects.get_for_model(Location),
                name__in=ATTRIBUTE_NAMES,
            ).delete()


def _delete_locations(codes):
    """Delete the given locations deepest-first — ``parent`` is PROTECT."""
    rows = {row.pk: row for row in Location.objects.filter(code__in=codes)}

    def depth(row):
        level, current = 0, row
        while current.parent_id in rows:
            current = rows[current.parent_id]
            level += 1
        return level

    for row in sorted(rows.values(), key=depth, reverse=True):
        row.delete()


def read_seed_rows(name):
    """Parse a data TOML back; it is the source of truth for expected values."""
    with open(DATA_DIR / name, "rb") as handle:
        return tomllib.load(handle)["rows"]


def expected_full_name(rows, code):
    """Derive e.g. "India / Kerala / Ernakulam" from the TOML rows themselves."""
    by_code = {row["code"]: row for row in rows}
    names = []
    row = by_code[code]
    while row is not None:
        names.append(row["name"])
        row = by_code.get(row.get("parent"))
    return " / ".join(reversed(names))


@pytest.fixture
def client():
    """An anonymous API client — the location reads are public (spec 0007 §6)."""
    return APIClient()


_mobiles = itertools.count(1)


@pytest.fixture
def admin_client(db):
    """A Django test client logged in as a superuser, for real admin POSTs (§5)."""
    superuser = User.objects.create_user(
        mobile_number=f"+9191000001{next(_mobiles):02d}",
        name="Location Admin",
        password="test-password",
        is_staff=True,
        is_superuser=True,
    )
    client = Client()
    client.force_login(superuser)
    client.user = superuser
    return client


def location_form_data(location, **overrides):
    """The change/add-form POST body for a location, with overrides.

    ``is_active`` is included only when asked for: an absent key is an
    unchecked checkbox.
    """
    data = {
        "code": location.code,
        "name": location.name,
        "short_name": location.short_name,
        "location_type": location.location_type,
        "parent": str(location.parent_id) if location.parent_id else "",
    }
    data.update(overrides)
    return data


def deactivate(admin_client, location):
    """Switch a location off through the real admin change view."""
    response = admin_client.post(
        reverse("admin:locations_location_change", args=[location.pk]),
        location_form_data(location),
    )
    assert response.status_code == 302
