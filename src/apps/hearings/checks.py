"""Startup checks for hearings configuration (spec 0023 #4)."""

from django.conf import settings
from django.core.checks import Error, Tags, Warning, register
from django.db import DatabaseError

from . import conf, ports


@register()
def check_establishment_setting(app_configs, **kwargs):
    """Warn when ``SCRUTINY_ESTABLISHMENT_ID`` is unset or not a UUID.

    Hearing roles count only at that establishment and its courtrooms
    (``ports.court_roles``), so without it nobody holds a hearing role anywhere.
    Scrutiny no longer reads it (it routes by the ``ROUTING`` rule, spec 0024
    #2.5); drop this check with the setting once hearings moves to court roles.
    """
    if ports.configured_establishment() is not None:
        return []
    shown = settings.SCRUTINY_ESTABLISHMENT_ID
    problem = f"is not a UUID ({shown!r})" if shown else "is not set"
    return [
        Warning(
            f"SCRUTINY_ESTABLISHMENT_ID {problem}: no hearing role counts in any court, "
            "so every hearings action is refused.",
            hint=(
                "Set SCRUTINY_ESTABLISHMENT_ID to the organization id of the establishment "
                "the scrutiny ROUTING rule names."
            ),
            id="hearings.W001",
        )
    ]


@register(Tags.database)
def check_business_date_override(app_configs, databases=None, **kwargs):
    """Refuse a pinned business date in production (run with ``check --database``)."""
    if not databases or not conf.is_production():
        return []
    from apps.core.models import Configuration

    try:
        pinned = (
            Configuration.objects.active()
            .filter(config_set=conf.CONFIG_SET, config_key="business_date_override")
            .exclude(config_value="")
            .exists()
        )
    except DatabaseError:
        return []
    if not pinned:
        return []
    return [
        Error(
            "hearings.business_date_override is set in production; it is a test-only setting.",
            hint="Deactivate or clear the hearings.business_date_override configuration entry.",
            id="hearings.E001",
        )
    ]
