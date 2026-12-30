"""Signing a filing on paper: upload the signed copy, every signer confirms by OTP.

efiling.md §18: ``SIG-01/02`` (the mode), ``SIG-04`` (every party signs the
same way), ``SIG-05`` (each signer confirms by phone OTP on their own device),
``SIG-10`` (why digital signing was not used).
"""

import uuid
from datetime import datetime, timedelta
from io import StringIO
from unittest.mock import patch

import pytest
from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.cases.models import (
    Case,
    CaseContact,
    CaseParticipant,
    CaseStatus,
    ComplaintSigningPackage,
    SigningOption,
    SigningPackageStatus,
)
from apps.cases.services.physical_sign import signatory_token
from apps.cases.services.signing import can_sign_case_filing
from apps.esign.constants import ESignStatus
from apps.esign.models import ESignTransaction
from apps.files.models import File
from apps.pdf.tests.factories import simple_pdf
from apps.users.services import otp as otp_service

from .conftest import error_codes, set_paper_signing_confirmation
from .test_complaint_pdf import add_second_complainant, prepare, read
from .test_filing import SECOND_MOBILE, make_complete_case
from .test_participants import MOBILE

pytestmark = pytest.mark.django_db

TEMPLATE_SEED = settings.BASE_DIR.parent / "data" / "seed" / "core" / "pdf"


@pytest.fixture(autouse=True)
def template():
    call_command("seed", str(TEMPLATE_SEED), "--strict", stdout=StringIO())


@pytest.fixture(autouse=True)
def fresh_otp_state():
    """OTP codes and resend cooldowns live in the cache; start every test without any."""
    from django.core.cache import cache

    cache.clear()
    yield
    cache.clear()


@pytest.fixture(autouse=True)
def confirmation_on():
    """Signers confirm by OTP (the switch on); ``TestWithoutConfirmation`` turns it off."""
    set_paper_signing_confirmation(True)


@pytest.fixture
def pdf():
    def factory(name="scan.pdf", content_type="application/pdf"):
        return SimpleUploadedFile(name, simple_pdf(text=name), content_type=content_type)

    return factory


@pytest.fixture
def sent():
    """Capture the codes sent: ``{mobile: (code, context)}``.

    The template each went out with is kept on ``sent.templates``.
    """

    class Sent(dict):
        """Codes by number, with the template each was sent with."""

    codes = Sent()
    codes.templates = {}

    def capture(mobile_number, code, purpose, context=None, *, message_key=None):
        codes[mobile_number] = (code, context)
        codes.templates[mobile_number] = message_key or otp_service.MESSAGE_KEYS[purpose]

    with patch("apps.users.services.otp._send_sms", side_effect=capture):
        yield codes


def submit(client, case_id, option=None):
    body = {} if option is None else {"signing_option": option}
    return client.post(reverse("case-submit-for-signing", args=[case_id]), body, format="json")


def upload_copy(client, case_id, reason="OTP_NOT_RECEIVED", note="", content=None, send_codes=None):
    """Upload the signed copy; the codes go out once the upload commits."""
    from django.db import connection

    signed = SimpleUploadedFile(
        "signed.pdf", content or simple_pdf(text="signed"), content_type="application/pdf"
    )
    start = len(connection.run_on_commit)
    body = {"file": signed, "reason": reason, "reason_note": note}
    if send_codes is not None:
        body["send_codes"] = "true" if send_codes else "false"
    response = client.post(
        reverse("case-physical-upload", args=[case_id]), body, format="multipart"
    )
    # The test runs in one transaction that never commits: run what the
    # upload scheduled for its commit.
    callbacks = connection.run_on_commit[start:]
    del connection.run_on_commit[start:]
    for _, callback, _ in callbacks:
        callback()
    return response


def confirm(case_id, participant_id, otp, token=None):
    """Confirm from the signer's own device, with the token in their link: no login."""
    return APIClient().post(
        reverse("case-physical-sign-confirm", args=[case_id]),
        {"token": token or signatory_token(case_id, participant_id), "otp": otp},
        format="json",
    )


@pytest.fixture
def physical(client, draft, pdf, sent):
    """Two complainants, the case submitted for physical signing and its PDF prepared."""
    first = make_complete_case(client, draft, pdf)
    second = add_second_complainant(client, draft, pdf)
    assert submit(client, draft, "PHYSICAL").status_code == 200
    assert prepare(client, draft).status_code == 201
    return {"first": first, "second": second}


