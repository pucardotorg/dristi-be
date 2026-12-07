"""Bank branch lookup by IFSC, for the filing form's pre-fill (spec 0007 §8).

The seed order mirrors the production load order: attribute definitions, then
the administrative chain, then the banks that carry an ``address``.
"""

import pytest
from django.urls import reverse

from apps.locations.models import Location

from .conftest import deactivate, read_seed_rows, seed_module

pytestmark = pytest.mark.django_db


@pytest.fixture(scope="module")
def seeded_locations(django_db_setup, django_db_blocker):
    """Seed the chain plus the two bank branches once for the module."""
    with seed_module(django_db_blocker, "locations.toml", "banks.toml"):
        yield


def lookup(client, code, **params):
    """Fetch a location by code with query filters, as the filing form does."""
    return client.get(reverse("location-by-code", args=[code]), params)


@pytest.mark.scenario("LOC-BANK-1")
def test_an_ifsc_resolves_to_the_branch(client, seeded_locations):
    """Code, name, parent and address read back verbatim from the TOML."""
    row = next(r for r in read_seed_rows("banks.toml") if r["code"] == "AUBL0002670")

    response = lookup(client, "AUBL0002670", location_type="bank", is_active="true")

    assert response.status_code == 200
    body = response.json()
    assert body["code"] == row["code"]
    assert body["short_name"] == row["short_name"]
    assert body["name"] == row["name"]
    assert body["location_type"] == "bank"
    assert body["parent_code"] == "IN_KL_ERN"
    assert body["additional_attributes"]["address"] == row["additional_attributes"]["address"]


@pytest.mark.scenario("LOC-BANK-2")
def test_a_deactivated_branch_is_not_found(client, admin_client, seeded_locations):
    """A closed branch answers "no pre-fill"; the user types bank and branch by hand."""
    assert lookup(client, "AUBL0002670", location_type="bank", is_active="true").status_code == 200

    deactivate(admin_client, Location.objects.get(code="AUBL0002670"))

    assert lookup(client, "AUBL0002670", location_type="bank", is_active="true").status_code == 404


@pytest.mark.scenario("LOC-BANK-3")
def test_a_district_code_is_not_a_bank(client, seeded_locations):
    """The code exists, but the type filter makes the lookup a 404."""
    assert lookup(client, "IN_KL_ERN", location_type="bank").status_code == 404


@pytest.mark.scenario("LOC-BANK-4")
def test_the_client_uppercases_the_ifsc(client, seeded_locations):
    """A lowercase IFSC matches nothing — codes are stored canonical."""
    assert lookup(client, "aubl0002670", location_type="bank", is_active="true").status_code == 404


@pytest.mark.scenario("LOC-BANK-5")
def test_a_bank_without_an_address_pre_fills_without_one(client, seeded_locations):
    """The attribute is defined but optional: it comes back null."""
    response = lookup(client, "SBIN0031601", location_type="bank", is_active="true")

    assert response.status_code == 200
    assert response.json()["additional_attributes"]["address"] is None
