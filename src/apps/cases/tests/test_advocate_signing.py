"""Advocates sign the complaint under the state's rule (spec 0044; efiling SIG-03, DOC-02).

The rule (``ADVOCATE_SIGNING``) is seeded per state; every cases test loads
Kerala's (``conftest.fee_rules``): advocates sign, one per complainant
(``ONE_PER_LITIGANT``), one block per advocate (``PER_ADVOCATE``).
"""

import uuid
from io import StringIO

import pytest
from django.conf import settings
from django.core.checks import run_checks
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone

from apps.cases.models import (
    Case,
    CaseParticipant,
    CaseStatus,
    ComplaintSigningPackage,
    Representation,
    SigningPackageStatus,
)
from apps.cases.services import sign_tasks, signing, signing_rules
from apps.cases.services.signing_rules import (
    EVERY_ADVOCATE,
    ONE_PER_CASE,
    ONE_PER_LITIGANT,
    PER_ADVOCATE,
    PER_REPRESENTATION,
    AdvocatePolicy,
)
from apps.core.models import BusinessRule
from apps.esign.constants import EntityType, ESignStatus
from apps.esign.models import ESignTransaction
from apps.files.tests.factories import make_file
from apps.users.models import ApprovalStatus, Role
from apps.workflows.enums import ClosedReason, ReferenceType, TaskStatus
from apps.workflows.models import CaseTask

from .conftest import error_codes, set_paper_signing_confirmation
from .fees_factories import SEED, STATES, seed_signing_rule
from .test_api import upload
from .test_filing import make_complete_case, open_signing_package, sign, submit
from .test_participants import PERSON, add, add_advocate, make_advocate, patch

pytestmark = pytest.mark.django_db

SECOND_COMPLAINANT_MOBILE = "+919811100001"


def policy_rule(advocate_signs=True, coverage=ONE_PER_LITIGANT, block=PER_ADVOCATE):
    """Replace the state's rule with one returning the given policy."""
    rule = BusinessRule.objects.get(code=signing_rules.RULE_CODE)
    rule.rule_expression = (
        rule.rule_expression.replace(
            '"value": "true"', f'"value": "{"true" if advocate_signs else "false"}"'
        )
        .replace('\\"ONE_PER_LITIGANT\\"', f'\\"{coverage}\\"')
        .replace('\\"PER_ADVOCATE\\"', f'\\"{block}\\"')
    )
    rule.save()


def represented_case(client, draft, pdf, make_user, advocates=2, complainants=2):
    """A complete draft whose complainants are represented, not in person.

    Returns ``(complainant ids, advocate profiles)``. Advocate 0 acts for every
    complainant; advocate 1 (if any) for complainant 1 only.
    """
    first = make_complete_case(client, draft, pdf)
    ids = [first["case_participant_id"]]
    assert patch(client, ids[0], {"is_party_in_person": False}).status_code == 200
    for n in range(1, complainants):
        other = add(
            client,
            draft,
            person={**PERSON, "name": f"Complainant {n + 1}"},
            mobile_numbers=[f"+91981110{n:04d}"],
        ).json()
        ids.append(other["case_participant_id"])
        response = upload(client, draft, pdf, "IDENTITY_PROOF", case_participant_id=ids[-1])
        assert response.status_code == 201, response.json()
    profiles = [make_advocate(make_user) for _ in range(advocates)]
    for profile in profiles:
        profile.user.role = Role.ADVOCATE
        profile.user.save(update_fields=["role"])
    assert add_advocate(client, draft, profiles[0].pk, ids).status_code == 201
    if advocates > 1:
        assert add_advocate(client, draft, profiles[1].pk, ids[:1]).status_code == 201
    for complainant_id in ids:
        response = upload(client, draft, pdf, "VAKALATNAMA", case_participant_id=complainant_id)
        assert response.status_code == 201, response.json()
    return ids, profiles


