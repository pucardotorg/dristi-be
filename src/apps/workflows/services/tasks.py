"""The task store's one write surface (spec 0041 #4).

Every call runs inside the caller's transaction, so a rolled-back action
leaves its tasks as they were; ``task_opened`` / ``task_closed`` are sent on
commit. Only modules complete tasks — there is no endpoint that does (§20.1,
0011 #7.2). A module never fails because a task is missing: ``complete_for`` /
``expire_for`` return ``None`` / ``[]`` when there is none.
"""

import jsonschema
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.api.errors import BusinessError

from .. import errors, signals
from ..enums import ClosedReason, TaskStatus
from ..models import CaseTask, CaseTaskUser, TaskDefinition

# The statuses an open task can be acted on from: open, or archived by a user
# who put it away without doing the work (#2.4).
_ACTIONABLE = (TaskStatus.OPEN, TaskStatus.ARCHIVED)


def _reference_fields(reference):
    """Split a ``(reference_type, reference_id)`` pair into model fields."""
    if reference is None:
        return "", None
    reference_type, reference_id = reference
    return reference_type, reference_id


def _render(template, context):
    """Render a ``{variable}`` template against ``context`` (attribute 1, 7)."""
    try:
        return template.format(**context)
    except (KeyError, IndexError) as exc:
        raise ValidationError({"context": f"Missing template variable: {exc}."}) from exc


def _validate_context(definition, context):
    """Refuse a context that does not match the definition's JSON Schema (#2.1)."""
    schema = definition.config_schema or {}
    if not schema:
        return
    try:
        jsonschema.validate(instance=context, schema=schema)
    except jsonschema.ValidationError as exc:
        raise ValidationError({"context": exc.message}) from exc


def _emit(signal, task):
    """Send ``signal`` once the caller's transaction commits."""
    transaction.on_commit(lambda: signal.send(sender=CaseTask, task=task))


def _match(case, task_key=None, reference=None, statuses=_ACTIONABLE):
    """Return the tasks of ``case`` matching the filters, in one of ``statuses``.

    Ordered oldest first, so a caller taking ``.first()`` acts on a single,
    deterministic row even if more than one somehow matches.
    """
    qs = CaseTask.objects.filter(case=case, status__in=statuses).order_by("created_at")
    if task_key is not None:
        qs = qs.filter(task__task_key=task_key)
    if reference is not None:
        reference_type, reference_id = _reference_fields(reference)
        qs = qs.filter(reference_type=reference_type, reference_id=reference_id)
    return qs


class TaskService:
    """Open, complete, expire and archive tasks (#4)."""

    @staticmethod
    def open(*, case, task_key, users, reference=None, due_date=None, context=None, side=None):
        """Open one task, or return the open one that already matches (idempotent).

        Idempotent per ``(case, task_key, reference)`` while one is actionable
        (open or archived): the existing task is returned with its users
        refreshed, no duplicate is created, and no new ``task_opened`` is sent.
        An empty ``users`` is allowed — the task exists and shows when someone
        is set (#7).
        """
        context = dict(context or {})
        definition = TaskDefinition.objects.get(task_key=task_key)
        reference_type, reference_id = _reference_fields(reference)

        existing = (
            _match(case, task_key=task_key, reference=reference)
            if reference is not None
            else _match(case, task_key=task_key).filter(reference_id__isnull=True)
        ).first()
        if existing is not None:
            return TaskService.set_users(existing, users)

        _validate_context(definition, context)
        task = CaseTask.objects.create(
            case=case,
            task=definition,
            reference_type=reference_type,
            reference_id=reference_id,
            name=_render(definition.name, context),
            link=_render(definition.link, context),
            status=TaskStatus.OPEN,
            side=side or "",
            due_date=due_date,
            context=context,
        )
        TaskService.set_users(task, users)
        _emit(signals.task_opened, task)
        return task

    @staticmethod
    def complete_for(*, case, task_key, reference, actor=None, payload=None):
        """Complete the open or archived task matching ``reference``, or return ``None``."""
        task = _match(case, task_key=task_key, reference=reference).first()
        if task is None:
            return None
        task.status = TaskStatus.COMPLETED
        task.completed_by = actor
        task.completed_at = timezone.now()
        if payload is not None:
            task.result_payload = payload
        task.updated_by = actor
        task.save(
            update_fields=[
                "status",
                "completed_by",
                "completed_at",
                "result_payload",
                "updated_by",
                "updated_at",
            ]
        )
        _emit(signals.task_closed, task)
        return task

    @staticmethod
    def expire_for(*, case, task_key=None, reference=None, reason):
        """Expire every open or archived task matching the filters; return them."""
        if reason not in ClosedReason.values:
            raise ValidationError({"reason": f"Unknown closed reason: {reason}."})
        tasks = list(_match(case, task_key=task_key, reference=reference))
        now = timezone.now()
        for task in tasks:
            task.status = TaskStatus.EXPIRED
            task.closed_reason = reason
            task.completed_at = now
            task.save(update_fields=["status", "closed_reason", "completed_at", "updated_at"])
            _emit(signals.task_closed, task)
        return tasks

    @staticmethod
    def set_users(task, users):
        """Make the task's users exactly ``users`` (a list of ``User``); idempotent."""
        desired = {user.pk for user in users}
        existing = set(task.task_users.values_list("user_id", flat=True))
        to_remove = existing - desired
        to_add = desired - existing
        if to_remove:
            task.task_users.filter(user_id__in=to_remove).delete()
        if to_add:
            CaseTaskUser.objects.bulk_create(
                [CaseTaskUser(task=task, user_id=user_id) for user_id in to_add]
            )
        return task

    @staticmethod
    def archive(task, *, actor):
        """Put an open task away for everyone who sees it (#6, 0011 #7.6)."""
        if task.status != TaskStatus.OPEN:
            raise BusinessError(errors.TASK_NOT_OPEN)
        task.status = TaskStatus.ARCHIVED
        task.archived_by = actor
        task.archived_at = timezone.now()
        task.updated_by = actor
        task.save(
            update_fields=["status", "archived_by", "archived_at", "updated_by", "updated_at"]
        )
        return task

    @staticmethod
    def restore(task, *, actor):
        """Bring an archived task back to open (#6)."""
        if task.status != TaskStatus.ARCHIVED:
            raise BusinessError(errors.TASK_NOT_OPEN)
        task.status = TaskStatus.OPEN
        task.archived_by = None
        task.archived_at = None
        task.updated_by = actor
        task.save(
            update_fields=["status", "archived_by", "archived_at", "updated_by", "updated_at"]
        )
        return task
