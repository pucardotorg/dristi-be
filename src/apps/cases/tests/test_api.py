"""Tests for the case filing endpoints (spec 0021 §2, §3, §5)."""

import dataclasses
import uuid
from decimal import Decimal

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.cases.models import (
    JOINABLE_STATUSES,
    Case,
    CaseContact,
    CaseDocument,
    CaseParticipant,
    CaseStatus,
    CaseType,
    ChequeBounceCase,
    ComplaintSigningPackage,
    ContactType,
    FilingDemand,
    ParticipantRole,
    PoaMandate,
    Representation,
    SigningOption,
)
from apps.cases.services import case_types
from apps.cases.services.case_types import DocumentType
from apps.cases.services.signing import required_signatories, slot_rows
from apps.files.models import File
from apps.files.tests.factories import make_file
from apps.organizations.models import OrganizationType
from apps.organizations.tests.factories import make_organization
from apps.parties.models import Person
from apps.parties.tests.factories import make_institution
from apps.payments.enums import ReferenceType as PaymentReferenceType
from apps.payments.models import Demand
from apps.users.models import AdvocateProfile, ApprovalStatus

from .conftest import (
    CHEQUE_INFO,
    DEMAND_NOTICE_INFO,
    RETURN_MEMO_INFO,
    error_codes,
    error_roots,
    item_url,
)

pytestmark = pytest.mark.django_db


def upload(client, case_id, pdf, document_type="BOUNCED_CHEQUE", **extra):
    return client.post(
        reverse("case-document-list", args=[case_id]),
        {"file": pdf(), "document_type": document_type, **extra},
        format="multipart",
    )


def add_evidence(client, case_id, evidence_type, evidence_info, **extra):
    return client.post(
        reverse("case-evidence-list", args=[case_id]),
        {"evidence_type": evidence_type, "evidence_info": evidence_info, **extra},
        format="json",
    )


def add_cheque(client, case_id, **extra):
    return add_evidence(client, case_id, "CHEQUE", CHEQUE_INFO, **extra)


def add_party(case, role, name, ordinal=1, **fields):
    """Create a participant directly; the listing reads only its name, role and order."""
    if role == ParticipantRole.ACCUSED:
        # The API defaults it; a direct create must set it (the database requires it).
        fields.setdefault("resides_within_jurisdiction", True)
    return CaseParticipant.objects.create(
        case=case,
        person=Person.objects.create(name=name),
        role=role,
        ordinal=ordinal,
        name_at_filing=name,
        **fields,
    )


class TestCaseTypes:
    def test_list_describes_every_case_type(self, client):
        response = client.get(reverse("case-type-list"))

        assert response.status_code == 200
        assert [item["case_type"] for item in response.json()["data"]] == ["CHEQUE_BOUNCE"]

    def test_detail_lists_documents_and_evidence_schemas(self, client):
        body = client.get(reverse("case-type-detail", args=["CHEQUE_BOUNCE"])).json()

        assert body["label"] == "Cheque bounce"
        sections = {item["code"]: item["schema"] for item in body["sections"]}
        assert list(sections) == ["jurisdiction_limitation", "adr_other_prayer"]
        assert sections["adr_other_prayer"]["required"] == [
            "adr_preference",
            "interim_relief",
            "final_relief",
        ]
        assert {"code": "REPLY_TO_DEMAND_NOTICE", "label": "Reply to demand notice"} in body[
            "document_types"
        ]
        cheque = next(item for item in body["evidence_types"] if item["code"] == "CHEQUE")
        assert "ifsc_code" in cheque["schema"]["required"]

    def test_detail_lists_required_evidence_and_the_new_document_types(self, client):
        body = client.get(reverse("case-type-detail", args=["CHEQUE_BOUNCE"])).json()

        assert body["required_evidence_types"] == ["CHEQUE", "RETURN_MEMO", "LEGAL_DEMAND_NOTICE"]
        codes = {item["code"] for item in body["document_types"]}
        assert {"IDENTITY_PROOF", "PROOF_OF_TRANSACTION"} <= codes

    def test_code_lists_are_published_with_labels(self, client):
        body = client.get(reverse("case-type-detail", args=["CHEQUE_BOUNCE"])).json()

        notice = next(
            item for item in body["evidence_types"] if item["code"] == "LEGAL_DEMAND_NOTICE"
        )
        assert notice["schema"]["properties"]["payment_status"] == {
            "oneOf": [
                {"const": "PART_PAYMENT", "title": "Part Payment"},
                {"const": "NO_PAYMENT_MADE", "title": "No Payment Made"},
            ]
        }

    def test_unknown_case_type_is_404(self, client):
        assert client.get(reverse("case-type-detail", args=["CIVIL"])).status_code == 404


class TestDraftsAndListing:
    def test_post_returns_a_draft_session_and_creates_no_case(self, client):
        response = client.post(reverse("case-list"), {"case_type": "CHEQUE_BOUNCE"}, format="json")

        assert response.status_code == 201
        assert response.json()["case_type"] == "CHEQUE_BOUNCE"
        uuid.UUID(response.json()["draft_session_id"])
        assert Case.objects.count() == 0

    def test_unknown_case_type_is_400(self, client):
        response = client.post(reverse("case-list"), {"case_type": "CIVIL"}, format="json")

        assert response.status_code == 400
        assert error_codes(response) == {"case_type": ["E00005"]}

    def test_court_given_on_the_draft_is_set_on_the_case(self, client):
        court = make_organization(organization_type=OrganizationType.MAGISTRATE_COURT)
        response = client.post(
            reverse("case-list"),
            {"case_type": "CHEQUE_BOUNCE", "court_id": str(court.pk)},
            format="json",
        )
        assert response.status_code == 201
        assert response.json()["court_id"] == str(court.pk)

        draft = response.json()["draft_session_id"]
        add_cheque(client, draft)

        assert Case.objects.get(pk=draft).court == court

    def test_court_is_optional(self, client):
        response = client.post(reverse("case-list"), {"case_type": "CHEQUE_BOUNCE"}, format="json")
        assert response.status_code == 201
        assert response.json()["court_id"] is None

        draft = response.json()["draft_session_id"]
        add_cheque(client, draft)

        assert Case.objects.get(pk=draft).court is None

    @pytest.mark.parametrize(
        ("court_id", "code"), [(str(uuid.uuid4()), "E00011"), ("not-a-uuid", "E00001")]
    )
    def test_unknown_court_is_400(self, client, court_id, code):
        response = client.post(
            reverse("case-list"),
            {"case_type": "CHEQUE_BOUNCE", "court_id": court_id},
            format="json",
        )

        assert response.status_code == 400
        assert error_codes(response) == {"court_id": [code]}

    def test_list_shows_only_the_callers_cases(self, client, user, other_user, draft):
        add_cheque(client, draft)
        Case.objects.create(case_type=CaseType.CHEQUE_BOUNCE, created_by=other_user)

        response = client.get(reverse("case-list"), {"created_by": "me"})

        assert response.status_code == 200
        assert [case["case_id"] for case in response.json()["results"]] == [draft]

    def test_list_filters_by_status(self, client, user):
        Case.objects.create(case_type=CaseType.CHEQUE_BOUNCE, created_by=user)
        Case.objects.create(
            case_type=CaseType.CHEQUE_BOUNCE, created_by=user, status=CaseStatus.PENDING_SIGN
        )

        response = client.get(reverse("case-list"), {"status": "PENDING_SIGN,UNDER_SCRUTINY"})

        assert [case["status"] for case in response.json()["results"]] == ["PENDING_SIGN"]

    def test_list_shows_the_parties_and_cause_of_action_date(self, client, user):
        case = Case.objects.create(case_type=CaseType.CHEQUE_BOUNCE, created_by=user)
        add_party(case, ParticipantRole.COMPLAINANT, "Rajesh Kumar")
        add_party(case, ParticipantRole.COMPLAINANT, "Meena Rao", ordinal=2)
        add_party(case, ParticipantRole.ACCUSED, "ABC Pvt Ltd")
        ChequeBounceCase.objects.create(
            case=case, jurisdiction_limitation={"cause_of_action_date": "2024-02-21"}
        )

        (listed,) = client.get(reverse("case-list")).json()["results"]

        assert listed["party_title"] == "Rajesh Kumar vs ABC Pvt Ltd"
        assert listed["cause_of_action_date"] == "2024-02-21"

    def test_party_title_and_date_are_null_until_added(self, client, user):
        case = Case.objects.create(case_type=CaseType.CHEQUE_BOUNCE, created_by=user)
        add_party(case, ParticipantRole.COMPLAINANT, "Rajesh Kumar")
        ChequeBounceCase.objects.create(case=case)

        (listed,) = client.get(reverse("case-list")).json()["results"]

        assert listed["party_title"] is None
        assert listed["cause_of_action_date"] is None

    def test_party_title_skips_removed_parties(self, client, user):
        case = Case.objects.create(case_type=CaseType.CHEQUE_BOUNCE, created_by=user)
        add_party(case, ParticipantRole.COMPLAINANT, "Removed", is_active=False)
        add_party(case, ParticipantRole.COMPLAINANT, "Rajesh Kumar")
        add_party(case, ParticipantRole.ACCUSED, "ABC Pvt Ltd")

        (listed,) = client.get(reverse("case-list")).json()["results"]

        assert listed["party_title"] == "Rajesh Kumar vs ABC Pvt Ltd"

    def test_party_title_names_the_institution_not_its_representative(self, client, user):
        case = Case.objects.create(case_type=CaseType.CHEQUE_BOUNCE, created_by=user)
        add_party(
            case,
            ParticipantRole.COMPLAINANT,
            "Priya Sharma",
            institution=make_institution(),
            entity_name_at_filing="ABC Pvt Ltd",
        )
        add_party(case, ParticipantRole.ACCUSED, "Suresh Patel")

        (listed,) = client.get(reverse("case-list")).json()["results"]

        assert listed["party_title"] == "ABC Pvt Ltd vs Suresh Patel"

    def test_list_query_count_does_not_grow_with_cases(
        self, client, user, django_assert_max_num_queries
    ):
        def list_cases():
            return client.get(reverse("case-list")).json()["results"]

        def add_case():
            case = Case.objects.create(case_type=CaseType.CHEQUE_BOUNCE, created_by=user)
            add_party(case, ParticipantRole.COMPLAINANT, "Rajesh Kumar")
            add_party(case, ParticipantRole.ACCUSED, "ABC Pvt Ltd")

        add_case()
        with CaptureQueriesContext(connection) as one:
            list_cases()
        for _ in range(5):
            add_case()

        with django_assert_max_num_queries(len(one.captured_queries)):
            assert len(list_cases()) == 6

    def test_join_lookup_does_not_show_the_parties(self, client, user):
        case = Case.objects.create(
            case_type=CaseType.CHEQUE_BOUNCE,
            created_by=user,
            status=JOINABLE_STATUSES[0],
            case_number="CC/1/2024",
        )
        add_party(case, ParticipantRole.COMPLAINANT, "Rajesh Kumar")
        add_party(case, ParticipantRole.ACCUSED, "ABC Pvt Ltd")

        body = client.get(reverse("case-by-number", args=["CC/1/2024"])).json()

        assert "party_title" not in body
        assert "cause_of_action_date" not in body

    def test_list_rejects_unknown_status(self, client):
        assert client.get(reverse("case-list"), {"status": "NOPE"}).status_code == 400

    def test_requires_authentication(self, db):
        from rest_framework.test import APIClient

        assert APIClient().get(reverse("case-list")).status_code in (401, 403)


