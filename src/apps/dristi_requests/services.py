"""Service layer for the generic request and approval workflow.

Views stay thin: all lifecycle transitions (submit, decide, resubmit,
cancel) and approval routing live here and run inside transactions so a
request is never left half-transitioned. Who may act is decided by
``apps.dristi_requests.access``; of the transitions only ``decide`` checks it,
since ``apps.users`` creates and resubmits registrations in-process.
"""

import logging

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Exists, OuterRef
from django.utils import timezone

from apps.organizations import selectors as court

from . import access, court_actions
from . import documents as request_documents
from .conditions import build_context, evaluate_condition
from .exceptions import (
    ApprovalRoutingError,
    InvalidApprovalStateError,
    InvalidRequestStateError,
)
from .hooks import run_post_approval_hooks, run_rejection_hooks
from .models import Request, RequestApproval, RequestDocument
from .numbering import next_request_number
from .schema import validate_against_schema

logger = logging.getLogger(__name__)
User = get_user_model()


# ---------------------------------------------------------------------------
# Routing (lazy, per step)
# ---------------------------------------------------------------------------
def routing_establishment():
    """Return the court establishment that decides court-action steps, or None.

    The court where cases go: the establishment the bound scrutiny ROUTING
    rule names (spec 0024 #2.5; account creation PRD ``REG-23b``, spec 0029
    #10.2), so one rule names the deployment's court for cases and
    registrations alike. Each deployment has one establishment (``RLE-00``);
    placing a request by the requester's own details is not part of this
    version (spec 0029 P-3, spec 0010 Q-9).
    """
    # Imported here: scrutiny reaches into cases, which this generic app must
    # not load at import time.
    from apps.scrutiny.checks.routing import registration_establishment

    return registration_establishment()


def establishment_for(request):
    """Return the id of the court establishment that decides ``request``.

    Routing fails when the ROUTING rule names no active establishment.
    """
    establishment = routing_establishment()
    if establishment is None:
        raise ApprovalRoutingError(
            f"Request {request.request_number} cannot be placed at a court establishment: "
            "the scrutiny ROUTING rule names no active court establishment."
        )
    return establishment.pk


def candidate_approvers(step, request):
    """Return the queryset of users eligible to approve a group ``step``.

    Only for steps routed by a group (spec 0010 Access, Group steps): a step
    routed by a court action assigns nobody (``_open_court_approval``).
    ``approver_group`` points at the group directly, ``approver_role`` names
    it. This is the one place the module still reads a group, until spec 0010
    Q-8 and Q-10 are answered. The requester is never eligible to approve
    their own request.
    """
    queryset = User.objects.filter(is_active=True)

    if step.approver_group_id:
        queryset = queryset.filter(groups=step.approver_group_id)
    elif step.approver_role:
        queryset = queryset.filter(groups__name=step.approver_role)
    else:
        raise ApprovalRoutingError(
            f"Approval step {step.order} of {step.request_type.code} has no "
            "approver_role or approver_group configured."
        )

    return queryset.exclude(pk=request.requester_id).order_by("mobile_number").distinct()


def resolve_approver(step, request):
    """Resolve the approver for ``step`` lazily, using the request's own data."""
    approver = candidate_approvers(step, request).first()
    if approver is None:
        raise ApprovalRoutingError(
            f"No eligible approver found for step {step.order} of {step.request_type.code}."
        )
    return approver


def _remaining_steps(request):
    """Return the template steps still to be considered for this round."""
    steps = request.request_type.approval_steps.all().order_by("order")
    decided_orders = request.approvals.filter(version=request.version).values_list(
        "step_order", flat=True
    )
    last_order = max(decided_orders, default=None)
    if last_order is not None:
        steps = steps.filter(order__gt=last_order)
    return steps


def get_or_create_next_step(request):
    """Return the pending approval for the request, creating it if needed.

    Steps whose ``condition`` does not match the request are recorded as
    ``skipped`` so the trail stays auditable. Returns ``None`` when no
    approval step remains, meaning the request is fully approved.
    """
    pending = request.current_approval
    if pending is not None:
        return pending

    context = build_context(request)
    for step in _remaining_steps(request):
        if not evaluate_condition(step.condition, context):
            RequestApproval.objects.create(
                request=request,
                step=step,
                step_order=step.order,
                version=request.version,
                status=RequestApproval.Status.SKIPPED,
                decided_at=timezone.now(),
                comments="Step condition not met.",
            )
            continue

        if step.court_action:
            return _open_court_approval(step, request)

        return RequestApproval.objects.create(
            request=request,
            step=step,
            step_order=step.order,
            version=request.version,
            approver=resolve_approver(step, request),
            status=RequestApproval.Status.PENDING,
        )

    return None


