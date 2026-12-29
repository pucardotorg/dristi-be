"""The case filing access table and its rules (spec 0021 §13, spec 0040 #4, #10).

The Court column is built with ``organizations`` court factories: this app
never imports the court modules that sit above it.

The matrix reads every row of §13.2 as each column, in the stages the access
rules turn on: a draft, a case under scrutiny at its establishment, and a
registered case in its courtroom. A column that may act passes the access
check; one that reads the case is refused ``403 E07053``; anyone else gets
``404 E00105``. The rule tests next to it cover what the table states in words.
"""

import itertools
from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.conf import settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.exceptions import NotFound
from rest_framework.test import APIClient

from apps.api.errors import BusinessError
from apps.cases import access, selectors
from apps.cases.models import (
    Case,
    CaseContact,
    CaseParticipant,
    CaseStatus,
    CaseType,
    ContactType,
    ParticipantRole,
    PoaMandate,
    Representation,
)
from apps.cases.services import services
from apps.cases.services.case_types import get_config
from apps.organizations import services as court_services
from apps.organizations.tests import court_actions as actions
from apps.organizations.tests.court_factories import (
    assign,
    make_courtroom,
    make_employee,
    make_establishment,
    make_role,
)
from apps.organizations.tests.court_factories import make_user as make_staff
from apps.parties.models import Person
from apps.users.models import (
    AdvocateProfile,
    ApprovalStatus,
    ClerkProfile,
    RegistrationStatus,
    Role,
    User,
)

from .conftest import error_codes

pytestmark = pytest.mark.django_db

NOT_FOUND = (404, "E00105")
NOT_ON_FILING_SIDE = (403, "E07053")
MAY_NOT_FILE = (403, "E07052")

DRAFT, SCRUTINY, REGISTERED = "draft", "under scrutiny", "registered"
STAGES = (DRAFT, SCRUTINY, REGISTERED)


