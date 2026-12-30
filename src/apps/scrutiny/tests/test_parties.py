"""Parties, prayer and affidavit on the scrutiny detail, and their correction (spec 0024 #3.2, #5, #7.2)."""

import pytest
from rest_framework.test import APIClient

from apps.api.errors import BusinessError
from apps.cases import errors as case_errors
from apps.cases.models import (
    CaseContact,
    CaseDocument,
    CaseParticipant,
    ComplaintSigningPackage,
    ContactType,
    ParticipantRole,
    PoaMandate,
    Representation,
    SigningPackageStatus,
    Witness,
    WitnessSide,
)
from apps.cases.services import complaint_pdf, participants
from apps.cases.services import services as case_services
from apps.cases.services.case_types import DocumentType
from apps.files.tests.factories import make_file
from apps.parties.models import Person
from apps.parties.tests.factories import make_address, make_institution
from apps.scrutiny import case_selectors, errors, ports, selectors
from apps.scrutiny.enums import FlagStatus, FlagTarget
from apps.scrutiny.models import ScrutinyFlag
from apps.scrutiny.services import flags, responses, rounds
from apps.users.models import AdvocateProfile, ApprovalStatus

from .factories import (
    add_address,
    code,
    correct_amount,
    draft_field,
    field,
    make_user,
    open_round,
)

pytestmark = pytest.mark.django_db


def sections(case, officer):
    detail = selectors.scrutiny_detail(case, open_round(case), officer)
    return {section["id"]: section for section in detail["sections"]}


def values(section):
    """Return ``{group title: {ref: field}}`` of one section."""
    return {
        group["title"]: {field["ref"]: field for field in group["fields"]}
        for group in section["groups"]
    }


def party(case, role):
    return CaseParticipant.objects.active().get(case=case, role=role, ordinal=1)


def add_individual(case, role, name, ordinal, **kwargs):
    participant = CaseParticipant.objects.create(
        case=case,
        person=Person.objects.create(name=name),
        role=role,
        ordinal=ordinal,
        name_at_filing=name,
        **kwargs,
    )
    add_address(participant)
    return participant


# The detail's sections (#7.2)


@pytest.mark.parametrize(
    ("field_id", "printed"),
    [
        ("LIT-5a", "gender"),
        ("LIT-17", "entity_type"),
        ("LIT-24a", "gender"),
        ("ACC-4", "entity_type"),
        ("CHQ-10", "return_reason"),
        ("LDN-1", "nature_of_debt"),
        ("LDN-3", "mode_of_service"),
        ("LDN-8", "non_delivery_reason"),
        ("LDN-10", "payment_status"),
        ("PRY-5", "adr"),
    ],
)
def test_a_drop_down_reads_as_the_complaint_prints_it(field_id, printed):
    for value, label in complaint_pdf._labels()[printed].items():
        assert ports.value_label(f"{field_id}[0]", value) == label


def test_detail_shows_parties_prayer_and_affidavit(case, officer):
    found = sections(case, officer)
    complainant = party(case, ParticipantRole.COMPLAINANT)
    proof = CaseDocument.objects.get(case=case, document_type=DocumentType.IDENTITY_PROOF)

    # The sections follow the filing form; there is no advocate or witness here.
    assert list(found) == ["LIT", "ACC", "CHQ", "LDN", "JUR", "PRY", "AFF"]
    litigant = values(found["LIT"])["Complainant 1"]
    assert {ref: field["value"] for ref, field in litigant.items()} == {
        "LIT-1[0]": True,
        "LIT-2[0]": "INDIVIDUAL",
        "LIT-3[0]": "+919876543210",
        "LIT-4[0]": "Complainant",
        "LIT-5[0]": 40,
        "LIT-5a[0]": None,
        "LIT-5b[0]": None,
        "LIT-6[0]": None,
        "LIT-7[0]": litigant["LIT-7[0]"]["value"],
        "LIT-8[0]": True,
        "LIT-10[0]": None,
        "LIT-27[0]": "<p>I ask to appear in person.</p>",
    }
    assert litigant["LIT-7[0]"]["value"]["line1"]
    # Name, age and address are read from the complainant's ID card.
    assert {ref for ref, field in litigant.items() if field["source_document_id"]} == {
        "LIT-4[0]",
        "LIT-5[0]",
        "LIT-7[0]",
    }
    assert litigant["LIT-4[0]"]["source_document_id"] == proof.pk
    assert complainant.ordinal == 1

    accused = values(found["ACC"])["Accused 1"]
    assert accused["ACC-1[0]"]["value"] == "INDIVIDUAL"
    assert accused["ACC-2[0]"]["value"] == "Accused"
    assert accused["ACC-6[0]"]["value"] == ["+919812345678"]
    assert len(accused["ACC-8[0]"]["value"]) == 1
    assert accused["ACC-24[0]"]["value"] is True

    prayer = values(found["PRY"])["Prayer"]
    assert prayer["PRY-5"]["value"] == "NO"
    # A drop-down value has its label next to its code; no other value has one.
    assert prayer["PRY-5"]["value_label"] == "No"
    assert litigant["LIT-2[0]"]["value_label"] == "Individual"
    assert litigant["LIT-4[0]"]["value_label"] is None
    assert litigant["LIT-5a[0]"]["value_label"] is None
    assert prayer["PRY-2"]["value"] == "Direct the accused to pay interim compensation."
    assert found["AFF"]["title"] == "Affidavit"
    affidavit = values(found["AFF"])["Affidavit"]
    assert affidavit["PRY-4"]["value"] == "<p>The facts above are true.</p>"


