"""Signing a case filing through ``POST esign/_esign/`` (spec 0015 Access, ES-9, ES-12).

The ``CASE_FILING`` row of e-sign's access table, tested by its owner through a
direct initiation: who signs is the filing side's own account, or for a party
without one the account of the number entered for them (efiling §18). A clerk
never signs (``ROLE-08``) and a filer is never matched by number (``FIL-04``).
"""

import pytest
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone

from apps.cases.models import Case, CaseParticipant, CaseStatus
from apps.esign.constants import EntityType, ESignStatus
from apps.esign.models import ESignTransaction
from apps.esign.providers import reset_provider_cache
from apps.files.tests.factories import make_file
from apps.parties.models import Person
from apps.pdf.tests import test_signing
from apps.pdf.tests.factories import simple_pdf
from apps.users.models import RegistrationStatus, Role

from .test_api import upload

# ``template`` seeds the complaint template the signing package is rendered from.
# ``TestSigning`` is aliased so pytest does not collect its tests a second time here.
from .test_complaint_pdf import TestSigning as SigningSteps
from .test_complaint_pdf import prepare, template  # noqa: F401
from .test_filing import (
    ACCUSED_MOBILE,
    POA_MOBILE,
    make_complete_case,
    submit,
    upload_identity_proof,
    validate,
)
from .test_participants import MOBILE, add_poa_holder

pytestmark = pytest.mark.django_db


@pytest.fixture
def pdf():
    """Uploads that are real PDFs, so they can be appended to the complaint."""

    def factory(name="scan.pdf", content_type="application/pdf"):
        return SimpleUploadedFile(name, simple_pdf(text=name), content_type=content_type)

    return factory


@pytest.fixture(scope="module")
def signing_esp():
    """A self-signed signer standing in for C-DAC, as the PDF signing tests use."""
    return test_signing.esp.__wrapped__()


def make_clerk(mobile_number):
    """An advocate's clerk who has finished registration."""
    return get_user_model().objects.create_user(
        mobile_number=mobile_number,
        name="Clerk",
        role=Role.CLERK,
        registration_status=RegistrationStatus.COMPLETE,
        terms_version_accepted=settings.CURRENT_TERMS_VERSION,
    )


def code_of(response):
    [error] = response.json()["errors"]
    return error["code"]


@pytest.fixture
def awaiting(client, draft, pdf, settings):
    """A case pending signature by a complainant with no account, numbered ``MOBILE``."""
    settings.ESIGN_PROVIDER = "apps.esign.providers.mock.MockESignProvider"
    reset_provider_cache()
    complainant = make_complete_case(client, draft, pdf)
    Person.objects.filter(pk=complainant["person_id"]).update(user=None)
    assert submit(client, draft, "signing").status_code == 200
    package = prepare(client, draft).json()
    [box] = package["signature_placeholders"]
    return {"complainant": complainant, "file_id": package["current_file_id"], "box": box}


def start(client, case_id, awaiting):
    return SigningSteps.initiate(client, case_id, awaiting["file_id"], awaiting["box"])


class TestWhoSignsACaseFiling:
    def test_the_party_signs_from_the_number_entered_for_them(
        self, client_for, make_user, draft, awaiting
    ):
        party = make_user()
        party.mobile_number = MOBILE
        party.save(update_fields=["mobile_number"])

        response = start(client_for(party), draft, awaiting)

        assert response.status_code == 201, response.json()

    def test_a_clerk_who_files_with_their_own_number_for_a_party_is_refused(
        self, client_for, draft, awaiting
    ):
        """403: the clerk sees the case as its filer, but never signs (ROLE-08).

        Validation now refuses a clerk's number on a signatory, so the case is
        put in this state after it, as a clerk registering the number later would.
        """
        clerk = make_clerk(MOBILE)
        Case.objects.filter(pk=draft).update(created_by=clerk)

        response = start(client_for(clerk), draft, awaiting)

        assert (response.status_code, code_of(response)) == (403, "E03005")
        assert not ESignTransaction.objects.exists()

    def test_a_clerk_whose_number_a_filer_entered_cannot_see_the_case(
        self, client_for, draft, awaiting
    ):
        response = start(client_for(make_clerk(MOBILE)), draft, awaiting)

        assert (response.status_code, code_of(response)) == (404, "E00105")

    def test_an_accused_signed_in_by_their_number_cannot_see_the_case(
        self, client_for, make_user, draft, awaiting
    ):
        """``signer_q`` matches any participant; only SIGNING_ROLES reach the case (ES-3)."""
        accused = make_user()
        accused.mobile_number = ACCUSED_MOBILE
        accused.save(update_fields=["mobile_number"])
        assert Case.objects.get(pk=draft).status == CaseStatus.PENDING_SIGN

        response = start(client_for(accused), draft, awaiting)

        assert (response.status_code, code_of(response)) == (404, "E00105")

    def test_a_filer_who_is_no_party_is_not_matched_by_their_own_number(
        self, client, user, draft, awaiting
    ):
        user.mobile_number = MOBILE
        user.save(update_fields=["mobile_number"])

        response = start(client, draft, awaiting)

        assert (response.status_code, code_of(response)) == (403, "E03005")

    def test_a_stranger_cannot_see_the_case(self, client_for, make_user, draft, awaiting):
        response = start(client_for(make_user()), draft, awaiting)

        assert (response.status_code, code_of(response)) == (404, "E00105")


