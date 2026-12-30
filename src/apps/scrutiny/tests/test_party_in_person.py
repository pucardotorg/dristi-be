"""Changing whether a complainant appears in person in a correction (#573, spec 0021 #4.1)."""

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from rest_framework.test import APIClient

from apps.cases.models import (
    CaseDocument,
    CaseParticipant,
    CaseStatus,
    ParticipantRole,
    Representation,
)
from apps.cases.services import correction
from apps.cases.services.case_types import DocumentType
from apps.cases.services.filing import validation_errors
from apps.files.tests.factories import make_file
from apps.parties.models import Person
from apps.scrutiny import selectors
from apps.scrutiny.enums import FlagStatus, FlagTarget
from apps.scrutiny.services import flags, responses, rounds
from apps.users.models import AdvocateProfile, ApprovalStatus

from .factories import enter, make_user
from .test_party_type_switch import codes, party, patch, send_back, to_institution

pytestmark = pytest.mark.django_db

COMPLAINANT, ACCUSED = ParticipantRole.COMPLAINANT, ParticipantRole.ACCUSED
VAKALATNAMA = DocumentType.VAKALATNAMA
PDF = b"%PDF-1.4\n%%EOF\n"
AFFIDAVIT = "<p>I will argue my own case.</p>"
TO_YES = {"is_party_in_person": True, "party_in_person_affidavit": AFFIDAVIT}
TO_NO = {"is_party_in_person": False}


def api(filer):
    client = APIClient()
    client.force_authenticate(filer)
    return client


def make_advocate(number="K/1/2020"):
    return AdvocateProfile.objects.create(
        user=make_user(name=f"Advocate {number}"),
        bar_registration_id=number,
        approval_status=ApprovalStatus.ACCEPTED,
    )


def file_vakalatnama(participant):
    case = participant.case
    return CaseDocument.objects.create(
        case=case,
        document=make_file(user=case.created_by),
        document_type=VAKALATNAMA,
        case_participant=participant,
    )


def represent(participant, advocate=None):
    """File ``participant`` as represented, not in person; return the representation and vakalatnama."""
    participant.is_party_in_person = False
    participant.party_in_person_affidavit = None
    participant.save()
    representation = Representation.objects.create(
        case=participant.case,
        advocate=advocate or make_advocate(),
        case_participant=participant,
    )
    return representation, file_vakalatnama(participant)


def second_complainant(case):
    return CaseParticipant.objects.create(
        case=case,
        person=Person.objects.create(name="Second"),
        role=COMPLAINANT,
        ordinal=2,
        name_at_filing="Second",
        is_party_in_person=True,
        party_in_person_affidavit=AFFIDAVIT,
    )


def add_advocate(filer, case, advocate, *clients):
    body = {
        "advocate_id": str(advocate.pk),
        "client_participant_ids": [str(client.pk) for client in clients],
    }
    return api(filer).post(reverse("case-advocate-list", args=[case.pk]), body, format="json")


def upload(filer, case, participant, document_type=VAKALATNAMA):
    body = {
        "file": SimpleUploadedFile("v.pdf", PDF, "application/pdf"),
        "document_type": document_type,
        "case_participant_id": str(participant.pk),
    }
    return api(filer).post(reverse("case-document-list", args=[case.pk]), body, format="multipart")


def back_to_draft(case):
    case.filed_at = None
    enter(case, CaseStatus.DRAFT_IN_PROGRESS)


def active(row):
    row.refresh_from_db()
    return row.is_active


def test_to_in_person_ends_the_advocate_and_vakalatnama(case, officer, filer):
    participant = party(case, COMPLAINANT)
    representation, vakalatnama = represent(participant)
    (flag,) = send_back(case, officer, "LIT-1[0]")

    response = patch(filer, participant, TO_YES)

    assert response.status_code == 200, response.json()
    assert response.json()["is_party_in_person"] is True
    assert response.json()["party_in_person_affidavit"] == AFFIDAVIT
    assert not active(representation)
    assert representation.to_date is not None
    assert not active(vakalatnama)
    flag.refresh_from_db()
    assert flag.status == FlagStatus.RESPONDED
    case.refresh_from_db()
    assert validation_errors(case) == []
    responses.submit_correction(case.pk, filer)
    case.refresh_from_db()
    assert case.status == CaseStatus.PENDING_SIGN


