"""Court staff reading a filed case through the cases API (spec 0029 #10.3, ``RLE-06``).

Before a courtroom is chosen, anyone allowed an establishment action at the
case's establishment reads it; once the Scrutiny officer has chosen one, the
staff on that courtroom's list do. Reading gives no right to change the filing.
"""

import pytest
from django.contrib.auth.models import Permission
from django.urls import reverse

from apps.cases.models import Case, CaseStatus
from apps.cases.tests.conftest import CHEQUE_INFO
from apps.scrutiny.services import rounds

from .factories import CASE_REGISTERER, draft_field, make_paid_case, make_user, place_at
from .test_api import client_for

pytestmark = pytest.mark.django_db

# The filing's read endpoints, each taking the case id.
READS = (
    "case-detail",
    "case-details",
    "case-document-list",
    "case-evidence-list",
    "case-participant-list",
    "case-representation-list",
    "case-poa-mandate-list",
    "case-affidavit",
)


def reads(user, case):
    """Return ``{url name: status}`` for ``user`` reading every endpoint of ``case``."""
    client = client_for(user)
    return {name: client.get(reverse(name, args=[case.pk])).status_code for name in READS}


def all_found(user, case):
    return set(reads(user, case).values()) == {200}


def none_found(user, case):
    return set(reads(user, case).values()) == {404}


@pytest.fixture
def courtroom(establishment):
    return establishment.children.get()


def test_entering_scrutiny_records_the_establishment(case, establishment):
    case.refresh_from_db()
    assert case.establishment_id == establishment.pk


def test_establishment_staff_read_a_case_under_scrutiny(case, officer, registerer):
    assert all_found(officer, case)
    assert all_found(registerer, case)


def test_establishment_staff_read_a_case_sent_back_for_correction(case, officer):
    draft_field(case, officer, "CHQ-3[0]")
    rounds.send_back(case.pk, officer)
    case.refresh_from_db()
    assert case.status == CaseStatus.PENDING_CORRECTION

    assert all_found(officer, case)


def test_a_case_not_yet_filed_has_no_court_reader(filer, officer, establishment):
    unsubmitted = make_paid_case(filer, establishment)

    assert unsubmitted.establishment_id is None
    assert none_found(officer, unsubmitted)


def test_another_establishments_staff_do_not_read_it(case, other_establishment):
    elsewhere = make_user(CASE_REGISTERER, at=other_establishment)

    assert none_found(elsewhere, case)


def test_a_case_moved_to_another_establishment_is_read_there(case, officer, other_establishment):
    place_at(case, other_establishment)
    there = make_user(CASE_REGISTERER, at=other_establishment)

    assert all_found(there, case)
    assert none_found(officer, case)


def test_establishment_staff_read_it_while_it_waits_to_be_registered(
    case, officer, registerer, courtroom
):
    # Registration happens at the establishment (SCR-07), after Forward chose the courtroom.
    rounds.forward(case.pk, officer)
    case.refresh_from_db()
    assert (case.status, case.court_id) == (CaseStatus.PENDING_REGISTRATION, courtroom.pk)

    assert all_found(registerer, case)
    assert all_found(officer, case)


def test_once_registered_the_courtrooms_staff_read_it(case, officer, registerer, courtroom):
    on_the_list = make_user(CASE_REGISTERER, at=courtroom)
    assert all_found(on_the_list, case)  # an action at a courtroom reads at its establishment
    rounds.forward(case.pk, officer)
    rounds.register(case.pk, registerer)
    case.refresh_from_db()
    assert case.status == CaseStatus.REGISTERED

    assert all_found(on_the_list, case)


def test_once_registered_establishment_staff_off_the_courtrooms_list_do_not(
    case, officer, registerer
):
    # The courtroom takes over from Cognisance (scrutiny PRD §4); whether the
    # establishment's staff keep reading after that is open (spec 0029 P-5).
    rounds.forward(case.pk, officer)
    rounds.register(case.pk, registerer)

    assert none_found(officer, case)
    assert none_found(registerer, case)


def test_court_staff_cannot_change_the_filing(case, officer):
    client = client_for(officer)
    section = reverse("case-details-section", args=[case.pk, "jurisdiction_limitation"])
    evidence = reverse("case-evidence-list", args=[case.pk])

    assert client.put(section, {}, format="json").status_code == 404
    cheque = {"evidence_type": "CHEQUE", "evidence_info": CHEQUE_INFO}
    assert client.post(evidence, cheque, format="json").status_code == 404
    to_draft = reverse("case-return-to-draft", args=[case.pk])
    assert client.post(to_draft, {"reason": "Fix it."}, format="json").status_code == 404
    assert Case.objects.get(pk=case.pk).status == CaseStatus.UNDER_SCRUTINY


def test_the_view_case_permission_reads_nothing(case):
    holder = make_user()
    holder.user_permissions.add(Permission.objects.get(codename="view_case"))

    assert none_found(holder, case)
