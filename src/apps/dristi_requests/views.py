"""API views for the generic request and approval workflow.

Every endpoint runs the default gates (spec 0040 #2): none opts out (spec
0010 Access). Who may see and do what is decided in ``access``.
"""

from django.core.exceptions import ValidationError as DjangoValidationError
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import APIException
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.api import errors as api_errors
from apps.api.schema import error_responses
from apps.files.services import FileNotFound

from . import access, errors, services
from .documents import open_document
from .models import Request, RequestApproval, RequestDocument, RequestType
from .serializers import (
    DecisionSerializer,
    GenericRequestCreateSerializer,
    RequestApprovalDetailSerializer,
    RequestApprovalSerializer,
    RequestDetailSerializer,
    RequestSerializer,
    RequestTypeSerializer,
)

# Detail routes only match UUIDs. Requests are mounted at the app's prefix
# root, so a permissive lookup would let ``<prefix>/approvals/`` or any typo
# be read as a request id instead of a 404 from the right route.
UUID_REGEX = "[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"

REQUEST_NUMBER_PARAMETER = OpenApiParameter(
    name="request_number",
    type=OpenApiTypes.STR,
    description="Filter by request number (exact, case-insensitive), e.g. KL-REQ-00001.",
)


class DocumentTooLargeToServe(APIException):  # noqa: N818
    """Raised when a stored document exceeds the configured read limit."""

    status_code = errors.DOCUMENT_TOO_LARGE.status
    default_detail = errors.DOCUMENT_TOO_LARGE.message
    default_code = errors.DOCUMENT_TOO_LARGE.code


class RequestTypeViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    """List available request types and their schemas."""

    serializer_class = RequestTypeSerializer
    queryset = RequestType.objects.active().prefetch_related("approval_steps")
    lookup_url_kwarg = "request_type_id"
    lookup_value_regex = UUID_REGEX


