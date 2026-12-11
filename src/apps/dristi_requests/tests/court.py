"""Court setup for requests decided by a court action (spec 0029 #10.2)."""

from itertools import count

from apps.dristi_requests import court_actions
from apps.organizations.models import Organization
from apps.organizations.tests.court_factories import (
    assign,
    make_establishment,
    make_role,
    make_user,
)
from apps.scrutiny.tests.factories import route_to

_roles = count(1)
# Kept apart from the numbers the other test factories hand out.
_mobiles = count(1)

REGISTRATION_ACTIONS = (court_actions.APPROVE_REGISTRATION, court_actions.REJECT_REGISTRATION)


def next_mobile():
    """Return a mobile number no other test factory hands out."""
    return f"+9197000{next(_mobiles):05d}"


def registration_establishment(code="REG_EST"):
    """Return the court establishment the ROUTING rule names, creating and routing to it.

    Registrations go where cases go (spec 0029 #10.2), so the test court is the
    one the bound scrutiny ROUTING rule names, as on a real deployment.
    """
    establishment = Organization.objects.filter(code=code).first() or make_establishment(
        code, name="Registration court"
    )
    route_to(establishment)
    return establishment


def make_registration_approver(
    mobile_number=None, *, establishment=None, actions=REGISTRATION_ACTIONS, role_code=None
):
    """Return an employee allowed ``actions`` at the routed court establishment.

    Each call makes its own role, so approvers can be given different actions.
    """
    establishment = establishment or registration_establishment()
    role = make_role(role_code or f"ACCOUNT_APPROVER_{next(_roles)}", actions)
    user = make_user(name="Account approver", mobile_number=mobile_number or next_mobile())
    assign(user, establishment, role)
    return user