def _open_court_approval(step, request):
    """Open a step routed by a court action at the request's establishment.

    The approval names no approver: everyone allowed the step's decisions
    there sees it, and any of them may decide (``REG-23a``, ``RLE-05``).
    Routing fails when no one but the requester holds the step's action
    there, so a request never waits on no one.
    """
    if not court_actions.decision_actions(step.court_action):
        raise ApprovalRoutingError(
            f"Step {step.order} of {step.request_type.code} names {step.court_action!r}, "
            "which is not an action that decides requests."
        )
    establishment_id = establishment_for(request)
    holders = court.action_holders(establishment_id, step.court_action)
    if not holders.exclude(pk=request.requester_id).exists():
        raise ApprovalRoutingError(
            f"No one is allowed {step.court_action} at the court establishment for step "
            f"{step.order} of {step.request_type.code}."
        )
    return RequestApproval.objects.create(
        request=request,
        step=step,
        step_order=step.order,
        version=request.version,
        court_action=step.court_action,
        establishment_id=establishment_id,
        status=RequestApproval.Status.PENDING,
    )


def create_first_approval_step(request):
    """Create the first pending approval for a freshly submitted request."""
    return get_or_create_next_step(request)


# ---------------------------------------------------------------------------
# Lifecycle
# ---------------------------------------------------------------------------
def create_request(*, request_type, requester, data, files=None, file_ids=None, submit=True):
    """Create a request (and its documents) and optionally submit it.

    ``files`` are uploads, stored here. ``file_ids`` are files the caller has
    already stored through ``apps.files`` (a registration document, say); they
    are only linked, and stay the caller's to clean up if this fails.

    Uploads are stored through ``apps.files`` *before* the request is
    created, outside the transaction, and deleted again if creating or
    submitting the request fails. The order matters: storage writes are not
    transactional, so the only way to undo them is to still hold the
    committed ``File`` rows when the request's transaction rolls back.
    """
    stored_ids = request_documents.store_documents(
        files or [], requester=requester, request_type=request_type
    )
    try:
        return _create_request(
            request_type=request_type,
            requester=requester,
            data=data,
            file_ids=[*(file_ids or []), *stored_ids],
            submit=submit,
        )
    except Exception:
        request_documents.discard_documents(stored_ids)
        raise


@transaction.atomic
def _create_request(*, request_type, requester, data, file_ids, submit):
    """Create the request and link its already-stored documents, atomically."""
    request = Request.objects.create(
        request_number=next_request_number(),
        request_type=request_type,
        requester=requester,
        data=data,
        status=Request.Status.DRAFT,
    )
    # bulk_create bypasses save(), so the audit fields are set explicitly.
    RequestDocument.objects.bulk_create(
        [
            RequestDocument(
                request=request,
                file_id=file_id,
                created_by=requester,
                updated_by=requester,
            )
            for file_id in file_ids
        ]
    )
    if submit:
        submit_request(request)
    return request


@transaction.atomic
def submit_request(request):
    """Move a draft request into the pending state and route the first step."""
    if request.status != Request.Status.DRAFT:
        raise InvalidRequestStateError(
            f"Only draft requests can be submitted (current status: {request.status})."
        )

    request.status = Request.Status.PENDING
    request.current_step = 0
    request.save(update_fields=["status", "current_step", "updated_at"])

    _advance(request)
    return request


def _advance(request):
    """Open the request's next step, or approve it when no step remains.

    A routing failure is not "no steps left" (spec 0010 RQ-7), so it is
    caught here rather than returned as ``None``: approving would accept the
    request with nobody having decided it. For an open type it is raised
    (``409 E02003``) and the caller may retry. For a closed type, such as a
    registration raised by ``apps.users``, the request stays ``pending`` with
    no pending approval (**unrouted**) until ``route_unrouted_requests``
    opens the step, so it is never refused and never lost.
    """
    try:
        approval = get_or_create_next_step(request)
    except ApprovalRoutingError as exc:
        if request.request_type.api_submittable:
            raise
        logger.warning(
            "event=REQUEST_UNROUTED request=%s type=%s reason=%s",
            request.request_number,
            request.request_type.code,
            exc.detail,
        )
        return
    if approval is None:
        _finalize_approved(request)
    else:
        request.current_step = approval.step_order
        request.save(update_fields=["current_step", "updated_at"])


def _finalize_approved(request):
    """Mark a request approved and run its post-approval hook."""
    request.status = Request.Status.APPROVED
    request.save(update_fields=["status", "updated_at"])
    run_post_approval_hooks(request)


