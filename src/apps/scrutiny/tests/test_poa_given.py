"""Changing whether a complainant gave a power of attorney in a correction (#561, spec 0021 #4.1)."""

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from apps.cases.models import (
    CaseContact,
    CaseDocument,
    CaseParticipant,
    CaseStatus,
    ContactType,
    ParticipantRole,
    PoaMandate,
)
from apps.cases.services.case_types import DocumentType
from apps.cases.services.filing import validation_errors
from apps.files.tests.factories import make_file
from apps.parties.models import Person
from apps.parties.tests.factories import ADDRESS_DEFAULTS, make_address
from apps.scrutiny import selectors
from apps.scrutiny.enums import FlagStatus, FlagTarget
from apps.scrutiny.services import flags, responses, rounds

from .test_party_in_person import PDF, active, api, back_to_draft, second_complainant, upload
from .test_party_type_switch import (
    codes,
    make_company,
    party,
    patch,
    send_back,
    shown,
    to_individual,
    to_institution,
)

pytestmark = pytest.mark.django_db

COMPLAINANT, HOLDER = ParticipantRole.COMPLAINANT, ParticipantRole.POA_HOLDER
ID_CARD, POA_DOCUMENT = DocumentType.IDENTITY_PROOF, DocumentType.POA_DOCUMENT
YES, NO = {"poa_given": True}, {"poa_given": False}


def add_holder(filer, case, *represented):
    body = {
        "person": {"name": "Suresh", "age": 45},
        "mobile_numbers": ["+919812300009"],
        "addresses": [ADDRESS_DEFAULTS],
        "represented_participant_ids": [str(participant.pk) for participant in represented],
    }
    return api(filer).post(reverse("case-poa-holder-list", args=[case.pk]), body, format="json")


def file_document(participant, document_type):
    return CaseDocument.objects.create(
        case=participant.case,
        document=make_file(user=participant.case.created_by),
        document_type=document_type,
        case_participant=participant,
    )


def file_holder(*represented):
    """File a holder for ``represented``; return the holder, ID card, mandates and POA documents."""
    case = represented[0].case
    holder = CaseParticipant.objects.create(
        case=case,
        person=Person.objects.create(name="Holder"),
        role=HOLDER,
        ordinal=1,
        name_at_filing="Holder",
    )
    mandates, documents = [], []
    for participant in represented:
        participant.poa_given = True
        participant.save()
        mandates.append(
            PoaMandate.objects.create(
                case=case, poa_participant=holder, represented_participant=participant
            )
        )
        documents.append(file_document(participant, POA_DOCUMENT))
    return holder, file_document(holder, ID_CARD), mandates, documents


@pytest.mark.parametrize("before", [False, None])
def test_no_to_yes_opens_the_holder_and_documents(case, officer, filer, before):
    participant = party(case, COMPLAINANT)
    participant.poa_given = before
    participant.save()
    (flag,) = send_back(case, officer, "LIT-10[0]")
    # Not before the answer changes.
    assert add_holder(filer, case, participant).status_code == 409
    assert upload(filer, case, participant, POA_DOCUMENT).status_code == 409

    changed = patch(filer, participant, YES)

    assert changed.status_code == 200, changed.json()
    case.refresh_from_db()
    assert selectors.corrections(case)["open_poa"] == [str(participant.pk)]
    assert validation_errors(case)
    added = add_holder(filer, case, participant)
    assert added.status_code == 201, added.json()
    holder = party(case, HOLDER)
    for owner, document_type in [(participant, POA_DOCUMENT), (holder, ID_CARD)]:
        uploaded = upload(filer, case, owner, document_type)
        assert uploaded.status_code == 201, uploaded.json()
    assert patch(filer, holder, {"name_at_filing": "Suresh K"}).status_code == 200
    flag.refresh_from_db()
    assert flag.status == FlagStatus.RESPONDED
    assert validation_errors(case) == []
    responses.submit_correction(case.pk, filer)
    case.refresh_from_db()
    assert case.status == "PENDING_SIGN"


def test_yes_to_no_removes_the_holder_and_documents(case, officer, filer):
    participant = party(case, COMPLAINANT)
    holder, id_card, (mandate,), (document,) = file_holder(participant)
    assert "LIT-12[0]" in shown(case, officer, "LIT")
    raised = send_back(case, officer, "LIT-10[0]", "LIT-12[0]")

    response = patch(filer, participant, NO)

    assert response.status_code == 200, response.json()
    assert not any(active(row) for row in (holder, id_card, mandate, document))
    assert mandate.revoked_at is not None
    for flag in raised:
        flag.refresh_from_db()
        assert flag.status == FlagStatus.RESPONDED
    assert add_holder(filer, case, participant).status_code == 409
    assert validation_errors(case) == []
    responses.submit_correction(case.pk, filer)
    case.refresh_from_db()
    assert case.status == "PENDING_SIGN"