def test_detail_shows_institutions_poa_holders_advocates_and_witnesses(case, officer):
    complainant = party(case, ParticipantRole.COMPLAINANT)
    complainant.is_party_in_person = False
    complainant.poa_given = True
    complainant.save()
    CaseContact.objects.create(
        case=case,
        case_participant=complainant,
        contact_type=ContactType.PERMANENT_ADDRESS,
        address=make_address(line1="12 Home Street"),
        ordinal=1,
    )
    holder = add_individual(case, ParticipantRole.POA_HOLDER, "Holder", 1, age_at_filing=50)
    PoaMandate.objects.create(
        case=case, poa_participant=holder, represented_participant=complainant
    )
    institution = make_institution(entity_name="Acme Pvt Ltd", cin="U12345KL2020PTC000001")
    company = CaseParticipant.objects.create(
        case=case,
        person=Person.objects.create(name="Ravi"),
        institution=institution,
        role=ParticipantRole.COMPLAINANT,
        ordinal=2,
        name_at_filing="Ravi",
        entity_name_at_filing="Acme Pvt Ltd",
        designation_at_filing="Director",
    )
    add_individual(
        case, ParticipantRole.ACCUSED, "Second accused", 2, resides_within_jurisdiction=True
    )
    witness = add_individual(case, ParticipantRole.WITNESS, "Witness", 1)
    Witness.objects.create(
        case_participant=witness, side=WitnessSide.COMPLAINANT, what_will_witness_prove="The loan"
    )
    advocate = AdvocateProfile.objects.create(
        user=make_user(name="Meera Nair"),
        bar_registration_id="KL/1/2020",
        approval_status=ApprovalStatus.ACCEPTED,
    )
    for client in (complainant, company):
        Representation.objects.create(case=case, advocate=advocate, case_participant=client)
    vakalatnama = CaseDocument.objects.create(
        case=case,
        document=make_file(),
        document_type=DocumentType.VAKALATNAMA,
        case_participant=company,
    )

    found = sections(case, officer)

    assert list(found) == ["LIT", "ADV", "ACC", "CHQ", "LDN", "JUR", "PRY", "WIT", "AFF"]
    litigants = values(found["LIT"])
    first = litigants["Complainant 1"]
    assert first["LIT-8[0]"]["value"] is False
    assert first["LIT-7[0]"]["value"]["line1"] == "12 Home Street"
    assert first["LIT-10[0]"]["value"] is True
    # The POA holder's fields sit on the record of the complainant they act for.
    assert (first["LIT-12[0]"]["value"], first["LIT-13[0]"]["value"]) == ("Holder", 50)
    assert "LIT-27[0]" not in first
    second = litigants["Complainant 2"]
    assert second["LIT-2[1]"]["value"] == "INSTITUTION"
    assert second["LIT-18[1]"]["value"] == "Acme Pvt Ltd"
    assert second["LIT-18a[1]"]["value"] == "U12345KL2020PTC000001"
    assert (second["LIT-23[1]"]["value"], second["LIT-25a[1]"]["value"]) == ("Ravi", "Director")
    assert "LIT-4[1]" not in second

    # One record per advocate, with every party they act for; an institution by its own name.
    advocate_fields = values(found["ADV"])["Advocate 1"]
    assert advocate_fields["ADV-4[0]"]["value"] == "Meera Nair"
    assert advocate_fields["ADV-3[0]"]["value"] == "KL/1/2020"
    assert advocate_fields["ADV-2[0]"]["value"] == ["Complainant", "Acme Pvt Ltd"]
    assert advocate_fields["ADV-4[0]"]["source_document_id"] == vakalatnama.pk

    assert values(found["ACC"])["Accused 2"]["ACC-2[1]"]["value"] == "Second accused"
    witness_fields = values(found["WIT"])["Witness 1"]
    assert witness_fields["WIT-3[0]"]["value"] == "The loan"