@transaction.atomic
def decide(approval, decision, actor, comments=""):
    """Record an approver's decision and advance the request.

    The approval row and its request are locked for the duration of the
    transaction, so concurrent decisions cannot interleave and the hook runs
    in the same atomic block as the status change.
    """
    if decision not in RequestApproval.DECISIONS:
        raise InvalidApprovalStateError(
            f"Decision must be one of {', '.join(RequestApproval.DECISIONS)}."
        )

    approval = (
        RequestApproval.objects.select_for_update()
        .select_related("request", "request__request_type")
        .get(pk=approval.pk)
    )
    request = approval.request

    if approval.status != RequestApproval.Status.PENDING:
        raise InvalidApprovalStateError(
            f"Approval has already been {approval.status} and cannot be decided again."
        )
    access.require_decision(actor, approval, decision)
    if request.status != Request.Status.PENDING:
        raise InvalidRequestStateError(
            f"The request is {request.status} and is no longer awaiting approval."
        )
    if approval.step_order != request.current_step or approval.version != request.version:
        raise InvalidApprovalStateError("Only the current approval step can be acted upon.")

    approval.status = decision
    approval.comments = comments or ""
    approval.decided_at = timezone.now()
    # On a step routed by a court action, whoever decides becomes the approver
    # of record: the trail, the hooks and the requester all read it there.
    approval.approver = actor
    approval.save(update_fields=["approver", "status", "comments", "decided_at", "updated_at"])

    if decision == RequestApproval.Status.REJECTED:
        request.status = Request.Status.REJECTED
        request.save(update_fields=["status", "updated_at"])
        run_rejection_hooks(request, approval)
        return approval

    _advance(request)
    return approval


@transaction.atomic
def resubmit(request, actor=None, data=None, file_ids=None):
    """Resubmit a rejected request, starting a new approval round.

    The same request row goes back for approval, so its id stays stable
    across rounds; only ``version`` moves on. A requester correcting what the
    approver objected to passes the corrected ``data`` (validated against the
    type's schema, as at submit time) and ``file_ids`` of documents already
    stored through ``apps.files``. ``file_ids`` replaces the request's
    documents: the old ``RequestDocument`` links go, the ``File`` rows stay.
    Either left as ``None`` keeps what the request already holds.
    """
    request = Request.objects.select_for_update().get(pk=request.pk)
    if request.status != Request.Status.REJECTED:
        raise InvalidRequestStateError(
            f"Only rejected requests can be resubmitted (current status: {request.status})."
        )

    if data is not None:
        validate_against_schema(request.request_type.schema, data)
        request.data = data

    if file_ids is not None:
        request.documents.all().delete()
        # bulk_create bypasses save(), so the audit fields are set explicitly.
        RequestDocument.objects.bulk_create(
            [
                RequestDocument(
                    request=request,
                    file_id=file_id,
                    created_by=actor,
                    updated_by=actor,
                )
                for file_id in file_ids
            ]
        )

    request.version += 1
    request.status = Request.Status.PENDING
    request.current_step = 0
    request.save(update_fields=["version", "status", "current_step", "data", "updated_at"])

    _advance(request)
    return request


@transaction.atomic
def cancel(request, actor=None):
    """Cancel a draft, pending or rejected request."""
    request = Request.objects.select_for_update().get(pk=request.pk)
    if request.status not in (
        Request.Status.DRAFT,
        Request.Status.PENDING,
        Request.Status.REJECTED,
    ):
        raise InvalidRequestStateError(f"A {request.status} request cannot be cancelled.")

    request.approvals.filter(status=RequestApproval.Status.PENDING).update(
        status=RequestApproval.Status.SKIPPED,
        decided_at=timezone.now(),
        comments="Request cancelled by the requester.",
    )
    request.status = Request.Status.CANCELLED
    request.save(update_fields=["status", "updated_at"])
    return request


# ---------------------------------------------------------------------------
# Unrouted requests (spec 0010 RQ-7)
# ---------------------------------------------------------------------------
def unrouted_requests():
    """Return the pending requests with no pending approval in their current round."""
    waiting = RequestApproval.objects.filter(
        request=OuterRef("pk"),
        version=OuterRef("version"),
        status=RequestApproval.Status.PENDING,
    )
    return Request.objects.filter(status=Request.Status.PENDING).exclude(Exists(waiting))


def route_unrouted_requests():
    """Open the next step of every unrouted request; return how many were routed.

    Each request is locked and checked again, so a run never races a
    decision, a cancellation or another run. It never approves a request: one
    with no step left is logged for an administrator and left as it is.
    While any request is still unrouted, the count is logged at ``ERROR`` on
    every run, so the alert repeats until an approver exists.
    """
    routed = 0
    for pk in list(unrouted_requests().values_list("pk", flat=True)):
        with transaction.atomic():
            request = (
                unrouted_requests()
                .select_for_update(of=("self",))
                .select_related("request_type", "requester")
                .filter(pk=pk)
                .first()
            )
            if request is None:
                continue
            try:
                approval = get_or_create_next_step(request)
            except ApprovalRoutingError as exc:
                logger.warning(
                    "event=REQUEST_STILL_UNROUTED request=%s reason=%s",
                    request.request_number,
                    exc.detail,
                )
                continue
            if approval is None:
                logger.error(
                    "event=REQUEST_UNROUTED_NO_STEP request=%s: no approval step remains; "
                    "an administrator must close it.",
                    request.request_number,
                )
                continue
            request.current_step = approval.step_order
            request.save(update_fields=["current_step", "updated_at"])
            routed += 1

    remaining = unrouted_requests().count()
    if remaining:
        logger.error(
            "event=REQUESTS_UNROUTED count=%s: no approver can be resolved for them yet.",
            remaining,
        )
    return routed