def esigned(case_id, signer):
    """A completed e-sign by ``signer`` of the case's open package's current file."""
    package = ComplaintSigningPackage.objects.get(case_id=case_id, status=SigningPackageStatus.OPEN)
    file = make_file(user=signer)
    ESignTransaction.objects.create(
        module="cases",
        entity_type=EntityType.CASE_FILING.value,
        entity_id=str(case_id),
        signer=signer,
        provider="mock",
        source_file_id=str(package.current_file_id),
        signed_file_id=str(file.id),
        status=ESignStatus.SUCCESS.value,
        completed_at=timezone.now(),
        expires_at=timezone.now() + timezone.timedelta(minutes=15),
    )
    return file.id


def rep_of(case_id, profile):
    return Representation.objects.active().filter(case_id=case_id, advocate=profile).first()


def advocate_sign(client, case_id, representation_id, document_id):
    return client.post(
        reverse("representation-sign", args=[case_id, representation_id]),
        {"signature_document_id": str(document_id)},
        format="json",
    )


def sign_as_participant(client, case_id, participant_id, signer):
    return sign(client, case_id, participant_id, esigned(case_id, signer))


def package(case_id):
    return (
        ComplaintSigningPackage.objects.filter(case_id=case_id)
        .exclude(status=SigningPackageStatus.SUPERSEDED)
        .order_by("-signing_round")
        .first()
    )


def advocate_tasks(case_id):
    return CaseTask.objects.filter(
        case_id=case_id,
        task__task_key=sign_tasks.TASK_KEY,
        reference_type__in=(ReferenceType.ADVOCATE, ReferenceType.REPRESENTATION),
    )


@pytest.fixture
def ready(client, user, draft, pdf, make_user):
    """A represented case pending signature with its package built.

    Complainants 1 and 2 (the filer is complainant 1); advocate A for both,
    advocate B for complainant 1.
    """
    ids, (a, b) = represented_case(client, draft, pdf, make_user)
    assert submit(client, draft, "signing").status_code == 200
    open_signing_package(user, draft)
    return draft, ids, a, b


# --- The rule (spec 0044 #4) ---------------------------------------------------


class TestRule:
    @pytest.mark.parametrize("state", STATES)
    def test_each_state_seeds_a_rule_matching_the_contract(self, state):
        seed_signing_rule(state)
        rule = BusinessRule.objects.get(code=signing_rules.RULE_CODE)

        assert rule.rule_input_schema == signing_rules.INPUT_SCHEMA
        assert rule.rule_output_schema == signing_rules.OUTPUT_SCHEMA
        assert signing_rules.evaluate(
            {"case_type": "CHEQUE_BOUNCE", "advocate_count": 0, "complainants": []}
        ) == AdvocatePolicy(True, ONE_PER_LITIGANT, PER_ADVOCATE)

    def test_the_state_folder_holds_it_not_core(self):
        assert (SEED / "kerala" / "signing" / "advocate_signing_rules.toml").exists()
        assert not list((SEED / "core").rglob("*signing*"))

    @pytest.mark.parametrize("absent", ["missing", "inactive"])
    def test_without_a_rule_the_sig_03_default_applies(
        self, client, user, draft, pdf, make_user, absent
    ):
        """An environment not yet seeded keeps filing under SIG-03 / D11 (#4.5)."""
        represented_case(client, draft, pdf, make_user)
        rule = BusinessRule.objects.get(code=signing_rules.RULE_CODE)
        if absent == "missing":
            rule.delete()
        else:
            BusinessRule.objects.filter(pk=rule.pk).update(is_active=False)

        assert submit(client, draft, "signing").status_code == 200
        open_signing_package(user, draft)

        assert package(draft).signing_policy == signing_rules.DEFAULT_POLICY.as_dict()
        assert [r for r in package(draft).signatories if r.get("kind") == "ADVOCATE"]

    def test_a_result_outside_the_contract_is_refused(self, client, draft, pdf, make_user):
        represented_case(client, draft, pdf, make_user)
        # The rule's own schemas widened, its result no longer the contract's.
        rule = BusinessRule.objects.get(code=signing_rules.RULE_CODE)
        BusinessRule.objects.filter(pk=rule.pk).update(
            rule_output_schema={"type": "object"},
            rule_expression=rule.rule_expression.replace('\\"PER_ADVOCATE\\"', '\\"BOTH\\"'),
        )

        response = submit(client, draft, "signing")

        assert (response.status_code, error_codes(response)) == (503, {None: ["E07052"]})

    def test_the_policy_is_frozen_on_the_package(self, ready):
        draft, _, _, _ = ready
        stored = package(draft)
        slots_before = stored.signatories

        policy_rule(advocate_signs=False)

        stored.refresh_from_db()
        assert stored.signing_policy == {
            "advocate_signs": True,
            "coverage": ONE_PER_LITIGANT,
            "block": PER_ADVOCATE,
        }
        assert stored.signatories == slots_before
        assert signing.policy_of(stored).advocate_signs

    def test_system_check_warns_without_the_rule_and_errors_on_a_broken_one(self):
        def ids():
            return {m.id for m in run_checks(databases=["default"])}

        assert not {"cases.W003", "cases.E003"} & ids()
        rule = BusinessRule.objects.get(code=signing_rules.RULE_CODE)
        # (a rule that exists but breaks the contract)
        BusinessRule.objects.filter(pk=rule.pk).update(
            rule_output_schema={"type": "object"},
            rule_expression=rule.rule_expression.replace('\\"PER_ADVOCATE\\"', '\\"BOTH\\"'),
        )
        assert "cases.E003" in ids()
        BusinessRule.objects.filter(code=signing_rules.RULE_CODE).delete()
        assert "cases.W003" in ids()


