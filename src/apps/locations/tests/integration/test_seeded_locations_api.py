"""The seeded hierarchy, read back over the API (spec 0007 §5–6; spec 0037 §3).

The chain under ``data/locations.toml`` is loaded once per module through the
product's own ``manage.py seed`` and parsed back with ``tomllib`` as the
single source of truth; the teardown deletes exactly the codes the TOML
declares so a later module seeds the same codes cleanly.
"""

from io import StringIO

import pytest
from django.core.management import call_command
from django.urls import reverse

from .conftest import DATA_DIR, expected_full_name, read_seed_rows, seed_module

pytestmark = pytest.mark.django_db


@pytest.fixture(scope="module")
def seeded_locations(django_db_setup, django_db_blocker):
    """Seed the IN → IN_KL → IN_KL_ERN → PIN_682001 chain once for the module."""
    with seed_module(django_db_blocker, "locations.toml"):
        yield


@pytest.mark.scenario("LOC-SEED-1")
def test_the_seeded_chain_is_listed_in_code_order(client, seeded_locations):
    """The four seeded codes come back in one ordered, paginated, meta-wrapped page."""
    expected = [row["code"] for row in read_seed_rows("locations.toml")]

    response = client.get(reverse("location-list"))

    assert response.status_code == 200
    body = response.json()
    assert "meta" in body
    assert body["count"] == len(expected)
    assert [row["code"] for row in body["results"]] == sorted(expected)


@pytest.mark.scenario("LOC-SEED-2")
def test_a_seeded_district_reads_back_verbatim(client, seeded_locations):
    """Names, type and parent come from the TOML; nullable attributes materialize as null."""
    rows = read_seed_rows("locations.toml")
    row = next(r for r in rows if r["code"] == "IN_KL_ERN")

    response = client.get(reverse("location-by-code", args=["IN_KL_ERN"]))

    assert response.status_code == 200
    body = response.json()
    assert body["name"] == row["name"]
    assert body["short_name"] == row.get("short_name", "")
    assert body["location_type"] == row["location_type"]
    assert body["parent_code"] == "IN_KL"
    assert body["full_name"] == expected_full_name(rows, "IN_KL_ERN")
    assert body["additional_attributes"] == {"address": None, "police_district": None}


@pytest.mark.scenario("LOC-SEED-3")
def test_reseeding_is_a_safe_no_op(client, seeded_locations):
    """Seeding is insert-only: a second run changes nothing."""
    before = client.get(reverse("location-list")).json()

    out = StringIO()
    call_command("seed", str(DATA_DIR / "locations.toml"), stdout=out)

    after = client.get(reverse("location-list")).json()
    assert "unchanged" in out.getvalue()
    assert after["count"] == before["count"]
    assert [row["code"] for row in after["results"]] == [row["code"] for row in before["results"]]


@pytest.mark.scenario("LOC-SEED-4")
def test_children_are_direct_only(client, seeded_locations):
    """IN's state child is listed; its districts (grandchildren) are not."""
    response = client.get(
        reverse("location-by-code-children", args=["IN"]), {"location_type": "state"}
    )
    assert [row["code"] for row in response.json()["results"]] == ["IN_KL"]

    response = client.get(
        reverse("location-by-code-children", args=["IN"]), {"location_type": "district"}
    )
    assert response.json()["results"] == []


@pytest.mark.scenario("LOC-SEED-5")
def test_the_read_api_is_public(client, seeded_locations):
    """The ``client`` fixture carries no credentials; every read route answers 200."""
    for url in (
        reverse("location-list"),
        reverse("location-by-code", args=["IN_KL"]),
        reverse("location-by-code-children", args=["IN"]),
        reverse("location-by-code-ancestors", args=["PIN_682001"]),
    ):
        assert client.get(url).status_code == 200


@pytest.mark.scenario("LOC-SEED-6")
def test_a_row_the_model_rejects_is_skipped_with_a_warning(client, seeded_locations):
    """A pincode naming a state as parent is refused by clean(); the valid row loads."""
    out = StringIO()
    call_command("seed", str(DATA_DIR / "invalid_pincode_parent.toml"), stdout=out)

    assert "skipped 1" in out.getvalue()
    assert client.get(reverse("location-by-code", args=["PIN_BAD"])).status_code == 404
    assert client.get(reverse("location-by-code", args=["PIN_682002"])).status_code == 200
