"""Hierarchy navigation: children and ancestors, by id and by code (spec 0008 §4–5).

Children are paginated like the list endpoint; ancestor chains are returned
whole (unpaginated), ordered root-first. The id and code routes answer alike.
"""

import pytest
from django.urls import reverse

from apps.organizations.models import Organization

pytestmark = pytest.mark.django_db


@pytest.mark.scenario("ORG-HIERARCHY-1")
def test_children_are_direct_only(client, seeded_tree):
    """The supreme court's children list holds the high court, not the district court."""
    response = client.get(reverse("organization-by-code-children", args=["SUPREME_COURT_INDIA"]))

    assert response.status_code == 200
    body = response.json()
    assert body["count"] == 1
    assert [row["code"] for row in body["results"]] == ["PATNA_HIGH_COURT"]


@pytest.mark.scenario("ORG-HIERARCHY-2")
def test_ancestors_come_back_root_first_and_whole(client, seeded_tree):
    """The district court's chain is the unpaginated root-first pair above it."""
    response = client.get(reverse("organization-by-code-ancestors", args=["PATNA_DISTRICT_COURT"]))

    assert response.status_code == 200
    assert [row["code"] for row in response.json()["data"]] == [
        "SUPREME_COURT_INDIA",
        "PATNA_HIGH_COURT",
    ]


@pytest.mark.scenario("ORG-HIERARCHY-3")
def test_a_root_has_no_ancestors(client, seeded_tree):
    """The chain is an empty list, not a 404."""
    response = client.get(reverse("organization-by-code-ancestors", args=["SUPREME_COURT_INDIA"]))

    assert response.status_code == 200
    assert response.json()["data"] == []


@pytest.mark.scenario("ORG-HIERARCHY-4")
def test_the_id_and_code_routes_agree(client, seeded_tree):
    """The same payloads come back whichever lookup names the organization."""
    supreme = Organization.objects.get(code="SUPREME_COURT_INDIA")
    district = Organization.objects.get(code="PATNA_DISTRICT_COURT")

    # The envelopes' meta timestamps differ between calls; the payloads agree.
    by_code = client.get(reverse("organization-by-code-children", args=[supreme.code])).json()
    by_id = client.get(reverse("organization-children", args=[supreme.pk])).json()
    assert {k: v for k, v in by_id.items() if k != "meta"} == {
        k: v for k, v in by_code.items() if k != "meta"
    }

    by_code = client.get(reverse("organization-by-code-ancestors", args=[district.code])).json()
    by_id = client.get(reverse("organization-ancestors", args=[district.pk])).json()
    assert {k: v for k, v in by_id.items() if k != "meta"} == {
        k: v for k, v in by_code.items() if k != "meta"
    }


@pytest.mark.scenario("ORG-HIERARCHY-5")
def test_a_leaf_has_an_empty_children_page(client, seeded_tree):
    """The district court has no children: count 0, results []."""
    district = Organization.objects.get(code="PATNA_DISTRICT_COURT")

    response = client.get(reverse("organization-children", args=[district.pk]))

    assert response.status_code == 200
    body = response.json()
    assert body["count"] == 0
    assert body["results"] == []
