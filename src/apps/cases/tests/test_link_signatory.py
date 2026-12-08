"""Linking an account to a signatory on OTP verification (spec 0041 #7, #11)."""

import pytest
from django.conf import settings

from apps.parties.models import Person, VerificationLevel
from apps.users.models import RegistrationStatus, Role, User
from apps.users.signals import mobile_verified
from apps.workflows.models import CaseTask

from .test_api import upload
from .test_filing import POA_MOBILE, add_poa_holder, make_complete_case, submit

pytestmark = pytest.mark.django_db


def _account(mobile):
    return User.objects.create_user(
        mobile_number=mobile,
        name="Holder",
        role=Role.LITIGANT,
        registration_status=RegistrationStatus.COMPLETE,
        terms_version_accepted=settings.CURRENT_TERMS_VERSION,
    )


@pytest.fixture
def poa_case(client, user, draft, pdf):
    """A case whose only signatory is a PoA holder with no account (D9)."""
    complainant = make_complete_case(client, draft, pdf)
    holder = add_poa_holder(
        client, draft, [complainant["case_participant_id"]], mobile_numbers=[POA_MOBILE]
    ).json()
    upload(
        client, draft, pdf, "POA_DOCUMENT", case_participant_id=complainant["case_participant_id"]
    )
    assert submit(client, draft, "signing").status_code == 200
    return draft, complainant, holder


def _sign_task(draft, participant_id):
    return CaseTask.objects.get(
        case_id=draft, task__task_key="sign_complaint", reference_id=participant_id
    )


def test_otp_verification_links_the_holder_and_fills_the_task(poa_case):
    draft, _, holder = poa_case
    account = _account(POA_MOBILE)

    mobile_verified.send(sender=None, user=account, mobile_number=POA_MOBILE)

    person = Person.objects.get(pk=holder["person_id"])
    assert person.user_id == account.pk
    assert person.verification_level == VerificationLevel.VERIFIED
    task = _sign_task(draft, holder["case_participant_id"])
    assert list(task.task_users.values_list("user_id", flat=True)) == [account.pk]


def test_a_user_who_already_owns_a_person_is_skipped_but_still_sees_the_task(poa_case):
    draft, complainant, holder = poa_case
    account = _account(POA_MOBILE)
    # The account already owns another person, so the holder is not bound (D8),
    # but the mobile match still lists the account on the task.
    Person.objects.filter(pk=complainant["person_id"]).update(user=account)

    mobile_verified.send(sender=None, user=account, mobile_number=POA_MOBILE)

    assert Person.objects.get(pk=holder["person_id"]).user_id is None
    task = _sign_task(draft, holder["case_participant_id"])
    assert list(task.task_users.values_list("user_id", flat=True)) == [account.pk]


def test_a_number_matching_nobody_links_nobody(poa_case):
    draft, _, holder = poa_case
    account = _account("+919800000001")

    mobile_verified.send(sender=None, user=account, mobile_number="+919800000001")

    assert Person.objects.get(pk=holder["person_id"]).user_id is None
    task = _sign_task(draft, holder["case_participant_id"])
    assert not task.task_users.exists()
