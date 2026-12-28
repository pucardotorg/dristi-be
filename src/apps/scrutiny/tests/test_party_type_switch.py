"""Changing a party between an individual and an institution in a correction (#572, spec 0021 #4.1)."""

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.cases.models import (
    CaseContact,
    CaseDocument,
    CaseParticipant,
    CaseStatus,
    ContactType,
    ParticipantRole,
    PoaMandate,
    Representation,
    UpfrontProcessChoice,
)
from apps.cases.services.contacts import contacts_of
from apps.parties.models import Institution, Person
from apps.parties.tests.factories import ADDRESS_DEFAULTS, make_address, make_institution
from apps.scrutiny import ports, selectors
from apps.scrutiny.enums import FlagStatus, FlagTarget
from apps.scrutiny.services import flags, responses, rounds
from apps.users.models import AdvocateProfile, ApprovalStatus

from .factories import add_address, draft_field, enter, make_user, open_round

pytestmark = pytest.mark.django_db

COMPLAINANT, ACCUSED = ParticipantRole.COMPLAINANT, ParticipantRole.ACCUSED
TYPE_REF = {COMPLAINANT: "LIT-2[0]", ACCUSED: "ACC-1[0]"}
OTHER_ADDRESS = {**ADDRESS_DEFAULTS, "line1": "9 Company Road"}


def to_institution(role, **body):
    """A complete switch to an institution, with the person acting for it."""
    institution = {
        "entity_type": "PRIVATE_LIMITED_COMPANY",
        "entity_name": "ABC Pvt Ltd",
        "mobile_numbers": ["080-22334455"],
        "addresses": [OTHER_ADDRESS],
    }
    if role == COMPLAINANT:
        institution["pan"] = "AAACA1234A"
    return {
        "litigant_type": "INSTITUTION",
        "institution": institution,
        "person": {"name": "Ravi", "age": 45},
        "designation": "Director",
        "mobile_numbers": ["+919812300001"],
        "addresses": [ADDRESS_DEFAULTS],
        **body,
    }


def to_individual(**body):
    return {
        "litigant_type": "INDIVIDUAL",
        "person": {"name": "Meena", "age": 50},
        "mobile_numbers": ["+919812300002"],
        "addresses": [ADDRESS_DEFAULTS],
        **body,
    }


def party(case, role, ordinal=1):
    return CaseParticipant.objects.active().get(case=case, role=role, ordinal=ordinal)


def patch(filer, participant, body):
    client = APIClient()
    client.force_authenticate(filer)
    url = reverse("case-participant-detail", args=[participant.case_id, participant.pk])
    return client.patch(url, body, format="json")


def codes(response):
    return {error.get("field"): error["code"] for error in response.json()["errors"]}


def make_company(case, role):
    """Turn the party of ``role`` into an institution, as it was filed."""
    participant = party(case, role)
    institution = make_institution(entity_name="Old Co")
    CaseContact.objects.filter(case_participant=participant).update(institution=institution)
    participant.institution = institution
    participant.entity_name_at_filing = "Old Co"
    participant.designation_at_filing = "Manager"
    participant.save()
    CaseContact.objects.create(
        case=case,
        institution=institution,
        contact_type=ContactType.ADDRESS,
        address=make_address(line1="1 Old Road"),
        ordinal=1,
    )
    return participant


def send_back(case, officer, *refs):
    raised = [draft_field(case, officer, ref, note="Please correct this.")[0] for ref in refs]
    rounds.send_back(case.pk, officer)
    return raised


def shown(case, officer, section_id):
    """Return ``{ref: value}`` of one section of the officer's screen."""
    detail = selectors.scrutiny_detail(case, open_round(case), officer)
    section = next(row for row in detail["sections"] if row["id"] == section_id)
    return {
        field["ref"]: field["value"] for group in section["groups"] for field in group["fields"]
    }