def add_mobile(participant, number):
    """Give ``participant`` a primary mobile on its case, as the filer enters it."""
    CaseContact.objects.create(
        case=participant.case,
        case_participant=participant,
        contact_type=ContactType.MOBILE_NUMBER,
        value=number,
        ordinal=1,
    )


def give_poa(complainant, holder):
    """Record that ``complainant`` gave ``holder`` a power of attorney on their case."""
    return PoaMandate.objects.create(
        case=complainant.case, poa_participant=holder, represented_participant=complainant
    )


def represent(make_user, participant, user=None):
    """Make an approved advocate (``user``, else a new account) represent ``participant``."""
    advocate = AdvocateProfile.objects.create(
        user=user or make_user(),
        name="Adv. Sharma",
        bar_registration_id=f"KA/{uuid.uuid4().hex[:8]}/2020",
        approval_status=ApprovalStatus.ACCEPTED,
    )
    Representation.objects.create(
        case=participant.case, advocate=advocate, case_participant=participant
    )
    return advocate.user


def listed_ids(client, **params):
    response = client.get(reverse("case-list"), params)
    assert response.status_code == 200
    return [case["case_id"] for case in response.json()["results"]]


class TestCasesTheCallerIsInvolvedIn:
    """``GET /cases`` lists every case the caller is on the complainant's side of.

    Not only the ones they created: a complainant, POA holder or advocate added
    by the filer sees the case too, and can open it.
    """

    @pytest.fixture
    def case(self, other_user):
        """A case someone else filed, waiting for signatures."""
        return Case.objects.create(
            case_type=CaseType.CHEQUE_BOUNCE,
            created_by=other_user,
            status=CaseStatus.PENDING_SIGN,
        )

    @pytest.mark.parametrize("role", [ParticipantRole.COMPLAINANT, ParticipantRole.POA_HOLDER])
    def test_a_complainant_or_poa_holder_with_an_account_sees_it(self, client, user, case, role):
        participant = add_party(case, role, "Rajesh Kumar")
        participant.person.user = user
        participant.person.save()

        assert listed_ids(client) == [str(case.pk)]

    def test_an_advocate_of_a_complainant_sees_it(self, client_for, make_user, case):
        advocate = represent(make_user, add_party(case, ParticipantRole.COMPLAINANT, "Rajesh"))

        assert listed_ids(client_for(advocate)) == [str(case.pk)]

    def test_an_advocate_of_the_accused_does_not(self, client_for, make_user, case):
        advocate = represent(make_user, add_party(case, ParticipantRole.ACCUSED, "Suresh"))

        assert listed_ids(client_for(advocate)) == []

    @pytest.mark.parametrize("role", [ParticipantRole.COMPLAINANT, ParticipantRole.POA_HOLDER])
    def test_one_entered_by_mobile_sees_it_with_no_linked_account(self, client, user, case, role):
        add_mobile(add_party(case, role, "Rajesh Kumar"), user.mobile_number)

        assert listed_ids(client) == [str(case.pk)]

    def test_one_entered_by_mobile_sees_a_draft(self, client, user, case):
        case.status = CaseStatus.DRAFT_IN_PROGRESS
        case.save()
        add_mobile(add_party(case, ParticipantRole.COMPLAINANT, "Rajesh"), user.mobile_number)

        assert listed_ids(client) == [str(case.pk)]
        assert client.get(reverse("case-detail", args=[case.pk])).status_code == 200

    def test_one_entered_by_mobile_does_not_see_a_deleted_case(self, client, user, case):
        add_mobile(add_party(case, ParticipantRole.COMPLAINANT, "Rajesh"), user.mobile_number)
        Case.objects.filter(pk=case.pk).update(status=CaseStatus.DELETED)

        assert listed_ids(client) == []
        assert client.get(reverse("case-detail", args=[case.pk])).status_code == 404

    def test_an_accused_entered_by_mobile_does_not(self, client, user, case):
        add_mobile(add_party(case, ParticipantRole.ACCUSED, "Suresh"), user.mobile_number)

        assert listed_ids(client) == []

    def test_a_participant_whose_person_has_another_account_is_not_matched_by_mobile(
        self, client, user, make_user, case
    ):
        participant = add_party(case, ParticipantRole.COMPLAINANT, "Rajesh")
        participant.person.user = make_user()
        participant.person.save()
        add_mobile(participant, user.mobile_number)

        assert listed_ids(client) == []

    def test_an_unrelated_user_sees_nothing(self, client, case):
        add_party(case, ParticipantRole.COMPLAINANT, "Rajesh")

        assert listed_ids(client) == []

    def test_a_case_is_listed_once_however_the_caller_is_on_it(self, client, user, make_user):
        case = Case.objects.create(case_type=CaseType.CHEQUE_BOUNCE, created_by=user)
        first = add_party(case, ParticipantRole.COMPLAINANT, "Rajesh")
        first.person.user = user
        first.person.save()
        add_mobile(
            add_party(case, ParticipantRole.COMPLAINANT, "Meena", ordinal=2), "+919999999999"
        )
        represent(make_user, first, user=user)

        assert listed_ids(client) == [str(case.pk)]

    def test_created_by_me_keeps_only_the_callers_own(self, client, user, case):
        own = Case.objects.create(case_type=CaseType.CHEQUE_BOUNCE, created_by=user)
        add_mobile(add_party(case, ParticipantRole.COMPLAINANT, "Rajesh"), user.mobile_number)

        assert set(listed_ids(client)) == {str(own.pk), str(case.pk)}
        assert listed_ids(client, created_by="me") == [str(own.pk)]

    def test_status_filter_applies(self, client, user, case):
        add_mobile(add_party(case, ParticipantRole.COMPLAINANT, "Rajesh"), user.mobile_number)

        assert listed_ids(client, status="PENDING_SIGN") == [str(case.pk)]
        assert listed_ids(client, status="PENDING_PAYMENT") == []

    def test_one_entered_by_mobile_opens_and_changes_it(self, client, user, case):
        add_mobile(add_party(case, ParticipantRole.COMPLAINANT, "Rajesh"), user.mobile_number)

        assert client.get(reverse("case-detail", args=[case.pk])).status_code == 200
        to_draft = reverse("case-return-to-draft", args=[case.pk])
        assert client.post(to_draft, {"reason": "x"}, format="json").status_code == 200
        response = client.put(
            reverse("case-affidavit", args=[case.pk]),
            {"affidavit": "<p>Changed.</p>"},
            format="json",
        )
        assert response.status_code == 200

    def test_an_accused_entered_by_mobile_changes_nothing(self, client, user, case):
        add_mobile(add_party(case, ParticipantRole.ACCUSED, "Suresh"), user.mobile_number)

        to_draft = reverse("case-return-to-draft", args=[case.pk])
        assert client.post(to_draft, {"reason": "x"}, format="json").status_code == 404

    def test_list_query_count_does_not_grow_with_cases(
        self, client, user, other_user, django_assert_max_num_queries
    ):
        def add_case():
            case = Case.objects.create(
                case_type=CaseType.CHEQUE_BOUNCE,
                created_by=other_user,
                status=CaseStatus.PENDING_SIGN,
            )
            add_mobile(add_party(case, ParticipantRole.COMPLAINANT, "Rajesh"), user.mobile_number)
            add_party(case, ParticipantRole.ACCUSED, "ABC Pvt Ltd")

        add_case()
        with CaptureQueriesContext(connection) as one:
            listed_ids(client)
        for _ in range(5):
            add_case()

        with django_assert_max_num_queries(len(one.captured_queries)):
            assert len(listed_ids(client)) == 6