# --- Slots and the PDF blocks (spec 0044 #5) ---------------------------------


class TestSlots:
    def test_each_advocate_gets_a_labelled_slot_after_the_participants(self, ready):
        draft, ids, a, b = ready
        rows = package(draft).signatories

        assert [r.get("kind", "PARTICIPANT") for r in rows] == [
            "PARTICIPANT",
            "PARTICIPANT",
            "ADVOCATE",
            "ADVOCATE",
        ]
        by_advocate = {r["advocate_id"]: r for r in rows if r.get("kind") == "ADVOCATE"}
        assert by_advocate[str(a.pk)]["label"] == "Advocate for Complainant 1, Complainant 2"
        assert by_advocate[str(a.pk)]["covers"] == ids
        assert by_advocate[str(b.pk)]["label"] == "Advocate for Complainant 1"
        assert by_advocate[str(a.pk)]["key"] == str(a.pk)

    def test_per_representation_gives_a_block_per_complainant(
        self, client, user, draft, pdf, make_user
    ):
        ids, (a,) = represented_case(client, draft, pdf, make_user, advocates=1)
        policy_rule(block=PER_REPRESENTATION)
        submit(client, draft, "signing")
        open_signing_package(user, draft)

        rows = [r for r in package(draft).signatories if r.get("kind") == "ADVOCATE"]

        assert [r["label"] for r in rows] == [
            "Advocate for Complainant 1",
            "Advocate for Complainant 2",
        ]
        assert {r["key"] for r in rows} == {
            str(r.pk) for r in Representation.objects.filter(advocate=a)
        }

    def test_no_advocate_slot_when_the_state_says_advocates_do_not_sign(
        self, client, user, draft, pdf, make_user
    ):
        represented_case(client, draft, pdf, make_user)
        policy_rule(advocate_signs=False)
        submit(client, draft, "signing")
        open_signing_package(user, draft)

        assert not [r for r in package(draft).signatories if r.get("kind") == "ADVOCATE"]
        assert not advocate_tasks(draft).exists()

    def test_the_accused_advocate_never_signs(self, client, user, draft, pdf, make_user):
        represented_case(client, draft, pdf, make_user, advocates=1)
        accused = CaseParticipant.objects.get(case_id=draft, role="ACCUSED")
        theirs = make_advocate(make_user)
        add_advocate(client, draft, theirs.pk, [str(accused.pk)])
        submit(client, draft, "signing")
        open_signing_package(user, draft)

        advocates = {r.get("advocate_id") for r in package(draft).signatories}
        assert str(theirs.pk) not in advocates

    def test_a_complainant_left_with_no_approved_advocate_fails_validation(
        self, client, draft, pdf, make_user
    ):
        ids, (a,) = represented_case(client, draft, pdf, make_user, advocates=1)
        type(a).objects.filter(pk=a.pk).update(approval_status=ApprovalStatus.REJECTED)

        response = submit(client, draft, "signing")

        assert response.status_code == 400
        assert {e["code"] for e in response.json()["errors"]} == {"E07005"}
        assert {e["field"] for e in response.json()["errors"]} == {
            f"participants.{pk}" for pk in ids
        }

    def test_the_complaint_pdf_draws_a_box_for_each_advocate(self, client, user, draft, make_user):
        from django.core.files.uploadedfile import SimpleUploadedFile

        from apps.pdf.tests.factories import simple_pdf

        from .test_complaint_pdf import TEMPLATE_SEED

        def real_pdf(name="scan.pdf", content_type="application/pdf"):
            return SimpleUploadedFile(name, simple_pdf(text=name), content_type=content_type)

        call_command("seed", str(TEMPLATE_SEED), "--strict", stdout=StringIO())
        represented_case(client, draft, real_pdf, make_user)
        submit(client, draft, "signing")

        response = client.post(reverse("case-complaint-pdf", args=[draft]))

        assert response.status_code == 201, response.json()
        body = response.json()
        kinds = [p["kind"] for p in body["signature_placeholders"]]
        assert kinds.count("ADVOCATE") == 2
        assert body["signing_policy"]["advocate_signs"] is True


