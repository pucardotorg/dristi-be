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
    employee's account is created by an administrator and never is (spec 0042 #4).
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


class IsCourtEmployee(BasePermission):
    """Allows only court employees' accounts (``User.is_employee``, spec 0042).

    Not a default: endpoints only court staff use add it on top of the
    defaults (``with_employee_gate``), so a citizen is refused before any court
    lookup. Which court and which action stays the owning app's check: an
    employee passes here and may still hold nothing at the court asked about.
    """

    message = errors.EMPLOYEE_REQUIRED.message
    code = errors.EMPLOYEE_REQUIRED.code

    def has_permission(self, request, view):
        """Return whether the caller is a court employee's account."""
        user = request.user
        return bool(user and user.is_authenticated and user.is_employee)


def with_employee_gate():
    """Return the default permission instances followed by ``IsCourtEmployee``.

    For a view's ``get_permissions``. Read per call, not at import: the
    defaults name this module, so building the list here at import would be
    circular.
    """
    from rest_framework.settings import api_settings

    return [cls() for cls in (*api_settings.DEFAULT_PERMISSION_CLASSES, IsCourtEmployee)]


class EmployeeOnlyMixin:
    """Gates a viewset's collection actions (``detail=False``) with ``IsCourtEmployee``.

    Detail routes keep the view's ordinary permission classes. Their own
    lookup tells anyone who cannot see the object that it does not exist
    (``404``, spec 0040 A-1), citizen or employee alike; a ``403`` from the
    gate would answer differently by caller type. A collection has no object
    to hide, so a citizen is refused there up front.

    ``employee_actions`` adds detail routes whose object is not hidden from
    anyone, such as a court's calendar: its outsiders already get ``403``.
    """

    employee_actions = frozenset()

    def get_permissions(self):
        if getattr(self, "detail", False) and self.action not in self.employee_actions:
            return super().get_permissions()
        return with_employee_gate()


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