class TestSigningOption:
    def test_submit_records_the_option(self, client, draft, pdf):
        make_complete_case(client, draft, pdf)

        response = submit(client, draft, "PHYSICAL")

        assert response.status_code == 200
        assert response.json()["signing_option"] == "PHYSICAL"
        assert Case.objects.get(pk=draft).signing_option == SigningOption.PHYSICAL

    def test_digital_when_not_sent(self, client, draft, pdf):
        make_complete_case(client, draft, pdf)

        assert submit(client, draft).json()["signing_option"] == "DIGITAL"

    def test_an_unknown_option_is_refused(self, client, draft, pdf):
        make_complete_case(client, draft, pdf)

        response = submit(client, draft, "CARRIER_PIGEON")

        assert response.status_code == 400
        assert "signing_option" in error_codes(response)
        assert Case.objects.get(pk=draft).status == CaseStatus.DRAFT_IN_PROGRESS

    def test_exposed_on_the_case_and_the_signing_package(self, client, draft, physical):
        detail = client.get(reverse("case-detail", args=[draft])).json()
        listed = client.get(reverse("case-list")).json()["results"][0]
        package = client.get(reverse("case-complaint-signing", args=[draft])).json()

        assert detail["signing_option"] == listed["signing_option"] == "PHYSICAL"
        assert package["signing_option"] == "PHYSICAL"
        assert package["physical_upload"] is None

    def test_return_to_draft_clears_it(self, client, draft, physical):
        response = client.post(
            reverse("case-return-to-draft", args=[draft]), {"reason": "Fix"}, format="json"
        )

        assert response.json()["signing_option"] is None

    def test_a_correction_returns_to_digital(self, client, draft, physical):
        from apps.cases.services.filing import return_to_signing

        case = Case.objects.get(pk=draft)
        case.status = CaseStatus.PENDING_CORRECTION
        case.save()

        return_to_signing(case)

        case.refresh_from_db()
        assert (case.status, case.signing_option) == (
            CaseStatus.PENDING_SIGN,
            SigningOption.DIGITAL,
        )


class TestSwitchToPhysical:
    def switch(self, client, case_id):
        return client.post(reverse("case-signing-option-physical", args=[case_id]))

    def test_a_digital_case_nobody_signed_switches(self, client, draft, pdf):
        make_complete_case(client, draft, pdf)
        submit(client, draft)

        response = self.switch(client, draft)

        assert response.status_code == 200
        assert response.json()["signing_option"] == "PHYSICAL"
        # Switching again changes nothing.
        assert self.switch(client, draft).json()["signing_option"] == "PHYSICAL"

    def test_refused_once_someone_has_signed(self, client, draft, pdf):
        complainant = make_complete_case(client, draft, pdf)
        submit(client, draft)
        CaseParticipant.objects.filter(pk=complainant["case_participant_id"]).update(
            has_signed=True
        )

        response = self.switch(client, draft)

        assert response.status_code == 409
        assert error_codes(response) == {None: ["E07044"]}

    @staticmethod
    def _attempt(draft, user, package, status):
        """An e-sign attempt of the case's copy to sign, in ``status``."""
        return ESignTransaction.objects.create(
            module="cases",
            entity_type="CASE_FILING",
            entity_id=str(draft),
            signer=user,
            provider="mock",
            source_file_id=package["current_file_id"],
            placeholder_file_id="placeholder" if status == ESignStatus.SIGNING.value else "",
            status=status,
            expires_at=Case.objects.get(pk=draft).updated_at,
        )

    def test_a_pending_e_sign_is_abandoned_and_the_case_switches(self, client, user, draft, pdf):
        """The OTP never came and the signer closed the ESP window: switch to paper at once.

        The attempt is failed as ``ESIGN_ABANDONED``, so a late callback for
        it can never put an e-signature on a case signed on paper.
        """
        make_complete_case(client, draft, pdf)
        submit(client, draft)
        package = prepare(client, draft).json()
        attempt = self._attempt(draft, user, package, ESignStatus.PENDING.value)

        response = self.switch(client, draft)

        assert response.status_code == 200, response.json()
        assert Case.objects.get(pk=draft).signing_option == SigningOption.PHYSICAL
        attempt.refresh_from_db()
        assert (attempt.status, attempt.failure_code) == (
            ESignStatus.FAILURE.value,
            "ESIGN_ABANDONED",
        )

    def test_refused_while_a_signature_is_being_written(self, client, user, draft, pdf):
        """The ESP has answered (``SIGNING``): let that signature finish first."""
        make_complete_case(client, draft, pdf)
        submit(client, draft)
        package = prepare(client, draft).json()
        writing = self._attempt(draft, user, package, ESignStatus.SIGNING.value)
        pending = self._attempt(draft, user, package, ESignStatus.PENDING.value)

        response = self.switch(client, draft)

        assert response.status_code == 409
        assert error_codes(response) == {None: ["E07039"]}
        assert Case.objects.get(pk=draft).signing_option == SigningOption.DIGITAL
        # The step rolled back: nothing was abandoned either.
        writing.refresh_from_db()
        pending.refresh_from_db()
        assert (writing.status, pending.status) == (
            ESignStatus.SIGNING.value,
            ESignStatus.PENDING.value,
        )

    def test_refused_outside_signing(self, client, draft, pdf):
        make_complete_case(client, draft, pdf)

        response = self.switch(client, draft)

        assert response.status_code == 409
        assert error_codes(response) == {None: ["E07004"]}


