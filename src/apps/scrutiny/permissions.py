"""Who may read and act on a filing in scrutiny (spec 0024 #2.2, "Access"; spec 0029 #10.1).

Every access rule of this module lives here (SC-4), so what a screen offers
comes from the same functions that refuse a step:

* **Reading** a case on the court routes: a court reader of the case
  (``cases.access.is_court_reader``) and nobody else (SC-1). Anyone else is
  told the case does not exist (``404 E00105``).
* **Listing**: the lists cover the establishments where the caller holds the
  list's stage actions. The *Closed* tab keeps the cases registered there as a
  record, though once registered only the courtroom's staff read them (spec
  0040 Q-5).
* **Acting**: each step is a court action held at the round's establishment,
  checked by the service that takes it (``403 E09008``). Start is not an
  action of its own: any action of the stage allows it (spec 0029 #3.3).
* **Offering**: ``allowed_actions`` lists the steps those checks would allow.
"""

from rest_framework.exceptions import NotFound

from apps.api.errors import BusinessError
from apps.organizations import access
from apps.organizations import selectors as court

from . import court_actions as actions
from . import errors, ports
from .enums import RoundStage
from .models import ScrutinyRound

# The duty each stage's Start belongs to: any one of its actions (spec 0029 #3.3).
STAGE_ACTIONS = {
    RoundStage.SCRUTINY: actions.SCRUTINY_STAGE,
    RoundStage.REGISTRATION: actions.REGISTRATION_STAGE,
}


def actions_held(user, establishment_id):
    """Return the action codes ``user`` is allowed at the establishment."""
    return court.actions_of(user, establishment_id)


def _holds_any(held, stage_actions):
    return any(action.code in held for action in stage_actions)


# Reading


def require_court_reader(user, stage_actions, establishment_id=None):
    """Return the ids of the establishments a list covers, refusing ``E09008`` when there are none.

    ``stage_actions`` is the list's duty (``SCRUTINY_STAGE`` or
    ``REGISTRATION_STAGE``). Without ``establishment_id``, the list covers
    every establishment where the caller is allowed one of them; with it, just
    that one, refused where the caller is allowed none of them there.
    """
    if establishment_id is not None:
        if not _holds_any(actions_held(user, establishment_id), stage_actions):
            raise BusinessError(errors.ROLE_REQUIRED)
        return [establishment_id]
    ids = list(court.establishments_of(user, stage_actions).values_list("pk", flat=True))
    if not ids:
        raise BusinessError(errors.ROLE_REQUIRED)
    return ids


def court_case(case_id, user):
    """Return ``(case, latest round)`` for a court reader of the case, or raise ``NotFound``.

    A case that never reached scrutiny has no round, so it is not found. A
    reader is a court reader of the case (``RLE-06``): before registration
    anyone allowed an establishment action there, after it the staff of the
    chosen courtroom only (SC-1, spec 0040 Q-5). An officer who registered the
    case keeps its row on the *Closed* tab but no longer opens it.
    """
    latest = (
        ScrutinyRound.objects.select_related("case")
        .filter(case_id=case_id)
        .order_by("-created_at")
        .first()
    )
    if latest is None:
        raise NotFound("Case not found.")
    if not ports.court_reader(user, latest.case):
        raise NotFound("Case not found.")
    return latest.case, latest


def filing_case(case_id, user):
    """Return the case for its filing side — filer, complainant, POA holder, their advocate.

    For reads: the case's court staff may read it too (``RLE-06``).
    """
    return ports.filing_side_case(case_id, user)


def filing_case_for_action(case_id, user):
    """Return the case for its filing side to act on; its readers get ``403 E07053``, others ``404``."""
    return ports.filing_side_case_for_action(case_id, user)


# Acting


def require_action(user, round_, action):
    """Refuse ``user`` unless allowed ``action`` at the round's establishment (``E09008``)."""
    access.require(user, action, round_.establishment_id, error=errors.ROLE_REQUIRED)


def require_stage(user, round_):
    """Refuse ``user`` unless allowed any action of the round's stage there (``E09008``)."""
    access.require_any(
        user, STAGE_ACTIONS[round_.stage], round_.establishment_id, error=errors.ROLE_REQUIRED
    )


def registers_at_scrutiny(user, round_):
    """Whether ``user`` registers at Scrutiny rather than forwards (``SCR-11``).

    Whoever may also register at the round's establishment registers there.
    """
    return court.can(user, actions.REGISTER, round_.establishment_id)


# Offering


def allowed_actions(user, round_):
    """Return what ``user`` may do on the round: its stage combined with their actions (#7.2)."""
    return offered(round_, actions_held(user, round_.establishment_id))


def offered(round_, held):
    """Return the steps offered on ``round_`` to someone allowed the action codes ``held``.

    Each step is offered when its service would allow it.
    """
    if not round_.is_open:
        return []

    def allowed(*needed):
        return all(action.code in held for action in needed)

    steps = []
    if round_.stage == RoundStage.SCRUTINY:
        if allowed(actions.FLAG):
            steps.append("flag")
        if allowed(actions.SEND_BACK):
            steps.append("send_back")
        # Forward is never offered to someone who would forward to themselves (SCR-11).
        if allowed(actions.FORWARD):
            steps.append("register" if allowed(actions.REGISTER) else "forward")
    else:
        if allowed(actions.REGISTER):
            steps.append("register")
        if allowed(actions.REGISTRATION_SEND_BACK):
            steps.append("send_back")
    # Start is the duty's first step: any action of the stage allows it (spec 0029 #3.3).
    if not round_.started_by_id and _holds_any(held, STAGE_ACTIONS[round_.stage]):
        steps.insert(0, "start")
    return steps
