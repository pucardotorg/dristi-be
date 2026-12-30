"""A signatory who never got their SMS is sent it again by the filer (spec 0021 §8.2, SIG-05).

After the upload, the first SMS can fail to reach a signatory: the gateway
fails, or the number is inside its resend cooldown. Without the SMS they have
no link, so they cannot ask for a code themselves. The filer, from the
signing package's ``signatories``, resends it; the signatory then confirms on
their own device, and no new upload is needed.
"""

from io import StringIO
from unittest.mock import patch

import pytest
from django.conf import settings
from django.core.cache import cache
from django.core.management import call_command
from django.urls import reverse

from apps.cases.models import Case, CaseStatus, ComplaintSigningPackage

from ..conftest import set_paper_signing_confirmation
from ..test_complaint_pdf import add_second_complainant, prepare
from ..test_filing import SECOND_MOBILE, make_complete_case
from ..test_participants import MOBILE
from ..test_physical_sign import confirm, submit, upload_copy

pytestmark = pytest.mark.django_db

TEMPLATE_SEED = settings.BASE_DIR.parent / "data" / "seed" / "core" / "pdf"


@pytest.fixture(autouse=True)
def confirmation_on():
    """Signers confirm by OTP: this flow only exists with the switch on."""
    set_paper_signing_confirmation(True)


@pytest.fixture(autouse=True)
def template():
    call_command("seed", str(TEMPLATE_SEED), "--strict", stdout=StringIO())


@pytest.fixture(autouse=True)
def fresh_otp_state():
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def pdf():
    from django.core.files.uploadedfile import SimpleUploadedFile

    from apps.pdf.tests.factories import simple_pdf

    def factory(name="scan.pdf", content_type="application/pdf"):
        return SimpleUploadedFile(name, simple_pdf(text=name), content_type=content_type)

    return factory


def pending(package):
    """The signatories still to confirm, as the frontend works them out."""
    confirmed = set(package["physical_upload"]["confirmed_participant_ids"])
    return [
        s["case_participant_id"]
        for s in package["signatories"]
        if s["case_participant_id"] not in confirmed
    ]


@pytest.mark.parametrize("failure", ["gateway", "cooldown"])
def test_a_signatory_whose_sms_was_lost_is_resent_it_and_confirms(client, draft, pdf, failure):
    first = make_complete_case(client, draft, pdf)
    second = add_second_complainant(client, draft, pdf)
    assert submit(client, draft, "PHYSICAL").status_code == 200
    assert prepare(client, draft).status_code == 201
    sent = {}
    gateway = {"down": failure == "gateway"}

    def deliver(mobile_number, code, purpose, context=None, *, message_key=None):
        if gateway["down"] and mobile_number == SECOND_MOBILE:
            raise RuntimeError("SMS gateway down")
        sent[mobile_number] = (code, context)

    if failure == "cooldown":
        # The second number was sent an SMS moments ago: the upload skips it.
        cache.add(f"otp:cooldown:{SECOND_MOBILE}", 0, timeout=settings.OTP_RESEND_COOLDOWN_SECONDS)

    with patch("apps.users.services.otp._send_sms", side_effect=deliver):
        upload = upload_copy(client, draft)
        assert upload.status_code == 200
        # The second signatory got nothing; the first confirms as usual.
        assert set(sent) == {MOBILE}
        assert confirm(draft, first["case_participant_id"], sent[MOBILE][0]).status_code == 200
        copy = ComplaintSigningPackage.objects.get(case_id=draft).current_file_id

        # The filer's screen: the signatory list, minus who has confirmed.
        package = client.get(reverse("case-complaint-signing", args=[draft])).json()
        assert pending(package) == [second["case_participant_id"]]

        # The cooldown has passed; the gateway is back.
        cache.delete(f"otp:cooldown:{SECOND_MOBILE}")
        gateway["down"] = False
        resend = client.post(
            reverse("case-physical-sign-resend", args=[draft]),
            {"case_participant_id": pending(package)[0]},
            format="json",
        )
        assert resend.status_code == 202
        code, context = sent[SECOND_MOBILE]
        token = context["link"].rsplit("token=", 1)[1]

        # The signatory confirms from their own link: the last confirmation.
        done = confirm(draft, None, code, token=token)

    assert done.status_code == 200
    assert done.json()["status"] == CaseStatus.PENDING_PAYMENT
    assert Case.objects.get(pk=draft).status == CaseStatus.PENDING_PAYMENT
    # No new upload was needed: the copy is the one first uploaded.
    assert ComplaintSigningPackage.objects.get(case_id=draft).current_file_id == copy