class TestUpload:
    def test_stores_the_copy_and_sends_every_signer_a_code(self, client, draft, physical, sent):
        response = upload_copy(client, draft, content=simple_pdf(text="wet signed"))

        assert response.status_code == 200
        body = response.json()
        assert body["physical_upload"]["reason"] == "OTP_NOT_RECEIVED"
        assert body["physical_upload"]["confirmed_participant_ids"] == []
        # The uploaded copy is now the file being signed, and the one shown.
        assert read(body["current_file_id"]) == simple_pdf(text="wet signed")
        assert client.get(reverse("case-complaint-pdf", args=[draft])).content == simple_pdf(
            text="wet signed"
        )
        # One code per signer, to the number entered for them, with the link.
        assert set(sent) == {MOBILE, SECOND_MOBILE}
        code, context = sent[MOBILE]
        token = signatory_token(draft, physical["first"]["case_participant_id"])
        assert context["link"] == (
            f"{settings.FRONTEND_URL}/cases/{draft}/physical-sign?token={token}"
        )
        assert Case.objects.get(pk=draft).status == CaseStatus.PENDING_SIGN

    def test_only_a_pdf_is_accepted(self, client, draft, physical):
        image = SimpleUploadedFile("signed.png", b"\x89PNG\r\n\x1a\n" + bytes(16), "image/png")

        response = client.post(
            reverse("case-physical-upload", args=[draft]),
            {"file": image, "reason": "OTP_NOT_RECEIVED"},
            format="multipart",
        )

        assert response.status_code == 400
        assert "file" in error_codes(response)

    def test_something_else_needs_a_note(self, client, draft, physical):
        response = upload_copy(client, draft, reason="OTHER")

        assert response.status_code == 400
        assert error_codes(response) == {"reason_note": ["E00002"]}
        assert upload_copy(client, draft, reason="OTHER", note="Printer at hand").status_code == 200

    def test_a_digital_case_takes_no_upload(self, client, draft, pdf):
        make_complete_case(client, draft, pdf)
        submit(client, draft)
        prepare(client, draft)

        response = upload_copy(client, draft)

        assert response.status_code == 409
        assert error_codes(response) == {None: ["E07044"]}
        # The stored scan is not kept.
        assert not File.objects.filter(tags__name="physically-signed").exists()

    def test_the_pdf_must_be_prepared_first(self, client, draft, pdf, sent):
        make_complete_case(client, draft, pdf)
        submit(client, draft, "PHYSICAL")

        assert upload_copy(client, draft).status_code == 409

    def test_uploading_again_resets_every_confirmation(self, client, draft, physical, sent):
        upload_copy(client, draft)
        first_id = physical["first"]["case_participant_id"]
        assert confirm(draft, first_id, sent[MOBILE][0]).status_code == 200
        old = ComplaintSigningPackage.objects.get(case_id=draft).current_file_id

        with patch("apps.users.services.otp.cache.add", return_value=True):
            response = upload_copy(client, draft, content=simple_pdf(text="second scan"))

        assert response.json()["physical_upload"]["confirmed_participant_ids"] == []
        assert not File.objects.filter(pk=old).exists()

    def test_a_failed_send_keeps_the_upload_and_reaches_the_others(
        self, client, draft, physical, sent
    ):
        from apps.users.services import otp

        real = otp._send_sms

        def flaky(mobile_number, *args, **kwargs):
            if mobile_number == MOBILE:
                raise RuntimeError("SMS gateway down")
            return real(mobile_number, *args, **kwargs)

        with patch("apps.users.services.otp._send_sms", side_effect=flaky):
            response = upload_copy(client, draft, content=simple_pdf(text="kept"))

        assert response.status_code == 200
        package = ComplaintSigningPackage.objects.get(case_id=draft)
        assert read(str(package.current_file_id)) == simple_pdf(text="kept")
        # The other signer still got a code; the failed one can ask again.
        assert set(sent) == {SECOND_MOBILE}

    def test_a_code_sent_for_an_earlier_copy_cannot_confirm_the_new_one(
        self, client, draft, physical, sent
    ):
        upload_copy(client, draft)
        old_code = sent[MOBILE][0]
        sent.clear()

        # The new copy goes up inside the resend cooldown: no new code reaches
        # the signer, yet the old one is revoked all the same.
        upload_copy(client, draft, content=simple_pdf(text="second scan"))

        assert sent == {}
        response = confirm(draft, physical["first"]["case_participant_id"], old_code)
        assert response.status_code == 400
        assert error_codes(response) == {"otp": ["E07046"]}

    def test_a_signer_with_no_mobile_number_is_skipped(self, client, draft, physical, sent):
        CaseContact.objects.filter(
            case_participant_id=physical["first"]["case_participant_id"]
        ).update(is_active=False)

        assert upload_copy(client, draft).status_code == 200

        assert set(sent) == {SECOND_MOBILE}