@extend_schema_view(
    list=extend_schema(parameters=[REQUEST_NUMBER_PARAMETER]),
    retrieve=extend_schema(responses=RequestDetailSerializer),
    create=extend_schema(
        responses={
            201: RequestDetailSerializer,
            **error_responses(
                errors.INVALID_ATTRIBUTES.example(
                    "attributes: 'reason' is required.", field="attributes"
                ),
                errors.INVALID_DOCUMENTS.example(
                    "At most 10 documents can be attached, got 11.", field="documents"
                ),
                errors.REQUEST_TYPE_CLOSED,
                errors.APPROVAL_ROUTING.example(
                    "No eligible approver found for step 1 of LEAVE_REQUEST."
                ),
                errors.REQUEST_NUMBERING_NOT_CONFIGURED,
            ),
        },
    ),
    approvals=extend_schema(
        # Explicit id: the default collides with RequestApprovalViewSet.list
        # (``/dristi-requests/approvals/``).
        operation_id="v1_dristi_requests_request_approvals_list",
    ),
    resubmit=extend_schema(
        request=None,
        responses={
            200: RequestDetailSerializer,
            **error_responses(
                errors.INVALID_REQUEST_STATE.example(
                    "Only rejected requests can be resubmitted (current status: pending)."
                ),
                errors.REQUEST_TYPE_CLOSED,
                errors.APPROVAL_ROUTING.example(
                    "No eligible approver found for step 1 of LEAVE_REQUEST."
                ),
            ),
        },
    ),
    cancel=extend_schema(
        request=None,
        responses={
            200: RequestDetailSerializer,
            **error_responses(
                errors.INVALID_REQUEST_STATE.example("A approved request cannot be cancelled."),
                errors.REQUEST_TYPE_CLOSED,
            ),
        },
    ),
)
class RequestViewSet(
    mixins.CreateModelMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    """Submitter-side request API: a request is read and acted on by its requester only."""

    lookup_url_kwarg = "request_id"
    lookup_value_regex = UUID_REGEX
    # The approval trail is short and returned whole.
    unpaginated_actions = {"approvals"}

    def get_queryset(self):
        """Return the caller's own requests.

        Admin flags grant nothing here (spec 0040 A-10): staff read requests in
        the Django admin, and approvers through ``approvals/``.
        """
        queryset = access.visible_requests(
            getattr(self.request, "user", None),
            Request.objects.select_related("request_type", "requester").prefetch_related(
                "documents__file__user", "approvals__approver"
            ),
        )
        request_number = self.request.query_params.get("request_number")
        if self.action == "list" and request_number:
            queryset = queryset.filter(request_number__iexact=request_number.strip())
        return queryset

    def get_serializer_class(self):
        """Return the serializer matching the current action."""
        if self.action == "create":
            return GenericRequestCreateSerializer
        if self.action == "retrieve":
            return RequestDetailSerializer
        if self.action == "approvals":
            return RequestApprovalSerializer
        return RequestSerializer

    def create(self, request, *args, **kwargs):
        """Create and submit a request of an open type (multipart)."""
        # A closed type is refused before its data is validated, so the
        # answer does not depend on what was sent with it. An unknown or
        # inactive type is left to the serializer (400 on ``request_type``).
        code = request.data.get("request_type")
        request_type = (
            RequestType.objects.active().filter(code=code).first()
            if isinstance(code, str)
            else None
        )
        if request_type is not None:
            access.require_open_type(request.user, request_type)
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        instance = serializer.save()
        output = RequestDetailSerializer(instance, context=self.get_serializer_context())
        return Response(output.data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["get"])
    def approvals(self, request, request_id=None):
        """Return the approval trail for a request."""
        instance = self.get_object()
        queryset = instance.approvals.select_related("approver").all()
        serializer = RequestApprovalSerializer(
            queryset, many=True, context=self.get_serializer_context()
        )
        return Response(serializer.data)

    @action(detail=True, methods=["post"])
    def resubmit(self, request, request_id=None):
        """Resubmit a rejected request, starting a new approval round."""
        instance = self._get_own_request()
        services.resubmit(instance, actor=request.user)
        instance.refresh_from_db()
        serializer = RequestDetailSerializer(instance, context=self.get_serializer_context())
        return Response(serializer.data)

    @action(detail=True, methods=["post"])
    def cancel(self, request, request_id=None):
        """Cancel a draft, pending or rejected request."""
        instance = self._get_own_request()
        services.cancel(instance, actor=request.user)
        instance.refresh_from_db()
        serializer = RequestDetailSerializer(instance, context=self.get_serializer_context())
        return Response(serializer.data)

    def _get_own_request(self):
        """Return the request being acted on: the caller's own, of an open type."""
        instance = self.get_object()
        access.require_requester(self.request.user, instance)
        access.require_open_type(self.request.user, instance.request_type)
        return instance


@extend_schema_view(
    list=extend_schema(
        parameters=[
            OpenApiParameter(
                name="status",
                type=OpenApiTypes.STR,
                many=True,
                enum=[choice.value for choice in RequestApproval.Status],
                description="Filter by approval status; repeat for multiple values. "
                "Defaults to pending.",
            ),
            REQUEST_NUMBER_PARAMETER,
        ],
    ),
    retrieve=extend_schema(responses=RequestApprovalDetailSerializer),
    decide=extend_schema(
        request=DecisionSerializer,
        responses={
            200: RequestApprovalDetailSerializer,
            **error_responses(
                api_errors.REQUIRED.example("A reason is required to reject.", field="comments"),
                errors.INVALID_APPROVAL_STATE.example(
                    "Approval has already been approved and cannot be decided again."
                ),
                errors.INVALID_REQUEST_STATE.example(
                    "The request is cancelled and is no longer awaiting approval."
                ),
                errors.COURT_ACTION_REQUIRED,
                errors.APPROVAL_ROUTING.example(
                    "No eligible approver found for step 2 of LEAVE_REQUEST."
                ),
            ),
        },
    ),
)
class RequestApprovalViewSet(
    mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet
):
    """Approver-side API: pending queue, decision history, and decide().

    No ``IsCourtEmployee`` gate (spec 0010 Access): a group approval's assigned
    approver need not be an employee. Anyone with nothing to decide gets an
    empty list.
    """

    lookup_url_kwarg = "approval_id"
    lookup_value_regex = UUID_REGEX

    def get_queryset(self):
        """Return the approvals visible to the caller, filtered by status (pending by default).

        Their queue (pending approvals they may decide) and their history
        (approvals they decided): ``access.visible_approvals``.
        """
        queryset = access.visible_approvals(
            getattr(self.request, "user", None),
            RequestApproval.objects.select_related(
                "request", "request__request_type", "request__requester", "approver"
            ).prefetch_related("request__documents__file__user"),
        )
        statuses = self.request.query_params.getlist("status")
        if statuses:
            queryset = queryset.filter(status__in=statuses)
        elif self.action == "list":
            queryset = queryset.filter(status=RequestApproval.Status.PENDING)
        request_number = self.request.query_params.get("request_number")
        if self.action == "list" and request_number:
            queryset = queryset.filter(request__request_number__iexact=request_number.strip())
        return queryset

    def get_serializer_class(self):
        """Return the serializer matching the current action."""
        if self.action == "retrieve":
            return RequestApprovalDetailSerializer
        return RequestApprovalSerializer

    @action(detail=True, methods=["post"])
    def decide(self, request, approval_id=None):
        """Approve or reject an approval in the caller's queue (checked by ``services.decide``)."""
        approval = self.get_object()
        serializer = DecisionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        approval = services.decide(
            approval,
            serializer.validated_data["decision"],
            actor=request.user,
            comments=serializer.validated_data.get("comments", ""),
        )
        approval.refresh_from_db()
        output = RequestApprovalDetailSerializer(approval, context=self.get_serializer_context())
        return Response(output.data)


class RequestDocumentDownloadView(APIView):
    """Download a document attached to a request, with authorization checks."""

    @extend_schema(
        operation_id="requests_documents_download",
        responses={
            (200, "application/octet-stream"): OpenApiTypes.BINARY,
            **error_responses(errors.DOCUMENT_TOO_LARGE),
        },
    )
    def get(self, request, request_id, document_id):
        """Stream the document if the caller is allowed to see it.

        Access is decided here, by the request's own rules, before
        ``apps.files`` is asked for anything: that module has no access model
        of its own, so a file is never served by ``file_id`` alone.
        """
        document = get_object_or_404(
            RequestDocument.objects.select_related("request"),
            pk=document_id,
            request_id=request_id,
        )
        if not access.can_download(request.user, document):
            raise Http404

        try:
            stream, metadata = open_document(document)
        except FileNotFound:
            raise Http404 from None
        except DjangoValidationError:
            raise DocumentTooLargeToServe() from None

        return FileResponse(
            stream,
            as_attachment=True,
            filename=metadata["file_name"],
            content_type=metadata["content_type"],
        )
