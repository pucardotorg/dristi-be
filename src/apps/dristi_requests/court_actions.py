"""The court actions that decide requests (spec 0029 #3.3, #10.2).

Each is held at a court establishment. ``group`` is the PRD role the action
comes from, a display label for admin and seed authors: no code checks it.
Which role holds them is data: a court gives them to any of its roles in admin.
"""

from apps.organizations.court_actions import define
from apps.organizations.enums import CourtLevel

EST = CourtLevel.ESTABLISHMENT

# Account approver (account creation PRD REG-23a, REG-23b)
APPROVE_REGISTRATION = define(
    "requests.approve_registration",
    EST,
    "Approve an advocate's or clerk's registration",
    group="Account approver",
)
REJECT_REGISTRATION = define(
    "requests.reject_registration",
    EST,
    "Reject an advocate's or clerk's registration",
    group="Account approver",
)

# The actions an approval step may name in ``ApprovalStep.court_action``, with
# the action each decision needs. The step names its approve action; holding
# either decision's action puts the approval on a person's queue.
DECISION_ACTIONS = {
    APPROVE_REGISTRATION.code: {
        "approved": APPROVE_REGISTRATION,
        "rejected": REJECT_REGISTRATION,
    },
}


def decision_actions(code):
    """Return the actions that decide a step routed by ``code`` (both decisions).

    Empty for a code that decides nothing (a typo in a seed file, which skips
    ``ApprovalStep.clean``, or an action since removed), so no one holds it.
    """
    return tuple(DECISION_ACTIONS.get(code, {}).values())


def action_for(code, decision):
    """Return the action a ``decision`` needs on a step routed by ``code``, or None."""
    return DECISION_ACTIONS.get(code, {}).get(decision)