class TestConfirm:
    def test_every_signer_confirms_then_the_case_moves_to_payment(
        self, client, draft, physical, sent
    ):
        upload_copy(client, draft)
        first_id = physical["first"]["case_participant_id"]
        second_id = physical["second"]["case_participant_id"]

        one = confirm(draft, first_id, sent[MOBILE][0])
        assert one.status_code == 200
        assert one.json()["status"] == "PENDING_SIGN"

        two = confirm(draft, second_id, sent[SECOND_MOBILE][0])
        assert two.status_code == 200
        assert two.json()["status"] == "PENDING_PAYMENT"

        package = ComplaintSigningPackage.objects.get(case_id=draft)
        assert package.status == SigningPackageStatus.COMPLETE
        assert set(package.physical_confirmed) == {first_id, second_id}
        signed = CaseParticipant.objects.filter(pk__in=[first_id, second_id])
        assert all(p.has_signed for p in signed)
        assert all(p.signature_document_id == package.current_file_id for p in signed)

    def test_a_wrong_code_is_refused(self, client, draft, physical, sent):
        upload_copy(client, draft)

        response = confirm(draft, physical["first"]["case_participant_id"], "000000")

        assert response.status_code == 400
        assert error_codes(response) == {"otp": ["E07046"]}

    def test_a_signer_confirms_once(self, client, draft, physical, sent):
        upload_copy(client, draft)
        first_id = physical["first"]["case_participant_id"]
        confirm(draft, first_id, sent[MOBILE][0])

        response = confirm(draft, first_id, sent[MOBILE][0])

        assert response.status_code == 409
        assert error_codes(response) == {None: ["E07047"]}

    def test_someone_who_is_not_a_signer_is_refused(self, client, draft, physical, sent):
        upload_copy(client, draft)

        response = confirm(draft, "00000000-0000-0000-0000-000000000000", "123456")

        assert error_codes(response) == {"token": ["E07046"]}

    def test_nothing_to_confirm_before_the_upload(self, client, draft, physical):
        response = confirm(draft, physical["first"]["case_participant_id"], "123456")

        assert response.status_code == 409
        assert error_codes(response) == {None: ["E07045"]}

    def test_signers_sharing_a_number_get_one_code_that_confirms_both(
        self, client, draft, physical, sent
    ):
        CaseContact.objects.filter(
            case_participant_id=physical["second"]["case_participant_id"], value=SECOND_MOBILE
        ).update(value=MOBILE)

        upload_copy(client, draft)

        assert set(sent) == {MOBILE}
        response = confirm(draft, physical["second"]["case_participant_id"], sent[MOBILE][0])
        assert response.json()["status"] == "PENDING_PAYMENT"
        package = ComplaintSigningPackage.objects.get(case_id=draft)
        assert set(package.physical_confirmed) == {
            physical["first"]["case_participant_id"],
            physical["second"]["case_participant_id"],
        }

    def test_the_last_confirmation_is_kept_in_the_case_history(self, client, draft, physical, sent):
        upload_copy(client, draft)
        confirm(draft, physical["first"]["case_participant_id"], sent[MOBILE][0])
        confirm(draft, physical["second"]["case_participant_id"], sent[SECOND_MOBILE][0])

        latest = Case.objects.get(pk=draft).history.first()
        assert latest.status == CaseStatus.PENDING_PAYMENT

    def test_the_last_confirmation_raises_the_filing_bill(self, client, draft, physical, sent):
        """Physical signing enters payment as digital signing does: the bill is raised."""
        from apps.cases.models import FilingDemand

        upload_copy(client, draft)
        confirm(draft, physical["first"]["case_participant_id"], sent[MOBILE][0])
        assert not FilingDemand.objects.filter(case_id=draft).exists()

        confirm(draft, physical["second"]["case_participant_id"], sent[SECOND_MOBILE][0])

        assert FilingDemand.objects.filter(case_id=draft).count() == 1
        bill = client.get(reverse("case-fees", args=[draft])).json()
        assert bill["demand"]["status"] == "RAISED"

    def test_a_tampered_token_is_refused(self, client, draft, physical, sent):
        upload_copy(client, draft)
        token = signatory_token(draft, physical["first"]["case_participant_id"]) + "x"

        response = confirm(draft, None, sent[MOBILE][0], token=token)

        assert response.status_code == 400
        assert error_codes(response) == {"token": ["E07046"]}

    def test_a_token_for_another_case_is_refused(self, client, draft, physical, sent):
        upload_copy(client, draft)
        other_case = "11111111-1111-1111-1111-111111111111"
        token = signatory_token(other_case, physical["first"]["case_participant_id"])

        response = confirm(draft, None, sent[MOBILE][0], token=token)

        assert error_codes(response) == {"token": ["E07046"]}

    def test_a_copy_replaced_while_confirming_is_refused(self, client, draft, physical, sent):
        from apps.cases.services import physical_sign

        upload_copy(client, draft)
        first_id = physical["first"]["case_participant_id"]
        real = physical_sign.verify_and_consume_otp

        def then_replaced(*args, **kwargs):
            ok = real(*args, **kwargs)
            ComplaintSigningPackage.objects.filter(case_id=draft).update(
                physical_uploaded_at=timezone.now()
            )
            return ok

        with patch.object(physical_sign, "verify_and_consume_otp", side_effect=then_replaced):
            response = confirm(draft, first_id, sent[MOBILE][0])

        assert error_codes(response) == {"otp": ["E07046"]}
        assert ComplaintSigningPackage.objects.get(case_id=draft).physical_confirmed == []

    def test_nothing_to_confirm_once_the_case_has_moved_on(self, client, draft, physical, sent):
        upload_copy(client, draft)
        Case.objects.filter(pk=draft).update(status=CaseStatus.DRAFT_IN_PROGRESS)

        response = confirm(draft, physical["first"]["case_participant_id"], sent[MOBILE][0])

        assert response.status_code == 409
        assert error_codes(response) == {None: ["E07004"]}

    def test_a_code_for_one_case_does_not_confirm_another(
        self, client, user, draft, pdf, physical, sent
    ):
        """The same number signs on two cases: each case's code confirms only that case."""
        from apps.cases.services import services
        from apps.cases.services.case_types import CaseType

        other = services.start_draft(user, CaseType.CHEQUE_BOUNCE)["draft_session_id"]
        other_first = make_complete_case(client, other, pdf)
        submit(client, other, "PHYSICAL")
        prepare(client, other)
        with patch("apps.users.services.otp.cache.add", return_value=True):
            upload_copy(client, draft)
        code_for_draft = sent[MOBILE][0]
        sent.clear()
        with patch("apps.users.services.otp.cache.add", return_value=True):
            upload_copy(client, other)
        code_for_other = sent[MOBILE][0]

        # The other case's valid link with this case's code: refused.
        response = confirm(other, other_first["case_participant_id"], code_for_draft)
        assert error_codes(response) == {"otp": ["E07046"]}
        assert ComplaintSigningPackage.objects.get(case_id=other).physical_confirmed == []
        # Each code still confirms its own case.
        assert confirm(other, other_first["case_participant_id"], code_for_other).status_code == 200
        first_id = physical["first"]["case_participant_id"]
        assert confirm(draft, first_id, code_for_draft).status_code == 200

    def test_an_unknown_case_is_refused(self):
        response = confirm("11111111-1111-1111-1111-111111111111", "x" * 36, "123456")

        assert response.status_code == 400