def client_for(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def result(response):
    """Return ``(status, first error code)``, or ``(status, None)`` for a success."""
    if response.status_code < 400 or not response.content:
        return response.status_code, None
    if response.get("Content-Type", "").startswith("application/json"):
        body = response.json()
        if "errors" in body:
            return response.status_code, next(iter(error_codes(response).values()))[0]
    return response.status_code, None


# The case and its people


_numbers = itertools.count(1)


def make_user(name="User"):
    """Return a registered account with no role yet, past every API gate."""
    return User.objects.create_user(
        mobile_number=f"+91930000{next(_numbers):04d}",
        name=name,
        registration_status=RegistrationStatus.COMPLETE,
        terms_version_accepted=settings.CURRENT_TERMS_VERSION,
    )


def court_staff(at, *held, name="Staff"):
    """Return an employee allowed ``held`` actions at ``at`` (the Court column, 0040 #10)."""
    user = make_staff(name=name, terms_version_accepted=settings.CURRENT_TERMS_VERSION)
    if held:
        assign(user, at, make_role(f"ACCESS_ROLE_{next(_numbers)}", list(held)))
    return user


def _litigant(name):
    user = make_user(name=name)
    user.role = Role.LITIGANT
    user.save(update_fields=["role"])
    return user


def _advocate(name):
    user = make_user(name=name)
    user.role = Role.ADVOCATE
    user.save(update_fields=["role"])
    profile = AdvocateProfile.objects.create(
        user=user,
        name=name,
        bar_registration_id=f"KER/{user.pk.hex[:8]}",
        approval_status=ApprovalStatus.ACCEPTED,
    )
    return user, profile


def _clerk():
    user = make_user(name="Clerk")
    user.role = Role.CLERK
    user.save(update_fields=["role"])
    ClerkProfile.objects.create(
        user=user,
        name="Clerk",
        clerk_registration_number=f"CLK/{user.pk.hex[:8]}",
        approval_status=ApprovalStatus.ACCEPTED,
    )
    return user


def add_party(case, role, name, user=None, ordinal=None):
    """Put a party on ``case`` directly, its person linked to ``user``."""
    if ordinal is None:
        ordinal = CaseParticipant.objects.filter(case=case, role=role).count() + 1
    return CaseParticipant.objects.create(
        case=case,
        person=Person.objects.create(name=name, user=user),
        role=role,
        ordinal=ordinal,
        name_at_filing=name,
        resides_within_jurisdiction=True if role == ParticipantRole.ACCUSED else None,
    )


def represent(participant, profile):
    return Representation.objects.create(
        case=participant.case, advocate=profile, case_participant=participant
    )


def mandate(holder, party):
    return PoaMandate.objects.create(
        case=holder.case, poa_participant=holder, represented_participant=party
    )


def make_case(filer):
    """A cheque bounce draft with its details row, as the first save creates it."""
    case = Case.objects.create(case_type=CaseType.CHEQUE_BOUNCE, created_by=filer, updated_by=filer)
    get_config(case.case_type).get_detail_model().objects.create(
        case=case, created_by=filer, updated_by=filer
    )
    return case


def bring_to(world, stage):
    """Put the case in ``stage``, as filing, scrutiny and registration would."""
    if stage == DRAFT:
        return
    fields = {
        "establishment_id": world.establishment.pk,
        "filed_at": timezone.now(),
        "status": CaseStatus.UNDER_SCRUTINY,
    }
    if stage == REGISTERED:
        fields.update(status=CaseStatus.REGISTERED, court_id=world.courtroom.pk)
    Case.objects.filter(pk=world.case.pk).update(**fields)
    world.case.refresh_from_db()


@pytest.fixture
def world():
    establishment = make_establishment("EST_ACCESS", name="Establishment")
    courtroom = make_courtroom("EST_ACCESS_CR1", establishment, name="Courtroom 1")
    other_establishment = make_establishment("EST_ELSEWHERE", name="Elsewhere")
    filer = _litigant("Filer")
    case = make_case(filer)
    complainant = add_party(case, ParticipantRole.COMPLAINANT, "Ravi", user=filer)
    accused = add_party(case, ParticipantRole.ACCUSED, "Suresh")
    return SimpleNamespace(
        case=case,
        filer=filer,
        complainant=complainant,
        accused=accused,
        establishment=establishment,
        courtroom=courtroom,
        other_establishment=other_establishment,
    )


# Columns (spec 0040 #5.2): who the caller is to the case.


def complainants_advocate(world):
    user, profile = _advocate("Meera")
    represent(world.complainant, profile)
    return user


def accused_side(world):
    user = _litigant("Suresh")
    Person.objects.filter(pk=world.accused.person_id).update(user=user)
    return user


def accused_advocate(world):
    user, profile = _advocate("Kiran")
    represent(world.accused, profile)
    return user


def court_reader(world):
    """A Scrutiny officer at the case's establishment: reads it until registered."""
    return court_staff(world.establishment, *actions.SCRUTINY_STAGE, name="Officer")


def courtroom_staff(world):
    """On the list of the case's courtroom, with no action: reads it once registered."""
    user = court_staff(world.courtroom, name="Bench clerk")
    court_services.assign_courtroom(user, world.courtroom, actor=None)
    return user


def other_court(world):
    """A Scrutiny officer at another establishment: never reads the case (A-5)."""
    return court_staff(world.other_establishment, *actions.SCRUTINY_STAGE, name="Elsewhere")


COLUMNS = {
    "filing_side": lambda world: world.filer,
    "complainants_advocate": complainants_advocate,
    "accused_side": accused_side,
    "accused_advocate": accused_advocate,
    "clerk": lambda world: _clerk(),
    "court": court_reader,
    "courtroom_staff": courtroom_staff,
    "other_court": other_court,
    "outsider": lambda world: _litigant("Outsider"),
}
FILING_SIDE = {"filing_side", "complainants_advocate"}


def reads(column, stage):
    """Whether the column reads the case in ``stage`` (§9.6, §13.3)."""
    if column in FILING_SIDE:
        return True
    if column in ("accused_side", "accused_advocate", "courtroom_staff"):
        return stage == REGISTERED
    if column == "court":
        return stage == SCRUTINY
    return False


def refused(column, stage):
    """What a column off the filing side gets on a filing-side route (0040 A-1, A-2)."""
    return NOT_ON_FILING_SIDE if reads(column, stage) else NOT_FOUND


# The rows of §13.2: (method, route name, url args, body).


def _accused_participant(world):
    return [world.case.pk, world.accused.pk]


READ_ROWS = {
    "case": ("get", "case-detail", None, None),
    "details": ("get", "case-details", None, None),
    "affidavit": ("get", "case-affidavit", None, None),
    "documents": ("get", "case-document-list", None, None),
    "evidence": ("get", "case-evidence-list", None, None),
    "participants": ("get", "case-participant-list", None, None),
    "representations": ("get", "case-representation-list", None, None),
    "poa_mandates": ("get", "case-poa-mandate-list", None, None),
    "fees": ("get", "case-fees", None, None),
    "upfront_processes": ("get", "case-upfront-processes", None, None),
}

# Filing-side routes: edits, filing steps and signing. The body need not be
# valid: the access check comes first (§13.4 CS-8).
FILING_SIDE_ROWS = {
    "edit_affidavit": ("put", "case-affidavit", None, {"affidavit": "Changed."}),
    "edit_details": ("put", "case-details-section", "jurisdiction_limitation", {}),
    "add_evidence": ("post", "case-evidence-list", None, {}),
    "add_accused": ("post", "case-accused-list", None, {}),
    "add_witness": ("post", "case-witness-list", None, {}),
    "add_advocate": ("post", "case-advocate-list", None, {}),
    "add_poa_holder": ("post", "case-poa-holder-list", None, {}),
    "add_document": ("post", "case-document-list", None, {}),
    "edit_party": ("patch", "case-participant-detail", _accused_participant, {}),
    "remove_party": ("delete", "case-participant-detail", _accused_participant, None),
    "upfront_processes": ("put", "case-upfront-processes", None, {}),
    "validate": ("post", "case-validate", None, None),
    "submit_for_signing": ("post", "case-submit-for-signing", None, {}),
    "submit_for_payment": ("post", "case-submit-for-payment", None, None),
    "submit_for_scrutiny": ("post", "case-submit-for-scrutiny", None, None),
    "return_to_draft": ("post", "case-return-to-draft", None, {}),
    "prepare_copy": ("post", "case-complaint-pdf", None, None),
    "open_copy": ("get", "case-complaint-signing", None, None),
    "sign_on_paper": ("post", "case-signing-option-physical", None, None),
    "physical_upload": ("post", "case-physical-upload", None, {}),
    "physical_resend": ("post", "case-physical-sign-resend", None, {}),
    "record_signature": ("post", "case-participant-sign", _accused_participant, {}),
    "delete": ("delete", "case-detail", None, None),
}

# Routes that answer the filing side 404 when there is nothing to show: no
# signing package has been prepared for the case.
NOTHING_TO_SHOW = {"open_copy"}

# Spec 0024 routes served for the filer: the corrections and the timeline.
FILER_READS = ("corrections", "scrutiny-history")


def call(client, world, row):
    method, name, args, body = row
    if callable(args):
        path_args = args(world)
    elif args is None:
        path_args = [world.case.pk]
    else:
        path_args = [world.case.pk, args]
    return getattr(client, method)(reverse(name, args=path_args), body, format="json")


@pytest.mark.parametrize("stage", STAGES)
@pytest.mark.parametrize("column", COLUMNS)
def test_reading_the_filing(world, column, stage):
    user = COLUMNS[column](world)
    bring_to(world, stage)
    client = client_for(user)

    for row_name, row in READ_ROWS.items():
        expected = (200, None) if reads(column, stage) else NOT_FOUND
        assert result(call(client, world, row)) == expected, row_name


@pytest.mark.parametrize("stage", STAGES)
@pytest.mark.parametrize("column", COLUMNS)
def test_acting_for_the_filer(world, column, stage):
    user = COLUMNS[column](world)
    bring_to(world, stage)
    client = client_for(user)

    for row_name, row in FILING_SIDE_ROWS.items():
        got = result(call(client, world, row))
        if column in FILING_SIDE:
            # Past the access check: what follows is the route's own rule.
            assert got != NOT_ON_FILING_SIDE, row_name
            assert got != NOT_FOUND or row_name in NOTHING_TO_SHOW, row_name
        else:
            assert got == refused(column, stage), row_name
    if column not in FILING_SIDE:
        # Nothing a refused caller sent changed the case.
        assert Case.objects.get(pk=world.case.pk).status == world.case.status


@pytest.mark.parametrize("stage", (SCRUTINY, REGISTERED))
@pytest.mark.parametrize("column", COLUMNS)
def test_reading_the_corrections(world, column, stage):
    user = COLUMNS[column](world)
    bring_to(world, stage)
    client = client_for(user)

    for path in FILER_READS:
        got = result(client.get(f"/api/v1/cases/{world.case.pk}/{path}/"))
        if column in FILING_SIDE or (reads(column, stage) and column.startswith("court")):
            assert got[0] == 200, path
        else:
            # Between the filer and the court: the accused side never reads them.
            assert got == refused(column, stage), path


@pytest.mark.parametrize("stage", STAGES)
@pytest.mark.parametrize("column", COLUMNS)
def test_the_list(world, column, stage):
    """``GET cases/`` lists what the caller reads as filing side or party, never as court."""
    user = COLUMNS[column](world)
    bring_to(world, stage)

    response = client_for(user).get(reverse("case-list"))

    listed = [row["case_id"] for row in response.json()["results"]]
    party = column in FILING_SIDE or (
        column in ("accused_side", "accused_advocate") and stage == REGISTERED
    )
    assert listed == ([str(world.case.pk)] if party else [])


@pytest.mark.parametrize(
    "column, expected",
    [
        ("filing_side", (201, None)),
        ("complainants_advocate", (201, None)),
        ("accused_side", (201, None)),
        ("outsider", (201, None)),
        # A clerk files (efiling ROLE-07), and is also a litigant (NAV-10).
        ("clerk", (201, None)),
        ("court", MAY_NOT_FILE),
        ("courtroom_staff", MAY_NOT_FILE),
    ],
)
def test_starting_a_filing(world, column, expected):
    user = COLUMNS[column](world)

    response = client_for(user).post(
        reverse("case-list"), {"case_type": "CHEQUE_BOUNCE"}, format="json"
    )

    assert result(response) == expected


# Rules (spec 0040 #10)


class TestRefusals:
    def test_not_visible_is_404(self, world):
        bring_to(world, REGISTERED)
        outsider = client_for(_litigant("Outsider"))

        assert result(outsider.get(reverse("case-detail", args=[world.case.pk]))) == NOT_FOUND

    def test_visible_without_the_right_is_403(self, world):
        bring_to(world, REGISTERED)
        accused = client_for(accused_side(world))
        url = reverse("case-affidavit", args=[world.case.pk])

        assert accused.get(url).status_code == 200
        assert result(accused.put(url, {"affidavit": "x"}, format="json")) == NOT_ON_FILING_SIDE

    def test_an_action_held_at_another_court_is_404(self, world):
        bring_to(world, SCRUTINY)
        elsewhere = client_for(other_court(world))

        assert result(elsewhere.get(reverse("case-detail", args=[world.case.pk]))) == NOT_FOUND

    def test_a_deleted_case_is_not_found_by_anyone(self, world):
        Case.objects.filter(pk=world.case.pk).update(status=CaseStatus.DELETED)
        filer = client_for(world.filer)

        assert result(filer.get(reverse("case-detail", args=[world.case.pk]))) == NOT_FOUND
        assert result(filer.post(reverse("case-validate", args=[world.case.pk]))) == NOT_FOUND


class TestTheAccessCheckComesBeforeTheBody:
    """§13.4 CS-8: a refused caller learns nothing from a malformed body."""

    def test_an_outsider_with_a_bad_body_is_not_found(self, world):
        outsider = client_for(_litigant("Outsider"))
        evidence = reverse("case-evidence-list", args=[world.case.pk])

        assert result(outsider.post(evidence, {}, format="json")) == NOT_FOUND

    def test_the_filing_side_with_a_bad_body_is_told_what_is_wrong(self, world):
        evidence = reverse("case-evidence-list", args=[world.case.pk])

        assert client_for(world.filer).post(evidence, {}, format="json").status_code == 400

    def test_the_creator_of_a_draft_session_passes(self, world):
        draft = services.start_draft(world.filer, CaseType.CHEQUE_BOUNCE)["draft_session_id"]
        evidence = reverse("case-evidence-list", args=[draft])

        assert client_for(world.filer).post(evidence, {}, format="json").status_code == 400
        other = client_for(_litigant("Other"))
        assert result(other.post(evidence, {}, format="json")) == NOT_FOUND


class TestLiveRelationships:
    """§13.4 CS-1, 0040 A-4: an ended relationship counts for nothing."""

    def test_a_complainant_whose_end_date_has_passed_is_not_found_and_not_listed(self, world):
        user = _litigant("Ravi")
        Person.objects.filter(pk=world.complainant.person_id).update(user=user)
        CaseParticipant.objects.filter(pk=world.complainant.pk).update(
            end_date=timezone.now() - timedelta(minutes=1)
        )
        client = client_for(user)

        assert result(client.get(reverse("case-detail", args=[world.case.pk]))) == NOT_FOUND
        affidavit = reverse("case-affidavit", args=[world.case.pk])
        assert result(client.put(affidavit, {"affidavit": "x"}, format="json")) == NOT_FOUND
        assert client.get(reverse("case-list")).json()["results"] == []

    def test_an_end_date_still_to_come_counts(self, world):
        user = _litigant("Ravi")
        Person.objects.filter(pk=world.complainant.person_id).update(user=user)
        CaseParticipant.objects.filter(pk=world.complainant.pk).update(
            end_date=timezone.now() + timedelta(days=1)
        )

        response = client_for(user).get(reverse("case-detail", args=[world.case.pk]))

        assert response.status_code == 200

    def test_an_advocate_whose_to_date_has_passed_is_not_found_and_not_listed(self, world):
        user = complainants_advocate(world)
        Representation.objects.filter(case=world.case).update(
            to_date=timezone.now() - timedelta(minutes=1)
        )
        client = client_for(user)

        assert result(client.get(reverse("case-detail", args=[world.case.pk]))) == NOT_FOUND
        assert client.get(reverse("case-list")).json()["results"] == []

    def test_an_advocate_of_an_ended_client_is_not_found(self, world):
        user = complainants_advocate(world)
        CaseParticipant.objects.filter(pk=world.complainant.pk).update(
            end_date=timezone.now() - timedelta(minutes=1)
        )

        response = client_for(user).get(reverse("case-detail", args=[world.case.pk]))

        assert result(response) == NOT_FOUND

    def test_an_accused_whose_end_date_has_passed_is_not_found_once_registered(self, world):
        user = accused_side(world)
        bring_to(world, REGISTERED)
        CaseParticipant.objects.filter(pk=world.accused.pk).update(
            end_date=timezone.now() - timedelta(minutes=1)
        )
        client = client_for(user)

        assert result(client.get(reverse("case-detail", args=[world.case.pk]))) == NOT_FOUND
        assert client.get(reverse("case-list")).json()["results"] == []
        assert not selectors.case_ids_visible_to(user).filter(pk=world.case.pk).exists()

    def test_a_number_matched_complainant_whose_end_date_has_passed_is_not_found(self, world):
        user = _litigant("Asha")
        second = add_party(world.case, ParticipantRole.COMPLAINANT, "Asha")
        CaseContact.objects.create(
            case=world.case,
            case_participant=second,
            contact_type=ContactType.MOBILE_NUMBER,
            value=user.mobile_number,
            ordinal=1,
        )
        Person.objects.filter(pk=second.person_id).update(user=None)
        client = client_for(user)
        assert client.get(reverse("case-detail", args=[world.case.pk])).status_code == 200

        CaseParticipant.objects.filter(pk=second.pk).update(
            end_date=timezone.now() - timedelta(minutes=1)
        )

        assert result(client.get(reverse("case-detail", args=[world.case.pk]))) == NOT_FOUND


class TestPoaHolders:
    """§13.4 CS-2, CS-3: a PoA holder is on the side of the parties they act for."""

    def holder(self, world, party):
        user = _litigant("Holder")
        holder = add_party(world.case, ParticipantRole.POA_HOLDER, "Holder", user=user)
        if party is not None:
            mandate(holder, party)
        return user, holder

    def test_a_holder_for_a_complainant_is_on_the_filing_side(self, world):
        user, _ = self.holder(world, world.complainant)
        client = client_for(user)
        affidavit = reverse("case-affidavit", args=[world.case.pk])

        assert client.put(affidavit, {"affidavit": "x"}, format="json").status_code == 200
        assert [row["case_id"] for row in client.get(reverse("case-list")).json()["results"]] == [
            str(world.case.pk)
        ]

    def test_a_holder_for_the_accused_does_not_see_the_draft(self, world):
        user, _ = self.holder(world, world.accused)
        client = client_for(user)
        affidavit = reverse("case-affidavit", args=[world.case.pk])

        assert result(client.get(affidavit)) == NOT_FOUND
        assert result(client.put(affidavit, {"affidavit": "x"}, format="json")) == NOT_FOUND
        assert client.get(reverse("case-list")).json()["results"] == []

    def test_a_holder_for_the_accused_reads_it_once_registered_as_the_accused_side(self, world):
        user, _ = self.holder(world, world.accused)
        bring_to(world, REGISTERED)
        client = client_for(user)
        affidavit = reverse("case-affidavit", args=[world.case.pk])

        assert client.get(affidavit).status_code == 200
        assert result(client.put(affidavit, {"affidavit": "x"}, format="json")) == (
            NOT_ON_FILING_SIDE
        )
        corrections = f"/api/v1/cases/{world.case.pk}/corrections/"
        assert result(client.get(corrections)) == NOT_ON_FILING_SIDE
        [row] = client.get(reverse("case-list")).json()["results"]
        assert (row["my_role"], row["filing_side"]) == ("POA_HOLDER", False)

    def test_a_holder_whose_last_mandate_was_revoked_is_not_found(self, world):
        user, holder = self.holder(world, world.complainant)
        PoaMandate.objects.filter(poa_participant=holder).update(
            is_active=False, revoked_at=timezone.now()
        )
        client = client_for(user)

        assert result(client.get(reverse("case-detail", args=[world.case.pk]))) == NOT_FOUND
        assert client.get(reverse("case-list")).json()["results"] == []

    def test_a_holder_with_no_mandate_is_not_found_even_once_registered(self, world):
        user, _ = self.holder(world, None)
        bring_to(world, REGISTERED)

        response = client_for(user).get(reverse("case-detail", args=[world.case.pk]))

        assert result(response) == NOT_FOUND

    def test_a_mandate_for_an_ended_party_counts_for_nothing(self, world):
        user, _ = self.holder(world, world.complainant)
        CaseParticipant.objects.filter(pk=world.complainant.pk).update(
            end_date=timezone.now() - timedelta(minutes=1)
        )

        response = client_for(user).get(reverse("case-detail", args=[world.case.pk]))

        assert result(response) == NOT_FOUND

    def test_a_holder_matched_by_number_is_on_the_filing_side_while_acting(self, world):
        user = _litigant("Holder by number")
        holder = add_party(world.case, ParticipantRole.POA_HOLDER, "Holder")
        CaseContact.objects.create(
            case=world.case,
            case_participant=holder,
            contact_type=ContactType.MOBILE_NUMBER,
            value=user.mobile_number,
            ordinal=1,
        )
        client = client_for(user)
        affidavit = reverse("case-affidavit", args=[world.case.pk])
        # Acting for no one: not on the case at all.
        assert result(client.get(affidavit)) == NOT_FOUND

        mandate(holder, world.complainant)

        assert client.put(affidavit, {"affidavit": "x"}, format="json").status_code == 200

    def test_the_contact_list_puts_a_holder_on_the_side_they_act_for(self, world):
        _, for_accused = self.holder(world, world.accused)
        add_party(world.case, ParticipantRole.POA_HOLDER, "Nobody's holder")

        contacts = selectors.get_case_contacts(world.case.pk)

        holders = [(c.name, c.side) for c in contacts if c.kind == ParticipantRole.POA_HOLDER]
        assert holders == [("Holder", selectors.ACCUSED_SIDE)]


class TestTheList:
    """§13.4 CS-5: ``GET cases/`` is the parties' part of ``visible_case_ids``."""

    def test_it_lists_exactly_the_parties_part_of_visible_case_ids(self, world):
        bring_to(world, REGISTERED)
        filed_elsewhere = make_case(_litigant("Someone"))
        deleted = make_case(world.filer)
        Case.objects.filter(pk=deleted.pk).update(status=CaseStatus.DELETED)
        for user in (world.filer, accused_side(world), accused_advocate(world)):
            listed = {
                row["case_id"]
                for row in client_for(user).get(reverse("case-list")).json()["results"]
            }
            expected = {str(pk) for pk in access.visible_case_ids(user, courts=False)}
            assert listed == expected == {str(world.case.pk)}
        assert str(filed_elsewhere.pk) not in expected

    def test_the_accused_is_listed_as_accused_and_not_on_the_filing_side(self, world):
        user = accused_side(world)
        bring_to(world, REGISTERED)

        [row] = client_for(user).get(reverse("case-list")).json()["results"]

        assert (row["my_role"], row["filing_side"]) == ("ACCUSED", False)

    def test_the_accused_s_advocate_is_listed_as_advocate(self, world):
        user = accused_advocate(world)
        bring_to(world, REGISTERED)

        [row] = client_for(user).get(reverse("case-list")).json()["results"]

        assert (row["my_role"], row["filing_side"]) == ("ADVOCATE", False)

    def test_a_court_reader_s_list_does_not_have_their_courts_cases(self, world):
        bring_to(world, SCRUTINY)
        reader = court_reader(world)

        assert client_for(reader).get(reverse("case-list")).json()["results"] == []
        # The court part of visible_case_ids still holds the case (0040 #4).
        assert list(access.visible_case_ids(reader)) == [world.case.pk]

    @pytest.mark.parametrize(
        "stage, column, visible",
        [
            (DRAFT, "court", False),
            (SCRUTINY, "court", True),
            (REGISTERED, "court", False),
            (SCRUTINY, "courtroom_staff", False),
            (REGISTERED, "courtroom_staff", True),
            (SCRUTINY, "other_court", False),
        ],
    )
    def test_the_court_part_follows_the_stage(self, world, stage, column, visible):
        user = COLUMNS[column](world)
        bring_to(world, stage)

        assert (world.case.pk in set(access.visible_case_ids(user))) is visible
        assert access.is_court_reader(user, world.case) is visible

    def test_a_registered_case_with_no_courtroom_is_read_by_the_establishment(self, world):
        # is_court_reader falls back to the establishment; so does the court part.
        bring_to(world, REGISTERED)
        Case.objects.filter(pk=world.case.pk).update(court_id=None)
        world.case.refresh_from_db()
        reader = court_reader(world)

        assert access.is_court_reader(reader, world.case)
        assert world.case.pk in set(access.visible_case_ids(reader))


class TestStartingAFiling:
    """§13.4 CS-6: an employee account cannot start a filing; a clerk can."""

    def test_an_employee_account_is_refused(self, world):
        # An employee account has no citizen role (spec 0042).
        employee = make_employee(make_user(name="Employee"))

        response = client_for(employee).post(
            reverse("case-list"), {"case_type": "CHEQUE_BOUNCE"}, format="json"
        )

        assert result(response) == MAY_NOT_FILE

    def test_who_may_file_is_decided_before_the_body_is_read(self, world):
        employee = make_employee(make_user(name="Employee"))

        response = client_for(employee).post(reverse("case-list"), {}, format="json")

        assert result(response) == MAY_NOT_FILE

    def test_a_draft_session_started_before_the_account_became_an_employee_s_creates_no_case(
        self, world
    ):
        user = make_user(name="Soon an employee")
        draft = services.start_draft(user, CaseType.CHEQUE_BOUNCE)["draft_session_id"]
        make_employee(user)
        affidavit = reverse("case-affidavit", args=[draft])

        response = client_for(user).put(affidavit, {"affidavit": "x"}, format="json")

        assert result(response) == MAY_NOT_FILE
        assert not Case.objects.filter(pk=draft).exists()

    def test_the_service_refuses_too(self, world):
        with pytest.raises(BusinessError) as refused_error:
            services.start_draft(make_employee(make_user(name="Employee")), CaseType.CHEQUE_BOUNCE)

        assert refused_error.value.error.code == "E07052"


class TestSigning:
    """The e-sign authorizer follows the same reading rule (0040 A-1)."""

    def test_an_accused_before_registration_is_told_the_case_does_not_exist(self, world):
        user = accused_side(world)
        Case.objects.filter(pk=world.case.pk).update(status=CaseStatus.PENDING_SIGN)

        with pytest.raises(NotFound):
            access.can_sign_case_filing(
                user=user, entity_type="CASE_FILING", entity_id=str(world.case.pk), file_id="x"
            )

    def test_the_filing_side_with_no_open_package_is_refused_with_false(self, world):
        Case.objects.filter(pk=world.case.pk).update(status=CaseStatus.PENDING_SIGN)

        allowed = access.can_sign_case_filing(
            user=world.filer, entity_type="CASE_FILING", entity_id=str(world.case.pk), file_id="x"
        )

        assert allowed is False


def test_other_modules_read_who_is_on_a_case_from_access():
    """§13.4 CS-10: one access module; the selectors only re-export it."""
    assert selectors.case_ids_visible_to is access.case_ids_visible_to
    assert selectors.filing_side_case_ids is access.filing_side_case_ids
