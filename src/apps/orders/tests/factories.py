"""Builders for the orders tests."""

from apps.hearings import court_actions as hearing_actions
from apps.hearings.services import courtroom as hearing_courtroom
from apps.hearings.tests.factories import (  # noqa: F401  (re-exported)
    CONTROLLER,
    TODAY,
    code,
    field,
    hold,
    make_case,
    make_court,
    make_user,
    schedule,
)
from apps.hearings.tests.factories import make_staff as make_court_staff
from apps.orders import court_actions

# The PRD roles the tests give people, each as the court actions it bundles (spec 0029 #4).
DRAFTER = "ORDER_DRAFTER"
FILLER = "ORDER_DATA_FILLER"
SETTER = "NEXT_HEARING_SETTER"
SIGNER = "ORDER_SIGNER"
ROLE_ACTIONS = {
    DRAFTER: court_actions.DRAFTER,
    FILLER: (*court_actions.DATA_FILLER, hearing_actions.MARK_ATTENDANCE),
    SETTER: (hearing_actions.SET_NEXT,),
    SIGNER: (court_actions.SIGN,),
    CONTROLLER: hearing_actions.CONTROLLER,
}


def all_roles():
    """Every role an order action needs, and the hearing controller."""
    return tuple(ROLE_ACTIONS)


def make_staff(*roles, court, name="User"):
    """Return an account on ``court``'s list holding ``roles`` there and nowhere else.

    ``court`` may be a tuple of courtrooms, for someone on several lists. Every
    role, the hearing controller's included, is court actions held through a
    court role assigned at each courtroom (spec 0029).
    """
    return make_court_staff(*roles, court=court, name=name, role_actions=ROLE_ACTIONS)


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