class TestSendCode:
    def send(self, case_id, participant_id):
        return APIClient().post(
            reverse("case-physical-sign-send-otp", args=[case_id]),
            {"token": signatory_token(case_id, participant_id)},
            format="json",
        )

    def test_resends_a_code_to_the_signer(self, client, draft, physical, sent):
        with patch("apps.users.services.otp.cache.add", return_value=True):
            upload_copy(client, draft)
        sent.clear()

        with patch("apps.users.services.otp.cache.add", return_value=True):
            response = self.send(draft, physical["first"]["case_participant_id"])

        assert response.status_code == 202
        assert set(sent) == {MOBILE}

    def test_inside_the_cooldown_it_waits(self, client, draft, physical, sent):
        upload_copy(client, draft)

        response = self.send(draft, physical["first"]["case_participant_id"])

        assert response.status_code == 429

    def test_a_signer_with_no_mobile_number_gets_no_code(self, client, draft, physical, sent):
        upload_copy(client, draft)
        sent.clear()
        first_id = physical["first"]["case_participant_id"]
        CaseContact.objects.filter(case_participant_id=first_id).update(is_active=False)

        with patch("apps.users.services.otp.cache.add", return_value=True):
            response = self.send(draft, first_id)

        assert response.status_code == 202
        assert sent == {}

    def test_a_signer_who_confirmed_gets_no_code(self, client, draft, physical, sent):
        upload_copy(client, draft)
        first_id = physical["first"]["case_participant_id"]
        confirm(draft, first_id, sent[MOBILE][0])

        assert self.send(draft, first_id).status_code == 409


class TestResend:
    """The filing side resends one signatory their SMS: link and a fresh code."""

    def resend(self, client, case_id, participant_id):
        return client.post(
            reverse("case-physical-sign-resend", args=[case_id]),
            {"case_participant_id": str(participant_id)},
            format="json",
        )

    def test_sends_the_signatory_their_link_and_a_fresh_code(self, client, draft, physical, sent):
        upload_copy(client, draft)
        first_id = physical["first"]["case_participant_id"]
        old_code = sent[MOBILE][0]
        sent.clear()

        with patch("apps.users.services.otp.cache.add", return_value=True):
            response = self.resend(client, draft, first_id)

        assert response.status_code == 202
        # One SMS, to that signatory's number only, with their own link.
        assert set(sent) == {MOBILE}
        code, context = sent[MOBILE]
        token = signatory_token(draft, first_id)
        assert context["link"] == (
            f"{settings.FRONTEND_URL}/cases/{draft}/physical-sign?token={token}"
        )
        # Neither the code nor the token reaches the filer.
        assert code not in response.content.decode()
        assert token not in response.content.decode()
        # The new code confirms; the one it replaced does not.
        assert confirm(draft, first_id, old_code).status_code == 400
        assert confirm(draft, first_id, code).status_code == 200

    def test_nothing_else_changes(self, client, draft, physical, sent):
        upload_copy(client, draft)
        first_id = physical["first"]["case_participant_id"]
        second_id = physical["second"]["case_participant_id"]
        assert confirm(draft, first_id, sent[MOBILE][0]).status_code == 200
        before = ComplaintSigningPackage.objects.get(case_id=draft)
        sent.clear()

        with patch("apps.users.services.otp.cache.add", return_value=True):
            assert self.resend(client, draft, second_id).status_code == 202

        after = ComplaintSigningPackage.objects.get(case_id=draft)
        assert (after.current_file_id, after.physical_uploaded_at) == (
            before.current_file_id,
            before.physical_uploaded_at,
        )
        assert after.physical_confirmed == [first_id]
        assert set(sent) == {SECOND_MOBILE}

    def test_the_signing_package_says_whom_to_resend_to(self, client, draft, physical, sent):
        """Each signatory row says whether it has confirmed: the rest can be resent to."""
        upload_copy(client, draft)
        first_id = physical["first"]["case_participant_id"]
        confirm(draft, first_id, sent[MOBILE][0])

        rows = client.get(reverse("case-complaint-signing", args=[draft])).json()["signatories"]

        assert {row["case_participant_id"]: row["confirmed"] for row in rows} == {
            first_id: True,
            physical["second"]["case_participant_id"]: False,
        }

    def test_a_digital_case_has_no_confirmed_flag(self, client, draft, pdf):
        make_complete_case(client, draft, pdf)
        submit(client, draft)

        rows = prepare(client, draft).json()["signatories"]

        assert [row["confirmed"] for row in rows] == [None]

    def test_a_signatory_with_no_mobile_number_is_refused(
        self, client, draft, physical, sent, caplog
    ):
        """Nothing is sent, so the filer is not told it was, nor is a resend logged."""
        upload_copy(client, draft)
        sent.clear()
        second_id = physical["second"]["case_participant_id"]
        CaseContact.objects.filter(case_participant_id=second_id).update(is_active=False)

        with patch("apps.users.services.otp.cache.add", return_value=True):
            response = self.resend(client, draft, second_id)

        assert (response.status_code, error_codes(response)) == (409, {None: ["E07050"]})
        assert sent == {}
        assert "PHYSICAL_SIGN_CODE_RESENT" not in caplog.text

    def test_a_signatory_who_confirmed_gets_no_sms(self, client, draft, physical, sent):
        upload_copy(client, draft)
        first_id = physical["first"]["case_participant_id"]
        confirm(draft, first_id, sent[MOBILE][0])
        sent.clear()

        with patch("apps.users.services.otp.cache.add", return_value=True):
            response = self.resend(client, draft, first_id)

        assert (response.status_code, error_codes(response)) == (409, {None: ["E07047"]})
        assert sent == {}

    def test_inside_the_cooldown_it_waits(self, client, draft, physical, sent):
        upload_copy(client, draft)

        response = self.resend(client, draft, physical["first"]["case_participant_id"])

        assert (response.status_code, error_codes(response)) == (429, {None: ["E01005"]})
        assert int(response["Retry-After"]) >= 1

    def test_someone_who_is_not_a_signatory_is_refused(self, client, draft, physical, sent):
        upload_copy(client, draft)

        response = self.resend(client, draft, "00000000-0000-0000-0000-000000000000")

        assert (response.status_code, error_codes(response)) == (
            400,
            {"case_participant_id": ["E07046"]},
        )

    def test_a_digital_case_is_refused(self, client, draft, pdf, sent):
        complainant = make_complete_case(client, draft, pdf)
        submit(client, draft)
        prepare(client, draft)

        response = self.resend(client, draft, complainant["case_participant_id"])

        assert (response.status_code, error_codes(response)) == (409, {None: ["E07044"]})

    def test_nothing_to_resend_before_the_upload(self, client, draft, physical, sent):
        response = self.resend(client, draft, physical["first"]["case_participant_id"])

        assert (response.status_code, error_codes(response)) == (409, {None: ["E07045"]})

    def test_a_case_no_longer_pending_signature_is_refused(self, client, draft, physical, sent):
        upload_copy(client, draft)
        Case.objects.filter(pk=draft).update(status=CaseStatus.PENDING_PAYMENT)

        response = self.resend(client, draft, physical["first"]["case_participant_id"])

        assert (response.status_code, error_codes(response)) == (409, {None: ["E07004"]})

    def test_only_the_filing_side_may_resend(
        self, client, client_for, other_user, draft, physical, sent
    ):
        upload_copy(client, draft)
        sent.clear()
        first_id = physical["first"]["case_participant_id"]

        assert self.resend(client_for(other_user), draft, first_id).status_code == 404
        assert self.resend(APIClient(), draft, first_id).status_code in (401, 403)
        assert sent == {}

    def test_a_request_without_an_id_is_refused(self, client, draft, physical, sent):
        upload_copy(client, draft)

        response = client.post(
            reverse("case-physical-sign-resend", args=[draft]), {}, format="json"
        )

        assert response.status_code == 400
        assert "case_participant_id" in error_codes(response)


