"""Jurisdiction mapping and filtering (spec 0008 §7).

Organizations reuse the location module rather than duplicating it: the
jurisdictions endpoints return Location objects, and the list filters by them.
Row 4 crosses two apps the way spec 0037 §5 describes: the edit happens in the
locations admin, the assertion lands on the organizations API.
"""

import pytest
from django.urls import reverse

from apps.locations.models import Location

from .conftest import deactivate_location

pytestmark = pytest.mark.django_db


def organizations(client, **params):
    """List organizations with query filters."""
    return client.get(reverse("organization-list"), params)


def jurisdictions(client, code):
    """List an organization's jurisdiction locations by code."""
    return client.get(reverse("organization-by-code-jurisdictions", args=[code]))


@pytest.mark.scenario("ORG-JURISDICTION-1")
def test_the_list_filters_by_jurisdiction_code(client, seeded_tree):
    """Only the high court maps to Bihar; the others map elsewhere or nowhere."""
    body = organizations(client, jurisdiction_code="BR").json()

    assert [row["code"] for row in body["results"]] == ["PATNA_HIGH_COURT"]


@pytest.mark.scenario("ORG-JURISDICTION-2")
def test_jurisdictions_are_location_objects(client, seeded_tree):
    """The endpoint returns spec 0007's serializer: code, type, parent_code, full_name."""
    body = jurisdictions(client, "PATNA_HIGH_COURT").json()

    assert body["count"] == 1
    (location,) = body["results"]
    assert location["code"] == "BR"
    assert location["location_type"] == "state"
    assert location["parent_code"] == "IN"
    assert location["full_name"] == "India / Bihar"


@pytest.mark.scenario("ORG-JURISDICTION-3")
def test_an_organization_without_jurisdictions_shows_empty(client, seeded_tree):
    """An empty page from the endpoint; an empty list on the fetch."""
    body = jurisdictions(client, "BIHAR_JUDICIAL_ACADEMY").json()
    assert body["count"] == 0
    assert body["results"] == []

    body = client.get(reverse("organization-by-code", args=["BIHAR_JUDICIAL_ACADEMY"])).json()
    assert body["jurisdiction_codes"] == []


@pytest.mark.scenario("ORG-JURISDICTION-4")
def test_deactivating_a_location_does_not_unmap_it(client, admin_client, seeded_tree):
    """The M2M mapping ignores location activity (current behavior; spec 0008 open question)."""
    assert [row["code"] for row in organizations(client, jurisdiction_code="BR").json()["results"]]
    deactivate_location(admin_client, Location.objects.get(code="BR"))

    assert [
        row["code"] for row in organizations(client, jurisdiction_code="BR").json()["results"]
    ] == ["PATNA_HIGH_COURT"]
    assert [row["code"] for row in jurisdictions(client, "PATNA_HIGH_COURT").json()["results"]] == [
        "BR"
    ]


@pytest.mark.scenario("ORG-JURISDICTION-5")
def test_the_jurisdiction_and_parent_param_pairs_are_mutually_exclusive(client, seeded_tree):
    """Supplying both halves of either pair is a 400, not a silent choice."""
    bihar = Location.objects.get(code="BR")

    assert (
        organizations(client, jurisdiction_id=bihar.pk, jurisdiction_code="BR").status_code == 400
    )
    assert organizations(client, parent_id=bihar.pk, parent_code="BR").status_code == 400