@pytest.mark.parametrize("differs", [False, True])
@pytest.mark.parametrize(
    ("role", "refs"),
    [
        (ParticipantRole.COMPLAINANT, ["LIT-7[0]", "LIT-8[0]", "LIT-9[0]"]),
        (ParticipantRole.POA_HOLDER, ["LIT-14[0]", "LIT-15[0]", "LIT-16[0]"]),
    ],
)
def test_the_permanent_address_comes_first_and_the_current_only_when_it_differs(
    case, officer, role, refs, differs
):
    """The PRD's address order (efiling #5), for a complainant and a POA holder."""
    complainant = party(case, ParticipantRole.COMPLAINANT)
    holder = add_individual(case, ParticipantRole.POA_HOLDER, "Holder", 1)
    PoaMandate.objects.create(
        case=case, poa_participant=holder, represented_participant=complainant
    )
    owner = complainant if role == ParticipantRole.COMPLAINANT else holder
    first_address = CaseContact.objects.get(
        case_participant=owner, contact_type=ContactType.ADDRESS
    ).address.line1
    if differs:
        CaseContact.objects.create(
            case=case,
            case_participant=owner,
            contact_type=ContactType.PERMANENT_ADDRESS,
            address=make_address(line1="12 Home Street"),
            ordinal=1,
        )

    litigant = values(sections(case, officer)["LIT"])["Complainant 1"]

    shown = [
        (ref, field["value"]["line1"] if isinstance(field["value"], dict) else field["value"])
        for ref, field in litigant.items()
        if ref in refs
    ]
    permanent, same, current = refs
    if differs:
        assert shown == [(permanent, "12 Home Street"), (same, False), (current, first_address)]
    else:
        assert shown == [(permanent, first_address), (same, True)]


def declarations(section):
    """Return ``{ref: declaration}`` of the fields of ``section`` that have one."""
    return {
        ref: field["declaration"]
        for group in values(section).values()
        for ref, field in group.items()
        if field["declaration"] is not None
    }


def test_an_accused_persons_unknown_contacts_are_shown_as_declared(case, officer):
    accused = add_individual(
        case,
        ParticipantRole.ACCUSED,
        "Second accused",
        2,
        resides_within_jurisdiction=True,
        contact_details_unknown_declared=True,
    )

    section = sections(case, officer)["ACC"]

    # Only the accused it was declared for, on the empty fields it explains.
    assert declarations(section) == dict.fromkeys(["ACC-6[1]", "ACC-7[1]"], ports.CONTACT_UNKNOWN)
    # The officer flags the empty field itself.
    assert values(section)["Accused 2"]["ACC-6[1]"]["flaggable"] is True

    accused.contact_details_unknown_declared = False
    accused.save()
    assert declarations(sections(case, officer)["ACC"]) == {}


