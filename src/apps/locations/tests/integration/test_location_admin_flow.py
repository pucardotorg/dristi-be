"""Admin changes drive API behavior (spec 0007 §5; spec 0037 §5).

Every beat POSTs the real admin form with a ``force_login`` superuser — never
``objects.update()`` behind the admin's back (anti-pattern 4).
"""

import pytest
from django.urls import reverse

from apps.locations.models import Location

from .conftest import location_form_data, seed_module

pytestmark = pytest.mark.django_db


@pytest.fixture(scope="module")
def seeded_locations(django_db_setup, django_db_blocker):
    """Seed the IN → IN_KL → IN_KL_ERN → PIN_682001 chain once for the module."""
    with seed_module(django_db_blocker, "locations.toml"):
        yield


@pytest.mark.scenario("LOC-ADMIN-1")
def test_deactivating_a_state_hides_its_children_routes(client, admin_client, seeded_locations):
    """Children routes 404; the plain fetch still shows the state, marked inactive."""
    state = Location.objects.get(code="IN_KL")

    response = admin_client.post(
        reverse("admin:locations_location_change", args=[state.pk]),
        location_form_data(state),  # no is_active key: the checkbox is unchecked
    )

    assert response.status_code == 302
    assert client.get(reverse("location-children", args=[state.pk])).status_code == 404
    assert client.get(reverse("location-by-code-children", args=["IN_KL"])).status_code == 404
    body = client.get(reverse("location-by-code", args=["IN_KL"])).json()
    assert body["is_active"] is False
    assert (
        client.get(reverse("location-by-code", args=["IN_KL"]), {"is_active": "true"}).status_code
        == 404
    )


@pytest.mark.scenario("LOC-ADMIN-2")
def test_deleting_a_state_with_districts_is_refused(client, admin_client, seeded_locations):
    """parent is PROTECT: the admin shows its protected-children page and deletes nothing."""
    state = Location.objects.get(code="IN_KL")

    response = admin_client.post(
        reverse("admin:locations_location_delete", args=[state.pk]),
        {"post": "yes"},
        follow=True,
    )

    content = response.content.decode()
    assert "Cannot delete" in content  # Django's protected-relations page
    assert "IN_KL_ERN" in content  # naming the child that protects it
    assert Location.objects.filter(code__in=["IN_KL", "IN_KL_ERN"]).count() == 2
    assert client.get(reverse("location-by-code", args=["IN_KL"])).status_code == 200
    assert client.get(reverse("location-by-code", args=["IN_KL_ERN"])).status_code == 200


@pytest.mark.scenario("LOC-ADMIN-3")
def test_deleting_a_leaf_pincode_succeeds(client, admin_client, seeded_locations):
    """A leaf has no children to protect; the by-code fetch is a 404 afterwards."""
    pincode = Location.objects.get(code="PIN_682001")

    response = admin_client.post(
        reverse("admin:locations_location_delete", args=[pincode.pk]), {"post": "yes"}
    )

    assert response.status_code == 302
    assert client.get(reverse("location-by-code", args=["PIN_682001"])).status_code == 404


BAD_ADD_FORMS = [
    (
        "pincode-under-state",
        {
            "code": "PIN_600001",
            "name": "600001",
            "location_type": "pincode",
            "parent": "IN_KL",
        },
        "A pincode must be under a district.",
    ),
    (
        "anything-under-a-pincode",
        {
            "code": "EXTRA_PLACE",
            "name": "Extra place",
            "location_type": "district",
            "parent": "PIN_682001",
        },
        "A pincode cannot have locations under it.",
    ),
    (
        "bank-without-an-ifsc",
        {
            "code": "NOT_AN_IFSC",
            "name": "Not a bank",
            "location_type": "bank",
            "parent": "IN_KL_ERN",
        },
        "code must be its IFSC",  # apostrophe-free: the page HTML-escapes them
    ),
    (
        "police-station-without-an-8-digit-code",
        {
            "code": "PS001",
            "name": "Police",
            "location_type": "police_station",
            "parent": "IN_KL_ERN",
        },
        "code must be its 8-digit code",
    ),
    (
        "lowercase-code",
        {"code": "in_kl", "name": "lowercase", "location_type": "state", "parent": "IN"},
        "Must be uppercase snake_case",
    ),
]


@pytest.mark.scenario("LOC-ADMIN-4")
@pytest.mark.parametrize(
    ("form", "message"),
    [(form, message) for _, form, message in BAD_ADD_FORMS],
    ids=[i for i, _, _ in BAD_ADD_FORMS],
)
def test_the_admin_add_form_enforces_the_hierarchy_rules(
    client, admin_client, seeded_locations, form, message
):
    """clean() holds on the admin surface: a field error, nothing saved, API unchanged."""
    form = dict(form)
    parent = Location.objects.get(code=form.pop("parent"))

    response = admin_client.post(
        reverse("admin:locations_location_add"),
        {"short_name": "", **form, "parent": str(parent.pk)},
    )

    assert response.status_code == 200
    assert message in response.content.decode()
    assert not Location.objects.filter(code=form["code"]).exists()
    assert client.get(reverse("location-by-code", args=[form["code"]])).status_code == 404


@pytest.mark.scenario("LOC-ADMIN-5")
def test_a_district_holding_pincodes_must_stay_a_district(client, admin_client, seeded_locations):
    """Re-typing the district is refused, and the pincodes' lookups keep resolving."""
    district = Location.objects.get(code="IN_KL_ERN")

    response = admin_client.post(
        reverse("admin:locations_location_change", args=[district.pk]),
        location_form_data(district, location_type="state", is_active="on"),
    )

    assert response.status_code == 200
    assert "A location with pincodes under it must stay a district." in response.content.decode()
    district.refresh_from_db()
    assert district.location_type == "district"
    assert (
        client.get(
            reverse("location-by-code-ancestors", args=["PIN_682001"]), {"is_active": "true"}
        ).status_code
        == 200
    )