@pytest.mark.parametrize(("ref", "stays"), [("LIT-10[0]", False), ("LIT-4[0]", True)])
def test_a_no_sent_again_removes_a_leftover_holder_only_when_open(case, officer, filer, ref, stays):
    """A draft may be filed with a no and a holder still on it."""
    participant = party(case, COMPLAINANT)
    holder, id_card, (mandate,), (document,) = file_holder(participant)
    participant.poa_given = False
    participant.save()
    send_back(case, officer, ref)

    assert patch(filer, participant, NO).status_code == 200

    assert [active(row) for row in (holder, id_card, mandate, document)] == [stays] * 4


@pytest.mark.parametrize("answer", [False, None])
@pytest.mark.parametrize(("ref", "refused"), [("LIT-10[0]", True), ("LIT-4[0]", False)])
def test_a_leftover_holder_blocks_resubmitting_only_when_the_answer_is_open(
    case, officer, filer, ref, refused, answer
):
    """A case filed so earlier is not stuck when the answer cannot be changed."""
    participant = party(case, COMPLAINANT)
    file_holder(participant)
    participant.poa_given = answer
    participant.save()
    send_back(case, officer, ref)
    case.refresh_from_db()

    fields = [problem["field"] for problem in validation_errors(case)]

    assert (f"participants.{participant.pk}" in fields) is refused
    if refused:
        assert patch(filer, participant, YES).status_code == 200
        fields = [problem["field"] for problem in validation_errors(case)]
        assert f"participants.{participant.pk}" not in fields


def test_a_leftover_holder_does_not_block_signing_after_resubmitting(case, officer, filer):
    """The completeness check runs again when the complaint to sign is prepared."""
    participant = party(case, COMPLAINANT)
    holder = file_holder(participant)[0]
    holder.age_at_filing = 45
    holder.save()
    for ordinal, contact in enumerate(
        [
            {"contact_type": ContactType.MOBILE_NUMBER, "value": "+919812300009"},
            {"contact_type": ContactType.ADDRESS, "address": make_address()},
        ],
        start=1,
    ):
        CaseContact.objects.create(case=case, case_participant=holder, ordinal=ordinal, **contact)
    participant.poa_given = False
    participant.save()
    send_back(case, officer, "LIT-4[0]")
    assert patch(filer, participant, {"name_at_filing": "Corrected"}).status_code == 200

    responses.submit_correction(case.pk, filer)

    case.refresh_from_db()
    assert case.status == CaseStatus.PENDING_SIGN
    assert validation_errors(case) == []


def test_an_institutions_holder_needs_no_answer(case):
    participant = party(case, COMPLAINANT)
    file_holder(participant)
    participant.poa_given = None
    participant.save()
    case.status = CaseStatus.DRAFT_IN_PROGRESS
    case.save()
    assert any("has a POA holder" in problem["message"] for problem in validation_errors(case))

    make_company(case, COMPLAINANT)

    assert not any("has a POA holder" in problem["message"] for problem in validation_errors(case))


def test_a_shared_holder_stays_for_the_other_complainant(case, officer, filer):
    first, second = party(case, COMPLAINANT), second_complainant(case)
    holder, id_card, mandates, documents = file_holder(first, second)
    send_back(case, officer, "LIT-10[0]")

    assert patch(filer, first, NO).status_code == 200

    assert [active(row) for row in mandates] == [False, True]
    assert [active(row) for row in documents] == [False, True]
    assert active(holder)
    assert active(id_card)
    # The holder now acts only for the second, who is not open.
    client = api(filer)
    refused = [
        client.delete(reverse("case-participant-detail", args=[case.pk, holder.pk])),
        client.delete(reverse("poa-mandate-detail", args=[case.pk, mandates[1].pk])),
        client.delete(reverse("case-document-detail", args=[case.pk, id_card.pk])),
    ]
    assert [response.status_code for response in refused] == [409] * 3


def test_only_that_complainants_power_of_attorney_opens(case, officer, filer):
    first, second = party(case, COMPLAINANT), second_complainant(case)
    send_back(case, officer, "LIT-10[0]")
    assert patch(filer, first, YES).status_code == 200

    refused = [
        patch(filer, second, YES),
        add_holder(filer, case, second),
        add_holder(filer, case, first, second),
        upload(filer, case, second, POA_DOCUMENT),
        upload(filer, case, first, ID_CARD),
        upload(filer, case, first, DocumentType.VAKALATNAMA),
    ]

    assert [response.status_code for response in refused] == [409] * 6
    assert not CaseParticipant.objects.filter(case=case, role=HOLDER).exists()