@pytest.mark.parametrize(
    ("of_institution", "of_person", "refs"),
    [
        (False, False, []),
        (True, False, ["ACC-6[1]", "ACC-7[1]"]),
        (False, True, ["ACC-16[1]", "ACC-17[1]"]),
        (True, True, ["ACC-6[1]", "ACC-7[1]", "ACC-16[1]", "ACC-17[1]"]),
    ],
)
def test_an_accused_institution_and_its_person_are_declared_separately(
    case, officer, of_institution, of_person, refs
):
    CaseParticipant.objects.create(
        case=case,
        person=Person.objects.create(name="Anil Menon"),
        institution=make_institution(entity_name="Beta Finance Ltd"),
        role=ParticipantRole.ACCUSED,
        ordinal=2,
        name_at_filing="Anil Menon",
        entity_name_at_filing="Beta Finance Ltd",
        resides_within_jurisdiction=True,
        contact_details_unknown_declared=of_person,
        institution_contact_details_unknown_declared=of_institution,
    )

    assert declarations(sections(case, officer)["ACC"]) == dict.fromkeys(
        refs, ports.CONTACT_UNKNOWN
    )


@pytest.mark.parametrize("cin", [None, "U12345KL2020PTC000001"])
def test_a_complainant_institution_without_cin_or_pan_is_shown_as_declared(case, officer, cin):
    CaseParticipant.objects.create(
        case=case,
        person=Person.objects.create(name="Ravi"),
        institution=make_institution(
            entity_name="Acme Pvt Ltd", pan=None, cin=cin, pan_cin_skip_declared=cin is None
        ),
        role=ParticipantRole.COMPLAINANT,
        ordinal=2,
        name_at_filing="Ravi",
        entity_name_at_filing="Acme Pvt Ltd",
        designation_at_filing="Director",
    )

    expected = {} if cin else {"LIT-18a[1]": ports.NO_CIN_OR_PAN}
    assert declarations(sections(case, officer)["LIT"]) == expected


def test_advocate_for_names_an_accused_institution_once(case, officer):
    """However many of its persons responsible the advocate acts for (ADV-2)."""
    beta = make_institution(entity_name="Beta Finance Ltd")
    persons = [
        CaseParticipant.objects.create(
            case=case,
            person=Person.objects.create(name=name),
            institution=beta,
            role=ParticipantRole.ACCUSED,
            ordinal=ordinal,
            name_at_filing=name,
            entity_name_at_filing="Beta Finance Ltd",
            designation_at_filing="Director",
            resides_within_jurisdiction=True,
        )
        for ordinal, name in ((2, "Anil Menon"), (3, "Priya Nair"))
    ]
    advocate = AdvocateProfile.objects.create(
        user=make_user(name="Meera Nair"),
        bar_registration_id="KL/1/2020",
        approval_status=ApprovalStatus.ACCEPTED,
    )
    for client in (party(case, ParticipantRole.ACCUSED), *persons):
        Representation.objects.create(case=case, advocate=advocate, case_participant=client)

    advocate_fields = values(sections(case, officer)["ADV"])["Advocate 1"]

    assert advocate_fields["ADV-2[0]"]["value"] == ["Accused", "Beta Finance Ltd"]


def test_an_alert_on_a_party_field_points_at_a_field_on_screen(case):
    # The CHECKS rule's CIN/PAN alert names LIT-18a, which must parse and exist.
    assert ports.split_ref("LIT-18a[0]") == ("LIT-18a", 0)
    assert ports.split_ref("LIT-18A[0]") is None
    assert "LIT-18a[0]" not in ports.fields(case)  # the complainant is an individual


def test_an_individual_accused_has_no_age_to_flag(case):
    # The PRD no longer asks the accused's age (ACC-3 was removed).
    catalogue = ports.fields(case)
    assert "ACC-2[0]" in catalogue
    assert not any(ref.startswith("ACC-3[") for ref in catalogue)


def add_address_to(participant, ordinal, **address):
    CaseContact.objects.create(
        case=participant.case,
        case_participant=participant,
        contact_type=ContactType.ADDRESS,
        address=make_address(**address),
        ordinal=ordinal,
    )


