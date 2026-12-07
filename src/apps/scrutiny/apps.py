"""Scrutiny app configuration."""

from django.apps import AppConfig


class ScrutinyConfig(AppConfig):
    """Scrutiny app config."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.scrutiny"
    verbose_name = "Scrutiny"

    def ready(self):
        """Connect the receivers, register the routing checks and the rule edit/delete checks."""
        from apps.core.rules.forms import register_delete_check, register_save_check

        from . import receivers, system_checks  # noqa: F401
        from .checks.routing import check_rule_delete, check_rule_edit

        register_save_check(check_rule_edit)
        register_delete_check(check_rule_delete)