@pytest.mark.parametrize("role", [COMPLAINANT, ACCUSED])
def test_a_flagged_individual_becomes_an_institution(case, officer, filer, role):
    participant = party(case, role)
    documents = set(participant.documents.values_list("pk", flat=True))
    old_person = participant.person
    (flag,) = send_back(case, officer, TYPE_REF[role])

    response = patch(filer, participant, to_institution(role))

    assert response.status_code == 200, response.json()
    changed = party(case, role)
    assert (changed.pk, changed.ordinal) == (participant.pk, 1)
    assert (changed.name_at_filing, changed.entity_name_at_filing) == ("Ravi", "ABC Pvt Ltd")
    assert changed.designation_at_filing == "Director"
    assert changed.is_party_in_person == participant.is_party_in_person
    assert set(changed.documents.values_list("pk", flat=True)) == documents
    own, of_institution = contacts_of(changed)
    assert {row.value for row in own if row.value} == {"+919812300001"}
    assert {row.value for row in of_institution if row.value} == {"080-22334455"}
    # The old person may be on other cases, so is left as it was.
    assert Person.objects.get(pk=old_person.pk).name == old_person.name

    flag.refresh_from_db()
    assert flag.status == FlagStatus.RESPONDED
    responses.submit_correction(case.pk, filer)
    case.refresh_from_db()
    assert case.status == CaseStatus.PENDING_SIGN
    enter(case, CaseStatus.UNDER_SCRUTINY)
    section = TYPE_REF[role].split("-")[0]
    assert shown(case, officer, section)[TYPE_REF[role]] == "INSTITUTION"


@pytest.mark.parametrize("role", [COMPLAINANT, ACCUSED])
def test_a_flagged_institution_becomes_an_individual(case, officer, filer, role):
    participant = make_company(case, role)
    institution = participant.institution
    send_back(case, officer, TYPE_REF[role])

    response = patch(filer, participant, to_individual())

    assert response.status_code == 200, response.json()
    changed = party(case, role)
    assert changed.pk == participant.pk
    assert (changed.institution_id, changed.entity_name_at_filing) == (None, None)
    assert (changed.name_at_filing, changed.designation_at_filing) == ("Meena", None)
    assert not CaseContact.objects.active().filter(case=case, institution=institution).exists()
    # What was filed is kept, and so is the row other cases may share.
    assert CaseContact.objects.filter(case=case, institution=institution).exists()
    assert Institution.objects.get(pk=institution.pk).entity_name == "Old Co"
    responses.submit_correction(case.pk, filer)
    enter(case, CaseStatus.UNDER_SCRUTINY)
    section = TYPE_REF[role].split("-")[0]
    assert shown(case, officer, section)[TYPE_REF[role]] == "INDIVIDUAL"


def test_flags_on_the_old_types_fields_are_answered_too(case, officer, filer):
    raised = send_back(case, officer, "LIT-2[0]", "LIT-4[0]")

    assert patch(filer, party(case, COMPLAINANT), to_institution(COMPLAINANT)).status_code == 200

    for flag in raised:
        flag.refresh_from_db()
        assert flag.status == FlagStatus.RESPONDED
    responses.submit_correction(case.pk, filer)
    enter(case, CaseStatus.UNDER_SCRUTINY)
    fields = shown(case, officer, "LIT")
    assert "LIT-4[0]" not in fields
    assert fields["LIT-18[0]"] == "ABC Pvt Ltd"


def test_the_section_flag_opens_the_type_too(case, officer, filer):
    flags.draft(
        case.pk, officer, target_type=FlagTarget.SECTION, target_ref="ACC", note="Wrong party."
    )
    rounds.send_back(case.pk, officer)

    assert patch(filer, party(case, ACCUSED), to_institution(ACCUSED)).status_code == 200


def test_the_type_may_be_changed_back(case, officer, filer):
    send_back(case, officer, "LIT-2[0]")
    participant = party(case, COMPLAINANT)

    assert patch(filer, participant, to_institution(COMPLAINANT)).status_code == 200
    response = patch(filer, participant, to_individual())

    assert response.status_code == 200, response.json()
    responses.submit_correction(case.pk, filer)