def listed(client, case):
    """Return ``case``'s row in the caller's ``GET /cases``."""
    rows = client.get(reverse("case-list")).json()["results"]
    return next(row for row in rows if row["case_id"] == str(case.pk))


def raise_bill(case, total, paid):
    """Give ``case`` an open filing bill with ``paid`` of ``total`` paid."""
    demand = Demand.objects.create(
        demand_number=f"D-{uuid.uuid4().hex[:8]}",
        case=case,
        reference_type=PaymentReferenceType.CASE_FILING,
        reference_id=str(case.pk),
        total_amount=Decimal(total),
        paid_amount=Decimal(paid),
        due_amount=Decimal(total) - Decimal(paid),
    )
    FilingDemand.objects.create(
        case=case, demand_id=demand.pk, signing_round=1, total_amount=Decimal(total)
    )


class TestListRowsSayWhereTheCallerStands:
    """Each ``GET /cases`` row carries the caller's part, signing progress and amount due."""

    @pytest.fixture
    def case(self, other_user):
        """A case someone else filed, waiting for signatures."""
        return Case.objects.create(
            case_type=CaseType.CHEQUE_BOUNCE,
            created_by=other_user,
            status=CaseStatus.PENDING_SIGN,
        )

    def test_the_filer(self, client, user):
        case = Case.objects.create(case_type=CaseType.CHEQUE_BOUNCE, created_by=user)

        row = listed(client, case)

        assert (row["my_role"], row["filing_side"]) == ("FILER", True)
        assert (row["signatures_done"], row["signatures_total"]) == (None, None)
        assert row["my_signature_owed"] is False
        assert row["amount_due"] is None

    def test_an_advocate_of_a_complainant(self, client_for, make_user, case):
        advocate = represent(make_user, add_party(case, ParticipantRole.COMPLAINANT, "Rajesh"))

        row = listed(client_for(advocate), case)

        assert (row["my_role"], row["filing_side"]) == ("ADVOCATE", True)
        assert row["my_signature_owed"] is False

    @pytest.mark.parametrize("role", [ParticipantRole.COMPLAINANT, ParticipantRole.POA_HOLDER])
    def test_a_party_with_an_account_is_on_the_filing_side(self, client, user, case, role):
        participant = add_party(case, role, "Rajesh")
        participant.person.user = user
        participant.person.save()
        if role == ParticipantRole.POA_HOLDER:
            # A holder signs only for a complainant they hold a mandate from (D9).
            give_poa(add_party(case, ParticipantRole.COMPLAINANT, "Meena"), participant)

        row = listed(client, case)

        assert (row["my_role"], row["filing_side"]) == (role.value, True)
        assert row["my_signature_owed"] is True

    def test_a_party_matched_by_mobile_is_on_the_filing_side(self, client, user, case):
        add_mobile(add_party(case, ParticipantRole.COMPLAINANT, "Rajesh"), user.mobile_number)

        row = listed(client, case)

        assert (row["my_role"], row["filing_side"]) == ("COMPLAINANT", True)
        assert row["my_signature_owed"] is True

    def test_a_poa_holder_who_is_also_a_complainant_is_listed_as_poa_holder(
        self, client, user, case
    ):
        for role in (ParticipantRole.COMPLAINANT, ParticipantRole.POA_HOLDER):
            add_mobile(add_party(case, role, "Rajesh"), user.mobile_number)

        assert listed(client, case)["my_role"] == "POA_HOLDER"

    def test_signatures_are_counted_and_the_callers_own_is_owed_until_made(
        self, client, user, case
    ):
        mine = add_party(case, ParticipantRole.COMPLAINANT, "Rajesh")
        add_mobile(mine, user.mobile_number)
        add_party(case, ParticipantRole.COMPLAINANT, "Meena", ordinal=2, has_signed=True)
        add_party(case, ParticipantRole.ACCUSED, "Suresh")

        row = listed(client, case)
        assert (row["signatures_done"], row["signatures_total"]) == (1, 2)
        assert row["my_signature_owed"] is True

        CaseParticipant.objects.filter(pk=mine.pk).update(has_signed=True)

        row = listed(client, case)
        assert (row["signatures_done"], row["signatures_total"]) == (2, 2)
        assert row["my_signature_owed"] is False

    def test_paper_signatures_are_the_confirmations_on_the_signing_package(
        self, client, user, case
    ):
        case.signing_option = SigningOption.PHYSICAL
        case.save()
        mine = add_party(case, ParticipantRole.COMPLAINANT, "Rajesh")
        add_mobile(mine, user.mobile_number)
        other = add_party(case, ParticipantRole.COMPLAINANT, "Meena", ordinal=2)
        file = make_file(user=user)
        ComplaintSigningPackage.objects.create(
            case=case,
            signing_round=1,
            complaint_file=file,
            signing_file=file,
            current_file=file,
            # The round's slots, stored on the package as it is built.
            signatories=slot_rows(required_signatories(case)),
            physical_confirmed=[str(other.pk)],
        )

        row = listed(client, case)

        assert (row["signatures_done"], row["signatures_total"]) == (1, 2)
        assert row["my_signature_owed"] is True

    def test_nothing_is_owed_once_the_case_has_moved_on(self, client, user, case):
        add_mobile(add_party(case, ParticipantRole.COMPLAINANT, "Rajesh"), user.mobile_number)
        # Saved without signals: entering scrutiny opens a round, not under test here.
        Case.objects.filter(pk=case.pk).update(status=CaseStatus.UNDER_SCRUTINY)

        assert listed(client, case)["my_signature_owed"] is False

    def test_amount_due_while_pending_payment(self, client, user, case):
        add_mobile(add_party(case, ParticipantRole.COMPLAINANT, "Rajesh"), user.mobile_number)
        case.status = CaseStatus.PENDING_PAYMENT
        case.save()
        raise_bill(case, "707.50", "200.00")

        assert listed(client, case)["amount_due"] == "507.50"

    def test_no_amount_before_the_bill_is_raised(self, client, user, case):
        add_mobile(add_party(case, ParticipantRole.COMPLAINANT, "Rajesh"), user.mobile_number)
        case.status = CaseStatus.PENDING_PAYMENT
        case.save()

        assert listed(client, case)["amount_due"] is None

    def test_query_count_does_not_grow_with_cases(
        self, client, user, other_user, make_user, django_assert_max_num_queries
    ):
        def add_cases():
            for status in (CaseStatus.PENDING_SIGN, CaseStatus.PENDING_PAYMENT):
                case = Case.objects.create(
                    case_type=CaseType.CHEQUE_BOUNCE,
                    created_by=other_user,
                    status=status,
                    signing_option=SigningOption.PHYSICAL,
                )
                add_mobile(add_party(case, ParticipantRole.COMPLAINANT, "R"), user.mobile_number)
                represent(make_user, add_party(case, ParticipantRole.COMPLAINANT, "M", 2))
                if status == CaseStatus.PENDING_PAYMENT:
                    raise_bill(case, "707.50", "0")

        add_cases()
        with CaptureQueriesContext(connection) as one:
            listed_ids(client)
        for _ in range(3):
            add_cases()

        with django_assert_max_num_queries(len(one.captured_queries)):
            assert len(listed_ids(client)) == 8