class TestDigitalStepsRefusePhysicalCases:
    """Every party signs the same way (SIG-04)."""

    def test_no_e_signature_on_a_physical_case(self, user, draft, physical):
        package = ComplaintSigningPackage.objects.get(case_id=draft)
        from apps.parties.models import Person

        Person.objects.filter(pk=physical["first"]["person_id"]).update(user=user)

        assert not can_sign_case_filing(
            user=user, entity_type="CASE_FILING", entity_id=draft, file_id=package.current_file_id
        )

    def test_no_recorded_signature_on_a_physical_case(self, client, user, draft, physical):
        response = client.post(
            reverse(
                "case-participant-sign", args=[draft, physical["first"]["case_participant_id"]]
            ),
            {"signature_document_id": "22222222-2222-2222-2222-222222222222"},
            format="json",
        )

        assert response.status_code == 409
        assert error_codes(response) == {None: ["E07044"]}


class TestWithoutConfirmation:
    """With ``ui_efiling.paper_signing_confirmation_on`` off, the upload signs the complaint."""

    @pytest.fixture(autouse=True)
    def confirmation_on(self):
        """No row: a missing switch counts as off, the default."""

    def test_the_upload_signs_and_moves_the_case_to_payment(self, client, draft, physical, sent):
        from apps.cases.models import FilingDemand

        response = upload_copy(client, draft, content=simple_pdf(text="wet signed"))

        assert response.status_code == 200
        body = response.json()
        assert body["status"] == SigningPackageStatus.COMPLETE
        assert all(row["confirmed"] for row in body["signatories"])
        participants = {
            physical["first"]["case_participant_id"],
            physical["second"]["case_participant_id"],
        }
        assert set(body["physical_upload"]["confirmed_participant_ids"]) == participants
        for participant in CaseParticipant.objects.filter(pk__in=participants):
            assert participant.has_signed
            assert str(participant.signature_document_id) == body["current_file_id"]
        assert Case.objects.get(pk=draft).status == CaseStatus.PENDING_PAYMENT
        assert FilingDemand.objects.filter(case_id=draft).count() == 1
        # No code goes to anyone.
        assert sent == {}

    def test_uploading_again_is_refused(self, client, draft, physical, sent):
        upload_copy(client, draft)

        response = upload_copy(client, draft)

        assert error_codes(response) == {None: ["E07004"]}

    def test_the_uploader_is_recorded_on_the_move_to_payment(
        self, client, user, draft, physical, sent
    ):
        # Whoever last saved the case before the upload must not be credited.
        Case.objects.filter(pk=draft).update(updated_by=None)

        upload_copy(client, draft)

        latest = Case.objects.get(pk=draft).history.first()
        assert latest.status == CaseStatus.PENDING_PAYMENT
        assert latest.updated_by_id == user.pk

    def test_an_inactive_row_counts_as_off(self, client, draft, physical, sent):
        set_paper_signing_confirmation(True, is_active=False)

        upload_copy(client, draft)

        assert Case.objects.get(pk=draft).status == CaseStatus.PENDING_PAYMENT
        assert sent == {}

    def test_codes_sent_for_an_earlier_copy_are_revoked(self, client, draft, physical, sent):
        """A copy uploaded while confirmation was on, then the switch turned off."""
        from apps.users.services.otp import Purpose, verify_and_consume_otp

        set_paper_signing_confirmation(True)
        old_file = upload_copy(client, draft).json()["current_file_id"]
        old_code = sent[MOBILE][0]
        set_paper_signing_confirmation(False)
        sent.clear()

        upload_copy(client, draft)

        assert sent == {}
        assert Case.objects.get(pk=draft).status == CaseStatus.PENDING_PAYMENT
        assert not verify_and_consume_otp(
            MOBILE, old_code, Purpose.CASE_SIGN_CONFIRM, scope=f"{draft}:{old_file}"
        )