@pytest.mark.parametrize("through", ["mandate", "participant"])
def test_an_added_holder_and_documents_can_be_changed(case, officer, filer, through):
    participant = party(case, COMPLAINANT)
    send_back(case, officer, "LIT-10[0]")
    patch(filer, participant, YES)
    added = add_holder(filer, case, participant).json()
    holder = party(case, HOLDER)
    upload(filer, case, holder, ID_CARD)
    upload(filer, case, participant, POA_DOCUMENT)
    client = api(filer)

    for owner, document_type in [(participant, POA_DOCUMENT), (holder, ID_CARD)]:
        document = owner.documents.active().get(document_type=document_type)
        replaced = client.post(
            reverse("case-document-replace", args=[case.pk, document.pk]),
            {"file": SimpleUploadedFile("w.pdf", PDF, "application/pdf")},
            format="multipart",
        )
        assert replaced.status_code in (200, 201), replaced.json()
    document = participant.documents.active().get(document_type=POA_DOCUMENT)
    removed = client.delete(reverse("case-document-detail", args=[case.pk, document.pk]))
    assert removed.status_code == 204
    id_card = holder.documents.active().get(document_type=ID_CARD)
    url = (
        reverse("poa-mandate-detail", args=[case.pk, added["poa_mandate_ids"][0]])
        if through == "mandate"
        else reverse("case-participant-detail", args=[case.pk, holder.pk])
    )
    assert client.delete(url).status_code == 204
    assert not active(holder)
    # Not left on the case with no owner.
    assert not active(id_card)
    assert add_holder(filer, case, participant).status_code == 201


def test_changing_back_removes_what_was_added(case, officer, filer):
    participant = party(case, COMPLAINANT)
    send_back(case, officer, "LIT-10[0]")
    patch(filer, participant, YES)
    add_holder(filer, case, participant)
    upload(filer, case, participant, POA_DOCUMENT)

    assert patch(filer, participant, NO).status_code == 200

    assert not CaseParticipant.objects.active().filter(case=case, role=HOLDER).exists()
    assert not participant.documents.active().filter(document_type=POA_DOCUMENT).exists()
    assert selectors.corrections(case)["open_poa"] == []
    assert upload(filer, case, participant, POA_DOCUMENT).status_code == 409


def test_a_flag_on_another_value_does_not_open_it(case, officer, filer):
    participant = party(case, COMPLAINANT)
    send_back(case, officer, "LIT-4[0]")

    refused = patch(filer, participant, {**YES, "name_at_filing": "Asha"})

    assert refused.status_code == 409
    assert codes(refused) == {"poa_given": "E07029"}
    # Not answered counts as no, so this is no change.
    same = patch(filer, participant, {**NO, "name_at_filing": "Asha"})
    assert same.status_code == 200, same.json()


def test_a_flag_on_a_holders_value_does_not_open_the_answer(case, officer, filer):
    participant = party(case, COMPLAINANT)
    holder, *_rest = file_holder(participant)
    send_back(case, officer, "LIT-12[0]")

    assert codes(patch(filer, participant, NO)) == {"poa_given": "E07029"}
    assert active(holder)


def test_an_open_section_opens_the_answer_and_documents(case, officer, filer):
    participant = party(case, COMPLAINANT)
    flags.draft(case.pk, officer, target_type=FlagTarget.SECTION, target_ref="LIT", note="Check.")
    rounds.send_back(case.pk, officer)

    assert patch(filer, participant, YES).status_code == 200
    assert add_holder(filer, case, participant).status_code == 201
    assert upload(filer, case, participant, POA_DOCUMENT).status_code == 201


def test_a_new_individual_may_give_a_power_of_attorney(case, officer, filer):
    """The type was flagged, and it makes ``LIT-10`` apply."""
    participant = make_company(case, COMPLAINANT)
    send_back(case, officer, "LIT-2[0]")

    response = patch(filer, participant, to_individual(**YES))

    assert response.status_code == 200, response.json()
    case.refresh_from_db()
    assert "LIT-10[0]" in selectors.corrections(case)["open_refs"]
    assert add_holder(filer, case, participant).status_code == 201
    # It may still be changed, either way.
    assert patch(filer, participant, NO).status_code == 200
    assert patch(filer, participant, YES).status_code == 200


def test_a_new_institution_loses_the_power_of_attorney(case, officer, filer):
    participant = party(case, COMPLAINANT)
    send_back(case, officer, "LIT-2[0]", "LIT-10[0]")
    patch(filer, participant, YES)
    add_holder(filer, case, participant)
    upload(filer, case, participant, POA_DOCUMENT)

    response = patch(filer, participant, to_institution(COMPLAINANT))

    assert response.status_code == 200, response.json()
    assert not CaseParticipant.objects.active().filter(case=case, role=HOLDER).exists()
    assert not participant.documents.active().filter(document_type=POA_DOCUMENT).exists()
    assert add_holder(filer, case, participant).status_code == 409


def test_a_draft_still_removes_the_holder_separately(case, filer):
    participant = party(case, COMPLAINANT)
    holder, id_card, (mandate,), (document,) = file_holder(participant)
    back_to_draft(case)

    assert patch(filer, participant, NO).status_code == 200

    assert all(active(row) for row in (holder, id_card, mandate, document))
