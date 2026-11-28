"""Seeded organizations, read back over the API (spec 0008 §4; spec 0037 §3).

The tree under ``data/`` is loaded once per module through the product's own
``manage.py seed`` — locations first, then the organizations referencing them —
and parsed back with ``tomllib`` as the single source of truth.
"""

from io import StringIO

import pytest
from django.core.management import call_command
from django.urls import reverse

from .conftest import DATA_DIR, read_seed_rows

pytestmark = pytest.mark.django_db


@pytest.mark.scenario("ORG-SEED-1")
def test_the_seeded_tree_is_listed(client, seeded_tree):
    """Every seeded code comes back in a paginated, meta-wrapped envelope."""
    expected = {row["code"] for row in read_seed_rows("organizations.toml")}

    response = client.get(reverse("organization-list"))

    assert response.status_code == 200
    body = response.json()
    assert "meta" in body
    assert body["count"] == len(expected)
    assert {row["code"] for row in body["results"]} == expected


@pytest.mark.scenario("ORG-SEED-2")
def test_a_seeded_organization_reads_back_verbatim(client, seeded_tree):
    """Fields, display label, parent code and jurisdiction codes come from the TOML."""
    row = next(
        r for r in read_seed_rows("organizations.toml") if r["code"] == "PATNA_DISTRICT_COURT"
    )

    response = client.get(reverse("organization-by-code", args=["PATNA_DISTRICT_COURT"]))

    assert response.status_code == 200
    body = response.json()
    assert body["name"] == row["name"]
    assert body["short_name"] == row.get("short_name", "")
    assert body["organization_type"] == row["organization_type"]
    assert body["organization_type_display"] == "District Court"
    assert body["parent_code"] == "PATNA_HIGH_COURT"
    assert body["jurisdiction_codes"] == row["jurisdictions"]


@pytest.mark.scenario("ORG-SEED-3")
def test_reseeding_is_a_safe_no_op(client, seeded_tree):
    """Seeding is insert-only: a second run changes nothing."""
    before = client.get(reverse("organization-list")).json()

    out = StringIO()
    call_command(
        "seed",
        str(DATA_DIR / "locations.toml"),
        str(DATA_DIR / "organizations.toml"),
        stdout=out,
    )

    after = client.get(reverse("organization-list")).json()
    assert "unchanged" in out.getvalue()
    assert after["count"] == before["count"]
    assert {row["code"] for row in after["results"]} == {row["code"] for row in before["results"]}


@pytest.mark.scenario("ORG-SEED-4")
def test_the_read_api_is_public(client, seeded_tree):
    """The ``client`` fixture carries no credentials; list and fetch answer 200."""
    assert client.get(reverse("organization-list")).status_code == 200
    assert client.get(reverse("organization-by-code", args=["PATNA_HIGH_COURT"])).status_code == 200