# --- The round (spec 0044 #6) ---------------------------------------------------


def _slots():
    a, b, c1, c2 = (uuid.uuid4() for _ in range(4))
    return (
        [
            signing.Slot("ADVOCATE", a, "A", "", covers=(c1, c2), advocate_id=a),
            signing.Slot("ADVOCATE", b, "B", "", covers=(c1,), advocate_id=b),
        ],
        a,
        b,
    )


class TestRoundState:
    def test_one_per_litigant_needs_a_while_b_alone_has_signed(self):
        slots, a, b = _slots()
        policy = AdvocatePolicy(True, ONE_PER_LITIGANT)

        assert signing.round_state(slots, policy, {b}).needed == {a}
        state = signing.round_state(slots, policy, {a})
        assert state.complete and state.not_needed == {b}

    def test_every_advocate_needs_both(self):
        slots, a, b = _slots()

        state = signing.round_state(slots, AdvocatePolicy(True, EVERY_ADVOCATE), {a})

        assert state.needed == {b}

    def test_one_per_case_needs_any_one(self):
        slots, a, b = _slots()

        state = signing.round_state(slots, AdvocatePolicy(True, ONE_PER_CASE), {b})

        assert state.complete and state.not_needed == {a}

    def test_a_participant_slot_is_always_needed(self):
        p = uuid.uuid4()
        slots = [signing.Slot("PARTICIPANT", p, "P", "")]

        assert signing.round_state(slots, AdvocatePolicy(True), set()).needed == {p}


# --- Recording an advocate's signature (spec 0044 #7) ------------------------


