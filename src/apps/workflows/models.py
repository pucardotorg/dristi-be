"""The pending-task store (spec 0041 #2): the task slice of 0011.

``TaskDefinition`` is the template a module seeds once; ``CaseTask`` is one
live task on one case; ``CaseTaskUser`` the users who may act on it. The 0011
engine adds its own fields (``visit``, ``template``, claiming, retries) by a
later migration; nothing here depends on them.
"""

import re

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from apps.core.models import BaseAuditableModel, BaseModel

from .enums import (
    CaseSide,
    ClosedReason,
    ReferenceType,
    TaskCategory,
    TaskSide,
    TaskStatus,
    TaskVisibility,
)

# A ``{variable}`` placeholder in a name or link template (attribute 1, 7).
_VARIABLE = re.compile(r"\{(\w+)\}")


class TaskDefinition(BaseModel, BaseAuditableModel):
    """The template for one kind of task (0011 #2.5).

    Every task in this slice is a human task; ``handler_path`` and
    ``task_type`` land with automatic tasks. Seeded from
    ``data/seed/core/workflows/task_definitions.toml`` (spec 0025).
    """

    task_key = models.CharField(max_length=64, unique=True)
    name = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    action_label = models.CharField(max_length=64)
    side = models.CharField(max_length=16, choices=TaskSide.choices)
    category = models.CharField(max_length=16, choices=TaskCategory.choices, blank=True)
    visibility = models.CharField(max_length=16, choices=TaskVisibility.choices)
    link = models.CharField(max_length=255)
    config_schema = models.JSONField(default=dict, blank=True)

    def __str__(self):
        return self.task_key

    def clean(self):
        """Apply 0011's rules the database cannot express (#2.1).

        A citizen-side task has a category and no other does; every
        ``{variable}`` in the name and link is declared in ``config_schema``.
        """
        super().clean()
        errors = {}
        if self.side == TaskSide.CITIZEN and not self.category:
            errors["category"] = "A citizen-side task needs a category."
        if self.side != TaskSide.CITIZEN and self.category:
            errors["category"] = "Only a citizen-side task has a category."
        declared = set((self.config_schema or {}).get("properties", {}))
        used = set(_VARIABLE.findall(self.name)) | set(_VARIABLE.findall(self.link))
        missing = sorted(used - declared)
        if missing:
            errors["config_schema"] = f"Undeclared template variable(s): {', '.join(missing)}."
        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        """Validate before saving, so a bad seed or admin edit is refused."""
        self.full_clean()
        super().save(*args, **kwargs)


class CaseTask(BaseModel, BaseAuditableModel):
    """One live task on one case (0011 #2.10, handover §1).

    Inherits ``BaseAuditableModel``, so every status change is in history.
    ``name`` and ``link`` are rendered from ``context`` at open and frozen;
    overdue is computed at read, never stored (#2.2).
    """

    case = models.ForeignKey("cases.Case", on_delete=models.CASCADE, related_name="tasks")
    task = models.ForeignKey(TaskDefinition, on_delete=models.PROTECT)
    reference_type = models.CharField(max_length=32, choices=ReferenceType.choices, blank=True)
    reference_id = models.UUIDField(null=True, blank=True)
    name = models.CharField(max_length=255)
    link = models.CharField(max_length=255)
    status = models.CharField(max_length=16, choices=TaskStatus.choices, default=TaskStatus.OPEN)
    court_id = models.UUIDField(null=True, blank=True, db_index=True)
    side = models.CharField(max_length=16, choices=CaseSide.choices, blank=True)
    due_date = models.DateField(null=True, blank=True)
    completed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    completed_at = models.DateTimeField(null=True, blank=True)
    closed_reason = models.CharField(max_length=32, choices=ClosedReason.choices, blank=True)
    archived_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    archived_at = models.DateTimeField(null=True, blank=True)
    context = models.JSONField(default=dict)
    result_payload = models.JSONField(default=dict, blank=True)

    class Meta(BaseModel.Meta):
        """Meta options."""

        constraints = [
            # One actionable (open or archived) task of a kind per referenced
            # thing, in a case: archiving must not let a second one open
            # alongside it. ``case`` is added to 0011's constraint because an
            # advocate slot repeats across cases (D6).
            models.UniqueConstraint(
                fields=["case", "task", "reference_type", "reference_id"],
                condition=models.Q(status__in=(TaskStatus.OPEN, TaskStatus.ARCHIVED))
                & models.Q(reference_id__isnull=False),
                name="workflows_case_task_one_actionable_per_reference",
            ),
            # A reference is set as a pair, or not at all.
            models.CheckConstraint(
                condition=(models.Q(reference_id__isnull=True) & models.Q(reference_type=""))
                | (models.Q(reference_id__isnull=False) & ~models.Q(reference_type="")),
                name="workflows_case_task_reference_pair",
            ),
        ]
        indexes = [
            models.Index(fields=["case", "status"]),
            models.Index(fields=["task", "status"]),
        ]

    def __str__(self):
        return f"{self.task_id} on {self.case_id} ({self.status})"


class CaseTaskUser(BaseModel):
    """A user who may act on a task (attribute 5, D5).

    Replaces 0011's ``ArrayField``: local tests run on SQLite, which has none,
    and the ``(user, task)`` index serves "my tasks".
    """

    task = models.ForeignKey(CaseTask, on_delete=models.CASCADE, related_name="task_users")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="case_tasks"
    )

    class Meta(BaseModel.Meta):
        """Meta options."""

        constraints = [
            models.UniqueConstraint(
                fields=["task", "user"], name="workflows_case_task_user_unique"
            ),
        ]
        indexes = [models.Index(fields=["user", "task"])]

    def __str__(self):
        return f"{self.user_id} on task {self.task_id}"
