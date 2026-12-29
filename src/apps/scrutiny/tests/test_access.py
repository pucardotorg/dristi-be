"""Access matrix for scrutiny and registration (spec 0024 "Access", SC-5; spec 0040 #10).

Each row of the Access table is checked for every profile column and every
court column. The expected cell is worked out from the table's rules below
(``reads_court``, ``reads_filer``, ``STEPS``), so a change to a rule is a
change in one place, as it is in the spec.

Court columns are one action alone, each PRD role, both roles, none, the same
actions at another establishment, another establishment action (Account
approver) and a courtroom's staff with no action.
"""

from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.utils import timezone

from apps.cases.models import CaseParticipant, ParticipantRole, Representation
from apps.dristi_requests import court_actions as requests_actions
from apps.organizations import services as court_services
from apps.organizations.tests.court_factories import make_employee
from apps.scrutiny import court_actions as actions
from apps.scrutiny.enums import FlagTarget
from apps.scrutiny.models import ScrutinyFlag
from apps.scrutiny.services import rounds
from apps.users.models import (
    AdvocateProfile,
    ApprovalStatus,
    ClerkProfile,
    Role,
)

from .factories import (
    CASE_REGISTERER,
    SCRUTINY_OFFICER,
    draft_field,
    make_user,
)
from .test_api import client_for, error_codes, filer_url, registration_url, url

pytestmark = pytest.mark.django_db

NOT_FOUND = (404, "E00105")
# Reads the case but is not on its filing side (spec 0021 §13.4 CS-7, 0040 A-2).
NOT_ON_FILING_SIDE = (403, "E07053")
NOT_EMPLOYEE = (403, "E01016")
ROLE_REQUIRED = (403, "E09008")
ROUND_NOT_OPEN = (409, "E09001")

# The case states the table is read in.
IN_SCRUTINY, IN_CORRECTION, FORWARDED, REGISTERED = (
    "in scrutiny",
    "in correction",
    "forwarded",
    "registered",
)
STATES = (IN_SCRUTINY, IN_CORRECTION, FORWARDED, REGISTERED)


# Columns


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


def _party(case, role):
    return CaseParticipant.objects.get(case=case, role=role, ordinal=1)


def filing_side(world):
    return world.filer


def complainants_advocate(world):
    user, profile = _advocate("Complainant's advocate")
    Representation.objects.create(
        case=world.case,
        advocate=profile,
        case_participant=_party(world.case, ParticipantRole.COMPLAINANT),
    )
    return user


def accused_side(world):
    user = make_user(name="Accused")
    person = _party(world.case, ParticipantRole.ACCUSED).person
    person.user = user
    person.save(update_fields=["user"])
    return user


def accused_advocate(world):
    user, profile = _advocate("Accused's advocate")
    Representation.objects.create(
        case=world.case,
        advocate=profile,
        case_participant=_party(world.case, ParticipantRole.ACCUSED),
    )
    return user


def clerk(world):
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


def superuser(world):
    """Not an employee: gets what a citizen gets (A-10)."""
    user = make_user(name="Superuser")
    user.is_superuser = user.is_staff = True
    user.save(update_fields=["is_superuser", "is_staff"])
    return user


def holding(*duties, elsewhere=False):
    def build(world):
        at = world.other_establishment if elsewhere else world.establishment
        return make_user(*duties, at=at)

    return build


def no_action(world):
    return make_employee(make_user(name="Employee"))


def establishment_action(world):
    """An Account approver: an establishment action that is not this module's."""
    return make_user(requests_actions.APPROVE_REGISTRATION, at=world.establishment)


def courtroom_staff(world):
    """On the list of the courtroom the case is registered in, with no action."""
    user = make_employee(make_user(name="Bench clerk"))
    court_services.assign_courtroom(user, world.courtroom, actor=None)
    return user


PROFILES = {
    "filing_side": filing_side,
    "complainants_advocate": complainants_advocate,
    "accused_side": accused_side,
    "accused_advocate": accused_advocate,
    "clerk": clerk,
    "superuser": superuser,
}
FILING_SIDE = {"filing_side", "complainants_advocate"}

