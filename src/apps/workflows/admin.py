"""Workflows admin (spec 0041 #9).

``TaskDefinition`` is editable; ``CaseTask`` is read-only. Nobody completes or
expires a task from the admin — a stuck task is fixed in its module.
"""

from django.contrib import admin
from simple_history.admin import SimpleHistoryAdmin

from apps.core.mixins import AuditUserAdminMixin

from .models import CaseTask, CaseTaskUser, TaskDefinition


@admin.register(TaskDefinition)
class TaskDefinitionAdmin(AuditUserAdminMixin, SimpleHistoryAdmin):
    """The seeded task templates; editable with model permissions."""

    list_display = ("task_key", "side", "category", "visibility", "action_label")
    list_filter = ("side", "category", "visibility")
    search_fields = ("task_key", "name")
    readonly_fields = ("id", "created_at", "updated_at")


class CaseTaskUserInline(admin.TabularInline):
    """The users who may act on a task, shown read-only on the task."""

    model = CaseTaskUser
    extra = 0
    raw_id_fields = ("user",)
    readonly_fields = ("user",)

    def has_add_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(CaseTask)
class CaseTaskAdmin(AuditUserAdminMixin, SimpleHistoryAdmin):
    """Read-only record of live tasks; the module opens, completes and expires them."""

    list_display = ("id", "task", "case", "status", "reference_type", "reference_id", "created_at")
    list_filter = ("status", "task", "reference_type")
    search_fields = ("case__id", "case__filing_number", "reference_id")
    raw_id_fields = ("case", "task", "completed_by", "archived_by")
    inlines = (CaseTaskUserInline,)
    readonly_fields = (
        "id",
        "case",
        "task",
        "reference_type",
        "reference_id",
        "name",
        "link",
        "status",
        "court_id",
        "side",
        "due_date",
        "completed_by",
        "completed_at",
        "closed_reason",
        "archived_by",
        "archived_at",
        "context",
        "result_payload",
        "created_at",
        "updated_at",
    )

    def has_add_permission(self, request):
        """Tasks are opened by their module only."""
        return False

    def has_delete_permission(self, request, obj=None):
        """Tasks are expired, never deleted."""
        return False