@pytest.mark.parametrize("ref", ["LIT-4[0]", "ACC-1[0]"])
def test_a_flag_on_another_field_or_party_does_not_open_the_type(case, officer, filer, ref):
    (flag,) = send_back(case, officer, ref)
    participant = party(case, COMPLAINANT)

    response = patch(filer, participant, to_institution(COMPLAINANT))

    assert response.status_code == 409
    assert codes(response) == {"litigant_type": "E07029"}
    assert party(case, COMPLAINANT).institution_id is None
    flag.refresh_from_db()
    assert flag.status == FlagStatus.RAISED


def test_only_the_flagged_accused_may_change(case, officer, filer):
    second = CaseParticipant.objects.create(
        case=case,
        person=Person.objects.create(name="Second"),
        role=ACCUSED,
        ordinal=2,
        name_at_filing="Second",
        resides_within_jurisdiction=True,
    )
    add_address(second)
    send_back(case, officer, "ACC-1[1]")

    assert codes(patch(filer, party(case, ACCUSED), to_institution(ACCUSED))) == {
        "litigant_type": "E07029"
    }
    assert patch(filer, second, to_institution(ACCUSED)).status_code == 200


def test_an_institution_without_a_type_change_is_still_refused(case, officer, filer):
    send_back(case, officer, "LIT-2[0]")

    response = patch(
        filer, party(case, COMPLAINANT), {"institution": {"entity_name": "ABC Pvt Ltd"}}
    )

    assert response.status_code == 400
    assert codes(response) == {"institution": "E07023"}


def test_the_partys_own_type_is_an_ordinary_edit(case, officer, filer):
    send_back(case, officer, "LIT-2[0]")
    participant = party(case, COMPLAINANT)

    response = patch(
        filer, participant, {"litigant_type": "INDIVIDUAL", "name_at_filing": "Corrected"}
    )

    assert response.status_code == 200
    changed = party(case, COMPLAINANT)
    assert (changed.name_at_filing, changed.person_id) == ("Corrected", participant.person_id)
    # Alone it changes nothing, so it must not answer the flag.
    assert patch(filer, participant, {"litigant_type": "INDIVIDUAL"}).status_code == 400


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ({"institution": None}, {"institution"}),
        ({"person": None}, {"person"}),
        ({"name_at_filing": "Ravi"}, {"name_at_filing"}),
        ({"poa_given": True}, {"poa_given"}),
        ({"permanent_address": ADDRESS_DEFAULTS}, {"permanent_address"}),
    ],
)
def test_a_body_that_does_not_fit_the_new_type_changes_nothing(
    case, officer, filer, body, expected
):
    send_back(case, officer, "LIT-2[0]")
    sent = {**to_institution(COMPLAINANT), **body}
    sent = {key: value for key, value in sent.items() if value is not None}

    response = patch(filer, party(case, COMPLAINANT), sent)

    assert response.status_code == 400
    assert set(codes(response)) == expected
    assert party(case, COMPLAINANT).institution_id is None


def test_an_individual_takes_no_institution(case, officer, filer):
    make_company(case, ACCUSED)
    send_back(case, officer, "ACC-1[0]")
    body = to_individual(institution={"entity_name": "ABC Pvt Ltd"})

    assert codes(patch(filer, party(case, ACCUSED), body)) == {"institution": "E07023"}


def test_the_power_of_attorney_ends_and_the_advocate_stays(case, officer, filer):
    participant = party(case, COMPLAINANT)
    participant.is_party_in_person = False
    participant.poa_given = True
    participant.save()
    add_permanent = CaseContact.objects.create(
        case=case,
        case_participant=participant,
        contact_type=ContactType.PERMANENT_ADDRESS,
        address=make_address(line1="Old home"),
        ordinal=1,
    )
    holder = CaseParticipant.objects.create(
        case=case,
        person=Person.objects.create(name="Holder"),
        role=ParticipantRole.POA_HOLDER,
        ordinal=1,
        name_at_filing="Holder",
    )
    mandate = PoaMandate.objects.create(
        case=case, poa_participant=holder, represented_participant=participant
    )
    advocate = AdvocateProfile.objects.create(
        user=make_user(name="Advocate"),
        bar_registration_id="K/1/2020",
        approval_status=ApprovalStatus.ACCEPTED,
    )
    representation = Representation.objects.create(
        case=case, advocate=advocate, case_participant=participant
    )
    send_back(case, officer, "LIT-2[0]")

    response = patch(filer, participant, to_institution(COMPLAINANT))

    assert response.status_code == 200, response.json()
    for row in (add_permanent, holder, mandate, representation):
        row.refresh_from_db()
    assert not add_permanent.is_active
    assert not holder.is_active
    assert not mandate.is_active
    assert mandate.revoked_at is not None
    assert representation.is_active
    assert party(case, COMPLAINANT).poa_given is None