@pytest.mark.usefixtures("case_routing")
class TestByNumber:
    def test_any_user_finds_a_registered_case(self, client_for, user, other_user):
        court = make_organization(organization_type=OrganizationType.MAGISTRATE_COURT)
        Case.objects.create(
            case_type=CaseType.CHEQUE_BOUNCE,
            created_by=other_user,
            case_number="CC/123/2024",
            status=CaseStatus.REGISTERED,
            court=court,
        )

        response = client_for(user).get(reverse("case-by-number", args=["CC/123/2024"]))

        assert response.status_code == 200
        assert response.json()["case_number"] == "CC/123/2024"
        assert response.json()["court_id"] == str(court.pk)

    def test_unregistered_case_is_not_found(self, client, user):
        Case.objects.create(
            case_type=CaseType.CHEQUE_BOUNCE,
            created_by=user,
            case_number="CC/9/2024",
            status=CaseStatus.UNDER_SCRUTINY,
        )

        assert client.get(reverse("case-by-number", args=["CC/9/2024"])).status_code == 404

    @pytest.mark.parametrize(
        "case_status", [s for s in CaseStatus.values if s not in JOINABLE_STATUSES]
    )
    def test_only_allow_listed_statuses_are_found(self, client, user, case_status):
        Case.objects.create(
            case_type=CaseType.CHEQUE_BOUNCE,
            created_by=user,
            case_number="CC/10/2024",
            status=case_status,
        )

        assert client.get(reverse("case-by-number", args=["CC/10/2024"])).status_code == 404


class TestDocuments:
    def test_first_upload_on_a_draft_creates_the_case(self, client, draft, pdf):
        response = upload(client, draft, pdf)

        assert response.status_code == 201
        body = response.json()
        assert body["case_id"] == draft
        assert body["document_type"] == "BOUNCED_CHEQUE"
        assert body["file_name"] == "cheque.pdf"
        assert Case.objects.filter(pk=draft).exists()

    def test_documents_round_trip(self, client, draft, pdf):
        upload(client, draft, pdf)
        upload(client, draft, pdf, document_type="RETURN_MEMO")

        everything = client.get(reverse("case-document-list", args=[draft]))
        memos = client.get(
            reverse("case-document-list", args=[draft]), {"document_type": "RETURN_MEMO"}
        )

        assert everything.json()["count"] == 2
        assert [doc["document_type"] for doc in memos.json()["results"]] == ["RETURN_MEMO"]

    @pytest.mark.parametrize(
        "document_type",
        [
            "PROOF_OF_DELIVERY_OF_DEMAND_NOTICE",
            "REPLY_TO_DEMAND_NOTICE",
            "VAKALATNAMA",
            "POA_DOCUMENT",
        ],
    )
    def test_cheque_bounce_document_types_are_accepted(self, client, draft, pdf, document_type):
        response = upload(client, draft, pdf, document_type=document_type)

        assert response.status_code == 201
        assert response.json()["document_type"] == document_type

    def test_unknown_document_type_is_400_and_creates_nothing(self, client, draft, pdf):
        response = upload(client, draft, pdf, document_type="UNKNOWN_TYPE")

        assert response.status_code == 400
        assert error_codes(response) == {"document_type": ["E00005"]}
        assert Case.objects.count() == File.objects.count() == 0

    def test_type_the_case_type_does_not_accept_is_400_and_creates_nothing(
        self, client, draft, pdf, monkeypatch
    ):
        # Cheque bounce accepts every known type today, so narrow its list to
        # exercise the per-case-type check.
        config = case_types.CASE_TYPES[CaseType.CHEQUE_BOUNCE]
        narrowed = dataclasses.replace(config, document_types=(DocumentType.BOUNCED_CHEQUE,))
        monkeypatch.setitem(case_types.CASE_TYPES, CaseType.CHEQUE_BOUNCE, narrowed)

        response = upload(client, draft, pdf, document_type="AFFIDAVIT")

        assert response.status_code == 400
        assert error_codes(response) == {"document_type": ["E07002"]}
        assert Case.objects.count() == File.objects.count() == 0

    def test_unsupported_file_type_is_400(self, client, draft, pdf):
        response = client.post(
            reverse("case-document-list", args=[draft]),
            {"file": pdf("notes.txt", "text/plain"), "document_type": "AFFIDAVIT"},
            format="multipart",
        )

        assert response.status_code == 400
        assert error_codes(response) == {"file": ["E00001"]}

    @pytest.mark.parametrize(
        ("name", "content", "content_type"),
        [
            ("cheque.webp", b"RIFF\x10\x00\x00\x00WEBPVP8 x", "image/webp"),
            ("cheque.heic", b"\x00\x00\x00\x18ftypheic\x00\x00\x00\x00", "image/heic"),
        ],
    )
    def test_a_phone_photo_is_accepted(self, client, draft, name, content, content_type):
        response = client.post(
            reverse("case-document-list", args=[draft]),
            {
                "file": SimpleUploadedFile(name, content, content_type=content_type),
                "document_type": "BOUNCED_CHEQUE",
            },
            format="multipart",
        )

        assert response.status_code == 201, response.json()

    def test_unknown_id_is_404_and_stores_no_file(self, client, pdf):
        assert upload(client, uuid.uuid4(), pdf).status_code == 404
        assert File.objects.count() == 0

    def test_delete_is_soft(self, client, draft, pdf):
        document_id = upload(client, draft, pdf).json()["case_document_id"]

        response = client.delete(item_url("case-document-detail", document_id))

        assert response.status_code == 204
        assert client.get(reverse("case-document-list", args=[draft])).json()["count"] == 0
        assert CaseDocument.objects.get(pk=document_id).is_active is False
        assert File.objects.count() == 1

    def test_other_users_cannot_see_or_change_documents(
        self, client, client_for, other_user, draft, pdf
    ):
        document_id = upload(client, draft, pdf).json()["case_document_id"]
        outsider = client_for(other_user)

        assert outsider.get(reverse("case-document-list", args=[draft])).status_code == 404
        assert upload(outsider, draft, pdf).status_code == 404
        detail = item_url("case-document-detail", document_id)
        assert outsider.delete(detail).status_code == 404


JURISDICTION = {
    "cheque_deposited_by_payee": True,
    "payee_ifsc_code": "HDFC0000512",
    "payee_bank_name": "HDFC Bank",
    "payee_bank_branch": "Kochi",
    "payee_bank_police_station": "Ernakulam Central",
    "other_complaints_pending": False,
    "complaint_filing_date": "2024-03-05",
}


def put_section(client, case_id, section, data):
    return client.put(reverse("case-details-section", args=[case_id, section]), data, format="json")


def serve_notice(client, case_id):
    """Add a demand notice delivered on 2024-02-05, so the cause of action is 2024-02-21."""
    info = {**DEMAND_NOTICE_INFO, "delivery_date": "2024-02-05"}
    assert add_evidence(client, case_id, "LEGAL_DEMAND_NOTICE", info).status_code == 201


def validation_messages(client, case_id, field):
    """Return what the completeness check reports on ``field`` of the case."""
    response = client.post(reverse("case-validate", args=[case_id]))
    assert response.status_code == 200
    return [error["message"] for error in response.json()["errors"] if error["field"] == field]