COURT = {
    "flag": holding(actions.FLAG),
    "send_back": holding(actions.SEND_BACK),
    "forward": holding(actions.FORWARD),
    "register": holding(actions.REGISTER),
    "registration_send_back": holding(actions.REGISTRATION_SEND_BACK),
    "scrutiny_officer": holding(SCRUTINY_OFFICER),
    "case_registerer": holding(CASE_REGISTERER),
    "officer_registerer": holding(SCRUTINY_OFFICER, CASE_REGISTERER),
    "no_action": no_action,
    "other_establishment": holding(SCRUTINY_OFFICER, CASE_REGISTERER, elsewhere=True),
    "establishment_action": establishment_action,
    "courtroom_staff": courtroom_staff,
}
COLUMNS = {**PROFILES, **COURT}

# What each court column is allowed at the case's establishment.
HELD = {
    "flag": {actions.FLAG},
    "send_back": {actions.SEND_BACK},
    "forward": {actions.FORWARD},
    "register": {actions.REGISTER},
    "registration_send_back": {actions.REGISTRATION_SEND_BACK},
    "scrutiny_officer": set(SCRUTINY_OFFICER),
    "case_registerer": set(CASE_REGISTERER),
    "officer_registerer": set(actions.ALL),
}


def held(column):
    return HELD.get(column, set())


# The table's rules


def reads_court(column, state):
    """``R`` on the court routes (SC-1): ``is_court_reader``.

    Before registration anyone allowed an establishment action there; once
    registered, the courtroom's staff only (spec 0040 Q-5).
    """
    if column in PROFILES:
        return False
    if state == REGISTERED:
        return column == "courtroom_staff"
    return bool(held(column)) or column == "establishment_action"


def reads_filer(column, state):
    """``R`` on the filer's routes: the filing side, or ``is_court_reader``."""
    return column in FILING_SIDE or reads_court(column, state)


def reads_case(column, state):
    """Whether the column reads the case at all: its court, or a party once registered.

    Such a caller refused a filer's route gets ``403 E07053``, not ``404``
    (spec 0040 A-2).
    """
    accused = column in ("accused_side", "accused_advocate") and state == REGISTERED
    return reads_court(column, state) or accused


def refused_filer(column, state):
    """What a caller off the filing side gets on a filer's route."""
    return NOT_ON_FILING_SIDE if reads_case(column, state) else NOT_FOUND


def needs(*needed):
    return lambda column: set(needed) <= held(column)


def needs_any(*stage):
    return lambda column: bool(set(stage) & held(column))


def stage_split(register):
    """Forward and Register at Scrutiny: ``scrutiny.forward``, then the ``SCR-11`` split."""

    def allowed(column):
        if actions.FORWARD not in held(column):
            return ROLE_REQUIRED
        if (actions.REGISTER in held(column)) != register:
            return (409, "E09007")
        return None

    return allowed


# The world: a case, the people who move it, and the column under test


@pytest.fixture
def world(case, establishment, other_establishment, officer, registerer, filer):
    return SimpleNamespace(
        case=case,
        establishment=establishment,
        other_establishment=other_establishment,
        courtroom=establishment.children.get(),
        officer=officer,
        registerer=registerer,
        filer=filer,
    )


def bring_to(world, state):
    """Move the case to ``state`` as its court would."""
    case, officer = world.case, world.officer
    if state == IN_CORRECTION:
        draft_field(case, officer, "CHQ-3[0]")
        rounds.send_back(case.pk, officer)
    elif state in (FORWARDED, REGISTERED):
        rounds.forward(case.pk, officer)
        if state == REGISTERED:
            rounds.register(case.pk, world.registerer)
    case.refresh_from_db()


def result(response):
    """Return ``(status, first error code)``, or ``(status, None)`` for a success."""
    if response.status_code < 400 or not response.content:
        return response.status_code, None
    body = response.json()
    if "errors" not in body:
        return response.status_code, None
    return response.status_code, next(iter(error_codes(response).values()))[0]


# Lists


