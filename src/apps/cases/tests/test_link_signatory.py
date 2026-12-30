"""OTP verification shows a signatory their tasks, binding nothing (spec 0041 #7, D7, #11).

An OTP proves the phone, not who holds it. The number the filer typed may be an
advocate's or a clerk's, entered for a client without a phone, so a person
record is never attached to the account that verifies it. The account is
listed on the live Sign and Pay tasks by the mobile match instead (#5.3).
"""

import pytest
from django.conf import settings
from rest_framework.test import APIClient

from apps.cases.models import Case, CaseContact, CaseStatus, ContactType
from apps.parties.models import Person, VerificationLevel
from apps.users.models import RegistrationStatus, Role, User
from apps.users.signals import mobile_verified
from apps.workflows.models import CaseTask

from .test_filing import (
    POA_MOBILE,
    add_complete_poa_holder,
    make_complete_case,
    open_signing_package,
    sign,
    signed_document,
    submit,
)

pytestmark = pytest.mark.django_db


def _account(mobile, role=Role.LITIGANT):
    return User.objects.create_user(
        mobile_number=mobile,
        name="Holder",
        role=role,
        registration_status=RegistrationStatus.COMPLETE,
        terms_version_accepted=settings.CURRENT_TERMS_VERSION,
    )


@pytest.fixture
def poa_case(client, user, draft, pdf):
    """A case whose only signatory is a PoA holder with no account (D9)."""
    complainant = make_complete_case(client, draft, pdf)
    holder = add_complete_poa_holder(client, draft, pdf, complainant, mobile_numbers=[POA_MOBILE])
    assert submit(client, draft, "signing").status_code == 200
    return draft, complainant, holder


def _sign_task(draft, participant_id):
    return CaseTask.objects.get(
        case_id=draft, task__task_key="sign_complaint", reference_id=participant_id
    )


def _users(task):
    return set(task.task_users.values_list("user_id", flat=True))


def test_otp_verification_fills_the_task_and_binds_nothing(poa_case):
    draft, _, holder = poa_case
    account = _account(POA_MOBILE)

    mobile_verified.send(sender=None, user=account, mobile_number=POA_MOBILE)

    person = Person.objects.get(pk=holder["person_id"])
    assert person.user_id is None
    assert person.verification_level == VerificationLevel.ASSERTED
    assert _users(_sign_task(draft, holder["case_participant_id"])) == {account.pk}


def test_an_advocates_number_entered_for_the_complainant_binds_nothing(client, user, draft, pdf):
    # The advocate typed their own number for a client with no phone. When the
    # advocate signs in by OTP, the client's identity must not become theirs.
    advocate = _account("+919800000077", role=Role.ADVOCATE)
    complainant = make_complete_case(client, draft, pdf)
    CaseContact.objects.filter(
        case_participant_id=complainant["case_participant_id"],
        contact_type=ContactType.MOBILE_NUMBER,
    ).update(value=advocate.mobile_number)
    assert submit(client, draft, "signing").status_code == 200

    mobile_verified.send(sender=None, user=advocate, mobile_number=advocate.mobile_number)

    person = Person.objects.get(pk=complainant["person_id"])
    assert person.user_id is None
    assert person.verification_level == VerificationLevel.ASSERTED
    assert not Person.objects.filter(user=advocate).exists()


def test_a_clerks_number_lists_no_user(poa_case):
    draft, _, holder = poa_case
    clerk = _account(POA_MOBILE, role=Role.CLERK)

    mobile_verified.send(sender=None, user=clerk, mobile_number=POA_MOBILE)

    assert Person.objects.get(pk=holder["person_id"]).user_id is None
    assert not _sign_task(draft, holder["case_participant_id"]).task_users.exists()


def test_a_number_matching_nobody_changes_nothing(poa_case):
    draft, _, holder = poa_case
    account = _account("+919800000001")

    mobile_verified.send(sender=None, user=account, mobile_number="+919800000001")

    assert Person.objects.get(pk=holder["person_id"]).user_id is None
    assert not _sign_task(draft, holder["case_participant_id"]).task_users.exists()


@pytest.mark.usefixtures("case_routing")
def test_signing_up_while_pending_payment_makes_you_a_payer(client, user, draft, pdf):
    # The Pay task exists only from PENDING_PAYMENT. A complainant who gave a
    # PoA (no Sign task, D9) and signs up after the bill is raised must still
    # be able to pay: the Pay task's users are refreshed in any state.
    late_number = "+919811100099"
    complainant = make_complete_case(client, draft, pdf)
    CaseContact.objects.filter(
        case_participant_id=complainant["case_participant_id"],
        contact_type=ContactType.MOBILE_NUMBER,
    ).update(value=late_number)
    holder = add_complete_poa_holder(client, draft, pdf, complainant, mobile_numbers=[POA_MOBILE])
    submit(client, draft, "signing")
    open_signing_package(user, draft)
    holder_user = _account(POA_MOBILE)
    signer = APIClient()
    signer.force_authenticate(holder_user)
    response = sign(
        signer, draft, holder["case_participant_id"], signed_document(holder_user, draft)
    )
    assert response.status_code == 200
    assert Case.objects.get(pk=draft).status == CaseStatus.PENDING_PAYMENT
    pay_task = CaseTask.objects.get(case_id=draft, task__task_key="pay_case_filing")
    late = _account(late_number)
    assert late.pk not in _users(pay_task)

    mobile_verified.send(sender=None, user=late, mobile_number=late_number)

    assert late.pk in _users(pay_task)
    late_client = APIClient()
    late_client.force_authenticate(late)
    rows = late_client.get("/api/v1/tasks/", {"category": "PAY"}).json()["results"]
    assert [row["can_act"] for row in rows] == [True]