class TestDetails:
    def test_first_put_on_a_draft_creates_the_case(self, client, draft):
        section = JURISDICTION

        response = client.put(
            reverse("case-details-section", args=[draft, "jurisdiction_limitation"]),
            section,
            format="json",
        )

        assert response.status_code == 200
        body = response.json()
        body.pop("meta")
        assert body == {"case_id": draft, "section": "jurisdiction_limitation", "data": section}
        details = client.get(reverse("case-details", args=[draft])).json()
        details.pop("meta")
        assert details == {"jurisdiction_limitation": section, "adr_other_prayer": {}}

    def test_unknown_section_is_400_and_creates_nothing(self, client, draft):
        response = client.put(
            reverse("case-details-section", args=[draft, "prayers"]), {}, format="json"
        )

        assert response.status_code == 400
        assert Case.objects.count() == 0

    @pytest.mark.parametrize(
        ("section", "data"),
        [
            # The old shared key is gone.
            ("jurisdiction_limitation", {**JURISDICTION, "bank_police_station": "Kochi"}),
            ("jurisdiction_limitation", {**JURISDICTION, "condonation_reason": " "}),
            ("jurisdiction_limitation", {**JURISDICTION, "complaint_filing_date": "05/03/2024"}),
            ("jurisdiction_limitation", {**JURISDICTION, "payee_ifsc_code": "HDFC512"}),
            ("jurisdiction_limitation", {**JURISDICTION, "limitation_notes": "typo"}),
            ("adr_other_prayer", {"adr_preference": "SOMETIMES", "final_relief": "Convict"}),
        ],
    )
    def test_invalid_section_is_400_and_creates_nothing(self, client, draft, section, data):
        response = put_section(client, draft, section, data)

        assert response.status_code == 400
        assert error_roots(response) == {"data"}
        assert Case.objects.count() == 0

    @pytest.mark.parametrize(
        ("section", "data", "missing"),
        [
            # Deposited by the payee, but no payee bank details.
            (
                "jurisdiction_limitation",
                {
                    "cheque_deposited_by_payee": True,
                    "payee_bank_police_station": "Ernakulam Central",
                    "complaint_filing_date": "2024-03-05",
                },
                ["payee_ifsc_code", "payee_bank_name", "payee_bank_branch"],
            ),
            # Deposited by the payee, but no police station for the payee's branch.
            (
                "jurisdiction_limitation",
                {
                    key: value
                    for key, value in JURISDICTION.items()
                    if key != "payee_bank_police_station"
                },
                ["payee_bank_police_station"],
            ),
            # Not deposited by the payee, but no police station for the drawer's branch.
            (
                "jurisdiction_limitation",
                {
                    "cheque_deposited_by_payee": False,
                    "complaint_filing_date": "2024-03-05",
                },
                ["drawer_bank_police_station"],
            ),
            (
                "jurisdiction_limitation",
                {
                    key: value
                    for key, value in JURISDICTION.items()
                    if key != "complaint_filing_date"
                },
                ["complaint_filing_date"],
            ),
            (
                "jurisdiction_limitation",
                {},
                ["cheque_deposited_by_payee", "other_complaints_pending", "complaint_filing_date"],
            ),
            ("adr_other_prayer", {"final_relief": "Convict"}, ["adr_preference", "interim_relief"]),
            ("adr_other_prayer", {"adr_preference": "YES"}, ["interim_relief", "final_relief"]),
        ],
    )
    def test_a_partly_filled_section_is_saved_and_validate_reports_the_rest(
        self, client, draft, section, data, missing
    ):
        response = put_section(client, draft, section, data)

        assert response.status_code == 200, response.json()
        assert response.json()["data"] == data
        messages = validation_messages(client, draft, f"details.{section}")
        for key in missing:
            assert f"'{key}' is a required property" in messages

    def test_payee_bank_details_not_needed_when_not_deposited_by_payee(self, client, draft):
        data = {
            "cheque_deposited_by_payee": False,
            "drawer_bank_police_station": "Ernakulam Central",
            "complaint_filing_date": "2024-03-05",
        }

        assert put_section(client, draft, "jurisdiction_limitation", data).status_code == 200

    def test_other_pending_complaints_are_listed_with_court_and_case_number(self, client, draft):
        data = {
            **JURISDICTION,
            "other_complaints_pending": True,
            "other_complaints": [
                {"court": "JMFC-II, Kochi", "case_number": "CC/482/2025"},
                {"court": "JMFC-I, Kollam", "case_number": "CC/77/2024"},
            ],
        }

        response = put_section(client, draft, "jurisdiction_limitation", data)

        assert response.status_code == 200, response.json()
        saved = ChequeBounceCase.objects.get(case_id=draft).jurisdiction_limitation
        assert saved["other_complaints"] == data["other_complaints"]

    def test_changing_a_jurisdiction_answer_clears_what_it_rules_out(self, client, draft):
        data = {
            **JURISDICTION,
            "cheque_deposited_by_payee": False,
            "drawer_bank_police_station": "Ernakulam Central",
            "other_complaints_pending": False,
        }
        stale = {
            "payee_bank_branch": "Kochi",
            "other_complaints": [{"court": "JMFC-II, Kochi", "case_number": "CC/482/2025"}],
        }

        response = put_section(client, draft, "jurisdiction_limitation", {**data, **stale})

        assert response.status_code == 200, response.json()
        saved = ChequeBounceCase.objects.get(case_id=draft).jurisdiction_limitation
        assert response.json()["data"] == saved
        assert not stale.keys() & saved.keys()
        assert saved["drawer_bank_police_station"] == "Ernakulam Central"

    def test_an_empty_list_of_pending_complaints_is_400(self, client, draft):
        change = {"other_complaints_pending": True, "other_complaints": []}

        response = put_section(client, draft, "jurisdiction_limitation", {**JURISDICTION, **change})

        assert response.status_code == 400
        assert error_codes(response) == {"data.other_complaints": ["E00001"]}

    @pytest.mark.parametrize(
        ("change", "message"),
        [
            ({"other_complaints_pending": True}, "'other_complaints' is a required property"),
            (
                {"other_complaints_pending": True, "other_complaints": [{"court": "JMFC-II"}]},
                "other_complaints[0]: 'case_number' is a required property",
            ),
        ],
    )
    def test_a_pending_complaint_needs_its_court_and_case_number_to_be_filed(
        self, client, draft, change, message
    ):
        response = put_section(client, draft, "jurisdiction_limitation", {**JURISDICTION, **change})

        assert response.status_code == 200, response.json()
        assert message in validation_messages(client, draft, "details.jurisdiction_limitation")

    def test_condonation_reason_required_when_filed_past_the_limitation_period(self, client, draft):
        serve_notice(client, draft)
        # A day past one month after the cause of action (2024-02-21).
        data = {**JURISDICTION, "complaint_filing_date": "2024-03-22"}

        response = put_section(client, draft, "jurisdiction_limitation", data)

        # Saved, but not ready to file without the reason.
        assert response.status_code == 200
        messages = validation_messages(client, draft, "details.jurisdiction_limitation")
        assert any("condonation_reason" in message for message in messages)

        data["condonation_reason"] = "The complainant was hospitalised."
        assert put_section(client, draft, "jurisdiction_limitation", data).status_code == 200
        assert validation_messages(client, draft, "details.jurisdiction_limitation") == []

    @pytest.mark.parametrize("reason", [" ", "\t\n"])
    def test_a_blank_condonation_reason_does_not_excuse_a_late_filing(self, client, draft, reason):
        data = {**JURISDICTION, "complaint_filing_date": "2024-03-22", "condonation_reason": reason}

        response = put_section(client, draft, "jurisdiction_limitation", data)

        assert response.status_code == 400
        assert error_codes(response) == {"data.condonation_reason": ["E00004"]}
        assert Case.objects.count() == 0

    def test_complaint_cannot_be_filed_before_the_cause_of_action(self, client, draft):
        serve_notice(client, draft)
        data = {**JURISDICTION, "complaint_filing_date": "2024-02-20"}

        response = put_section(client, draft, "jurisdiction_limitation", data)

        assert response.status_code == 400
        assert error_codes(response) == {"data.complaint_filing_date": ["E00001"]}
        assert ChequeBounceCase.objects.get(case_id=draft).jurisdiction_limitation == {}

    def test_the_cause_of_action_is_set_from_the_notice(self, client, draft):
        serve_notice(client, draft)
        # Whatever the filer sends for it is replaced (PRD JUR-9: auto, uneditable).
        data = {**JURISDICTION, "cause_of_action_date": "2030-01-01"}

        response = put_section(client, draft, "jurisdiction_limitation", data)

        assert response.status_code == 200
        assert response.json()["data"] == {**JURISDICTION, "cause_of_action_date": "2024-02-21"}

    def test_the_cause_of_action_follows_the_notice(self, client, draft):
        put_section(client, draft, "jurisdiction_limitation", JURISDICTION)
        info = {**DEMAND_NOTICE_INFO, "delivery_date": "2024-02-05"}
        notice = item_url(
            "case-evidence-detail",
            add_evidence(client, draft, "LEGAL_DEMAND_NOTICE", info).json()["case_evidence_id"],
        )

        def cause_of_action():
            section = ChequeBounceCase.objects.get(case_id=draft).jurisdiction_limitation
            return section.get("cause_of_action_date")

        assert cause_of_action() == "2024-02-21"
        info["delivery_date"] = "2024-02-09"
        client.patch(notice, {"evidence_info": info}, format="json")
        assert cause_of_action() == "2024-02-25"
        # Returned undelivered: served on its return date.
        del info["delivery_date"]
        info.update(is_delivered=False, return_date="2024-02-07", non_delivery_reason="REFUSED")
        client.patch(notice, {"evidence_info": info}, format="json")
        assert cause_of_action() == "2024-02-23"
        client.delete(notice)
        assert cause_of_action() is None

    def test_a_section_not_yet_saved_gets_no_cause_of_action(self, client, draft):
        serve_notice(client, draft)

        assert ChequeBounceCase.objects.get(case_id=draft).jurisdiction_limitation == {}

    @pytest.mark.parametrize(
        "complaint_filing_date",
        [
            "2024-02-21",  # the same day
            "2024-03-21",  # one month after, though only 29 days in February
        ],
    )
    def test_condonation_reason_not_needed_within_the_limitation_period(
        self, client, draft, complaint_filing_date
    ):
        serve_notice(client, draft)
        data = {**JURISDICTION, "complaint_filing_date": complaint_filing_date}

        assert put_section(client, draft, "jurisdiction_limitation", data).status_code == 200
        assert validation_messages(client, draft, "details.jurisdiction_limitation") == []

    @pytest.mark.parametrize("adr_preference", ["YES", "NO", "MAYBE"])
    def test_adr_other_prayer_round_trip(self, client, draft, adr_preference):
        data = {
            "adr_preference": adr_preference,
            "other_details": "<p>The accused has other cheques pending.</p>",
            "interim_relief": "<p>Interim compensation under Section 143A.</p>",
            "final_relief": "<p>Take cognizance of the offence under Section 138.</p>",
        }

        assert put_section(client, draft, "adr_other_prayer", data).status_code == 200
        details = client.get(reverse("case-details", args=[draft])).json()
        assert details["adr_other_prayer"] == data

    def test_an_empty_input_is_saved_as_not_given(self, client, draft):
        """A form sends a field left empty as ``""``; any type of value, nested too."""
        data = {
            "cheque_deposited_by_payee": "",
            "payee_ifsc_code": "",
            "payee_bank_name": "",
            "other_complaints": [{"court": "", "case_number": "CC/1/2024"}],
            "complaint_filing_date": "",
        }

        response = put_section(client, draft, "jurisdiction_limitation", data)

        assert response.status_code == 200, response.json()
        saved = {"other_complaints": [{"case_number": "CC/1/2024"}]}
        assert response.json()["data"] == saved
        details = client.get(reverse("case-details", args=[draft])).json()
        assert details["jurisdiction_limitation"] == saved
        messages = validation_messages(client, draft, "details.jurisdiction_limitation")
        assert any("'complaint_filing_date' is a required property" in m for m in messages)

    def test_an_empty_condonation_reason_is_asked_for_by_validate(self, client, draft):
        serve_notice(client, draft)
        data = {**JURISDICTION, "complaint_filing_date": "2024-03-22", "condonation_reason": ""}

        assert put_section(client, draft, "jurisdiction_limitation", data).status_code == 200
        assert validation_messages(client, draft, "details.jurisdiction_limitation")

    @pytest.mark.parametrize(
        ("section", "data", "field"),
        [
            ("adr_other_prayer", {"final_relief": "<p>Pay</p>", "final_releif": ""}, "data"),
            (
                "jurisdiction_limitation",
                {"other_complaints": [{"case_number": "CC/1/2024", "cort": ""}]},
                "data.other_complaints[0]",
            ),
        ],
    )
    def test_an_empty_unknown_key_is_still_refused(self, client, draft, section, data, field):
        """Only a key the schema knows is read as not given; a typo is still a 400."""
        response = put_section(client, draft, section, data)

        assert response.status_code == 400
        assert error_codes(response) == {field: ["E00001"]}

    def test_one_section_reads_as_saved(self, client, draft):
        put_section(client, draft, "jurisdiction_limitation", JURISDICTION)

        response = client.get(
            reverse("case-details-section", args=[draft, "jurisdiction_limitation"])
        )

        assert response.status_code == 200
        assert response.json()["section"] == "jurisdiction_limitation"
        assert response.json()["data"] == JURISDICTION

    def test_a_section_not_yet_saved_reads_empty(self, client, draft):
        put_section(client, draft, "jurisdiction_limitation", JURISDICTION)

        response = client.get(reverse("case-details-section", args=[draft, "adr_other_prayer"]))

        assert response.json()["data"] == {}

    def test_an_unknown_section_is_400(self, client, draft):
        put_section(client, draft, "jurisdiction_limitation", JURISDICTION)

        response = client.get(reverse("case-details-section", args=[draft, "nonsense"]))

        assert error_codes(response) == {"section": ["E07002"]}

    def test_another_users_section_is_not_found(self, client, client_for, other_user, draft):
        put_section(client, draft, "jurisdiction_limitation", JURISDICTION)

        url = reverse("case-details-section", args=[draft, "jurisdiction_limitation"])
        assert client_for(other_user).get(url).status_code == 404

    def test_details_of_a_draft_with_no_case_yet_are_not_found(self, client, draft):
        assert client.get(reverse("case-details", args=[draft])).status_code == 404

    def test_case_without_a_detail_row_reads_empty_and_saves(self, client, user):
        # Created outside the API (admin, shell), so no detail row exists.
        case = Case.objects.create(case_type=CaseType.CHEQUE_BOUNCE, created_by=user)

        details = client.get(reverse("case-details", args=[case.pk])).json()
        details.pop("meta")
        assert details == {"jurisdiction_limitation": {}, "adr_other_prayer": {}}

        assert (
            put_section(client, case.pk, "jurisdiction_limitation", JURISDICTION).status_code == 200
        )
        details = client.get(reverse("case-details", args=[case.pk])).json()
        assert details["jurisdiction_limitation"] == JURISDICTION


