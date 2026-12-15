"""Workflows app configuration."""

from django.apps import AppConfig


class WorkflowsConfig(AppConfig):
    """Pending-task store (spec 0041)."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.workflows"
    verbose_name = "Workflows"

    def ready(self):
        """Register the startup check for the seeded task definitions."""
        from . import system_checks  # noqa: F401
