"""Access gates.

Applied as DRF default permission classes so that forgetting to think about
access on a new endpoint fails closed. Endpoints that must be reachable earlier
opt out explicitly.
"""

from rest_framework.permissions import BasePermission

from apps.users import errors

from ..models import ApprovalStatus
from ..verification import approval_status_of


class IsAuthenticatedAndRegistered(BasePermission):
    """Allows only signed-in accounts that finished the registration wizard.

    Checks both halves, because a session issued part-way through registration
    is valid but gated: `POST /users/` sets a cookie before the wizard is done.
    """

    message = errors.REGISTRATION_INCOMPLETE.message
    code = errors.REGISTRATION_INCOMPLETE.code

    def has_permission(self, request, view):
        """Return whether the caller is signed in and past the wizard."""
        user = request.user
        return bool(user and user.is_authenticated and user.is_registration_complete)


class IsNotAwaitingApproval(BasePermission):
    """Refuses an advocate or clerk whose registration is not approved.

    PENDING is waiting on the approver; REJECTED was refused and may only
    correct and resubmit. Accounts whose role is not verified (litigants,
    power of attorney holders, staff, approvers) and accounts without a
    profile yet pass: the latter are IsAuthenticatedAndRegistered's to gate.
    """

    message = "Account approval is pending or was not approved."

    def has_permission(self, request, view):
        """Return whether the caller is not held up by approval."""
        user = request.user
        if not (user and user.is_authenticated):
            return True
        return approval_status_of(user) not in (ApprovalStatus.PENDING, ApprovalStatus.REJECTED)


def owes_terms(user):
    """Whether `user` must accept the current terms before going further.

    Only self-registering users are asked for the terms (`REG-06`). A court
    employee's account is created by an administrator and never is (spec 0040 #4).
    """
    return not user.is_employee and not user.has_current_terms


class HasAcceptedCurrentTerms(BasePermission):
    """Allows only accounts holding the terms version currently in force.

    Employees pass: the terms are asked of citizens only (see `owes_terms`).
    Kept separate from IsAuthenticatedAndRegistered: the remedies differ — one
    sends the user to the wizard, the other to a re-acceptance screen.
    """

    message = errors.TERMS_NOT_CURRENT.message
    code = errors.TERMS_NOT_CURRENT.code

    def has_permission(self, request, view):
        """Return whether the caller holds the current terms or is not asked for them."""
        user = request.user
        return bool(user and user.is_authenticated and not owes_terms(user))


def next_step(user):
    """The screen that clears the first gate refusing `user`, or None if none does.

    Follows the order of the default permission classes: the wizard takes terms
    acceptance itself, so it comes before the standalone terms screen, and a
    rejected registration must be corrected before anything else opens up.
    """
    if not user.is_registration_complete:
        return "profile"
    if approval_status_of(user) == ApprovalStatus.REJECTED:
        return "resubmit"
    if owes_terms(user):
        return "terms"
    return None