class TestEvidence:
    def test_several_types_are_listed_together_in_order(self, client, draft):
        add_cheque(client, draft)
        add_evidence(client, draft, "RETURN_MEMO", RETURN_MEMO_INFO)
        add_evidence(client, draft, "LEGAL_DEMAND_NOTICE", DEMAND_NOTICE_INFO)

        response = client.get(
            reverse("case-evidence-list", args=[draft]), {"evidence_type": "CHEQUE,RETURN_MEMO"}
        )

        rows = response.json()["results"]
        assert [(row["evidence_type"], row["ordinal"]) for row in rows] == [
            ("CHEQUE", 1),
            ("RETURN_MEMO", 1),
        ]
        assert rows[1]["evidence_info"] == RETURN_MEMO_INFO

    def test_evidence_round_trip(self, client, draft):
        first = add_cheque(client, draft)
        second = add_cheque(client, draft)

        assert first.status_code == second.status_code == 201
        assert [first.json()["ordinal"], second.json()["ordinal"]] == [1, 2]

        evidence_id = first.json()["case_evidence_id"]
        detail = item_url("case-evidence-detail", evidence_id)
        changed = {**CHEQUE_INFO, "amount": 75000}
        patched = client.patch(detail, {"evidence_info": changed}, format="json")
        assert patched.status_code == 200
        assert patched.json()["evidence_info"]["amount"] == 75000

        assert client.delete(detail).status_code == 204
        listed = client.get(
            reverse("case-evidence-list", args=[draft]), {"evidence_type": "CHEQUE"}
        )
        assert [item["ordinal"] for item in listed.json()["results"]] == [2]

    def test_an_empty_input_is_saved_as_not_given(self, client, draft):
        """``""`` for a date, a number, a pattern or a choice is a value left out, not a 400."""
        blank = dict.fromkeys(("cheque_date", "amount", "cheque_number", "ifsc_code"), "")
        response = client.post(
            reverse("case-evidence-list", args=[draft]),
            {
                "evidence_type": "CHEQUE",
                "evidence_info": {**blank, "bank_name": "SBI"},
                "case_document_id": "",
            },
            format="json",
        )

        assert response.status_code == 201, response.json()
        assert response.json()["evidence_info"] == {"bank_name": "SBI"}
        assert response.json()["case_document_id"] is None

        patched = client.patch(
            item_url("case-evidence-detail", response.json()["case_evidence_id"]),
            {"evidence_info": {"bank_name": "", "bank_branch": "Kochi"}},
            format="json",
        )

        assert patched.status_code == 200, patched.json()
        assert patched.json()["evidence_info"] == {"bank_branch": "Kochi"}

    def test_an_empty_unknown_key_is_still_refused(self, client, draft):
        response = client.post(
            reverse("case-evidence-list", args=[draft]),
            {"evidence_type": "CHEQUE", "evidence_info": {"bank_name": "SBI", "bank_nmae": ""}},
            format="json",
        )

        assert response.status_code == 400
        assert error_codes(response) == {"evidence_info": ["E00001"]}

    @pytest.mark.parametrize(
        "evidence_info",
        [
            {**CHEQUE_INFO, "amount": -1},
            {**CHEQUE_INFO, "cheque_date": "15/01/2024"},
            {**CHEQUE_INFO, "cheque_number": "1234567"},
            {**CHEQUE_INFO, "ifsc_code": "SBIN1234"},
            {**CHEQUE_INFO, "bank_name": "   "},
            {**CHEQUE_INFO, "bank_account_number": "1234"},
            {**CHEQUE_INFO, "bank_account_number": "3001-2345-678"},
            {**CHEQUE_INFO, "drawee_bank": "SBI"},  # unknown key
        ],
    )
    def test_invalid_evidence_info_is_400_and_creates_nothing(self, client, draft, evidence_info):
        response = client.post(
            reverse("case-evidence-list", args=[draft]),
            {"evidence_type": "CHEQUE", "evidence_info": evidence_info},
            format="json",
        )

        assert response.status_code == 400
        assert error_roots(response) == {"evidence_info"}
        assert Case.objects.count() == 0

    def test_a_partly_filled_cheque_is_saved_and_validate_reports_the_rest(self, client, draft):
        response = client.post(
            reverse("case-evidence-list", args=[draft]),
            {"evidence_type": "CHEQUE", "evidence_info": {"cheque_number": "123456"}},
            format="json",
        )

        assert response.status_code == 201, response.json()
        assert response.json()["evidence_info"] == {"cheque_number": "123456"}
        messages = validation_messages(client, draft, "evidence.CHEQUE")
        for key in (
            "cheque_date",
            "amount",
            "ifsc_code",
            "bank_name",
            "bank_branch",
            "bank_account_number",
        ):
            assert f"Cheque #1: '{key}' is a required property" in messages

    def test_a_demand_notice_of_another_nature_needs_it_described(self, client, draft):
        notice = {**DEMAND_NOTICE_INFO, "nature_of_debt": "OTHER_LIABILITY"}
        response = client.post(
            reverse("case-evidence-list", args=[draft]),
            {"evidence_type": "LEGAL_DEMAND_NOTICE", "evidence_info": notice},
            format="json",
        )
        assert response.status_code == 201, response.json()
        url = item_url("case-evidence-detail", response.json()["case_evidence_id"])
        message = "Legal demand notice #1: 'nature_of_debt_other' is a required property"
        assert message in validation_messages(client, draft, "evidence.LEGAL_DEMAND_NOTICE")

        described = {"evidence_info": {**notice, "nature_of_debt_other": "Rent arrears"}}
        assert client.patch(url, described, format="json").status_code == 200

        assert message not in validation_messages(client, draft, "evidence.LEGAL_DEMAND_NOTICE")

    def test_a_description_with_another_listed_nature_is_cleared(self, client, draft):
        response = client.post(
            reverse("case-evidence-list", args=[draft]),
            {
                "evidence_type": "LEGAL_DEMAND_NOTICE",
                "evidence_info": {**DEMAND_NOTICE_INFO, "nature_of_debt_other": "Rent arrears"},
            },
            format="json",
        )

        assert response.status_code == 201, response.json()
        assert response.json()["evidence_info"] == DEMAND_NOTICE_INFO

    def test_changing_an_answer_clears_what_it_rules_out(self, client, draft):
        response = add_evidence(client, draft, "LEGAL_DEMAND_NOTICE", DEMAND_NOTICE_INFO)
        url = item_url("case-evidence-detail", response.json()["case_evidence_id"])
        returned = {
            "is_delivered": False,
            "return_date": "2024-02-07",
            "non_delivery_reason": "REFUSED",
        }
        # The delivery date is still sent, and is even before the dispatch date.
        info = {**DEMAND_NOTICE_INFO, **returned, "delivery_date": "2024-01-01"}

        response = client.patch(url, {"evidence_info": info}, format="json")

        del info["delivery_date"]
        assert response.status_code == 200, response.json()
        assert response.json()["evidence_info"] == info

    def test_a_blank_nature_of_debt_description_is_400(self, client, draft):
        notice = {**DEMAND_NOTICE_INFO, "nature_of_debt": "OTHER_LIABILITY"}
        response = client.post(
            reverse("case-evidence-list", args=[draft]),
            {
                "evidence_type": "LEGAL_DEMAND_NOTICE",
                "evidence_info": {**notice, "nature_of_debt_other": "   "},
            },
            format="json",
        )

        assert response.status_code == 400

    def test_evidence_info_can_be_saved_empty(self, client, draft):
        response = client.post(
            reverse("case-evidence-list", args=[draft]),
            {"evidence_type": "RETURN_MEMO", "evidence_info": {}},
            format="json",
        )

        assert response.status_code == 201, response.json()

    def test_the_bank_account_number_is_optional(self, client, draft):
        info = {key: value for key, value in CHEQUE_INFO.items() if key != "bank_account_number"}

        response = client.post(
            reverse("case-evidence-list", args=[draft]),
            {"evidence_type": "CHEQUE", "evidence_info": info},
            format="json",
        )

        assert response.status_code == 201, response.json()

    def test_invalid_value_error_names_its_field(self, client, draft):
        response = client.post(
            reverse("case-evidence-list", args=[draft]),
            {"evidence_type": "CHEQUE", "evidence_info": {**CHEQUE_INFO, "cheque_number": "12"}},
            format="json",
        )

        assert response.status_code == 400
        assert response.json()["errors"] == [
            {
                "code": "E00001",
                "message": "'12' does not match '^[0-9]{6}$'",
                "field": "evidence_info.cheque_number",
            }
        ]

    @pytest.mark.parametrize(
        ("evidence_type", "evidence_info"),
        [("RETURN_MEMO", RETURN_MEMO_INFO), ("LEGAL_DEMAND_NOTICE", DEMAND_NOTICE_INFO)],
    )
    def test_return_memo_and_demand_notice_are_accepted(
        self, client, draft, evidence_type, evidence_info
    ):
        response = client.post(
            reverse("case-evidence-list", args=[draft]),
            {"evidence_type": evidence_type, "evidence_info": evidence_info},
            format="json",
        )

        assert response.status_code == 201
        assert response.json()["evidence_info"] == evidence_info

    @pytest.mark.parametrize(
        "evidence_info",
        [
            {**DEMAND_NOTICE_INFO, "is_delivered": "yes"},
            {**DEMAND_NOTICE_INFO, "mode_of_service": " "},
            # Labels, not codes.
            {**DEMAND_NOTICE_INFO, "mode_of_service": "Registered post (RPAD)"},
            {**DEMAND_NOTICE_INFO, "nature_of_debt": "Loan"},
            {**DEMAND_NOTICE_INFO, "payment_status": "No payment"},
            {**DEMAND_NOTICE_INFO, "payment_status": "PART_PAYMENT", "part_payment_amount": 0},
        ],
    )
    def test_invalid_demand_notice_is_400(self, client, draft, evidence_info):
        response = client.post(
            reverse("case-evidence-list", args=[draft]),
            {"evidence_type": "LEGAL_DEMAND_NOTICE", "evidence_info": evidence_info},
            format="json",
        )

        assert response.status_code == 400
        assert error_roots(response) == {"evidence_info"}

    def test_undelivered_demand_notice_needs_return_date_and_reason_not_delivery_date(
        self, client, draft
    ):
        info = {k: v for k, v in DEMAND_NOTICE_INFO.items() if k != "delivery_date"}
        undelivered = {**info, "is_delivered": False}

        def post(evidence_info):
            return client.post(
                reverse("case-evidence-list", args=[draft]),
                {"evidence_type": "LEGAL_DEMAND_NOTICE", "evidence_info": evidence_info},
                format="json",
            )

        missing = post(undelivered)

        # Saved; validate reports one error per missing key.
        assert missing.status_code == 201, missing.json()
        messages = validation_messages(client, draft, "evidence.LEGAL_DEMAND_NOTICE")
        assert "Legal demand notice #1: 'return_date' is a required property" in messages
        assert "Legal demand notice #1: 'non_delivery_reason' is a required property" in messages
        assert not any("delivery_date" in message for message in messages)

        evidence_id = missing.json()["case_evidence_id"]
        completed = {**undelivered, "return_date": "2024-02-10", "non_delivery_reason": "UNCLAIMED"}
        response = client.patch(
            item_url("case-evidence-detail", evidence_id),
            {"evidence_info": completed},
            format="json",
        )
        assert response.status_code == 200
        assert validation_messages(client, draft, "evidence.LEGAL_DEMAND_NOTICE") == []

    @pytest.mark.parametrize(
        ("evidence_info", "message"),
        [
            (
                {k: v for k, v in DEMAND_NOTICE_INFO.items() if k != "delivery_date"},
                "'delivery_date' is a required property",
            ),
            (
                {**DEMAND_NOTICE_INFO, "payment_status": "PART_PAYMENT"},
                "'part_payment_amount' is a required property",
            ),
        ],
    )
    def test_conditional_demand_notice_values_are_asked_for_by_validate(
        self, client, draft, evidence_info, message
    ):
        response = client.post(
            reverse("case-evidence-list", args=[draft]),
            {"evidence_type": "LEGAL_DEMAND_NOTICE", "evidence_info": evidence_info},
            format="json",
        )

        assert response.status_code == 201, response.json()
        messages = validation_messages(client, draft, "evidence.LEGAL_DEMAND_NOTICE")
        assert f"Legal demand notice #1: {message}" in messages

    def test_payment_status_outside_the_list_is_an_invalid_choice(self, client, draft):
        response = client.post(
            reverse("case-evidence-list", args=[draft]),
            {
                "evidence_type": "LEGAL_DEMAND_NOTICE",
                "evidence_info": {**DEMAND_NOTICE_INFO, "payment_status": "No payment"},
            },
            format="json",
        )

        assert error_codes(response) == {"evidence_info.payment_status": ["E00005"]}

    def test_non_delivery_reason_outside_the_list_is_an_invalid_choice(self, client, draft):
        info = {k: v for k, v in DEMAND_NOTICE_INFO.items() if k != "delivery_date"}
        response = client.post(
            reverse("case-evidence-list", args=[draft]),
            {
                "evidence_type": "LEGAL_DEMAND_NOTICE",
                "evidence_info": {
                    **info,
                    "is_delivered": False,
                    "return_date": "2024-02-10",
                    "non_delivery_reason": "Left without instructions",
                },
            },
            format="json",
        )

        assert error_codes(response) == {"evidence_info.non_delivery_reason": ["E00005"]}

    @pytest.mark.parametrize(
        ("change", "field"),
        [
            ({"delivery_date": "2024-01-31"}, "delivery_date"),
            (
                {
                    "is_delivered": False,
                    "delivery_date": None,
                    "return_date": "2024-01-31",
                    "non_delivery_reason": "UNCLAIMED",
                },
                "return_date",
            ),
        ],
    )
    def test_a_notice_delivered_or_returned_before_dispatch_is_refused(
        self, client, draft, change, field
    ):
        info = {k: v for k, v in {**DEMAND_NOTICE_INFO, **change}.items() if v is not None}

        response = add_evidence(client, draft, "LEGAL_DEMAND_NOTICE", info)

        assert response.status_code == 400
        assert error_codes(response) == {f"evidence_info.{field}": ["E00001"]}

    def test_a_notice_delivered_on_the_dispatch_date_is_saved(self, client, draft):
        info = {**DEMAND_NOTICE_INFO, "delivery_date": DEMAND_NOTICE_INFO["dispatch_date"]}

        assert add_evidence(client, draft, "LEGAL_DEMAND_NOTICE", info).status_code == 201

    def test_a_partly_filled_notice_with_one_date_is_saved(self, client, draft):
        # The rule needs both dates; one alone is a draft.
        info = {"delivery_date": "2024-01-31"}

        assert add_evidence(client, draft, "LEGAL_DEMAND_NOTICE", info).status_code == 201

    def test_a_return_before_presentation_is_refused(self, client, draft):
        info = {**RETURN_MEMO_INFO, "return_date": "2024-01-17"}

        response = add_evidence(client, draft, "RETURN_MEMO", info)

        assert response.status_code == 400
        assert error_codes(response) == {"evidence_info.return_date": ["E00001"]}

    def test_a_return_on_the_presentation_date_is_saved(self, client, draft):
        info = {**RETURN_MEMO_INFO, "return_date": RETURN_MEMO_INFO["presentation_date"]}

        assert add_evidence(client, draft, "RETURN_MEMO", info).status_code == 201

    def test_a_patch_moving_the_return_before_presentation_is_refused(self, client, draft):
        evidence_id = add_evidence(client, draft, "RETURN_MEMO", RETURN_MEMO_INFO).json()[
            "case_evidence_id"
        ]

        response = client.patch(
            item_url("case-evidence-detail", evidence_id),
            {"evidence_info": {**RETURN_MEMO_INFO, "return_date": "2024-01-01"}},
            format="json",
        )

        assert error_codes(response) == {"evidence_info.return_date": ["E00001"]}

    def test_part_payment_is_stored_with_its_amount(self, client, draft):
        info = {
            **DEMAND_NOTICE_INFO,
            "payment_status": "PART_PAYMENT",
            "part_payment_amount": 10000,
        }

        response = client.post(
            reverse("case-evidence-list", args=[draft]),
            {"evidence_type": "LEGAL_DEMAND_NOTICE", "evidence_info": info},
            format="json",
        )

        assert response.status_code == 201
        assert response.json()["evidence_info"] == info

    def test_invalid_patch_is_400(self, client, draft):
        evidence_id = add_cheque(client, draft).json()["case_evidence_id"]

        response = client.patch(
            item_url("case-evidence-detail", evidence_id),
            {"evidence_info": {"cheque_number": "1"}},
            format="json",
        )

        assert response.status_code == 400

    def test_links_a_document_of_the_same_case(self, client, draft, pdf):
        document_id = upload(client, draft, pdf).json()["case_document_id"]

        response = add_cheque(client, draft, case_document_id=document_id)

        assert response.status_code == 201
        assert response.json()["case_document_id"] == document_id

    def test_rejects_a_document_of_another_case(self, client, user, draft, pdf):
        other = Case.objects.create(case_type=CaseType.CHEQUE_BOUNCE, created_by=user)
        document_id = upload(client, other.pk, pdf).json()["case_document_id"]

        response = add_cheque(client, draft, case_document_id=document_id)

        assert response.status_code == 400
        assert error_codes(response) == {"case_document_id": ["E07003"]}

    def test_other_users_cannot_reach_evidence(self, client, client_for, other_user, draft):
        evidence_id = add_cheque(client, draft).json()["case_evidence_id"]
        outsider = client_for(other_user)
        detail = item_url("case-evidence-detail", evidence_id)

        assert outsider.get(reverse("case-evidence-list", args=[draft])).status_code == 404
        assert (
            outsider.patch(detail, {"evidence_info": CHEQUE_INFO}, format="json").status_code == 404
        )
        assert outsider.delete(detail).status_code == 404