def test_police_stations_are_fields_of_their_own(case, officer):
    """The police station is not part of an address (efiling §5): one per address."""
    accused = party(case, ParticipantRole.ACCUSED)
    add_address_to(accused, 2, line1="2 Second Street", police_station="Kochi South")
    company = CaseParticipant.objects.create(
        case=case,
        person=Person.objects.create(name="Ravi"),
        institution=make_institution(entity_name="Drawer Pvt Ltd", cin="U12345KL2020PTC000002"),
        role=ParticipantRole.ACCUSED,
        ordinal=2,
        name_at_filing="Ravi",
        entity_name_at_filing="Drawer Pvt Ltd",
        resides_within_jurisdiction=True,
    )
    add_address_to(company, 1, line1="9 Rep Lane", police_station="Ernakulam North")
    witness = CaseParticipant.objects.create(
        case=case,
        person=Person.objects.create(name="Witness"),
        role=ParticipantRole.WITNESS,
        ordinal=1,
        name_at_filing="Witness",
    )
    Witness.objects.create(case_participant=witness, side=WitnessSide.COMPLAINANT)
    add_address_to(witness, 1, line1="4 Witness Road", police_station="")

    found = sections(case, officer)
    first, second = values(found["ACC"])["Accused 1"], values(found["ACC"])["Accused 2"]
    assert first["ACC-13[0]"]["value"] == ["Cubbon Park", "Kochi South"]
    assert [address["line1"] for address in first["ACC-8[0]"]["value"]] == [
        "12 MG Road",
        "2 Second Street",
    ]
    assert second["ACC-23[1]"]["value"] == ["Ernakulam North"]
    witness_fields = values(found["WIT"])["Witness 1"]
    assert witness_fields["WIT-8[0]"]["value"] == [None]
    addresses = [
        address
        for section in found.values()
        for group in section["groups"]
        for field in group["fields"]
        if field["ref"].split("[")[0] in ("LIT-7", "ACC-8", "ACC-18", "WIT-7")
        for address in (field["value"] if isinstance(field["value"], list) else [field["value"]])
    ]
    assert addresses and not any("police_station" in address for address in addresses)


def test_every_mobile_and_email_of_an_accused_and_a_witness_is_shown(case, officer):
    """They may each have any number of them (efiling ACC-6/7, ACC-16/17, WIT-5/6)."""

    def add(ordinal, contact_type, value, **owner):
        CaseContact.objects.create(
            case=case, contact_type=contact_type, value=value, ordinal=ordinal, **owner
        )

    accused = party(case, ParticipantRole.ACCUSED)
    add(2, ContactType.MOBILE_NUMBER, "+919812345679", case_participant=accused)
    add(1, ContactType.EMAIL, "one@example.com", case_participant=accused)
    add(2, ContactType.EMAIL, "two@example.com", case_participant=accused)
    institution = make_institution(entity_name="Drawer Pvt Ltd", cin="U12345KL2020PTC000002")
    company = add_individual(
        case,
        ParticipantRole.ACCUSED,
        "Ravi",
        2,
        institution=institution,
        entity_name_at_filing="Drawer Pvt Ltd",
        resides_within_jurisdiction=True,
    )
    add(1, ContactType.MOBILE_NUMBER, "+919812345670", institution=institution)
    add(2, ContactType.MOBILE_NUMBER, "+919812345671", institution=institution)
    add(1, ContactType.EMAIL, "office@example.com", institution=institution)
    add(2, ContactType.EMAIL, "legal@example.com", institution=institution)
    add(1, ContactType.MOBILE_NUMBER, "+919812345672", case_participant=company)
    add(2, ContactType.MOBILE_NUMBER, "+919812345673", case_participant=company)
    add(1, ContactType.EMAIL, "ravi@example.com", case_participant=company)
    add(2, ContactType.EMAIL, "ravi.home@example.com", case_participant=company)
    witness = add_individual(case, ParticipantRole.WITNESS, "Witness", 1)
    Witness.objects.create(case_participant=witness, side=WitnessSide.COMPLAINANT)
    add(1, ContactType.MOBILE_NUMBER, "+919812345674", case_participant=witness)
    add(2, ContactType.MOBILE_NUMBER, "+919812345675", case_participant=witness)
    second_witness = add_individual(case, ParticipantRole.WITNESS, "Second witness", 2)
    Witness.objects.create(case_participant=second_witness, side=WitnessSide.COMPLAINANT)
    add(1, ContactType.EMAIL, "w1@example.com", case_participant=second_witness)
    add(2, ContactType.EMAIL, "w2@example.com", case_participant=second_witness)

    found = sections(case, officer)
    shown = {
        ref: field["value"]
        for section in ("ACC", "WIT")
        for group in values(found[section]).values()
        for ref, field in group.items()
        if ref.split("[")[0] in ("ACC-6", "ACC-7", "ACC-16", "ACC-17", "WIT-5", "WIT-6")
    }
    assert shown == {
        "ACC-6[0]": ["+919812345678", "+919812345679"],
        "ACC-7[0]": ["one@example.com", "two@example.com"],
        "ACC-6[1]": ["+919812345670", "+919812345671"],
        "ACC-7[1]": ["office@example.com", "legal@example.com"],
        "ACC-16[1]": ["+919812345672", "+919812345673"],
        "ACC-17[1]": ["ravi@example.com", "ravi.home@example.com"],
        "WIT-5[0]": ["+919812345674", "+919812345675"],
        # None given is an empty list, as for addresses.
        "WIT-6[0]": [],
        "WIT-5[1]": [],
        "WIT-6[1]": ["w1@example.com", "w2@example.com"],
    }

    flag = draft_field(case, officer, "ACC-6[0]", note="The second number is wrong.")[0]
    assert flag.value_at_flag == ["+919812345678", "+919812345679"]