class TestRecordingTheSignature:
    def test_a_party_matched_by_number_records_their_own_signature(
        self, client_for, make_user, signing_esp, draft, awaiting
    ):
        """ES-6: the signer the authorizer let start may also record."""
        party = make_user()
        party.mobile_number = MOBILE
        party.save(update_fields=["mobile_number"])
        client = client_for(party)
        started = start(client, draft, awaiting)
        transaction = SigningSteps.complete(client, signing_esp, started.json()["transaction_id"])

        recorded = client.post(
            reverse(
                "case-participant-sign",
                args=[draft, awaiting["complainant"]["case_participant_id"]],
            ),
            {"signature_document_id": transaction.signed_file_id},
            format="json",
        )

        assert recorded.status_code == 200, recorded.json()

    def test_a_clerks_signature_is_not_recorded(self, client, draft, awaiting):
        clerk = make_clerk(MOBILE)
        signed = make_file()
        ESignTransaction.objects.create(
            module="cases",
            entity_type=EntityType.CASE_FILING.value,
            entity_id=str(draft),
            signer=clerk,
            provider="mock",
            provider_transaction_id="cases-clerk",
            source_file_id=str(awaiting["file_id"]),
            signed_file_id=str(signed.pk),
            status=ESignStatus.SUCCESS.value,
            expires_at=timezone.now(),
            completed_at=timezone.now(),
        )

        response = client.post(
            reverse(
                "case-participant-sign",
                args=[draft, awaiting["complainant"]["case_participant_id"]],
            ),
            {"signature_document_id": str(signed.pk)},
            format="json",
        )

        assert response.status_code == 400
        [error] = response.json()["errors"]
        assert (error["code"], error["field"]) == ("E07027", "signature_document_id")
        assert not CaseParticipant.objects.get(
            pk=awaiting["complainant"]["case_participant_id"]
        ).has_signed


class TestSignerNumbersAtValidation:
    """Spec 0021 #6.3: a number that can never sign for its party is refused early (ES-12)."""

    def signer_errors(self, client, draft):
        return [
            error
            for error in validate(client, draft)["errors"]
            if "filer's" in error["message"] or "cannot be used to sign" in error["message"]
        ]

    def test_the_filers_number_on_a_complainant_is_reported(self, client, user, draft, pdf):
        complainant = make_complete_case(client, draft, pdf)
        user.mobile_number = MOBILE
        user.save(update_fields=["mobile_number"])

        assert self.signer_errors(client, draft) == [
            {
                "field": f"participants.{complainant['case_participant_id']}",
                "message": "Complainant #1's mobile number is the filer's. Enter the "
                "complainant's own number, or add the filer as this complainant.",
            }
        ]

    def test_a_clerks_number_on_a_poa_holder_is_reported(self, client, draft, pdf):
        complainant = make_complete_case(client, draft, pdf)
        holder = add_poa_holder(
            client, draft, [complainant["case_participant_id"]], mobile_numbers=[POA_MOBILE]
        ).json()
        upload_identity_proof(client, draft, pdf, holder)
        upload(
            client,
            draft,
            pdf,
            "POA_DOCUMENT",
            case_participant_id=complainant["case_participant_id"],
        )
        # Compared by digits: a clerk's E.164 number matches however it was entered.
        make_clerk(POA_MOBILE)

        assert self.signer_errors(client, draft) == [
            {
                "field": f"participants.{holder['case_participant_id']}",
                "message": "POA holder #1's mobile number cannot be used to sign for this party.",
            }
        ]

    def test_a_clerks_number_on_a_complainant_is_reported(self, client, draft, pdf):
        complainant = make_complete_case(client, draft, pdf)
        make_clerk(MOBILE)

        errors = self.signer_errors(client, draft)

        assert [error["field"] for error in errors] == [
            f"participants.{complainant['case_participant_id']}"
        ]

    def test_a_filer_who_is_the_complainant_is_not_reported(self, client, user, draft, pdf):
        """The filer added as the complainant (``"self": true``) signs as themselves."""
        complainant = make_complete_case(client, draft, pdf)
        Person.objects.filter(pk=complainant["person_id"]).update(user=user)
        user.mobile_number = MOBILE
        user.save(update_fields=["mobile_number"])

        assert self.signer_errors(client, draft) == []

    def test_an_inactive_clerk_account_is_not_reported(self, client, draft, pdf):
        make_complete_case(client, draft, pdf)
        clerk = make_clerk(MOBILE)
        clerk.is_active = False
        clerk.save(update_fields=["is_active"])

        assert self.signer_errors(client, draft) == []

    def test_validation_is_refused_on_submit(self, client, user, draft, pdf):
        make_complete_case(client, draft, pdf)
        user.mobile_number = MOBILE
        user.save(update_fields=["mobile_number"])

        response = submit(client, draft, "signing")

        assert response.status_code == 400
        assert {error["code"] for error in response.json()["errors"]} == {"E07005"}
