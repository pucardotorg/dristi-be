"""Startup validation of the seeded task definitions (spec 0041 #4, spec 0025).

Modules open tasks by ``task_key``. The definitions are reference data seeded
from ``data/seed/core/workflows/`` (spec 0025), never a data migration, so a
deployment that migrated but did not seed has none. Opening a task then logs
and does nothing (``TaskService.open``): the filing action still succeeds, but
no Sign or payment task appears. This check says so at startup. It reads the
database, so it runs with ``check --database`` (and before ``migrate``).
"""

from django.core.checks import Tags, Warning, register
from django.db import DatabaseError

# The task keys the modules of this slice open (spec 0041 #5.1, #5.4).
REQUIRED_TASK_KEYS = ("sign_complaint", "pay_case_filing")

SEED_HINT = "Run `python manage.py seed data/seed/core/workflows/` (spec 0025)."


@register(Tags.database)
def check_task_definitions(app_configs, databases=None, **kwargs):
    """Warn when a task definition a module opens has not been seeded."""
    if not databases:
        return []
    from .models import TaskDefinition

    try:
        seeded = set(
            TaskDefinition.objects.filter(task_key__in=REQUIRED_TASK_KEYS).values_list(
                "task_key", flat=True
            )
        )
    except DatabaseError:
        # Not migrated yet: ``migrate`` runs database checks before it creates the tables.
        return []
    missing = [key for key in REQUIRED_TASK_KEYS if key not in seeded]
    if not missing:
        return []
    return [
        Warning(
            f"Task definitions not seeded: {', '.join(missing)}. Those pending tasks are "
            "never opened; the actions that would open them still succeed.",
            hint=SEED_HINT,
            id="workflows.W001",
        )
    ]
