"""Police-station suggestions for a district (spec 0007 §9, issue #250).

The list is a suggestion only; filing never checks it. These rows pin the read
contract: only the district's active stations, each with its police district,
and a whole district loadable in one request.
"""

import pytest
from django.urls import reverse

from .conftest import seed_module

pytestmark = pytest.mark.django_db


@pytest.fixture(scope="module")
def seeded_locations(django_db_setup, django_db_blocker):
    """Seed the chain plus the station districts once for the module."""
    with seed_module(django_db_blocker, "locations.toml", "police_stations.toml"):
        yield


def stations(client, district):
    """List a district's active police stations as the suggestion dropdown does."""
    return client.get(
        reverse("location-list"),
        {
            "parent_code": district,
            "location_type": "police_station",
            "is_active": "true",
            "page_size": 100,
        },
    )


@pytest.mark.scenario("LOC-POLICE-1")
def test_a_districts_active_stations_are_suggested(client, seeded_locations):
    """Exactly the active district stations, each with its police district."""
    body = stations(client, "IN_KL_TSR").json()

    assert body["count"] == 1
    (station,) = body["results"]
    assert station["code"] == "15996001"
    assert station["additional_attributes"]["police_district"] == "THRISSUR CITY"
    # The inactive station and the state-wide railway unit under IN_KL are absent.
    assert "15996002" not in [row["code"] for row in body["results"]]


@pytest.mark.scenario("LOC-POLICE-2")
def test_pincode_prefill_then_station_suggestion(client, seeded_locations):
    """The two-call sequence: resolve the pincode's district, then list its stations."""
    chain = client.get(
        reverse("location-by-code-ancestors", args=["PIN_680001"]), {"is_active": "true"}
    ).json()["data"]
    district = next(row for row in chain if row["location_type"] == "district")
    assert district["code"] == "IN_KL_TSR"

    body = stations(client, district["code"]).json()

    assert [row["code"] for row in body["results"]] == ["15996001"]


@pytest.mark.scenario("LOC-POLICE-3")
def test_a_whole_district_loads_in_one_request(client, seeded_locations):
    """Twenty-five stations fit one page — the default page size would split them."""
    body = stations(client, "IN_KL_KZD").json()

    assert body["count"] == 25
    assert len(body["results"]) == 25
    assert body["next"] is None