def test_another_complainant_keeps_the_shared_advocate(case, officer, filer):
    first, second = party(case, COMPLAINANT), second_complainant(case)
    advocate = make_advocate()
    represent(first, advocate)
    kept = represent(second, advocate)
    send_back(case, officer, "LIT-1[0]")

    assert patch(filer, first, TO_YES).status_code == 200

    assert all(active(row) for row in kept)
    refused = patch(filer, second, TO_YES)
    assert refused.status_code == 409
    assert codes(refused) == {"is_party_in_person": "E07029"}


@pytest.mark.parametrize("affidavit", [{}, {"party_in_person_affidavit": "<p>&nbsp;</p>"}])
def test_to_in_person_needs_the_affidavit(case, officer, filer, affidavit):
    participant = party(case, COMPLAINANT)
    kept = represent(participant)
    (flag,) = send_back(case, officer, "LIT-1[0]")

    response = patch(filer, participant, {"is_party_in_person": True, **affidavit})

    assert response.status_code == 400
    assert codes(response) == {"party_in_person_affidavit": "E00002"}
    assert all(active(row) for row in kept)
    flag.refresh_from_db()
    assert flag.status == FlagStatus.RAISED


def test_to_represented_opens_the_advocate_and_vakalatnama(case, officer, filer):
    participant = party(case, COMPLAINANT)
    advocate = make_advocate()
    (flag,) = send_back(case, officer, "LIT-1[0]")
    # Not before the answer changes.
    assert add_advocate(filer, case, advocate, participant).status_code == 409
    assert upload(filer, case, participant).status_code == 409

    changed = patch(filer, participant, TO_NO)

    assert changed.status_code == 200, changed.json()
    assert changed.json()["party_in_person_affidavit"] is None
    case.refresh_from_db()
    view = selectors.corrections(case)
    assert view["open_advocates"] == [str(participant.pk)]
    added = add_advocate(filer, case, advocate, participant)
    assert added.status_code == 201, added.json()
    uploaded = upload(filer, case, participant)
    assert uploaded.status_code == 201, uploaded.json()
    flag.refresh_from_db()
    assert flag.status == FlagStatus.RESPONDED
    assert validation_errors(case) == []
    responses.submit_correction(case.pk, filer)
    case.refresh_from_db()
    assert case.status == CaseStatus.PENDING_SIGN


def test_an_added_advocate_and_vakalatnama_can_be_changed(case, officer, filer):
    participant = party(case, COMPLAINANT)
    send_back(case, officer, "LIT-1[0]")
    patch(filer, participant, TO_NO)
    added = add_advocate(filer, case, make_advocate(), participant).json()
    upload(filer, case, participant)
    document = participant.documents.active().get(document_type=VAKALATNAMA)
    client = api(filer)

    replaced = client.post(
        reverse("case-document-replace", args=[case.pk, document.pk]),
        {"file": SimpleUploadedFile("w.pdf", PDF, "application/pdf")},
        format="multipart",
    )
    assert replaced.status_code in (200, 201), replaced.json()
    document = participant.documents.active().get(document_type=VAKALATNAMA)
    removed = client.delete(reverse("case-document-detail", args=[case.pk, document.pk]))
    assert removed.status_code == 204
    ended = client.delete(
        reverse("representation-detail", args=[case.pk, added["representation_ids"][0]])
    )
    assert ended.status_code == 204


def test_only_that_complainants_advocates_and_vakalatnama_open(case, officer, filer):
    first, second = party(case, COMPLAINANT), second_complainant(case)
    other, others_vakalatnama = represent(second)
    send_back(case, officer, "LIT-1[0]")
    patch(filer, first, TO_NO)
    client, advocate = api(filer), make_advocate("K/2/2020")

    refused = [
        add_advocate(filer, case, advocate, second),
        add_advocate(filer, case, advocate, first, second),
        upload(filer, case, second),
        upload(filer, case, first, DocumentType.IDENTITY_PROOF),
        client.delete(reverse("representation-detail", args=[case.pk, other.pk])),
        client.delete(reverse("case-document-detail", args=[case.pk, others_vakalatnama.pk])),
    ]

    assert [response.status_code for response in refused] == [409] * 6
    assert active(other)
    assert active(others_vakalatnama)