def test_a_party_cannot_become_its_own_advocate(case, officer, filer):
    participant = party(case, COMPLAINANT)
    participant.is_party_in_person = False
    participant.save()
    advocate = AdvocateProfile.objects.create(
        user=filer, bar_registration_id="K/2/2020", approval_status=ApprovalStatus.ACCEPTED
    )
    Representation.objects.create(case=case, advocate=advocate, case_participant=participant)
    send_back(case, officer, "LIT-2[0]")
    body = to_institution(COMPLAINANT)
    del body["person"]

    response = patch(filer, participant, {**body, "self": True})

    assert codes(response) == {"self": "E07018"}
    assert party(case, COMPLAINANT).institution_id is None


def test_the_process_choices_of_the_old_addresses_go(case, officer, filer):
    participant = party(case, ACCUSED)
    address = CaseContact.objects.get(
        case_participant=participant, contact_type=ContactType.ADDRESS
    ).address_id
    UpfrontProcessChoice.objects.create(
        case=case,
        case_participant=participant,
        process_type="SUMMONS",
        rounds=1,
        address_ids=[str(address)],
    )
    send_back(case, officer, "ACC-1[0]")

    assert patch(filer, participant, to_institution(ACCUSED)).status_code == 200

    assert not UpfrontProcessChoice.objects.filter(case_participant=participant).exists()
    responses.submit_correction(case.pk, filer)


def test_an_unknown_contact_declaration_goes_with_the_institution(case, officer, filer):
    participant = make_company(case, ACCUSED)
    participant.institution_contact_details_unknown_declared = True
    participant.save()
    send_back(case, officer, "ACC-1[0]")

    assert patch(filer, participant, to_individual()).status_code == 200
    assert not party(case, ACCUSED).institution_contact_details_unknown_declared


def test_one_of_several_representatives_cannot_become_an_individual(case, officer, filer):
    participant = make_company(case, ACCUSED)
    other = CaseParticipant.objects.create(
        case=case,
        person=Person.objects.create(name="Other director"),
        institution=participant.institution,
        entity_name_at_filing="Old Co",
        role=ACCUSED,
        ordinal=2,
        name_at_filing="Other director",
        resides_within_jurisdiction=True,
    )
    add_address(other)
    send_back(case, officer, "ACC-1[0]")

    response = patch(filer, participant, to_individual())

    assert response.status_code == 400
    assert codes(response) == {"litigant_type": "E07023"}
    assert party(case, ACCUSED).institution_id == participant.institution_id


def test_the_other_sides_institution_is_refused(case, officer, filer):
    institution = make_company(case, ACCUSED).institution
    institution.pan = "AAACA1234A"
    institution.pan_cin_skip_declared = False
    institution.save()
    send_back(case, officer, "LIT-2[0]")

    response = patch(filer, party(case, COMPLAINANT), to_institution(COMPLAINANT))

    assert response.status_code == 400
    assert party(case, COMPLAINANT).institution_id is None
    assert CaseDocument.objects.active().filter(case=case).exists()


def test_the_registration_send_back_opens_the_type(case, filer, officer):
    """A send back that opens everything (``ALL``) opens the type too."""
    send_back(case, officer, "ACC-2[0]")
    scope = ports.correction_scope(case)
    ports.open_for_correction(case, {**scope, "mode": "ALL"}, scope["round_id"])

    assert patch(filer, party(case, COMPLAINANT), to_institution(COMPLAINANT)).status_code == 200