@pytest.mark.parametrize("column", COLUMNS)
def test_lists(world, column):
    user = COLUMNS[column](world)
    client = client_for(user)
    for path, stage in (
        ("/api/v1/scrutiny/cases/", actions.SCRUTINY_STAGE),
        ("/api/v1/registration/cases/", actions.REGISTRATION_STAGE),
    ):
        response = client.get(path)
        if column in PROFILES:
            expected = NOT_EMPLOYEE
        elif set(stage) & held(column) or column == "other_establishment":
            expected = (200, None)
        else:
            expected = ROLE_REQUIRED
        assert result(response) == expected, path


def test_a_list_never_shows_another_establishments_case(world):
    user = COURT["other_establishment"](world)
    rows = client_for(user).get("/api/v1/scrutiny/cases/", {"tab": "registry"}).json()
    assert rows["results"] == []


# Reading


@pytest.mark.parametrize("state", STATES)
@pytest.mark.parametrize("column", COLUMNS)
def test_reads(world, column, state):
    user = COLUMNS[column](world)
    bring_to(world, state)
    client = client_for(user)
    case = world.case

    court = (200, None) if reads_court(column, state) else NOT_FOUND
    assert result(client.get(url(case))) == court
    assert result(client.get(url(case, "history"))) == court
    # The registration detail exists only once the latest round is a registration round (Q-15).
    has_registration = state in (FORWARDED, REGISTERED)
    expected = court if has_registration else NOT_FOUND
    assert result(client.get(registration_url(case))) == expected

    filer = (200, None) if reads_filer(column, state) else refused_filer(column, state)
    assert result(client.get(filer_url(case, "corrections"))) == filer
    assert result(client.get(filer_url(case, "scrutiny-history"))) == filer


# Court steps: (state, method, path, body, setup, allowed, success)


def _flag(world):
    return draft_field(world.case, world.officer, "CHQ-3[0]")[0]


def _flag_path(world):
    return url(world.case, "flags", str(_flag(world).pk))


STEPS = {
    "scrutiny start": (
        IN_SCRUTINY,
        "post",
        lambda w: url(w.case, "start"),
        {},
        needs_any(*actions.SCRUTINY_STAGE),
        200,
    ),
    "draft a flag": (
        IN_SCRUTINY,
        "post",
        lambda w: url(w.case, "flags"),
        {"target_type": FlagTarget.FIELD, "target_ref": "CHQ-3[0]", "note": "Check."},
        needs(actions.FLAG),
        201,
    ),
    "edit a flag": (
        IN_SCRUTINY,
        "patch",
        _flag_path,
        {"note": "Check again."},
        needs(actions.FLAG),
        200,
    ),
    "withdraw a flag": (
        IN_SCRUTINY,
        "delete",
        _flag_path,
        None,
        needs(actions.FLAG),
        204,
    ),
    # Past the action, a draft of this round cannot be raised again: E09021.
    "raise a flag again": (
        IN_SCRUTINY,
        "post",
        lambda w: url(w.case, "flags", str(_flag(w).pk), "raise-again"),
        {},
        needs(actions.FLAG),
        (409, "E09021"),
    ),
    "scrutiny send back": (
        IN_SCRUTINY,
        "post",
        lambda w: (_flag(w), url(w.case, "send-back"))[1],
        {},
        needs(actions.SEND_BACK),
        200,
    ),
    "forward": (
        IN_SCRUTINY,
        "post",
        lambda w: url(w.case, "forward"),
        {},
        stage_split(register=False),
        200,
    ),
    "register at scrutiny": (
        IN_SCRUTINY,
        "post",
        lambda w: url(w.case, "register"),
        {},
        stage_split(register=True),
        200,
    ),
    "registration start": (
        FORWARDED,
        "post",
        lambda w: registration_url(w.case, "start"),
        {},
        needs_any(*actions.REGISTRATION_STAGE),
        200,
    ),
    "register": (
        FORWARDED,
        "post",
        lambda w: registration_url(w.case, "register"),
        {},
        needs(actions.REGISTER),
        200,
    ),
    "registration send back": (
        FORWARDED,
        "post",
        lambda w: registration_url(w.case, "send-back"),
        {"comment": "Attach the return memo."},
        needs(actions.REGISTRATION_SEND_BACK),
        200,
    ),
}


