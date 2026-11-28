"""Pincode pre-fill: the ancestors contract address forms rely on (spec 0007 §7).

A 404 on this route is a contract, not a failure: it means "no pre-fill", and
the form falls back to manual entry. Rows 2–4 are the admin-between-calls
shape (spec 0037 §5): a real change-view POST switches a link off, the API
client re-reads.
"""

import pytest
from django.urls import reverse

from apps.locations.models import Location

from .conftest import deactivate, seed_module

pytestmark = pytest.mark.django_db


@pytest.fixture(scope="module")
def seeded_locations(django_db_setup, django_db_blocker):
    """Seed the IN → IN_KL → IN_KL_ERN → PIN_682001 chain once for the module."""
    with seed_module(django_db_blocker, "locations.toml"):
        yield


def prefill(client, code="PIN_682001", **params):
    """GET the ancestor chain an address form pre-fills from."""
    return client.get(reverse("location-by-code-ancestors", args=[code]), params)


@pytest.mark.scenario("LOC-PINCODE-1")
def test_an_all_active_chain_pre_fills(client, seeded_locations):
    """The chain comes back root-first; the state and district entries are the pre-fill."""
    response = prefill(client, is_active="true")

    assert response.status_code == 200
    chain = response.json()["data"]
    assert [row["location_type"] for row in chain] == ["country", "state", "district"]
    by_type = {row["location_type"]: row for row in chain}
    assert by_type["state"]["name"] == "Kerala"
    assert by_type["district"]["name"] == "Ernakulam"


@pytest.mark.scenario("LOC-PINCODE-2")
def test_an_inactive_link_breaks_the_chain(client, admin_client, seeded_locations):
    """A deactivated district turns the pre-fill lookup into a 404."""
    assert prefill(client, is_active="true").status_code == 200

    deactivate(admin_client, Location.objects.get(code="IN_KL_ERN"))

    assert prefill(client, is_active="true").status_code == 404


@pytest.mark.scenario("LOC-PINCODE-3")
def test_an_inactive_pincode_is_not_found(client, admin_client, seeded_locations):
    """The location itself must be active, not just its chain."""
    deactivate(admin_client, Location.objects.get(code="PIN_682001"))

    assert prefill(client, is_active="true").status_code == 404


@pytest.mark.scenario("LOC-PINCODE-4")
def test_is_active_false_finds_an_inactive_pincode(client, admin_client, seeded_locations):
    """`false` finds only an inactive location, chain included."""
    deactivate(admin_client, Location.objects.get(code="PIN_682001"))

    response = prefill(client, is_active="false")

    assert response.status_code == 200
    assert [row["code"] for row in response.json()["data"]] == ["IN", "IN_KL", "IN_KL_ERN"]


@pytest.mark.scenario("LOC-PINCODE-5")
def test_an_empty_is_active_is_not_sent_but_a_typo_is_a_400(client, seeded_locations):
    """`?is_active=` counts as omitted; `?is_active=yes` is refused on the field."""
    assert prefill(client, is_active="").status_code == 200

    response = prefill(client, is_active="yes")

    assert response.status_code == 400
    assert response.json()["errors"][0]["field"] == "is_active"