class TestPhysicalSignTasks:
    """Paper signing carries no digital Sign tasks (spec 0041 #5.1, SIG-11)."""

    def _open_sign_tasks(self, draft):
        from apps.workflows.models import CaseTask

        return CaseTask.objects.filter(
            case_id=draft, task__task_key="sign_complaint", status="OPEN"
        )

    def test_physical_submit_opens_no_sign_tasks(self, client, draft, pdf):
        make_complete_case(client, draft, pdf)
        assert submit(client, draft, "PHYSICAL").status_code == 200
        assert prepare(client, draft).status_code == 201

        from apps.workflows.models import CaseTask

        assert not CaseTask.objects.filter(case_id=draft, task__task_key="sign_complaint").exists()

    def test_switching_to_physical_expires_sign_tasks(self, client, draft, pdf):
        make_complete_case(client, draft, pdf)
        assert submit(client, draft).status_code == 200
        assert self._open_sign_tasks(draft).exists()

        response = client.post(reverse("case-signing-option-physical", args=[draft]))

        assert response.status_code == 200
        assert not self._open_sign_tasks(draft).exists()


# --- Issue #511: the filer sends each code and enters it ----------------------


def send_otp(client, case_id, signatory_id, sms="CODE_ONLY"):
    """The filer's "Send OTP" on one signatory's row (``resend``)."""
    body = {"signatory_id": str(signatory_id)}
    if sms is not None:  # None: leave it out, to get the default
        body["sms"] = sms
    with patch("apps.users.services.otp.cache.add", return_value=True):
        return client.post(
            reverse("case-physical-sign-resend", args=[case_id]), body, format="json"
        )


def filer_confirm(client, case_id, signatory_id, otp, field="signatory_id"):
    """The filer types in the code the signatory read out."""
    return client.post(
        reverse("case-physical-sign-filer-confirm", args=[case_id]),
        {field: str(signatory_id), "otp": otp},
        format="json",
    )


class TestUploadWithoutCodes:
    def test_send_codes_false_texts_nobody(self, client, draft, physical, sent):
        response = upload_copy(client, draft, send_codes=False)

        assert response.status_code == 200
        assert response.json()["physical_upload"]["confirmed_participant_ids"] == []
        assert sent == {}

    def test_codes_for_the_replaced_copy_are_still_revoked(self, client, draft, physical, sent):
        from apps.cases.services import physical_sign

        first = upload_copy(client, draft).json()["current_file_id"]
        old_code = sent[MOBILE][0]
        first_id = physical["first"]["case_participant_id"]

        with patch.object(physical_sign, "revoke_otp", wraps=physical_sign.revoke_otp) as revoke:
            assert (
                upload_copy(client, draft, content=simple_pdf(text="again"), send_codes=False)
            ).status_code == 200

        # Revoked by the copy they were sent for, not merely outscoped by the new one.
        old_scope = f"{draft}:{first}"
        assert {call.args[0] for call in revoke.call_args_list} == {MOBILE, SECOND_MOBILE}
        assert {call.kwargs["scope"] for call in revoke.call_args_list} == {old_scope}
        response = confirm(draft, first_id, old_code)
        assert response.status_code == 400
        assert error_codes(response) == {"otp": ["E07046"]}