def test_changing_back_closes_the_advocates_again(case, officer, filer):
    participant = party(case, COMPLAINANT)
    send_back(case, officer, "LIT-1[0]")
    patch(filer, participant, TO_NO)
    advocate = make_advocate()
    add_advocate(filer, case, advocate, participant)
    upload(filer, case, participant)

    assert patch(filer, participant, TO_YES).status_code == 200

    assert not participant.representations.active().exists()
    assert not participant.documents.active().filter(document_type=VAKALATNAMA).exists()
    assert correction.get_scope(case)["advocates_for"] == []
    assert upload(filer, case, participant).status_code == 409


def test_a_flag_on_another_value_does_not_open_it(case, officer, filer):
    participant = party(case, COMPLAINANT)
    send_back(case, officer, "LIT-4[0]")

    refused = patch(filer, participant, {**TO_NO, "name_at_filing": "Asha"})

    assert refused.status_code == 409
    assert codes(refused) == {"is_party_in_person": "E07029"}
    # The answer as it stands is no change.
    same = patch(filer, participant, {"is_party_in_person": True, "name_at_filing": "Asha"})
    assert same.status_code == 200, same.json()


def test_a_flag_on_the_type_does_not_open_it(case, officer, filer):
    participant = party(case, COMPLAINANT)
    send_back(case, officer, "LIT-2[0]")

    refused = patch(filer, participant, to_institution(COMPLAINANT, **TO_NO))

    assert codes(refused) == {"is_party_in_person": "E07029"}
    assert party(case, COMPLAINANT).institution_id is None


def test_the_type_and_the_answer_change_together(case, officer, filer):
    participant = party(case, COMPLAINANT)
    representation, vakalatnama = represent(participant)
    send_back(case, officer, "LIT-1[0]", "LIT-2[0]")

    response = patch(filer, participant, to_institution(COMPLAINANT, **TO_YES))

    assert response.status_code == 200, response.json()
    changed = party(case, COMPLAINANT)
    assert changed.institution_id is not None
    assert changed.is_party_in_person
    assert not active(representation)
    assert not active(vakalatnama)


def test_an_open_section_opens_it(case, officer, filer):
    participant = party(case, COMPLAINANT)
    flags.draft(case.pk, officer, target_type=FlagTarget.SECTION, target_ref="LIT", note="Check.")
    rounds.send_back(case.pk, officer)

    assert patch(filer, participant, TO_NO).status_code == 200


def test_flags_on_the_advocate_are_answered_by_their_removal(case, officer, filer):
    participant = party(case, COMPLAINANT)
    represent(participant)
    raised = send_back(case, officer, "LIT-1[0]", "ADV-3[0]")

    assert patch(filer, participant, TO_YES).status_code == 200

    for flag in raised:
        flag.refresh_from_db()
        assert flag.status == FlagStatus.RESPONDED


def test_a_flag_on_the_removed_vakalatnama_can_be_explained(case, officer, filer):
    participant = party(case, COMPLAINANT)
    _representation, vakalatnama = represent(participant)
    flag = flags.draft(
        case.pk,
        officer,
        target_type=FlagTarget.DOCUMENT,
        target_ref=str(vakalatnama.pk),
        note="Not signed.",
    )[0]
    send_back(case, officer, "LIT-1[0]")
    patch(filer, participant, TO_YES)

    responses.explain(case.pk, flag.pk, filer, "I now appear in person.")

    responses.submit_correction(case.pk, filer)
    case.refresh_from_db()
    assert case.status == CaseStatus.PENDING_SIGN


def test_a_draft_still_removes_the_advocate_first(case, filer):
    participant = party(case, COMPLAINANT)
    kept = represent(participant)
    back_to_draft(case)

    assert codes(patch(filer, participant, TO_YES)) == {"is_party_in_person": "E07022"}
    assert all(active(row) for row in kept)


def test_a_draft_keeps_the_affidavit(case, filer):
    back_to_draft(case)

    response = patch(filer, party(case, COMPLAINANT), TO_NO)

    assert response.json()["party_in_person_affidavit"]
