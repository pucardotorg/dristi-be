"""Sign and payment tasks: access, slots, users, SMS and linking (spec 0041 #3, #5, #7, #8).

Each test pins a behaviour raised in the PR 468 review, so a regression shows
up by name.
"""

import pytest
from django.conf import settings
from django.urls import reverse
from rest_framework.test import APIClient

from apps.cases.models import (
    Case,
    CaseContact,
    CaseParticipant,
    ComplaintSigningPackage,
    ContactType,
    ParticipantRole,
    PoaMandate,
    SigningPackageStatus,
)
from apps.cases.services import pay_tasks, sign_tasks
from apps.cases.services.signing import required_signatories, signature_progress, slots_of
from apps.messaging.models import MessageLog
from apps.parties.models import Person
from apps.users.models import RegistrationStatus, Role, User
from apps.users.signals import mobile_verified
from apps.workflows.models import CaseTask
from apps.workflows.services.tasks import TaskService

from .test_filing import (
    ACCUSED_MOBILE,
    POA_MOBILE,
    add_complete_poa_holder,
    make_complete_case,
    open_signing_package,
    sign,
    signed_document,
    submit,
)

pytestmark = pytest.mark.django_db


def account(mobile, role=Role.LITIGANT):
    return User.objects.create_user(
        mobile_number=mobile,
        name="Someone",
        role=role,
        registration_status=RegistrationStatus.COMPLETE,
        terms_version_accepted=settings.CURRENT_TERMS_VERSION,
    )


