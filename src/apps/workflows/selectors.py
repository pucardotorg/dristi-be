"""Reading tasks: who sees what, and the counts (spec 0041 #6).

One selector decides who sees a task (attribute 10). ``apps.workflows`` reads
cases only through ``apps.cases.selectors`` (the ``filing_side_case_ids``
audience), never through the cases models directly (#1, §11 isolation).
"""

from django.db.models import Count, Exists, OuterRef, Q

from apps.cases.selectors import filing_side_case_ids

from .enums import CaseSide, TaskStatus, TaskVisibility
from .models import CaseTask, CaseTaskUser
from .services.tasks import court_today


def _mine(user):
    """The ids of the tasks ``user`` may act on (is a user of)."""
    return CaseTaskUser.objects.filter(user=user).values("task_id")


def visible_tasks(user):
    """Return the tasks ``user`` may see, annotated with ``can_act`` (#6).

    - ``USERS_ONLY``: the caller is a user of the task.
    - ``SAME_SIDE``: the caller is a user of the task, or on the task's side of
      its case. Only the complainant side is served in this slice.
    - ``COURTROOM``: not served here.

    Seeing a task never lets the caller act on it; the module still checks.
    """
    if not user or not user.is_authenticated:
        return CaseTask.objects.none()
    mine = _mine(user)
    complainant_cases = filing_side_case_ids(user)
    visible = Q(task__visibility=TaskVisibility.USERS_ONLY, id__in=mine) | (
        Q(task__visibility=TaskVisibility.SAME_SIDE)
        & (Q(id__in=mine) | Q(side=CaseSide.COMPLAINANT, case_id__in=complainant_cases))
    )
    # ``task`` is read for every row (key, label, category): one join, not a
    # query per row, so a page costs the same however long it is (#6).
    return (
        CaseTask.objects.filter(visible)
        .select_related("task")
        .annotate(can_act=Exists(CaseTaskUser.objects.filter(task=OuterRef("pk"), user=user)))
    )


# The fields a list filter may order by (#6); default is newest first.
ORDERINGS = {
    "created_at": "-created_at",
    "due_date": "due_date",
}


def tasks_for(user, filters=None):
    """Return the tasks ``user`` sees, narrowed by ``filters`` (#6).

    ``filters`` is a validated dict: ``category``, ``task`` (a list of
    ``task_key``), ``status`` (default ``OPEN``), ``case``, ``overdue``,
    ``mine`` and ``ordering``.
    """
    filters = filters or {}
    qs = visible_tasks(user).filter(status=filters.get("status", TaskStatus.OPEN))
    if filters.get("category"):
        qs = qs.filter(task__category=filters["category"])
    if filters.get("task"):
        qs = qs.filter(task__task_key__in=filters["task"])
    if filters.get("case"):
        qs = qs.filter(case_id=filters["case"])
    if filters.get("mine"):
        qs = qs.filter(id__in=_mine(user))
    overdue = filters.get("overdue")
    if overdue is not None:
        today = court_today()
        condition = Q(status=TaskStatus.OPEN, due_date__lt=today)
        qs = qs.filter(condition) if overdue else qs.exclude(condition)
    return qs.order_by(ORDERINGS.get(filters.get("ordering"), "-created_at"))


def open_counts(user, filters=None):
    """Return ``{"by_task": {...}, "by_category": {...}}`` for the caller's open tasks (#6).

    Takes the same filters as ``tasks_for`` except ``status`` (always open),
    including ``mine``.
    """
    filters = dict(filters or {})
    filters["status"] = TaskStatus.OPEN
    # Clear the list ordering: Django groups by every ORDER BY column, so
    # ``created_at`` would make each task its own group and the counts all 1.
    qs = tasks_for(user, filters).order_by()
    by_task = {
        row["task__task_key"]: row["n"]
        for row in qs.values("task__task_key").annotate(n=Count("id"))
    }
    by_category = {
        row["task__category"]: row["n"]
        for row in qs.values("task__category").annotate(n=Count("id"))
        if row["task__category"]
    }
    return {"by_task": by_task, "by_category": by_category}