class TestAdvocateSignature:
    def test_the_advocate_signs_and_others_covered_are_no_longer_needed(
        self, client, client_for, ready
    ):
        draft, ids, a, b = ready
        rep = rep_of(draft, a)

        response = advocate_sign(client_for(a.user), draft, rep.pk, esigned(draft, a.user))

        assert response.status_code == 200, response.json()
        body = response.json()
        assert body["has_signed"] is True
        assert body["signatory_id"] == str(a.pk)
        assert body["covers"] == ids
        # Every representation of A's slot is signed; B's slot is redundant.
        assert set(
            Representation.objects.filter(advocate=a).values_list("has_signed", flat=True)
        ) == {True}
        tasks = {t.reference_id: t for t in advocate_tasks(draft)}
        assert tasks[a.pk].status == TaskStatus.COMPLETED
        assert tasks[a.pk].completed_by == a.user
        assert tasks[b.pk].status == TaskStatus.EXPIRED
        assert tasks[b.pk].closed_reason == ClosedReason.NO_LONGER_RELEVANT
        # B can no longer sign.
        late = advocate_sign(client_for(b.user), draft, rep_of(draft, b).pk, esigned(draft, b.user))
        assert (late.status_code, error_codes(late)) == (409, {None: ["E07054"]})

    def test_b_signing_leaves_a_needed_for_complainant_2(self, client_for, ready):
        draft, _, a, b = ready

        advocate_sign(client_for(b.user), draft, rep_of(draft, b).pk, esigned(draft, b.user))

        _, _, state = signing.package_round(package(draft))
        assert a.pk in state.needed and b.pk in state.signed
        assert Case.objects.get(pk=draft).status == CaseStatus.PENDING_SIGN

    def test_the_last_signature_in_any_order_moves_to_payment(
        self, client, user, client_for, ready, make_user
    ):
        draft, ids, a, _ = ready
        second = make_user()
        for participant_id, account in zip(ids, (user, second), strict=True):
            person = CaseParticipant.objects.get(pk=participant_id).person
            person.user = account
            person.save(update_fields=["user"])
        advocate_sign(client_for(a.user), draft, rep_of(draft, a).pk, esigned(draft, a.user))
        assert sign_as_participant(client, draft, ids[0], user).status_code == 200

        response = sign_as_participant(client_for(second), draft, ids[1], second)

        assert response.status_code == 200, response.json()
        assert package(draft).status == SigningPackageStatus.COMPLETE
        assert Case.objects.get(pk=draft).status != CaseStatus.PENDING_SIGN

    def test_participants_alone_do_not_complete_the_round(self, client, user, client_for, ready):
        draft, ids, _, _ = ready
        CaseParticipant.objects.filter(pk=ids[0]).update(has_signed=True)

        response = submit(client, draft, "payment")

        assert response.status_code == 400
        fields = {e["field"] for e in response.json()["errors"]}
        assert f"participants.{ids[1]}" in fields
        assert any(f.startswith("signatories.") for f in fields)

    def test_someone_elses_e_sign_is_refused(self, client, user, ready):
        draft, _, a, _ = ready

        response = advocate_sign(client, draft, rep_of(draft, a).pk, esigned(draft, user))

        assert (response.status_code, error_codes(response)) == (
            400,
            {"signature_document_id": ["E07027"]},
        )

    def test_a_document_used_for_a_participant_is_refused(self, client, user, client_for, ready):
        draft, ids, a, _ = ready
        document = esigned(draft, a.user)
        CaseParticipant.objects.filter(pk=ids[0]).update(signature_document_id=document)

        response = advocate_sign(client_for(a.user), draft, rep_of(draft, a).pk, document)

        assert error_codes(response) == {"signature_document_id": ["E07026"]}

    def test_signing_twice_is_refused(self, client_for, ready):
        draft, _, a, _ = ready
        rep = rep_of(draft, a)
        advocate_sign(client_for(a.user), draft, rep.pk, esigned(draft, a.user))

        again = advocate_sign(client_for(a.user), draft, rep.pk, esigned(draft, a.user))

        assert (again.status_code, error_codes(again)) == (409, {None: ["E07007"]})

    def test_the_accused_advocate_has_no_slot(
        self, client, user, draft, pdf, make_user, client_for
    ):
        represented_case(client, draft, pdf, make_user, advocates=1)
        accused = CaseParticipant.objects.get(case_id=draft, role="ACCUSED")
        theirs = make_advocate(make_user)
        add_advocate(client, draft, theirs.pk, [str(accused.pk)])
        submit(client, draft, "signing")
        open_signing_package(user, draft)

        response = advocate_sign(
            client, draft, rep_of(draft, theirs).pk, esigned(draft, theirs.user)
        )

        assert (response.status_code, error_codes(response)) == (
            400,
            {"representation_id": ["E07053"]},
        )

    def test_a_stranger_gets_404(self, client_for, other_user, ready):
        draft, _, a, _ = ready

        response = advocate_sign(
            client_for(other_user), draft, rep_of(draft, a).pk, esigned(draft, a.user)
        )

        assert response.status_code == 404

    def test_not_while_a_draft(self, client, client_for, draft, pdf, make_user):
        _, (a, _) = represented_case(client, draft, pdf, make_user)

        response = advocate_sign(client_for(a.user), draft, rep_of(draft, a).pk, uuid.uuid4())

        assert (response.status_code, error_codes(response)) == (409, {None: ["E07004"]})

    def test_return_to_draft_clears_advocate_signatures(self, client, client_for, ready):
        draft, _, a, _ = ready
        advocate_sign(client_for(a.user), draft, rep_of(draft, a).pk, esigned(draft, a.user))

        response = client.post(
            reverse("case-return-to-draft", args=[draft]), {"reason": "edit"}, format="json"
        )

        assert response.status_code == 200
        assert not Representation.objects.filter(case_id=draft, has_signed=True).exists()
        assert not advocate_tasks(draft).filter(status=TaskStatus.OPEN).exists()


