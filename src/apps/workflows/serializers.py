"""Task API serializers (spec 0041 #6)."""

from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from .enums import TaskCategory, TaskStatus


class TaskFilterSerializer(serializers.Serializer):
    """Query parameters of ``GET /tasks/`` and ``/tasks/counts/`` (#6)."""

    category = serializers.ChoiceField(choices=TaskCategory.choices, required=False)
    task = serializers.ListField(child=serializers.CharField(), required=False)
    status = serializers.ChoiceField(
        choices=TaskStatus.choices, required=False, default=TaskStatus.OPEN
    )
    case = serializers.UUIDField(required=False)
    overdue = serializers.BooleanField(required=False, allow_null=True, default=None)
    mine = serializers.BooleanField(required=False, default=False)
    ordering = serializers.ChoiceField(
        choices=["created_at", "due_date"], required=False, default="created_at"
    )


class TaskSerializer(serializers.Serializer):
    """One task as the list and the archive/restore responses return it (#6).

    Needs ``summaries`` in context: ``{case_id: TaskCaseSummary}`` for the page,
    so the case column costs a fixed number of queries whatever the page size.
    """

    task_id = serializers.UUIDField(source="id")
    task_key = serializers.CharField(source="task.task_key")
    name = serializers.CharField()
    action_label = serializers.CharField(source="task.action_label")
    link = serializers.CharField()
    category = serializers.CharField(source="task.category")
    status = serializers.CharField()
    due_date = serializers.DateField(allow_null=True)
    overdue = serializers.SerializerMethodField()
    created_at = serializers.DateTimeField()
    reference = serializers.SerializerMethodField()
    slot_label = serializers.SerializerMethodField()
    can_act = serializers.SerializerMethodField()
    case = serializers.SerializerMethodField()

    @extend_schema_field(OpenApiTypes.BOOL)
    def get_overdue(self, obj):
        """Overdue is computed at read, never stored (#2.2)."""
        return bool(
            obj.status == TaskStatus.OPEN
            and obj.due_date
            and obj.due_date < timezone.localdate()
        )

    @extend_schema_field(OpenApiTypes.OBJECT)
    def get_reference(self, obj):
        if not obj.reference_id:
            return None
        return {"type": obj.reference_type, "id": str(obj.reference_id)}

    @extend_schema_field(OpenApiTypes.STR)
    def get_slot_label(self, obj):
        return obj.context.get("slot_label")

    @extend_schema_field(OpenApiTypes.BOOL)
    def get_can_act(self, obj):
        # Annotated by ``selectors.visible_tasks``; defaults to False elsewhere.
        return bool(getattr(obj, "can_act", False))

    @extend_schema_field(OpenApiTypes.OBJECT)
    def get_case(self, obj):
        summary = self.context.get("summaries", {}).get(obj.case_id)
        if summary is None:
            return None
        return {
            "case_id": str(summary.id),
            "case_type": summary.case_type,
            "filing_number": summary.filing_number or None,
            "case_number": summary.case_number or None,
            "status": summary.status,
            "title": summary.title,
        }


class TaskCountsSerializer(serializers.Serializer):
    """The ``/tasks/counts/`` response (#6)."""

    by_task = serializers.DictField(child=serializers.IntegerField())
    by_category = serializers.DictField(child=serializers.IntegerField())
