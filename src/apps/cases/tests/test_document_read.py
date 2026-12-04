"""Tests for reading one case document and streaming its file (spec 0021 §3.2)."""

import uuid

import pytest
from django.contrib.auth.models import Permission
from django.urls import reverse

from apps.cases.models import CaseDocument, CaseType, ParticipantRole
from apps.cases.services import services
from apps.files import storage
from apps.files.models import File

from .conftest import error_codes
from .test_api import upload
from .test_filing import link_role
from .test_participants import PERSON, add, add_advocate, add_complainant, make_advocate

pytestmark = pytest.mark.django_db

CONTENT = b"%PDF-1.4 fake"


def uploaded(client, case_id, pdf, document_type="BOUNCED_CHEQUE"):
    response = upload(client, case_id, pdf, document_type)
    assert response.status_code == 201, response.json()
    return response.json()


def detail(client, case_id, case_document_id):
    return client.get(reverse("case-document", args=[case_id, case_document_id]))


def stream(client, case_id, case_document_id, **params):
    return client.get(reverse("case-document-stream", args=[case_id, case_document_id]), params)


def body(response):
    return b"".join(response.streaming_content)


@pytest.fixture
def document(client, draft, pdf):
    """A bounced cheque uploaded on the filer's case, which has a complainant."""
    add_complainant(client, draft)
    return uploaded(client, draft, pdf)


class TestDetail:
    def test_the_filer_reads_the_document_as_listed(self, client, draft, document):
        response = detail(client, draft, document["case_document_id"])

        assert response.status_code == 200
        listed = client.get(reverse("case-document-list", args=[draft])).json()["results"]
        read = response.json()
        read.pop("meta", None)
        assert read == listed[0]

    def test_a_removed_document_is_not_found(self, client, draft, document):
        removed = client.delete(
            reverse("case-document-detail", args=[document["case_document_id"]])
        )
        assert removed.status_code == 204

        assert detail(client, draft, document["case_document_id"]).status_code == 404
        assert stream(client, draft, document["case_document_id"]).status_code == 404

    def test_a_document_of_another_case_is_not_found(self, client, user, draft, document, pdf):
        other = services.start_draft(user, CaseType.CHEQUE_BOUNCE)["draft_session_id"]
        uploaded(client, other, pdf)

        assert detail(client, other, document["case_document_id"]).status_code == 404
        assert stream(client, other, document["case_document_id"]).status_code == 404

    def test_an_unknown_document_is_not_found(self, client, draft, document):
        assert detail(client, draft, uuid.uuid4()).status_code == 404


class TestAccess:
    """Documents are visible to whoever may preview the case (spec 0021 §9.6)."""

    def test_staff_with_the_view_permission_may_read(self, client_for, other_user, draft, document):
        other_user.user_permissions.add(Permission.objects.get(codename="view_case"))
        reader = client_for(other_user)

        assert detail(reader, draft, document["case_document_id"]).status_code == 200
        assert stream(reader, draft, document["case_document_id"]).status_code == 200

    def test_an_advocate_of_a_complainant_may_read(
        self, client, client_for, make_user, other_user, draft, document
    ):
        complainant = client.get(reverse("case-participant-list", args=[draft])).json()
        complainant_id = complainant["results"][0]["case_participant_id"]
        advocate = make_advocate(make_user, user=other_user)
        assert add_advocate(client, draft, advocate.pk, [complainant_id]).status_code == 201
        reader = client_for(other_user)

        assert detail(reader, draft, document["case_document_id"]).status_code == 200
        assert stream(reader, draft, document["case_document_id"]).status_code == 200

    def test_the_accused_is_told_it_does_not_exist(
        self, client, client_for, other_user, draft, document
    ):
        accused = add(client, draft, "accused", person={**PERSON, "name": "Suresh Patel"})
        assert accused.status_code == 201
        link_role(draft, ParticipantRole.ACCUSED, other_user)
        reader = client_for(other_user)

        assert detail(reader, draft, document["case_document_id"]).status_code == 404
        assert stream(reader, draft, document["case_document_id"]).status_code == 404

    def test_anyone_else_is_told_it_does_not_exist(self, client_for, other_user, draft, document):
        reader = client_for(other_user)

        assert detail(reader, draft, document["case_document_id"]).status_code == 404
        assert stream(reader, draft, document["case_document_id"]).status_code == 404


class TestStream:
    def test_the_file_is_sent_inline_with_its_type_and_name(self, client, draft, document):
        response = stream(client, draft, document["case_document_id"])

        assert response.status_code == 200
        assert body(response) == CONTENT
        assert response["Content-Type"] == "application/pdf"
        assert response["Content-Disposition"] == 'inline; filename="cheque.pdf"'

    def test_download_sends_an_attachment(self, client, draft, document):
        response = stream(client, draft, document["case_document_id"], download="true")

        assert response.status_code == 200
        assert response["Content-Disposition"] == 'attachment; filename="cheque.pdf"'

    def test_a_file_over_the_read_limit_is_refused(self, client, draft, document, settings):
        settings.FILE_MAX_READ_BYTES = len(CONTENT) - 1

        response = stream(client, draft, document["case_document_id"])

        assert response.status_code == 413
        assert error_codes(response) == {None: ["E07048"]}

    def test_a_stored_file_that_is_gone_is_not_found(self, client, draft, document):
        file = File.objects.get(
            pk=CaseDocument.objects.get(pk=document["case_document_id"]).document_id
        )
        storage.delete(file.storage_path)

        assert stream(client, draft, document["case_document_id"]).status_code == 404