def client_of(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def sign_tasks_of(case_id, status=None):
    qs = CaseTask.objects.filter(case_id=case_id, task__task_key="sign_complaint")
    return qs.filter(status=status) if status else qs


@pytest.fixture
def poa_case(client, user, draft, pdf):
    """A case pending signature whose only signatory is a PoA holder with no account."""
    complainant = make_complete_case(client, draft, pdf)
    holder = add_complete_poa_holder(client, draft, pdf, complainant, mobile_numbers=[POA_MOBILE])
    assert submit(client, draft, "signing").status_code == 200
    open_signing_package(user, draft)
    return draft, complainant, holder


# --- B1: only a slot's signer reaches the signing file ------------------------


class TestSignerAccess:
    def test_the_accused_cannot_read_the_signing_package_or_file(self, client, user, draft, pdf):
        make_complete_case(client, draft, pdf)
        submit(client, draft, "signing")
        open_signing_package(user, draft)
        accused = client_of(account(ACCUSED_MOBILE))

        assert accused.get(reverse("case-complaint-signing", args=[draft])).status_code == 404
        assert accused.get(reverse("case-complaint-pdf", args=[draft])).status_code == 404

    def test_the_accused_cannot_record_a_signature(self, client, user, draft, pdf):
        make_complete_case(client, draft, pdf)
        submit(client, draft, "signing")
        open_signing_package(user, draft)
        accused_user = account(ACCUSED_MOBILE)
        accused = CaseParticipant.objects.get(case_id=draft, role=ParticipantRole.ACCUSED)

        response = sign(
            client_of(accused_user), draft, accused.pk, signed_document(accused_user, draft)
        )

        # Not "not a signer" (400): the case is not disclosed at all.
        assert response.status_code == 404

    def test_a_poa_holder_matched_by_number_reads_the_signing_package(self, poa_case):
        draft, _, _ = poa_case
        holder = client_of(account(POA_MOBILE))

        response = holder.get(reverse("case-complaint-signing", args=[draft]))

        assert response.status_code == 200

    def test_a_matched_signer_loses_access_once_signing_is_over(self, poa_case):
        # The holder is mobile-matched, so on the filing side while a mandate
        # links them; once the round's package is complete and the holder's
        # mandate is gone, a signer match no longer opens the file.
        draft, _, holder = poa_case
        holder_client = client_of(account(POA_MOBILE))
        assert holder_client.get(reverse("case-complaint-signing", args=[draft])).status_code == 200

        CaseParticipant.objects.filter(pk=holder["case_participant_id"]).update(is_active=False)
        ComplaintSigningPackage.objects.filter(case_id=draft).update(
            status=SigningPackageStatus.COMPLETE
        )

        response = holder_client.get(reverse("case-complaint-signing", args=[draft]))
        assert response.status_code == 404


# --- D9 slots: who signs, in what order, with what label ----------------------


class TestSlots:
    def test_complainants_then_holders_each_labelled(self, client, user, draft, pdf):
        first = make_complete_case(client, draft, pdf)
        holder = add_complete_poa_holder(client, draft, pdf, first, mobile_numbers=[POA_MOBILE])

        slots = required_signatories(Case.objects.get(pk=draft))

        assert [(str(s.key), s.label) for s in slots] == [
            (holder["case_participant_id"], "PoA holder for Complainant 1")
        ]

    def test_a_holder_acting_for_no_active_complainant_has_no_slot(self, client, user, draft, pdf):
        complainant = make_complete_case(client, draft, pdf)
        add_complete_poa_holder(client, draft, pdf, complainant, mobile_numbers=[POA_MOBILE])
        PoaMandate.objects.filter(case_id=draft).update(is_active=False)

        slots = required_signatories(Case.objects.get(pk=draft))

        # The mandate is revoked: the complainant signs again, and no slot is
        # labelled "PoA holder for " with nobody after it.
        assert [s.label for s in slots] == ["Complainant 1"]
        assert all(s.label.strip() != "PoA holder for" for s in slots)


# --- The case list follows the round's slots (main #487 + D9) -----------------


class TestCaseListFollowsSlots:
    def test_a_complainant_who_gave_a_poa_is_not_counted_and_owes_nothing(
        self, client, user, draft, pdf
    ):
        complainant = make_complete_case(client, draft, pdf)
        holder = add_complete_poa_holder(
            client, draft, pdf, complainant, mobile_numbers=[POA_MOBILE]
        )
        Person.objects.filter(pk=complainant["person_id"]).update(user=user)
        submit(client, draft, "signing")

        progress = signature_progress(Case.objects.filter(pk=draft))[Case.objects.get(pk=draft).pk]
        assert progress.signers == {holder["case_participant_id"]}

        row = next(
            r for r in client.get(reverse("case-list")).json()["results"] if r["case_id"] == draft
        )
        assert (row["signatures_done"], row["signatures_total"]) == (0, 1)
        assert row["my_signature_owed"] is False

    def test_the_poa_holder_owes_the_signature(self, poa_case):
        draft, _, _ = poa_case
        holder = client_of(account(POA_MOBILE))

        row = next(
            r for r in holder.get(reverse("case-list")).json()["results"] if r["case_id"] == draft
        )

        assert row["my_signature_owed"] is True

    def test_once_built_the_package_slots_are_counted(self, poa_case):
        draft, _, holder = poa_case
        package = ComplaintSigningPackage.objects.get(case_id=draft)
        assert [str(s.key) for s in slots_of(package)] == [holder["case_participant_id"]]

        progress = signature_progress(Case.objects.filter(pk=draft))
        assert progress[package.case_id].signers == {holder["case_participant_id"]}


# --- M5: never a clerk; never the accused -------------------------------------


class TestTaskUsers:
    def test_a_clerk_with_the_number_is_not_a_user(self, poa_case):
        draft, _, holder = poa_case
        account(POA_MOBILE, role=Role.CLERK)

        users = sign_tasks.participant_users(
            Case.objects.get(pk=draft), holder["case_participant_id"]
        )

        assert users == []

    def test_a_deactivated_account_is_not_a_user(self, poa_case):
        draft, _, holder = poa_case
        gone = account(POA_MOBILE)
        User.objects.filter(pk=gone.pk).update(is_active=False)

        users = sign_tasks.participant_users(
            Case.objects.get(pk=draft), holder["case_participant_id"]
        )

        assert users == []

    def test_the_payment_task_never_lists_a_clerk_or_the_accused(self, poa_case):
        draft, _, _ = poa_case
        clerk = account(POA_MOBILE, role=Role.CLERK)
        accused = account(ACCUSED_MOBILE)

        users = {u.pk for u in pay_tasks.pay_task_users(Case.objects.get(pk=draft))}

        assert clerk.pk not in users
        assert accused.pk not in users


# --- m8: no SMS to the filer for their own slot -------------------------------


class TestSigningSmsRecipients:
    def test_the_filer_is_not_texted_about_their_own_slot(
        self, client, user, draft, pdf, django_capture_on_commit_callbacks
    ):
        complainant = make_complete_case(client, draft, pdf)
        # The filer is the complainant: their person is the filer's (as with
        # ``"self": true``, FIL-04) and their number is on the slot. Main's
        # ES-12 check refuses the filer's number on anyone else's slot.
        Person.objects.filter(pk=complainant["person_id"]).update(user=user)
        CaseContact.objects.filter(
            case_participant_id=complainant["case_participant_id"],
            contact_type=ContactType.MOBILE_NUMBER,
        ).update(value=user.mobile_number)

        with django_capture_on_commit_callbacks(execute=True):
            assert submit(client, draft, "signing").status_code == 200

        assert sign_tasks_of(draft, "OPEN").count() == 1
        assert not MessageLog.objects.filter(
            message_key="CASE_FILING_SIGNATURE_PENDING_SMS"
        ).exists()


# --- OTP verification binds no person, in any state (devrat, D7) -------------


class TestLinking:
    @pytest.mark.parametrize("stage", ["draft", "deleted", "pending_sign"])
    def test_no_person_is_ever_bound(self, client, user, draft, pdf, stage):
        complainant = make_complete_case(client, draft, pdf)
        add_complete_poa_holder(client, draft, pdf, complainant, mobile_numbers=[POA_MOBILE])
        if stage != "draft":
            submit(client, draft, "signing")
        if stage == "deleted":
            assert client.delete(reverse("case-detail", args=[draft])).status_code == 204
        holder_user = account(POA_MOBILE)

        mobile_verified.send(sender=None, user=holder_user, mobile_number=POA_MOBILE)

        assert not Person.objects.filter(user=holder_user).exists()

    def test_a_deleted_case_has_no_task_users_refreshed(self, client, user, draft, pdf):
        complainant = make_complete_case(client, draft, pdf)
        holder = add_complete_poa_holder(
            client, draft, pdf, complainant, mobile_numbers=[POA_MOBILE]
        )
        submit(client, draft, "signing")
        assert client.delete(reverse("case-detail", args=[draft])).status_code == 204

        mobile_verified.send(sender=None, user=account(POA_MOBILE), mobile_number=POA_MOBILE)

        task = sign_tasks_of(draft).get(reference_id=holder["case_participant_id"])
        assert not task.task_users.exists()

    def test_the_accused_is_never_matched(self, poa_case):
        draft, _, _ = poa_case
        accused_user = account(ACCUSED_MOBILE)

        mobile_verified.send(sender=None, user=accused_user, mobile_number=ACCUSED_MOBILE)

        assert not Person.objects.filter(user=accused_user).exists()
        assert not CaseTask.objects.filter(case_id=draft, task_users__user=accused_user).exists()

    def test_the_holder_of_a_live_sign_task_is_listed_on_it(self, poa_case):
        draft, _, holder = poa_case
        holder_user = account(POA_MOBILE)

        mobile_verified.send(sender=None, user=holder_user, mobile_number=POA_MOBILE)

        task = sign_tasks_of(draft, "OPEN").get()
        assert set(task.task_users.values_list("user_id", flat=True)) == {holder_user.pk}
        assert Person.objects.get(pk=holder["person_id"]).user_id is None

    def test_a_failing_listener_does_not_fail_sign_in(
        self, poa_case, monkeypatch, caplog, django_capture_on_commit_callbacks
    ):
        from apps.cases import receivers
        from apps.users.signals import announce_mobile_verified

        def boom(*args, **kwargs):
            raise RuntimeError("linking failed")

        monkeypatch.setattr(receivers.sign_tasks, "refresh_sign_task_users", boom)
        holder_user = account(POA_MOBILE)

        # Runs on commit; the error is logged, never raised to the view.
        with django_capture_on_commit_callbacks(execute=True):
            announce_mobile_verified(None, holder_user, POA_MOBILE)

        assert "MOBILE_VERIFIED_RECEIVER_FAILED" in caplog.text


# --- m3: an archived task still gets its users refreshed ----------------------


def test_an_archived_sign_task_is_refreshed_when_its_signer_verifies(poa_case):
    draft, _, holder = poa_case
    task = sign_tasks_of(draft, "OPEN").get()
    filer = Case.objects.get(pk=draft).created_by
    TaskService.archive(task, actor=filer)
    holder_user = account(POA_MOBILE)

    mobile_verified.send(sender=None, user=holder_user, mobile_number=POA_MOBILE)

    task.refresh_from_db()
    assert list(task.task_users.values_list("user_id", flat=True)) == [holder_user.pk]


# --- M6: reconcile keeps tasks for slots the package still has ---------------


def test_reconcile_keeps_a_task_for_a_slot_the_package_has(poa_case):
    draft, _, holder = poa_case
    case = Case.objects.get(pk=draft)
    package = ComplaintSigningPackage.objects.get(case_id=draft)

    sign_tasks.reconcile_sign_tasks(case, package)

    (task,) = sign_tasks_of(draft, "OPEN")
    assert str(task.reference_id) == holder["case_participant_id"]


# --- B4: long party names never fail submit-for-signing -----------------------


def test_submit_with_the_longest_party_names_opens_its_tasks(client, user, draft, pdf):
    # Each name may be 256 characters; the rendered task name must still fit
    # its column (PostgreSQL enforces it), or the whole submit rolls back.
    make_complete_case(client, draft, pdf)
    CaseParticipant.objects.filter(case_id=draft).update(name_at_filing="N" * 256)

    assert submit(client, draft, "signing").status_code == 200

    (task,) = sign_tasks_of(draft, "OPEN")
    assert len(task.name) <= CaseTask._meta.get_field("name").max_length
