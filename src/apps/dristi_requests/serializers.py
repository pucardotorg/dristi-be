"""Serializers for the generic request and approval workflow."""

import json

from django.urls import reverse
from rest_framework import serializers

from apps.api import errors as api_errors
from apps.users.models import User

from . import access, errors, services
from .documents import validate_documents
from .models import (
    ApprovalStep,
    Request,
    RequestApproval,
    RequestDocument,
    RequestType,
)
from .schema import SchemaValidationError, validate_against_schema


class ApprovalStepSerializer(serializers.ModelSerializer):
    """Read-only serializer for approval step templates."""

    approver_group = serializers.SlugRelatedField(slug_field="name", read_only=True)

    class Meta:
        """Meta options."""

        model = ApprovalStep
        fields = ["id", "order", "approver_role", "approver_group", "court_action", "condition"]


class RequestTypeSerializer(serializers.ModelSerializer):
    """Serializer used for dynamic form rendering on the client."""

    approval_steps = ApprovalStepSerializer(many=True, read_only=True)

    class Meta:
        """Meta options."""

        model = RequestType
        fields = [
            "id",
            "code",
            "name",
            "description",
            "schema",
            "min_documents",
            "api_submittable",
            "is_active",
            "approval_steps",
        ]


class ApproverSerializer(serializers.ModelSerializer):
    """Minimal representation of a user acting as approver or requester."""

    class Meta:
        """Meta options."""

        model = User
        fields = ["id", "name", "mobile_number", "email"]


class RequestDocumentSerializer(serializers.ModelSerializer):
    """Serializer for request documents (metadata plus download URL).

    Metadata is read from the ``apps.files`` record. ``file_id`` is the
    handle consuming modules persist (spec 0014), e.g. a profile storing the
    approved bar certificate, or eSign signing it.
    """

    file_id = serializers.UUIDField(read_only=True)
    filename = serializers.CharField(source="file.file_name", read_only=True)
    content_type = serializers.CharField(source="file.content_type", read_only=True)
    file_size = serializers.IntegerField(source="file.file_size", read_only=True)
    file_type = serializers.CharField(source="file.file_type", read_only=True)
    uploaded_by = ApproverSerializer(source="file.user", read_only=True)
    uploaded_at = serializers.DateTimeField(source="file.created_at", read_only=True)
    download_url = serializers.SerializerMethodField()

    class Meta:
        """Meta options."""

        model = RequestDocument
        fields = [
            "id",
            "file_id",
            "filename",
            "content_type",
            "file_size",
            "file_type",
            "download_url",
            "uploaded_by",
            "uploaded_at",
        ]

    def get_download_url(self, obj) -> str:
        """Return the authorization-checked download path for the document."""
        url = reverse("request-document-download", args=[obj.request_id, obj.pk])
        request = self.context.get("request")
        return request.build_absolute_uri(url) if request else url


class RequestApprovalSerializer(serializers.ModelSerializer):
    """Serializer for a single approval entry in a request's trail.

    On a step routed by a court action, ``approver`` is null until someone
    decides, and ``court_action`` and ``establishment_id`` say who may.
    """

    approver = ApproverSerializer(read_only=True, allow_null=True)

    class Meta:
        """Meta options."""

        model = RequestApproval
        fields = [
            "id",
            "request",
            "step_order",
            "version",
            "approver",
            "court_action",
            "establishment_id",
            "status",
            "comments",
            "decided_at",
            "created_at",
        ]
        read_only_fields = fields


class RequestSerializer(serializers.ModelSerializer):
    """Serializer for reading requests."""

    request_type = serializers.SlugRelatedField(slug_field="code", read_only=True)
    requester = ApproverSerializer(read_only=True)
    documents = RequestDocumentSerializer(many=True, read_only=True)

    class Meta:
        """Meta options."""

        model = Request
        fields = [
            "id",
            "request_number",
            "request_type",
            "requester",
            "data",
            "status",
            "version",
            "current_step",
            "documents",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


def _caller(serializer):
    request = serializer.context.get("request")
    return getattr(request, "user", None)


class RequestDetailSerializer(RequestSerializer):
    """Request serializer that also embeds the approval trail.

    ``allowed_actions`` lists what the caller may do now (``cancel``,
    ``resubmit``), from the same checks the endpoints make (spec 0040 A-8).
    """

    approvals = RequestApprovalSerializer(many=True, read_only=True)
    allowed_actions = serializers.SerializerMethodField()

    class Meta(RequestSerializer.Meta):
        """Meta options."""

        fields = [*RequestSerializer.Meta.fields, "approvals", "allowed_actions"]
        read_only_fields = fields

    def get_allowed_actions(self, obj) -> list[str]:
        """Return what the caller may do to the request now."""
        return access.request_actions(_caller(self), obj)


class RequestApprovalDetailSerializer(RequestApprovalSerializer):
    """Approval serializer with the nested request (data + documents).

    ``allowed_actions`` lists the decisions the caller may take now
    (``approve``, ``reject``), from the same checks ``decide`` makes.
    """

    request = RequestSerializer(read_only=True)
    allowed_actions = serializers.SerializerMethodField()

    class Meta(RequestApprovalSerializer.Meta):
        """Meta options."""

        fields = [*RequestApprovalSerializer.Meta.fields, "allowed_actions"]
        read_only_fields = fields

    def get_allowed_actions(self, obj) -> list[str]:
        """Return the decisions the caller may take on the approval now."""
        return access.approval_actions(_caller(self), obj)


class GenericRequestCreateSerializer(serializers.Serializer):
    """Generic multipart create serializer shared by every request type."""

    request_type = serializers.SlugRelatedField(
        slug_field="code",
        queryset=RequestType.objects.filter(is_active=True),
    )
    attributes = serializers.CharField()
    documents = serializers.ListField(
        child=serializers.FileField(),
        required=False,
        allow_empty=True,
    )

    def validate_attributes(self, value):
        """Parse the attributes JSON string into a dict."""
        try:
            parsed = json.loads(value)
        except (json.JSONDecodeError, TypeError):
            raise serializers.ValidationError("attributes must be a valid JSON object.") from None
        if not isinstance(parsed, dict):
            raise serializers.ValidationError("attributes must be a JSON object.")
        return parsed

    def validate(self, attrs):
        """Validate attributes against the type schema, then the documents.

        Everything is checked here, before ``create()`` uploads anything, so an
        invalid submission never reaches storage.
        """
        request_type = attrs["request_type"]

        try:
            validate_against_schema(request_type.schema, attrs["attributes"])
        except SchemaValidationError as exc:
            raise errors.INVALID_ATTRIBUTES.validation_error({"attributes": exc.errors}) from None

        validate_documents(attrs.get("documents", []), request_type=request_type)
        return attrs

    def create(self, validated_data):
        """Create and submit the request with its documents."""
        return services.create_request(
            request_type=validated_data["request_type"],
            requester=self.context["request"].user,
            data=validated_data["attributes"],
            files=validated_data.get("documents", []),
        )


class DecisionSerializer(serializers.Serializer):
    """Payload for POST /approvals/{id}/decide/."""

    # The schema names this enum DecisionEnum through ENUM_NAME_OVERRIDES.
    decision = serializers.ChoiceField(choices=RequestApproval.DECISIONS)
    comments = serializers.CharField(required=False, allow_blank=True, default="")

    def validate(self, attrs):
        """Require a reason with a rejection: it is what the requester is told."""
        if attrs["decision"] == RequestApproval.Status.REJECTED and not attrs["comments"].strip():
            raise api_errors.REQUIRED.validation_error(
                {"comments": "A reason is required to reject."}
            )
        return attrs