# --- Who may e-sign (spec 0044 #7.2) -------------------------------------------


class TestAuthorizer:
    def _can(self, draft, user):
        return signing.can_sign_case_filing(
            user=user,
            entity_type=EntityType.CASE_FILING.value,
            entity_id=str(draft),
            file_id=str(package(draft).current_file_id),
        )

    def test_a_needed_advocate_may_e_sign(self, ready):
        draft, _, a, b = ready

        assert self._can(draft, a.user) and self._can(draft, b.user)

    def test_a_covered_advocate_may_not(self, client_for, ready):
        draft, _, a, b = ready
        advocate_sign(client_for(a.user), draft, rep_of(draft, a).pk, esigned(draft, a.user))

        assert not self._can(draft, b.user)

    def test_a_clerk_or_unapproved_advocate_may_not(self, ready):
        draft, _, a, b = ready
        type(a).objects.filter(pk=a.pk).update(approval_status=ApprovalStatus.PENDING)
        b.user.role = Role.CLERK
        b.user.save(update_fields=["role"])

        assert not self._can(draft, a.user)
        assert not self._can(draft, b.user)

    def test_the_filer_is_not_the_advocate(self, user, ready):
        draft, ids, _, _ = ready
        CaseParticipant.objects.filter(pk=ids[0]).update(has_signed=True)

        assert not self._can(draft, user)


# --- Read APIs (spec 0044 #8) ---------------------------------------------------


class TestReads:
    def test_the_package_marks_the_advocates_row_as_theirs(self, client_for, ready):
        draft, _, a, b = ready

        body = client_for(a.user).get(reverse("case-complaint-signing", args=[draft])).json()

        mine = [row for row in body["signatories"] if row["is_me"]]
        assert [(r["kind"], r["advocate_id"], r["needed"]) for r in mine] == [
            ("ADVOCATE", str(a.pk), True)
        ]
        assert mine[0]["case_participant_id"] is None
        assert mine[0]["representation_ids"]

    def test_the_list_shows_the_advocate_owes_a_signature_until_covered(self, client_for, ready):
        draft, _, a, b = ready

        def row(user):
            rows = client_for(user).get(reverse("case-list")).json()["results"]
            return next(r for r in rows if r["case_id"] == str(draft))

        assert row(b.user)["my_signature_owed"] is True
        assert row(b.user)["signatures_total"] == 4
        advocate_sign(client_for(a.user), draft, rep_of(draft, a).pk, esigned(draft, a.user))

        after = row(b.user)
        assert after["my_signature_owed"] is False
        assert (after["signatures_done"], after["signatures_total"]) == (1, 3)

    def test_representations_show_has_signed(self, client, client_for, ready):
        draft, _, a, _ = ready
        advocate_sign(client_for(a.user), draft, rep_of(draft, a).pk, esigned(draft, a.user))

        rows = client.get(reverse("case-representation-list", args=[draft])).json()["results"]

        assert {r["advocate_id"]: r["has_signed"] for r in rows}[str(a.pk)] is True


# --- Sign tasks (spec 0044 #10) ------------------------------------------------


class TestTasks:
    def test_each_advocate_slot_has_a_task_for_the_advocate(self, ready):
        draft, _, a, b = ready

        tasks = {t.reference_id: t for t in advocate_tasks(draft)}

        assert set(tasks) == {a.pk, b.pk}
        assert list(tasks[a.pk].task_users.values_list("user_id", flat=True)) == [a.user.pk]
        assert tasks[a.pk].context["slot_label"] == "Advocate for Complainant 1, Complainant 2"

    def test_per_representation_tasks_reference_the_representation(
        self, client, user, draft, pdf, make_user
    ):
        represented_case(client, draft, pdf, make_user, advocates=1)
        policy_rule(block=PER_REPRESENTATION)
        submit(client, draft, "signing")
        open_signing_package(user, draft)

        assert set(advocate_tasks(draft).values_list("reference_type", flat=True)) == {
            ReferenceType.REPRESENTATION
        }


