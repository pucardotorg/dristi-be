"""Tests for reading one case document and streaming its file (spec 0021 §3.2)."""

import uuid

import pytest
from django.conf import settings
from django.contrib.auth.models import Permission
from django.urls import reverse

from apps.cases.models import Case, CaseDocument, CaseStatus, CaseType, ParticipantRole
from apps.cases.services import services
from apps.files import storage
from apps.files.models import File
from apps.organizations.tests import court_actions as actions
from apps.organizations.tests.court_factories import (
    assign,
    make_courtroom,
    make_establishment,
    make_role,
)
from apps.organizations.tests.court_factories import make_user as make_employee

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
    return client.get(reverse("case-document-detail", args=[case_id, case_document_id]))


def stream(client, case_id, case_document_id, **params):
    return client.get(reverse("case-document-stream", args=[case_id, case_document_id]), params)


def reads(client, case_id, case_document_id):
    """Return the status of each document read: the list, the detail and the stream.

    All three follow one rule (``access.require_case_viewer``), so a caller
    gets all of them or none.
    """
    return (
        client.get(reverse("case-document-list", args=[case_id])).status_code,
        detail(client, case_id, case_document_id).status_code,
        stream(client, case_id, case_document_id).status_code,
    )


ALLOWED = (200, 200, 200)
NOT_FOUND = (404, 404, 404)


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
            reverse("case-document-detail", args=[draft, document["case_document_id"]])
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


def file_at(case_id, establishment, case_status=CaseStatus.UNDER_SCRUTINY, courtroom=None):
    """Put the case at ``establishment`` in ``case_status``, as filing and scrutiny would."""
    Case.objects.filter(pk=case_id).update(
        establishment_id=establishment.pk,
        status=case_status,
        court_id=courtroom.pk if courtroom else None,
    )


@pytest.fixture
def establishment():
    return make_establishment("EST_DOCS", name="Establishment")


@pytest.fixture
def staff():
    """Return a factory of employee accounts past the terms gate; only those hold court access."""
    return lambda: make_employee(terms_version_accepted=settings.CURRENT_TERMS_VERSION)


@pytest.fixture
def scrutiny_staff(staff, establishment):
    """An employee allowed establishment actions there: a Scrutiny officer (RLE-06)."""
    user = staff()
    assign(user, establishment, make_role("DOCS_SCRUTINY", list(actions.SCRUTINY_STAGE)))
    return user


class TestAccess:
    """Documents are listed and read by whoever may read the case (``require_case_viewer``)."""

    def test_the_filer_may_read(self, client, draft, document):
        assert reads(client, draft, document["case_document_id"]) == ALLOWED

    def test_the_listed_documents_are_the_case_s(
        self, client_for, scrutiny_staff, establishment, draft, document
    ):
        file_at(draft, establishment)

        listed = client_for(scrutiny_staff).get(reverse("case-document-list", args=[draft]))

        assert [item["case_document_id"] for item in listed.json()["results"]] == [
            document["case_document_id"]
        ]

    def test_court_staff_at_the_establishment_may_read(
        self, client_for, scrutiny_staff, establishment, draft, document
    ):
        file_at(draft, establishment)
        reader = client_for(scrutiny_staff)

        assert reads(reader, draft, document["case_document_id"]) == ALLOWED

    def test_court_staff_of_another_establishment_are_told_it_does_not_exist(
        self, client_for, scrutiny_staff, draft, document
    ):
        file_at(draft, make_establishment("EST_ELSEWHERE"))
        reader = client_for(scrutiny_staff)

        assert reads(reader, draft, document["case_document_id"]) == NOT_FOUND

    def test_court_staff_do_not_read_a_draft(self, client_for, scrutiny_staff, draft, document):
        # A case not yet filed at an establishment has no court reader.
        reader = client_for(scrutiny_staff)

        assert reads(reader, draft, document["case_document_id"]) == NOT_FOUND

    def test_once_registered_only_the_courtroom_staff_read(
        self, client_for, staff, scrutiny_staff, establishment, draft, document
    ):
        courtroom = make_courtroom("EST_DOCS_CR1", establishment)
        file_at(draft, establishment, CaseStatus.REGISTERED, courtroom)
        clerk = staff()
        assign(clerk, courtroom, make_role("DOCS_CLERK", [actions.EDIT]))

        assert reads(client_for(clerk), draft, document["case_document_id"]) == ALLOWED
        assert reads(client_for(scrutiny_staff), draft, document["case_document_id"]) == NOT_FOUND

    def test_the_view_permission_alone_reads_nothing(self, client_for, other_user, draft, document):
        # Court staff read through their court role (RLE-06), never a Django permission.
        other_user.user_permissions.add(Permission.objects.get(codename="view_case"))
        reader = client_for(other_user)

        assert reads(reader, draft, document["case_document_id"]) == NOT_FOUND

    def test_an_advocate_of_a_complainant_may_read(
        self, client, client_for, make_user, other_user, draft, document
    ):
        complainant = client.get(reverse("case-participant-list", args=[draft])).json()
        complainant_id = complainant["results"][0]["case_participant_id"]
        advocate = make_advocate(make_user, user=other_user)
        assert add_advocate(client, draft, advocate.pk, [complainant_id]).status_code == 201
        reader = client_for(other_user)

        assert reads(reader, draft, document["case_document_id"]) == ALLOWED

    def test_the_accused_is_told_it_does_not_exist_before_registration(
        self, client, client_for, other_user, draft, document
    ):
        accused = add(client, draft, "accused", person={**PERSON, "name": "Suresh Patel"})
        assert accused.status_code == 201
        link_role(draft, ParticipantRole.ACCUSED, other_user)
        reader = client_for(other_user)

        assert reads(reader, draft, document["case_document_id"]) == NOT_FOUND

    def test_anyone_else_is_told_it_does_not_exist(self, client_for, other_user, draft, document):
        reader = client_for(other_user)

        assert reads(reader, draft, document["case_document_id"]) == NOT_FOUND

    def test_reading_a_document_gives_no_right_to_change_it(
        self, client_for, scrutiny_staff, establishment, draft, document
    ):
        # GET, PATCH and DELETE share one URL; only GET follows the reading rule.
        file_at(draft, establishment)
        reader = client_for(scrutiny_staff)
        url = reverse("case-document-detail", args=[draft, document["case_document_id"]])

        # The reader knows the case exists, so is told they may not (spec 0040 A-2).
        assert reader.get(url).status_code == 200
        assert reader.patch(url, {"display_name": "Cheque"}, format="json").status_code == 403
        assert reader.delete(url).status_code == 403
        assert CaseDocument.objects.get(pk=document["case_document_id"]).is_active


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