# Flagging (#3.2)


def test_party_fields_are_flagged_by_record(case, officer):
    flag = draft_field(case, officer, "ACC-2[0]", note="Name differs from the notice.")[0]
    assert (flag.target_label, flag.section_id, flag.value_at_flag) == (
        "Full name",
        "ACC",
        "Accused",
    )
    detail = sections(case, officer)
    assert values(detail["ACC"])["Accused 1"]["ACC-2[0]"]["flag_id"] == flag.pk

    with pytest.raises(BusinessError) as excinfo:
        draft_field(case, officer, "ACC-2[1]", note="There is no accused 2.")
    assert code(excinfo) == errors.FLAG_TARGET_UNKNOWN.code


def test_the_affidavit_is_flagged_as_a_field(case, officer):
    flag = draft_field(case, officer, "PRY-4", note="Not signed.")[0]
    assert (flag.target_label, flag.section_id) == ("Affidavit", "AFF")
    section = flags.draft(
        case.pk, officer, target_type=FlagTarget.SECTION, target_ref="AFF", note="Redo it."
    )[0]
    assert section.target_label == "Affidavit"


# Correction (#5)


def test_a_party_field_flag_opens_its_party_for_correction(case, officer, filer):
    flag = draft_field(case, officer, "LIT-4[0]", note="Spelt differently on the ID card.")[0]
    rounds.send_back(case.pk, officer)

    scope = ports.correction_scope(case)
    assert (scope["fields"], scope["sections"], scope["records"]) == (
        ["LIT-4[0]"],
        [],
        ["LIT[0]"],
    )

    participants.update_participant(
        party(case, ParticipantRole.COMPLAINANT), filer, {"name_at_filing": "Complainant K"}
    )
    flag.refresh_from_db()
    assert flag.status == FlagStatus.RESPONDED
    # The other side stays closed.
    with pytest.raises(BusinessError) as excinfo:
        participants.update_participant(
            party(case, ParticipantRole.ACCUSED), filer, {"name_at_filing": "Someone else"}
        )
    assert code(excinfo) == case_errors.FIELD_NOT_OPEN_FOR_CORRECTION.code
    responses.submit_correction(case.pk, filer)


def test_a_party_write_answers_only_its_own_sections_flags(case, officer, filer):
    accused_flag = draft_field(case, officer, "ACC-2[0]", note="Check the name.")[0]
    complainant_flag = draft_field(case, officer, "LIT-5[0]", note="Check the age.")[0]
    rounds.send_back(case.pk, officer)

    participants.update_participant(
        party(case, ParticipantRole.ACCUSED), filer, {"name_at_filing": "Accused K"}
    )
    accused_flag.refresh_from_db()
    complainant_flag.refresh_from_db()
    assert (accused_flag.status, complainant_flag.status) == (
        FlagStatus.RESPONDED,
        FlagStatus.RAISED,
    )


def add_second_accused(case):
    add_individual(
        case, ParticipantRole.ACCUSED, "Second accused", 2, resides_within_jurisdiction=True
    )


def accused(case, ordinal):
    return CaseParticipant.objects.active().get(
        case=case, role=ParticipantRole.ACCUSED, ordinal=ordinal
    )


def refused(write, *args):
    with pytest.raises(BusinessError) as excinfo:
        write(*args)
    assert code(excinfo) == case_errors.FIELD_NOT_OPEN_FOR_CORRECTION.code


