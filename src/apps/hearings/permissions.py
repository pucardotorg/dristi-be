"""Who may read and act on hearings (spec 0023 #1.2, #10.5; spec 0029).

* Court staff of a courtroom are the people on its list (spec 0029 #5.3) and
  see every hearing of it, in every status (``RLE-06``). Each action needs its
  court action there (``court_actions.py``); without it, ``403 E10025``.
* Parties (``case_ids_visible_to``) read their cases' hearings, never a
  provisional or released one, and act on none (``403 E10018``).
* Anyone else, staff of another courtroom included, is told the hearing does
  not exist (``404 E00105``).

Actions are read at the hearing's courtroom only, through
``apps.organizations.selectors``: an action held in another courtroom allows
nothing here (``RLE-02b``).
"""

from dataclasses import dataclass

from rest_framework.exceptions import NotFound

from apps.api.errors import BusinessError
from apps.cases.selectors import case_ids_visible_to
from apps.organizations import selectors as court

from . import court_actions as actions
from . import errors
from .enums import HearingStatus
from .models import Hearing

# The court action each step needs in the hearing's courtroom (#10.1).
ACTION_GRANTS = {
    "start": actions.START,
    "pass_over": actions.PASS_OVER,
    "end": actions.END,
    "reorder": actions.REORDER,
    "reschedule": actions.SET_NEXT,
    "cancel": actions.SET_NEXT,
    "bulk_reschedule": actions.SET_NEXT,
    "calendar_entry": actions.SET_NEXT,
    "mark_attendance": actions.MARK_ATTENDANCE,
}
# Never shown to parties: a date is not announced before its order is triggered (PUB-07).
UNANNOUNCED = (HearingStatus.PROVISIONAL, HearingStatus.RELEASED)


@dataclass(frozen=True)
class CourtAccess:
    """The caller in one courtroom: whether they are its staff, and the action codes held there.

    Staff may hold no action and still read everything (``RLE-06``), so being
    staff is not the same as holding something. Truthy for staff, so
    ``if access:`` reads "is court staff here".
    """

    is_staff: bool = False
    held: frozenset = frozenset()

    def __bool__(self):
        return self.is_staff

    def permits(self, step):
        """Whether the actions held allow ``step`` (a key of ``ACTION_GRANTS``)."""
        grant = ACTION_GRANTS.get(step)
        return grant is not None and grant.code in self.held


PARTY = CourtAccess()


def court_access(user, court_id):
    """Return the caller's ``CourtAccess`` in the courtroom; nothing in any other court."""
    if court_id is None or not court.is_court_reader(user, None, court_id):
        return PARTY
    return CourtAccess(is_staff=True, held=court.actions_of(user, court_id))


def require_staff(user, court_id):
    """Return the caller's access in the courtroom; refuse anyone not on its list (``403 E10018``)."""
    access = court_access(user, court_id)
    if not access:
        raise BusinessError(errors.NOT_COURT_STAFF)
    return access


def require_role(access, step):
    """Refuse court staff without the court action ``step`` needs (``403 E10025``)."""
    if not access.permits(step):
        raise BusinessError(
            errors.ROLE_REQUIRED,
            f"You need the {ACTION_GRANTS[step].group.lower()} role in this courtroom to do this.",
        )


def require_action(user, court_id, step):
    """Court staff of the courtroom holding the action ``step`` needs; return their access."""
    access = require_staff(user, court_id)
    require_role(access, step)
    return access


def allowed_for_roles(steps, access):
    """The ``allowed_actions`` the caller's court actions permit (#10.2, ``CLS-06``)."""
    return [step for step in steps if access.permits(step)]


def is_party(user, case_id):
    """Whether ``user`` has an active relationship with the case."""
    return case_ids_visible_to(user).filter(pk=case_id).exists()


def visible_hearing(user, hearing_id):
    """Return ``(hearing, access)`` for a hearing the caller may see, or raise ``NotFound``.

    ``access`` is ``PARTY`` for a party.
    """
    hearing = Hearing.objects.select_related("purpose", "court").filter(pk=hearing_id).first()
    if hearing is None:
        raise NotFound("Hearing not found.")
    access = court_access(user, hearing.court_id)
    if access:
        return hearing, access
    if hearing.status not in UNANNOUNCED and is_party(user, hearing.case_id):
        return hearing, PARTY
    raise NotFound("Hearing not found.")


def actionable_hearing(user, hearing_id, step):
    """Return ``(hearing, access)`` for an action on the hearing.

    Not visible: ``404``. A party: ``403 E10018``. Court staff without the
    action: ``403 E10025``.
    """
    hearing, access = visible_hearing(user, hearing_id)
    if not access:
        raise BusinessError(errors.NOT_COURT_STAFF)
    require_role(access, step)
    return hearing, access


def case_access(user, case_id, case_court_id):
    """Return the caller's access to a case's hearings: staff of its courtroom, or ``PARTY``.

    Raises ``NotFound`` for anyone else, so the case is not revealed.
    """
    access = court_access(user, case_court_id)
    if access:
        return access
    if is_party(user, case_id):
        return PARTY
    raise NotFound("Case not found.")
