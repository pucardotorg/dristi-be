"""Builders for the orders tests."""

from itertools import count

from apps.hearings import court_actions as hearing_actions
from apps.hearings.enums import HearingRole
from apps.hearings.services import courtroom as hearing_courtroom
from apps.hearings.tests.factories import (  # noqa: F401  (re-exported)
    TODAY,
    code,
    field,
    hold,
    make_case,
    make_court,
    make_user,
    schedule,
)
from apps.orders import court_actions
from apps.organizations import services as court_services
from apps.organizations.tests.court_factories import assign, make_employee, make_role

# The PRD roles the tests give people, each as the court actions it bundles (spec 0029 #4).
DRAFTER = "ORDER_DRAFTER"
FILLER = "ORDER_DATA_FILLER"
SETTER = "NEXT_HEARING_SETTER"
SIGNER = "ORDER_SIGNER"
ROLE_ACTIONS = {
    DRAFTER: court_actions.DRAFTER,
    FILLER: court_actions.DATA_FILLER,
    SETTER: (hearing_actions.SET_NEXT,),
    SIGNER: (court_actions.SIGN,),
}
_roles = count(1)


def all_roles():
    """Every role an order action needs, plus the hearing controller."""
    return (*ROLE_ACTIONS, HearingRole.HEARING_CONTROLLER.value)


def make_staff(*roles, court, name="User"):
    """Return an account on ``court``'s list holding ``roles`` there and nowhere else.

    ``court`` may be a tuple of courtrooms, for someone on several lists. Order
    actions come from a court role assigned at each (spec 0029). The hearing roles
    among ``roles`` are also given as the placeholder groups that ``apps.hearings``
    still reads, so the same person can start a hearing or mark the roll.
    """
    user = make_user(*(role for role in roles if role in HearingRole.values), name=name)
    make_employee(user)
    actions = [action for role in roles for action in ROLE_ACTIONS.get(role, ())]
    role = make_role(f"ORDERS_TEST_{next(_roles)}", actions) if actions else None
    for courtroom in court if isinstance(court, tuple) else (court,):
        if role is None:
            court_services.assign_courtroom(user, courtroom, actor=None)
        else:
            assign(user, courtroom, role)
    return user


def started_hearing(case, controller, date=TODAY, purpose="APPEARANCE"):
    """Schedule a hearing of ``case`` for ``date`` and start it; return the hearing."""
    hearing = schedule(case, date, purpose)
    return hearing_courtroom.start(hearing_id=hearing.pk, actor=controller, court_id=case.court_id)


def mark_roll(hearing, controller):
    """Mark everyone on the hearing's roll present, in person."""
    from apps.cases.selectors import get_attendance_roll

    marks = [
        {
            "attendee_type": entry.type,
            "participant_id": entry.participant_id,
            "mark": "PRESENT",
            "appearance_mode": "IN_PERSON",
        }
        for entry in get_attendance_roll(hearing.case_id)
    ]
    hearing_courtroom.set_attendance(hearing_id=hearing.pk, marks=marks, actor=controller)