def test_a_party_field_flag_opens_only_that_party(case, officer, filer):
    add_second_accused(case)
    draft_field(case, officer, "ACC-2[0]", note="Name differs from the notice.")
    rounds.send_back(case.pk, officer)

    # The other accused stays closed, and no accused may be added or removed:
    # a removal renumbers the rest, so the flag would point at someone else.
    refused(participants.update_participant, accused(case, 2), filer, {"name_at_filing": "Other"})
    refused(participants.remove_participant, accused(case, 1), filer)
    refused(
        participants.add_participant,
        case.pk,
        filer,
        ParticipantRole.ACCUSED,
        {"name_at_filing": "Third accused"},
    )


def test_a_party_edit_answers_only_that_partys_flags(case, officer, filer):
    add_second_accused(case)
    first = draft_field(case, officer, "ACC-2[0]", note="Check the name.")[0]
    second = draft_field(case, officer, "ACC-2[1]", note="Check the name.")[0]
    rounds.send_back(case.pk, officer)

    participants.update_participant(
        accused(case, 2), filer, {"name_at_filing": "Second accused, corrected"}
    )

    first.refresh_from_db()
    second.refresh_from_db()
    assert (first.status, second.status) == (FlagStatus.RAISED, FlagStatus.RESPONDED)
    assert not first.responses.exists()


def test_a_party_edit_answers_a_flag_on_a_blank_value(case, officer, filer):
    # A party write carries no value of its own, so it cannot look like the
    # blank value flagged being put back.
    CaseParticipant.objects.filter(pk=accused(case, 1).pk).update(name_at_filing=None)
    flag = draft_field(case, officer, "ACC-2[0]", note="The name is missing.")[0]
    assert flag.value_at_flag in (None, "")
    rounds.send_back(case.pk, officer)

    participants.update_participant(accused(case, 1), filer, {"name_at_filing": "First accused"})

    flag.refresh_from_db()
    assert flag.status == FlagStatus.RESPONDED


def test_a_poa_holder_flag_opens_the_holder(case, officer, filer):
    complainant = party(case, ParticipantRole.COMPLAINANT)
    complainant.poa_given = True
    complainant.save()
    holder = add_individual(case, ParticipantRole.POA_HOLDER, "Holder", 1)
    PoaMandate.objects.create(
        case=case, poa_participant=holder, represented_participant=complainant
    )
    flag = draft_field(case, officer, "LIT-12[0]", note="Holder's name is misspelt.")[0]
    rounds.send_back(case.pk, officer)

    # The holder's values sit on the complainant's record, which the flag opens.
    holder = CaseParticipant.objects.get(pk=holder.pk)
    participants.update_participant(holder, filer, {"name_at_filing": "Holder K"})
    flag.refresh_from_db()
    assert flag.status == FlagStatus.RESPONDED


def test_an_evidence_write_does_not_answer_other_field_flags(case, officer, filer):
    # Only party sections are answered as a whole; a cheque keeps its field refs.
    draft_field(case, officer, "CHQ-2[0]", note="Amount.")
    flag = draft_field(case, officer, "LIT-4[0]", note="Name.")[0]
    rounds.send_back(case.pk, officer)

    correct_amount(case, filer)
    flag.refresh_from_db()
    assert flag.status == FlagStatus.RAISED


def test_a_flagged_affidavit_may_be_corrected(case, officer, filer):
    flag = draft_field(case, officer, "PRY-4", note="Not signed.")[0]
    rounds.send_back(case.pk, officer)
    assert "AFF" not in ports.correction_scope(case)["sections"]

    case_services.save_affidavit(case.pk, filer, "<p>The corrected facts are true.</p>")

    flag.refresh_from_db()
    response = flag.responses.get()
    assert (flag.status, response.value_after) == (
        FlagStatus.RESPONDED,
        "<p>The corrected facts are true.</p>",
    )


def test_an_unflagged_affidavit_is_closed_in_correction(case, officer, filer):
    draft_field(case, officer, "CHQ-2[0]", note="Amount.")
    rounds.send_back(case.pk, officer)

    # Saving it unchanged (an autosave) is not a change.
    case_services.save_affidavit(case.pk, filer, "<p>The facts above are true.</p>")
    with pytest.raises(BusinessError) as excinfo:
        case_services.save_affidavit(case.pk, filer, "<p>Something else.</p>")
    assert code(excinfo) == case_errors.FIELD_NOT_OPEN_FOR_CORRECTION.code
    assert field(excinfo) == "affidavit"
    case.refresh_from_db()
    assert case.affidavit == "<p>The facts above are true.</p>"


