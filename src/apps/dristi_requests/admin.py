"""Admin configuration for the request workflow."""

from django import forms
from django.contrib import admin

from apps.core.mixins import AuditUserAdminMixin
from apps.organizations import selectors as court

from . import court_actions, services
from .models import (
    ApprovalStep,
    Request,
    RequestApproval,
    RequestDocument,
    RequestType,
)


class ApprovalStepForm(forms.ModelForm):
    """Refuses to switch a step to a court action no one holds (spec 0010 RQ-3).

    A deployment moves a step from its group to a court action only once an
    active employee holds the action at the court establishment, so requests
    never start waiting on no one. Only setting or changing ``court_action``
    is checked: other edits of a step already on an action are not blocked
    when its holders leave (``dristi_requests.W001`` reports that).
    """

    class Meta:
        """Meta options."""

        model = ApprovalStep
        fields = "__all__"

    def clean(self):
        """Refuse a new ``court_action`` nobody holds at the court establishment."""
        cleaned = super().clean()
        code = cleaned.get("court_action")
        if code and "court_action" in self.changed_data and not self._held(code):
            self.add_error(
                "court_action",
                f"No active employee holds {code} at the court establishment yet. Give it to a "
                "court role and assign that role first.",
            )
        return cleaned

    @staticmethod
    def _held(code):
        establishment = services.routing_establishment()
        if establishment is None or not court_actions.decision_actions(code):
            return False
        return court.action_holders(establishment.pk, code).exists()


class ApprovalStepInline(admin.TabularInline):
    """Inline editor for a request type's approval steps."""

    model = ApprovalStep
    form = ApprovalStepForm
    extra = 1
    fields = ("order", "approver_role", "approver_group", "court_action", "condition")


@admin.register(RequestType)
class RequestTypeAdmin(AuditUserAdminMixin, admin.ModelAdmin):
    """Admin configuration for request types."""

    list_display = ("code", "name", "min_documents", "api_submittable", "is_active", "created_at")
    list_filter = ("is_active", "api_submittable")
    search_fields = ("code", "name")
    readonly_fields = ("id", "created_at", "updated_at")
    inlines = [ApprovalStepInline]


@admin.register(ApprovalStep)
class ApprovalStepAdmin(AuditUserAdminMixin, admin.ModelAdmin):
    """Admin configuration for approval step templates."""

    form = ApprovalStepForm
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
        "establishment_id",
        "approver",
        "status",
        "comments",
        "decided_at",
    )
    # How the approval was routed is fixed when it opens (spec 0010 RQ-3).
    readonly_fields = ("court_action", "establishment_id", "decided_at")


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
    """Admin configuration for approvals.

    An administrator may reassign a group approval's ``approver`` when they
    can no longer act (spec 0010 RQ-3). ``court_action`` and
    ``establishment_id`` are read-only, so an approval is never turned from a
    group approval into a court-action approval, or back, by hand.
    """

    list_display = ("request", "version", "step_order", "approver", "status", "decided_at")
    list_filter = ("status",)
    search_fields = ("request__request_number", "request__id", "approver__email")
    raw_id_fields = ("approver",)
    readonly_fields = ("id", "court_action", "establishment_id", "created_at", "updated_at")


@admin.register(RequestDocument)
class RequestDocumentAdmin(AuditUserAdminMixin, admin.ModelAdmin):
    """Admin configuration for request documents."""

    list_display = ("id", "request", "file", "created_at")
    list_select_related = ("request", "file")
    search_fields = ("request__id", "file__file_name")
    raw_id_fields = ("request", "file")
    readonly_fields = ("id", "created_at", "updated_at")
