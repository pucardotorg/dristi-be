"""Admin configuration for the request workflow."""

from django.contrib import admin

from apps.core.mixins import AuditUserAdminMixin

from .models import (
    ApprovalStep,
    Request,
    RequestApproval,
    RequestDocument,
    RequestType,
)


class ApprovalStepInline(admin.TabularInline):
    """Inline editor for a request type's approval steps."""

    model = ApprovalStep
    extra = 1
    fields = ("order", "approver_role", "approver_group", "court_action", "condition")


@admin.register(RequestType)
class RequestTypeAdmin(AuditUserAdminMixin, admin.ModelAdmin):
    """Admin configuration for request types."""

    list_display = ("code", "name", "min_documents", "is_active", "created_at")
    list_filter = ("is_active",)
    search_fields = ("code", "name")
    readonly_fields = ("id", "created_at", "updated_at")
    inlines = [ApprovalStepInline]


@admin.register(ApprovalStep)
class ApprovalStepAdmin(AuditUserAdminMixin, admin.ModelAdmin):
    """Admin configuration for approval step templates."""

    list_display = ("request_type", "order", "approver_role", "approver_group", "court_action")
    list_filter = ("request_type",)
    readonly_fields = ("id", "created_at", "updated_at")


class RequestDocumentInline(admin.TabularInline):
    """Inline listing of a request's documents."""

    model = RequestDocument
    extra = 0
    fields = ("file", "created_at")
    # Uploads go through apps.files, so the file is picked by id, never via a
    # select over every stored file.
    raw_id_fields = ("file",)
    readonly_fields = ("created_at",)


class RequestApprovalInline(admin.TabularInline):
    """Inline listing of a request's approval trail."""

    model = RequestApproval
    extra = 0
    fields = (
        "version",
        "step_order",
        "court_action",
        "approver",
        "status",
        "comments",
        "decided_at",
    )
    readonly_fields = ("decided_at",)


@admin.register(Request)
class RequestAdmin(AuditUserAdminMixin, admin.ModelAdmin):
    """Admin configuration for requests."""

    list_display = (
        "request_number",
        "id",
        "request_type",
        "requester",
        "status",
        "version",
        "current_step",
        "created_at",
    )
    list_filter = ("status", "request_type")
    search_fields = ("request_number", "id", "requester__email")
    readonly_fields = ("id", "request_number", "created_at", "updated_at")
    inlines = [RequestDocumentInline, RequestApprovalInline]

    def has_add_permission(self, request):
        """Requests are created by ``services.create_request`` only, which numbers them."""
        return False


@admin.register(RequestApproval)
class RequestApprovalAdmin(AuditUserAdminMixin, admin.ModelAdmin):
    """Admin configuration for approvals."""

    list_display = ("request", "version", "step_order", "approver", "status", "decided_at")
    list_filter = ("status",)
    search_fields = ("request__request_number", "request__id", "approver__email")
    readonly_fields = ("id", "created_at", "updated_at")


@admin.register(RequestDocument)
class RequestDocumentAdmin(AuditUserAdminMixin, admin.ModelAdmin):
    """Admin configuration for request documents."""

    list_display = ("id", "request", "file", "created_at")
    list_select_related = ("request", "file")
    search_fields = ("request__id", "file__file_name")
    raw_id_fields = ("request", "file")
    readonly_fields = ("id", "created_at", "updated_at")
