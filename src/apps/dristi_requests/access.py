"""Who may see and act on requests and approvals (spec 0010 Access, spec 0040 A-8).

Every access check of the module is here; views and ``services.decide`` call
it, and ``allowed_actions`` is built from it.

* A request belongs to its **requester**. Only they see it, its trail and its
  documents through the request routes, and only they cancel or resubmit it.
* A **court-action approval** (``establishment_id`` set) is offered, while
  pending, to everyone holding either decision's action at its establishment
  (``REG-23a``), never to the requester. Approving and rejecting are separate
  actions.
* A **group approval** (``establishment_id`` empty) is seen and decided by its
  assigned ``approver`` only.
* Decided approvals stay visible, as history, to whoever decided them.

Anyone else is told an approval or request does not exist (``404``, A-1).
``is_staff``, ``is_superuser`` and Django groups grant nothing here (A-10).
"""

from django.db.models import Q, QuerySet
from django.http import Http404

from apps.api.errors import BusinessError
from apps.organizations import access as court_access
from apps.organizations import selectors as court

from . import court_actions, errors
from .exceptions import NotTheAssignedApproverError
from .models import Request, RequestApproval

CANCELLABLE_STATUSES = (Request.Status.DRAFT, Request.Status.PENDING, Request.Status.REJECTED)


def _signed_in(user):
    return user is not None and user.is_authenticated


# ---------------------------------------------------------------------------
# Requests
# ---------------------------------------------------------------------------
def visible_requests(user, queryset: QuerySet | None = None) -> QuerySet:
    """Requests ``user`` may read through the request routes: their own."""
    queryset = Request.objects.all() if queryset is None else queryset
    if not _signed_in(user):
        return queryset.none()
    return queryset.filter(requester=user)


def require_requester(user, request):
    """Raise ``404`` unless ``user`` raised ``request``."""
    if not _signed_in(user) or request.requester_id != user.pk:
        raise Http404


def is_open_type(user, request_type):
    """Whether ``user`` may raise, cancel or resubmit ``request_type`` through the API.

    Two separate checks (RQ-4): the type must be ``api_submittable``, and the
    caller must have a citizen role. Court and admin accounts raise nothing.
    """
    return bool(request_type.api_submittable and _signed_in(user) and user.role)


def require_open_type(user, request_type):
    """Raise ``403 E02010`` unless ``user`` may use ``request_type`` through the API.

    Called by the views only: ``apps.users`` raises and resubmits the
    registration types through the services in-process, and must keep doing so.
    """
    if not is_open_type(user, request_type):
        raise BusinessError(errors.REQUEST_TYPE_CLOSED)


def request_actions(user, request):
    """Return what ``user`` may do to ``request`` now: ``cancel``, ``resubmit``."""
    if not _signed_in(user) or request.requester_id != user.pk:
        return []
    if not is_open_type(user, request.request_type):
        return []
    actions = []
    if request.status in CANCELLABLE_STATUSES:
        actions.append("cancel")
    if request.status == Request.Status.REJECTED:
        actions.append("resubmit")
    return actions


# ---------------------------------------------------------------------------
# Approvals
# ---------------------------------------------------------------------------
def _court_approvals(user) -> Q:
    """Pending court-action approvals at establishments where ``user`` holds either decision."""
    where = Q(pk__in=[])
    for code in court_actions.DECISION_ACTIONS:
        ids = list(
            court.establishments_of(user, court_actions.decision_actions(code)).values_list(
                "pk", flat=True
            )
        )
        if ids:
            where |= Q(court_action=code, establishment_id__in=ids)
    return where & ~Q(request__requester=user)


def _group_approvals(user) -> Q:
    """Pending group approvals assigned to ``user``."""
    return Q(establishment_id__isnull=True, approver=user)


def visible_approvals(user, queryset: QuerySet | None = None) -> QuerySet:
    """Approvals ``user`` may see: their queue, and the ones they decided.

    The queue is the pending court-action approvals at establishments where
    they hold either decision's action, and the pending group approvals
    assigned to them. The history is the approvals they approved or rejected.
    """
    queryset = RequestApproval.objects.all() if queryset is None else queryset
    if not _signed_in(user):
        return queryset.none()
    pending = Q(status=RequestApproval.Status.PENDING) & (
        _court_approvals(user) | _group_approvals(user)
    )
    decided = Q(status__in=RequestApproval.DECISIONS, approver=user)
    return queryset.filter(pending | decided)


def require_decision(user, approval, decision):
    """Raise unless ``user`` may take ``decision`` on the pending ``approval``.

    On a court-action approval: ``403 E02009`` unless ``user`` holds the
    decision's action at the approval's establishment and is not the
    requester. On a group approval: ``403 E02004`` unless ``user`` is its
    assigned approver; through the API anyone else never sees it (``404``),
    so this guards in-process callers only.
    """
    if approval.establishment_id is None:
        if approval.approver_id is None or approval.approver_id != getattr(user, "pk", None):
            raise NotTheAssignedApproverError()
        return
    action = court_actions.action_for(approval.court_action, decision)
    if action is None or getattr(user, "pk", None) == approval.request.requester_id:
        raise BusinessError(errors.COURT_ACTION_REQUIRED)
    court_access.require(
        user, action, approval.establishment_id, error=errors.COURT_ACTION_REQUIRED
    )


def approval_actions(user, approval):
    """Return the decisions ``user`` may take on ``approval`` now: ``approve``, ``reject``."""
    request = approval.request
    if (
        approval.status != RequestApproval.Status.PENDING
        or request.status != Request.Status.PENDING
        or approval.version != request.version
        or approval.step_order != request.current_step
    ):
        return []
    actions = []
    for decision, name in (
        (RequestApproval.Status.APPROVED, "approve"),
        (RequestApproval.Status.REJECTED, "reject"),
    ):
        try:
            require_decision(user, approval, decision)
        except (BusinessError, NotTheAssignedApproverError):
            continue
        actions.append(name)
    return actions


# ---------------------------------------------------------------------------
# Documents
# ---------------------------------------------------------------------------
def can_download(user, document):
    """Whether ``user`` may download ``document``.

    The requester, and those who can see an approval of its request (Bar ID
    or clerk ID card photos reach no one else, ``REG-14a``).
    """
    if not _signed_in(user):
        return False
    request = document.request
    if request.requester_id == user.pk:
        return True
    return visible_approvals(user).filter(request_id=request.pk).exists()
