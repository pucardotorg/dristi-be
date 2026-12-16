"""The task store's one write surface (spec 0041 #4).

Every call runs inside the caller's transaction, so a rolled-back action
leaves its tasks as they were; ``task_opened`` / ``task_closed`` are sent on
commit. Only modules complete tasks — there is no endpoint that does (§20.1,
0011 #7.2). A module never fails because a task is missing: ``complete_for`` /
``expire_for`` return ``None`` / ``[]`` when there is none.
"""

import logging
from zoneinfo import ZoneInfo

import jsonschema
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.api.errors import BusinessError

from .. import errors, signals
from ..enums import ClosedReason, TaskStatus
from ..models import CaseTask, CaseTaskUser, TaskDefinition

logger = logging.getLogger(__name__)

# Courts keep Indian time, so "+0 days" and overdue are judged by the IST
# calendar. The server runs in UTC (TIME_ZONE), where a task opened between
# 00:00 and 05:30 IST would otherwise be due the day before.
COURT_TIMEZONE = ZoneInfo("Asia/Kolkata")


def court_today():
    """Today's date in court time (IST), for due dates and overdue (#2.2)."""
    return timezone.now().astimezone(COURT_TIMEZONE).date()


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


def _fit(text, field_name):
    """Cut ``text`` to ``CaseTask.<field_name>``'s length, ending in an ellipsis.

    A task name embeds free text (party names up to 256 characters each), so
    it can outgrow its column. PostgreSQL would refuse the row and roll back
    the filing action that opened it; the name is a display label, so it is
    shortened instead.
    """
    limit = CaseTask._meta.get_field(field_name).max_length
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "\u2026"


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


def _lock(task):
    """Return ``task`` re-read under a row lock, so its status is current."""
    return CaseTask.objects.select_for_update().get(pk=task.pk)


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

        Returns ``None``, and logs, when ``task_key`` has no definition — the
        task definitions are seeded (spec 0025), and a deployment that has not
        seeded them must not fail the filing action or payment that opens the
        task (#4: a module never fails because of a task). ``workflows.W001``
        reports the gap at startup.
        """
        context = dict(context or {})
        definition = TaskDefinition.objects.filter(task_key=task_key).first()
        if definition is None:
            logger.error(
                "event=TASK_DEFINITION_MISSING task_key=%s case=%s; seed data/seed/core/workflows",
                task_key,
                case.pk,
            )
            return None
        reference_type, reference_id = _reference_fields(reference)

        existing = (
            _match(case, task_key=task_key, reference=reference)
            if reference is not None
            else _match(case, task_key=task_key).filter(reference_id__isnull=True)
        ).first()
        _validate_context(definition, context)
        name = _fit(_render(definition.name, context), "name")
        link = _render(definition.link, context)
        if existing is not None:
            # What it shows follows the latest call: a slot's label or the
            # case's title can change between submit and the package build.
            # The due date is the one it opened with.
            fresh = {"context": context, "name": name, "link": link}
            changed = [field for field, value in fresh.items() if getattr(existing, field) != value]
            for field in changed:
                setattr(existing, field, fresh[field])
            if changed:
                existing.save(update_fields=[*changed, "updated_at"])
            return TaskService.set_users(existing, users)

        task = CaseTask.objects.create(
            case=case,
            task=definition,
            reference_type=reference_type,
            reference_id=reference_id,
            name=name,
            link=link,
            status=TaskStatus.OPEN,
            side=side or "",
            due_date=due_date,
            context=context,
        )
        TaskService.set_users(task, users)
        _emit(signals.task_opened, task)
        return task

    @staticmethod
    @transaction.atomic
    def complete_for(*, case, task_key, reference, actor=None, payload=None):
        """Complete the open or archived task matching ``reference``, or return ``None``."""
        # Locked, so an archive or restore racing this sees the closed status.
        task = _match(case, task_key=task_key, reference=reference).select_for_update().first()
        if task is None:
            return None
        task.status = TaskStatus.COMPLETED
        task.completed_by = actor
        task.completed_at = timezone.now()
        if payload is not None:
            task.result_payload = payload
        # A payment notice completes with no actor: keep who last touched it.
        if actor is not None:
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
    @transaction.atomic
    def expire_for(*, case, task_key=None, reference=None, reason, actor=None):
        """Expire every open or archived task matching the filters; return them.

        ``completed_at`` records when the task closed, completed or expired
        (0011 #2.10 has one closing time); ``closed_reason`` tells them apart.
        """
        if reason not in ClosedReason.values:
            raise ValidationError({"reason": f"Unknown closed reason: {reason}."})
        tasks = list(_match(case, task_key=task_key, reference=reference).select_for_update())
        now = timezone.now()
        fields = ["status", "closed_reason", "completed_at", "updated_at"]
        if actor is not None:
            fields.append("updated_by")
        for task in tasks:
            task.status = TaskStatus.EXPIRED
            task.closed_reason = reason
            task.completed_at = now
            if actor is not None:
                task.updated_by = actor
            task.save(update_fields=fields)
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
        """Put an open task away for everyone who sees it (#6, 0011 #7.6).

        The row is locked and its status read again under the lock, so a
        module completing or expiring the task at the same moment either wins
        (and archiving is refused, ``E08011``) or waits; a closed task is never
        put back to ``ARCHIVED`` (#2.4).
        """
        with transaction.atomic():
            locked = _lock(task)
            if locked.status != TaskStatus.OPEN:
                raise BusinessError(errors.TASK_NOT_OPEN)
            locked.status = TaskStatus.ARCHIVED
            locked.archived_by = actor
            locked.archived_at = timezone.now()
            locked.updated_by = actor
            locked.save(
                update_fields=["status", "archived_by", "archived_at", "updated_by", "updated_at"]
            )
        return locked

    @staticmethod
    def restore(task, *, actor):
        """Bring an archived task back to open (#6), under the same lock as ``archive``."""
        with transaction.atomic():
            locked = _lock(task)
            if locked.status != TaskStatus.ARCHIVED:
                raise BusinessError(errors.TASK_NOT_OPEN)
            locked.status = TaskStatus.OPEN
            locked.archived_by = None
            locked.archived_at = None
            locked.updated_by = actor
            locked.save(
                update_fields=["status", "archived_by", "archived_at", "updated_by", "updated_at"]
            )
        return locked