def expected_step(step, column):
    state, _method, _path, _body, allowed, success = STEPS[step]
    if not reads_court(column, state):
        return NOT_FOUND
    refusal = allowed(column)
    if refusal is True:
        refusal = None
    elif refusal is False:
        refusal = ROLE_REQUIRED
    if refusal:
        return refusal
    return success if isinstance(success, tuple) else (success, None)


@pytest.mark.parametrize("column", COLUMNS)
@pytest.mark.parametrize("step", STEPS)
def test_court_steps(world, step, column):
    state, method, path, body, _allowed, _success = STEPS[step]
    user = COLUMNS[column](world)
    bring_to(world, state)
    target = path(world)
    response = getattr(client_for(user), method)(target, body, format="json")
    assert result(response) == expected_step(step, column)


@pytest.mark.parametrize("column", COLUMNS)
def test_edit_case_title_is_not_served(world, column):
    """SC-3: removed (spec 0029 #3.3); the route answers 404 to every caller."""
    user = COLUMNS[column](world)
    response = client_for(user).patch(
        url(world.case, "title"), {"complainant": "A", "accused": "B"}, format="json"
    )
    assert response.status_code == 404


@pytest.mark.parametrize("column", COURT)
def test_offers_match_the_steps(world, column):
    """``allowed_actions`` lists exactly the steps the services allow (SC-4)."""
    user = COURT[column](world)
    response = client_for(user).get(url(world.case))
    if not reads_court(column, IN_SCRUTINY):
        assert response.status_code == 404
        return
    names = {
        "scrutiny start": "start",
        "draft a flag": "flag",
        "scrutiny send back": "send_back",
        "forward": "forward",
        "register at scrutiny": "register",
    }
    offered = {name for step, name in names.items() if expected_step(step, column)[0] in (200, 201)}
    assert set(response.json()["allowed_actions"]) == offered


# The filer's steps: the filing side only, while the case is in correction


def _raised_flag(world):
    return ScrutinyFlag.objects.filter(round__case=world.case).first()


FILER_STEPS = {
    "explain": (
        lambda w: filer_url(w.case, "corrections", "flags", str(_raised_flag(w).pk), "explain"),
        {"note": "The date is right."},
        (201, None),
    ),
    # The flag is on a field, not an oath (E09023): past every access check.
    "rerecord": (
        lambda w: filer_url(w.case, "corrections", "flags", str(_raised_flag(w).pk), "rerecord"),
        {},
        (400, "E09023"),
    ),
    # The flag sent back is still unanswered (E09022): past every access check.
    "submit": (
        lambda w: filer_url(w.case, "corrections", "submit"),
        {},
        (409, "E09022"),
    ),
}


@pytest.mark.parametrize("column", COLUMNS)
@pytest.mark.parametrize("step", FILER_STEPS)
def test_filer_steps_in_correction(world, step, column):
    path, body, success = FILER_STEPS[step]
    user = COLUMNS[column](world)
    bring_to(world, IN_CORRECTION)
    response = client_for(user).post(path(world), body, format="json")
    expected = success if column in FILING_SIDE else refused_filer(column, IN_CORRECTION)
    assert result(response) == expected


@pytest.mark.parametrize("column", sorted(FILING_SIDE))
def test_filer_steps_need_the_case_in_correction(world, column):
    """The "while" is a state, not a relationship: ``409 E09001``, not ``404``."""
    user = COLUMNS[column](world)
    draft_field(world.case, world.officer, "CHQ-3[0]")
    client = client_for(user)
    flag = _raised_flag(world)
    explain = filer_url(world.case, "corrections", "flags", str(flag.pk), "explain")
    assert result(client.post(explain, {"note": "x"}, format="json")) == ROUND_NOT_OPEN
    submit = filer_url(world.case, "corrections", "submit")
    assert result(client.post(submit, {}, format="json")) == ROUND_NOT_OPEN


# Rules the table states beside the matrix