def test_the_affidavit_is_open_after_a_registration_send_back(case, officer, registerer, filer):
    rounds.forward(case.pk, officer)
    rounds.registration_send_back(case.pk, registerer, "Re-check the affidavit.")

    case_services.save_affidavit(case.pk, filer, "<p>Rewritten.</p>")
    case.refresh_from_db()
    assert case.affidavit == "<p>Rewritten.</p>"


def test_a_flagged_prayer_value_may_be_corrected_alone(case, officer, filer):
    flag = draft_field(case, officer, "PRY-2", note="Interim relief is unclear.")[0]
    rounds.send_back(case.pk, officer)
    prayer = dict(ports.detail(case).adr_other_prayer)

    case_services.save_details_section(
        case.pk, filer, "adr_other_prayer", {**prayer, "interim_relief": "Pay ₹1,00,000 now."}
    )
    flag.refresh_from_db()
    assert flag.status == FlagStatus.RESPONDED
    with pytest.raises(BusinessError) as excinfo:
        case_services.save_details_section(
            case.pk, filer, "adr_other_prayer", {**prayer, "final_relief": "Something else."}
        )
    assert code(excinfo) == case_errors.FIELD_NOT_OPEN_FOR_CORRECTION.code


def test_scope_sections_are_not_repeated(case, officer):
    flags.draft(case.pk, officer, target_type=FlagTarget.SECTION, target_ref="LIT", note="All.")
    draft_field(case, officer, "LIT-4[0]", note="Name.")
    draft_field(case, officer, "LIT-5[0]", note="Age.")
    rounds.send_back(case.pk, officer)
    assert ports.correction_scope(case)["sections"] == ["LIT"]
    assert ScrutinyFlag.objects.filter(status=FlagStatus.RAISED).count() == 3


# Bundle (#7.2)


def make_package(case, status=SigningPackageStatus.COMPLETE, affidavit_page=4):
    file = make_file()
    return ComplaintSigningPackage.objects.create(
        case=case,
        signing_round=ComplaintSigningPackage.objects.filter(case=case).count() + 1,
        status=status,
        complaint_file=file,
        signing_file=file,
        current_file=file,
        affidavit_page=affidavit_page,
    )


def test_bundle_starts_with_the_signed_complaint_and_affidavit(case, officer, document):
    make_package(case)
    detail = selectors.scrutiny_detail(case, open_round(case), officer)
    bundle = detail["bundle"]
    assert [(item["no"], item["kind"], item["name"], item["page"]) for item in bundle[:2]] == [
        (1, "GENERATED", "Complaint", 1),
        (2, "GENERATED", "Affidavit", 4),
    ]
    assert {item["document_id"] for item in bundle[:2]} == {None}
    assert {item["flag_id"] for item in bundle[:2]} == {None}
    uploads = bundle[2:]
    assert uploads[0]["no"] == 3 and {item["kind"] for item in uploads} == {"SCAN"}
    assert document.pk in {item["document_id"] for item in uploads}


def test_bundle_has_no_generated_documents_before_signing(case):
    assert {item["kind"] for item in case_selectors.get_bundle(case)} == {"SCAN"}
    make_package(case, status=SigningPackageStatus.SUPERSEDED)
    assert {item["kind"] for item in case_selectors.get_bundle(case)} == {"SCAN"}


def test_detail_endpoint_serializes_parties_and_generated_documents(case, officer):
    make_package(case)
    client = APIClient()
    client.force_authenticate(officer)
    response = client.get(f"/api/v1/scrutiny/cases/{case.pk}/")
    assert response.status_code == 200, response.content
    body = response.json()
    assert [section["id"] for section in body["sections"]][:2] == ["LIT", "ACC"]
    assert body["bundle"][1] == {
        "no": 2,
        "kind": "GENERATED",
        "name": "Affidavit",
        "document_id": None,
        "page": 4,
        "poor_scan": False,
        "flag_id": None,
    }
