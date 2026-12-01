"""Admin changes drive API behavior (spec 0008 §6; spec 0037 §5).

Every beat POSTs the real admin form with a ``force_login`` superuser — never
``objects.update()`` behind the admin's back (anti-pattern 4).
"""

import pytest
from django.urls import reverse

from apps.locations.models import Location
from apps.organizations.models import Organization

from .conftest import inline_management_data, organization_form_data

pytestmark = pytest.mark.django_db

ADD_FORM = {
    **inline_management_data(),
    "code": "NEW_ORG",
    "organization_type": "district_court",
    "name": "New Organization",
    "short_name": "",
    "description": "",
    "parent": "",
}


@pytest.mark.scenario("ORG-ADMIN-1")
def test_an_active_organization_needs_a_jurisdiction(client, admin_client, seeded_tree):
    """The add form refuses an active organization with no jurisdictions; nothing is created."""
    response = admin_client.post(
        reverse("admin:organizations_organization_add"),
        {**ADD_FORM, "is_active": "on", "jurisdictions": []},
    )

    assert response.status_code == 200
    assert "Active organizations must have at least one jurisdiction location." in (
        response.content.decode()
    )
    assert not Organization.objects.filter(code="NEW_ORG").exists()
    assert client.get(reverse("organization-by-code", args=["NEW_ORG"])).status_code == 404


@pytest.mark.scenario("ORG-ADMIN-2")
def test_an_inactive_organization_needs_no_jurisdiction(client, admin_client, seeded_tree):
    """The same form saves when is_active is unchecked, and the API filters it accordingly."""
    response = admin_client.post(
        reverse("admin:organizations_organization_add"), {**ADD_FORM, "jurisdictions": []}
    )

    assert response.status_code == 302
    active = client.get(reverse("organization-list"), {"is_active": "true"}).json()
    inactive = client.get(reverse("organization-list"), {"is_active": "false"}).json()
    assert "NEW_ORG" not in [row["code"] for row in active["results"]]
    assert "NEW_ORG" in [row["code"] for row in inactive["results"]]


@pytest.mark.scenario("ORG-ADMIN-3")
def test_the_jurisdictions_picker_offers_administrative_areas_only(admin_client, seeded_tree):
    """Pincodes, banks and police stations never appear as jurisdiction choices."""
    response = admin_client.get(reverse("admin:organizations_organization_add"))

    content = response.content.decode()
    offered = set()
    for code in ("IN", "BR", "PATNA", "PIN_800001", "SBIN0001234", "15999001"):
        location = Location.objects.get(code=code)
        if f'value="{location.pk}"' in content:
            offered.add(code)
    assert offered == {"IN", "BR", "PATNA"}


@pytest.mark.scenario("ORG-ADMIN-4")
def test_changing_jurisdictions_shows_up_on_the_api(client, admin_client, seeded_tree):
    """The change-view POST remaps; the fetch and the jurisdictions endpoint agree."""
    bihar = Location.objects.get(code="BR")
    organization = Organization.objects.get(code="PATNA_DISTRICT_COURT")

    response = admin_client.post(
        reverse("admin:organizations_organization_change", args=[organization.pk]),
        organization_form_data(organization, jurisdictions=[str(bihar.pk)]),
    )

    assert response.status_code == 302
    body = client.get(reverse("organization-by-code", args=["PATNA_DISTRICT_COURT"])).json()
    assert body["jurisdiction_codes"] == ["BR"]
    listed = client.get(
        reverse("organization-by-code-jurisdictions", args=["PATNA_DISTRICT_COURT"])
    ).json()
    assert [row["code"] for row in listed["results"]] == ["BR"]


@pytest.mark.scenario("ORG-ADMIN-5")
def test_deactivating_a_parent_keeps_its_children_routes(client, admin_client, seeded_tree):
    """The parent leaves the active list; its children are listed regardless."""
    parent = Organization.objects.get(code="PATNA_HIGH_COURT")

    response = admin_client.post(
        reverse("admin:organizations_organization_change", args=[parent.pk]),
        organization_form_data(parent),  # no is_active key: unchecked
    )

    assert response.status_code == 302
    active = client.get(reverse("organization-list"), {"is_active": "true"}).json()
    inactive = client.get(reverse("organization-list"), {"is_active": "false"}).json()
    assert "PATNA_HIGH_COURT" not in [row["code"] for row in active["results"]]
    assert "PATNA_HIGH_COURT" in [row["code"] for row in inactive["results"]]
    children = client.get(
        reverse("organization-by-code-children", args=["PATNA_HIGH_COURT"])
    ).json()
    assert [row["code"] for row in children["results"]] == ["PATNA_DISTRICT_COURT"]


@pytest.mark.scenario("ORG-ADMIN-6")
def test_deleting_a_parent_is_refused(client, admin_client, seeded_tree):
    """parent is PROTECT: Django's stock delete view shows the protected-relations page."""
    parent = Organization.objects.get(code="PATNA_HIGH_COURT")

    response = admin_client.post(
        reverse("admin:organizations_organization_delete", args=[parent.pk]),
        {"post": "yes"},
        follow=True,
    )

    content = response.content.decode()
    assert "Cannot delete" in content
    assert "PATNA_DISTRICT_COURT" in content  # naming the child that protects it
    assert (
        Organization.objects.filter(code__in=["PATNA_HIGH_COURT", "PATNA_DISTRICT_COURT"]).count()
        == 2
    )
    assert client.get(reverse("organization-by-code", args=["PATNA_HIGH_COURT"])).status_code == 200


@pytest.mark.scenario("ORG-ADMIN-7")
def test_a_circular_parent_chain_is_rejected(client, admin_client, seeded_tree):
    """Re-parenting a court under its own descendant is a form error; the tree stands."""
    parent = Organization.objects.get(code="PATNA_HIGH_COURT")
    descendant = Organization.objects.get(code="PATNA_DISTRICT_COURT")

    response = admin_client.post(
        reverse("admin:organizations_organization_change", args=[parent.pk]),
        organization_form_data(parent, parent=str(descendant.pk)),
    )

    assert response.status_code == 200
    assert "Circular parent chain detected." in response.content.decode()
    parent.refresh_from_db()
    assert parent.parent.code == "SUPREME_COURT_INDIA"
    chain = client.get(
        reverse("organization-by-code-ancestors", args=["PATNA_DISTRICT_COURT"])
    ).json()
    assert [row["code"] for row in chain["data"]] == ["SUPREME_COURT_INDIA", "PATNA_HIGH_COURT"]