def test_a_reader_without_the_action_is_refused_403(world):
    """A-2, after SC-1: the Account approver reads the case and is refused its steps."""
    approver = COURT["establishment_action"](world)
    client = client_for(approver)
    detail = client.get(url(world.case))
    assert detail.status_code == 200
    assert detail.json()["allowed_actions"] == []
    assert result(client.post(url(world.case, "start"), {}, format="json")) == ROLE_REQUIRED


def test_a_step_of_another_stage_is_409_before_403(world):
    """Order of refusals: no open round of the step's stage comes before the action."""
    approver = COURT["establishment_action"](world)
    response = client_for(approver).post(registration_url(world.case, "start"), {}, format="json")
    assert result(response) == ROUND_NOT_OPEN


def test_a_body_the_serializer_refuses_is_400_before_403(world):
    approver = COURT["establishment_action"](world)
    body = {"target_type": "PARTY", "target_ref": "LDN", "note": "x"}
    response = client_for(approver).post(url(world.case, "flags"), body, format="json")
    assert result(response) == (400, "E00005")


def test_a_blank_registration_comment_is_checked_after_the_action(world):
    """The service, not the serializer, refuses a blank comment, after ``403 E09008``."""
    bring_to(world, FORWARDED)
    response = client_for(world.officer).post(
        registration_url(world.case, "send-back"), {"comment": ""}, format="json"
    )
    assert result(response) == ROLE_REQUIRED
    response = client_for(world.registerer).post(
        registration_url(world.case, "send-back"), {"comment": ""}, format="json"
    )
    assert error_codes(response) == {"comment": ["E09010"]}


def test_after_registration_only_the_courtroom_reads_and_the_officer_keeps_the_row(world):
    """SC-1, 0040 Q-5: the courtroom's staff read; the officer keeps the row, not the case."""
    staff = COURT["courtroom_staff"](world)
    bring_to(world, REGISTERED)
    assert client_for(staff).get(url(world.case)).status_code == 200
    assert client_for(staff).get(url(world.case, "history")).status_code == 200
    officer = client_for(world.officer)
    assert result(officer.get(url(world.case))) == NOT_FOUND
    assert result(officer.get(url(world.case, "history"))) == NOT_FOUND
    assert result(client_for(world.registerer).get(registration_url(world.case))) == NOT_FOUND
    closed = officer.get("/api/v1/scrutiny/cases/", {"tab": "closed"}).json()
    assert [row["case_id"] for row in closed["results"]] == [str(world.case.pk)]
    assert closed["results"][0]["stage"] == "REGISTERED"


def test_a_step_on_a_registered_case_is_404_to_the_establishment_and_409_to_the_courtroom(world):
    """Reading is checked first: the registerer no longer reads it; the courtroom's staff do."""
    staff = COURT["courtroom_staff"](world)
    bring_to(world, REGISTERED)
    start = registration_url(world.case, "start")
    assert result(client_for(world.registerer).post(start, {}, format="json")) == NOT_FOUND
    assert result(client_for(staff).post(start, {}, format="json")) == ROUND_NOT_OPEN


def test_a_registered_case_offers_nothing(world):
    staff = COURT["courtroom_staff"](world)
    bring_to(world, REGISTERED)
    assert client_for(staff).get(url(world.case)).json()["allowed_actions"] == []


# SC-2: ended relationships (spec 0040 C-1, ``cases.access`` live filters).


def test_an_ended_representation_is_not_found(world):
    advocate = complainants_advocate(world)
    Representation.objects.filter(case=world.case).update(
        to_date=timezone.now() - timedelta(days=1)
    )
    response = client_for(advocate).get(filer_url(world.case, "corrections"))
    assert result(response) == NOT_FOUND


def test_an_ended_participant_is_not_found(world):
    party = make_user(name="Complainant")
    participant = _party(world.case, ParticipantRole.COMPLAINANT)
    participant.person.user = party
    participant.person.save(update_fields=["user"])
    CaseParticipant.objects.filter(pk=participant.pk).update(
        end_date=timezone.now() - timedelta(minutes=1)
    )
    response = client_for(party).get(filer_url(world.case, "corrections"))
    assert result(response) == NOT_FOUND