# --- Paper signing (spec 0044 #9) ----------------------------------------------


def test_paper_completes_once_the_advocate_confirms(client, user, draft, pdf, make_user):
    from apps.cases.services import physical_sign

    _, (a,) = represented_case(client, draft, pdf, make_user, advocates=1, complainants=1)
    submit(client, draft, "signing")
    open_signing_package(user, draft)
    client.post(reverse("case-signing-option-physical", args=[draft]))
    stored = package(draft)
    stored.physical_uploaded_at = timezone.now()
    stored.save(update_fields=["physical_uploaded_at"])
    rows = stored.signatories
    advocate_row = next(r for r in rows if r.get("kind") == "ADVOCATE")

    assert physical_sign._mobile_of(advocate_row) == a.user.mobile_number
    stored.physical_confirmed = [r["key"] for r in rows]
    stored.save(update_fields=["physical_confirmed"])
    assert signing.package_round(stored)[2].complete


def test_seed_folder_loads_alone(db):
    BusinessRule.objects.filter(code=signing_rules.RULE_CODE).delete()
    out = StringIO()
    call_command(
        "seed", str(settings.BASE_DIR.parent / "data" / "seed" / "gujarat" / "signing"), stdout=out
    )
    assert "created 1" in out.getvalue()


class TestPaperAsksTheFewestAdvocates:
    """#471: paper confirmation asks only the fewest advocates covering every complainant."""

    def test_greedy_cover_takes_one_advocate_for_both_complainants(self):
        slots, a, b = _slots()

        chosen = signing.fewest_advocate_slots(slots, AdvocatePolicy(True, ONE_PER_LITIGANT))

        assert [s.key for s in chosen] == [a]

    def test_every_advocate_asks_them_all_and_one_per_case_asks_one(self):
        slots, a, b = _slots()

        assert [
            s.key
            for s in signing.fewest_advocate_slots(slots, AdvocatePolicy(True, EVERY_ADVOCATE))
        ] == [a, b]
        assert len(signing.fewest_advocate_slots(slots, AdvocatePolicy(True, ONE_PER_CASE))) == 1

    def test_upload_sends_codes_to_parties_and_the_covering_advocate_only(
        self, client, user, draft, pdf, make_user, monkeypatch
    ):
        from apps.cases.services import physical_sign

        sent, revoked = [], []
        monkeypatch.setattr(
            physical_sign,
            "_send_code",
            lambda case, row, mobile=None, *, scope: sent.append(row["key"]),
        )
        monkeypatch.setattr(
            physical_sign, "revoke_otp", lambda mobile, *a, **k: revoked.append(mobile)
        )
        ids, (a, b) = represented_case(client, draft, pdf, make_user)
        submit(client, draft, "signing")
        open_signing_package(user, draft)
        stored = package(draft)
        stored.case.signing_option = "PHYSICAL"
        stored.case.save(update_fields=["signing_option"])

        asked = {row["key"] for row in physical_sign._first_asked(stored)}
        physical_sign._send_codes(stored.case, stored.signatories, "new", "old", asked=asked)

        # A covers complainants 1 and 2; B (complainant 1 only) is not asked.
        assert set(sent) == {*ids, str(a.pk)}
        # Every signatory's earlier code is revoked, B's included.
        assert b.user.mobile_number in revoked