class TestSendOtp:
    def test_sends_the_code_alone_and_says_when_it_expires(
        self, client, draft, physical, sent, settings
    ):
        settings.OTP_TTL_SECONDS = 300
        upload_copy(client, draft, send_codes=False)
        first_id = physical["first"]["case_participant_id"]
        before = timezone.now()

        response = send_otp(client, draft, first_id)

        assert response.status_code == 202
        assert set(sent) == {MOBILE}
        code, context = sent[MOBILE]
        # No link: the code is read out and entered by the filer.
        assert context == {"case_number": context["case_number"]}
        assert sent.templates[MOBILE] == "CASE_FILING_SIGN_CONFIRM_CODE_SMS"
        expires_at = datetime.fromisoformat(response.json()["expires_at"])
        assert before + timedelta(seconds=299) <= expires_at
        assert expires_at <= timezone.now() + timedelta(seconds=301)
        assert code not in response.content.decode()

    def test_the_link_sms_stays_the_default(self, client, draft, physical, sent):
        upload_copy(client, draft, send_codes=False)

        response = send_otp(client, draft, physical["first"]["case_participant_id"], sms=None)

        assert response.status_code == 202
        assert "link" in sent[MOBILE][1]
        assert sent.templates[MOBILE] == "CASE_FILING_MOBILE_VERIFICATION_OTP_SMS"
        assert "expires_at" in response.json()

    def test_the_code_only_template_takes_no_link(self, db):
        from apps.messaging.models import MessageTemplate

        call_command(
            "seed",
            str(settings.BASE_DIR.parent / "data/seed/core/messaging/case_filing_templates.toml"),
            stdout=StringIO(),
        )
        template = MessageTemplate.objects.get(message_key="CASE_FILING_SIGN_CONFIRM_CODE_SMS")
        assert "{{link}}" not in template.content
        assert template.data_schema["required"] == ["otp", "case_number"]
        assert template.data_schema["additionalProperties"] is False


class TestFilerConfirm:
    def test_the_filer_enters_each_code_and_the_last_moves_to_payment(
        self, client, draft, physical, sent
    ):
        upload_copy(client, draft, send_codes=False)
        first_id = physical["first"]["case_participant_id"]
        second_id = physical["second"]["case_participant_id"]

        send_otp(client, draft, first_id)
        response = filer_confirm(client, draft, first_id, sent[MOBILE][0])

        assert response.status_code == 200
        body = response.json()
        assert body["case"]["status"] == CaseStatus.PENDING_SIGN
        rows = {
            row["signatory_id"]: row["confirmed"] for row in body["signing_package"]["signatories"]
        }
        assert rows == {first_id: True, second_id: False}

        send_otp(client, draft, second_id)
        response = filer_confirm(client, draft, second_id, sent[SECOND_MOBILE][0])

        assert response.status_code == 200
        assert response.json()["case"]["status"] == CaseStatus.PENDING_PAYMENT
        assert Case.objects.get(pk=draft).status == CaseStatus.PENDING_PAYMENT
        assert set(
            CaseParticipant.objects.filter(pk__in=[first_id, second_id]).values_list(
                "has_signed", flat=True
            )
        ) == {True}

    def test_a_participant_id_names_the_signatory_too(self, client, draft, physical, sent):
        upload_copy(client, draft, send_codes=False)
        first_id = physical["first"]["case_participant_id"]
        send_otp(client, draft, first_id)

        response = filer_confirm(
            client, draft, first_id, sent[MOBILE][0], field="case_participant_id"
        )

        assert response.status_code == 200

    def test_a_wrong_code_is_refused(self, client, draft, physical, sent):
        upload_copy(client, draft, send_codes=False)
        first_id = physical["first"]["case_participant_id"]
        send_otp(client, draft, first_id)

        response = filer_confirm(client, draft, first_id, "000000")

        assert response.status_code == 400
        assert error_codes(response) == {"otp": ["E07046"]}

    def test_a_signatory_confirms_once(self, client, draft, physical, sent):
        upload_copy(client, draft, send_codes=False)
        first_id = physical["first"]["case_participant_id"]
        send_otp(client, draft, first_id)
        assert filer_confirm(client, draft, first_id, sent[MOBILE][0]).status_code == 200

        response = filer_confirm(client, draft, first_id, sent[MOBILE][0])

        assert response.status_code == 409
        assert error_codes(response) == {None: ["E07047"]}

    def test_someone_who_is_not_a_signatory_is_refused_on_the_field_sent(
        self, client, draft, physical, sent
    ):
        upload_copy(client, draft, send_codes=False)

        response = filer_confirm(client, draft, uuid.uuid4(), "123456")

        assert response.status_code == 400
        assert error_codes(response) == {"signatory_id": ["E07046"]}

    def test_one_signatory_must_be_named(self, client, draft, physical):
        response = client.post(
            reverse("case-physical-sign-filer-confirm", args=[draft]),
            {"otp": "123456"},
            format="json",
        )

        assert response.status_code == 400

    def test_off_the_filing_side_it_is_not_found(
        self, client, client_for, other_user, draft, physical, sent
    ):
        upload_copy(client, draft, send_codes=False)
        first_id = physical["first"]["case_participant_id"]
        send_otp(client, draft, first_id)

        response = filer_confirm(client_for(other_user), draft, first_id, sent[MOBILE][0])

        assert response.status_code == 404
        assert not ComplaintSigningPackage.objects.get(case_id=draft).physical_confirmed

    def test_a_signed_out_caller_is_refused(self, client, draft, physical, sent):
        upload_copy(client, draft, send_codes=False)

        response = filer_confirm(
            APIClient(), draft, physical["first"]["case_participant_id"], "123456"
        )

        assert response.status_code in (401, 403)

    def test_nothing_to_confirm_before_the_upload(self, client, draft, physical):
        response = filer_confirm(client, draft, physical["first"]["case_participant_id"], "1")

        assert response.status_code == 409
        assert error_codes(response) == {None: ["E07045"]}

    def test_a_code_from_the_link_sms_works_here_too(self, client, draft, physical, sent):
        upload_copy(client, draft)
        first_id = physical["first"]["case_participant_id"]

        assert filer_confirm(client, draft, first_id, sent[MOBILE][0]).status_code == 200