class TestPaperFilerEntersTheAdvocatesCode:
    """Issue #511: the filer sends an advocate's code and types it in (SIG-05)."""

    @pytest.fixture(autouse=True)
    def confirmation_on(self):
        """Signers confirm by OTP; with the switch off (the default) the upload signs."""
        set_paper_signing_confirmation(True)

    @pytest.fixture
    def paper(self, client, user, draft, pdf, make_user):
        """Two complainants; A covers both, B only complainant 1; the copy uploaded silently."""
        from django.core.files.uploadedfile import SimpleUploadedFile
        from django.db import connection

        from apps.pdf.tests.factories import simple_pdf

        ids, (a, b) = represented_case(client, draft, pdf, make_user)
        assert submit(client, draft, "signing").status_code == 200
        open_signing_package(user, draft)
        assert client.post(reverse("case-signing-option-physical", args=[draft])).status_code == 200
        start = len(connection.run_on_commit)
        response = client.post(
            reverse("case-physical-upload", args=[draft]),
            {
                "file": SimpleUploadedFile("s.pdf", simple_pdf(text="s"), "application/pdf"),
                "reason": "OTP_NOT_RECEIVED",
                "send_codes": "false",
            },
            format="multipart",
        )
        assert response.status_code == 200, response.json()
        for _, callback, _ in connection.run_on_commit[start:]:
            callback()
        del connection.run_on_commit[start:]
        rows = package(draft).signatories
        slot_of = {r.get("advocate_id"): r["key"] for r in rows if r.get("kind") == "ADVOCATE"}
        return ids, slot_of[str(a.pk)], slot_of[str(b.pk)], a

    @staticmethod
    def send_and_capture(client, draft, signatory_id):
        """Send OTP on one row; return ``(response, {mobile: code})``."""
        from unittest import mock

        codes = {}

        def capture(mobile_number, code, purpose, context=None, *, message_key=None):
            codes[mobile_number] = code

        with (
            mock.patch("apps.users.services.otp._send_sms", side_effect=capture),
            mock.patch("apps.users.services.otp.cache.add", return_value=True),
        ):
            response = client.post(
                reverse("case-physical-sign-resend", args=[draft]),
                {"signatory_id": signatory_id, "sms": "CODE_ONLY"},
                format="json",
            )
        return response, codes

    def test_the_advocates_code_goes_to_their_account_and_the_filer_enters_it(
        self, client, draft, paper
    ):
        ids, a_slot, _, a = paper

        response, codes = self.send_and_capture(client, draft, a_slot)

        assert response.status_code == 202
        assert set(codes) == {a.user.mobile_number}
        confirmed = client.post(
            reverse("case-physical-sign-filer-confirm", args=[draft]),
            {"signatory_id": a_slot, "otp": codes[a.user.mobile_number]},
            format="json",
        )
        assert confirmed.status_code == 200
        assert a_slot in package(draft).physical_confirmed

    def test_an_advocate_no_longer_needed_is_refused(self, client, draft, paper):
        _, a_slot, b_slot, a = paper
        _, codes = self.send_and_capture(client, draft, a_slot)
        client.post(
            reverse("case-physical-sign-filer-confirm", args=[draft]),
            {"signatory_id": a_slot, "otp": codes[a.user.mobile_number]},
            format="json",
        )

        # A covered every complainant, so B's code is neither sent nor taken.
        response, _ = self.send_and_capture(client, draft, b_slot)
        assert response.status_code == 409
        assert error_codes(response) == {None: ["E07054"]}
        response = client.post(
            reverse("case-physical-sign-filer-confirm", args=[draft]),
            {"signatory_id": b_slot, "otp": "123456"},
            format="json",
        )
        assert response.status_code == 409
        assert error_codes(response) == {None: ["E07054"]}


def test_with_confirmation_off_the_upload_signs_the_advocates_too(
    client, user, draft, pdf, make_user
):
    """#526 (the default) with advocates: the wet-signed upload signs every slot (spec 0044 #9)."""
    from django.core.files.uploadedfile import SimpleUploadedFile

    from apps.pdf.tests.factories import simple_pdf

    set_paper_signing_confirmation(False)
    ids, (a, b) = represented_case(client, draft, pdf, make_user)
    assert submit(client, draft, "signing").status_code == 200
    open_signing_package(user, draft)
    assert client.post(reverse("case-signing-option-physical", args=[draft])).status_code == 200

    response = client.post(
        reverse("case-physical-upload", args=[draft]),
        {
            "file": SimpleUploadedFile("s.pdf", simple_pdf(text="s"), "application/pdf"),
            "reason": "OTP_NOT_RECEIVED",
        },
        format="multipart",
    )

    assert response.status_code == 200, response.json()
    assert response.json()["status"] == SigningPackageStatus.COMPLETE
    assert set(
        Representation.objects.filter(case_id=draft).values_list("has_signed", flat=True)
    ) == {True}
    assert Case.objects.get(pk=draft).status != CaseStatus.PENDING_SIGN
