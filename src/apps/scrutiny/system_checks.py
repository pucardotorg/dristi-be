"""Startup validation of where cases go (spec 0024 #2.5).

The ``ROUTING`` business rule names the establishment every case entering
scrutiny goes to, so a missing or broken rule refuses every submission for
scrutiny (``E09019``). These checks say so at startup instead of leaving filers
to find out after paying. They read the database, so they run with
``check --database`` (and before ``migrate``).

``scrutiny.W001``, ``E001`` and ``E002`` checked ``SCRUTINY_ESTABLISHMENT_ID``
when scrutiny routed by it, and ``W003`` compared it with the rule while
hearings still read it; they are retired, not reused.
"""

from django.core.checks import Error, Tags, Warning, register
from django.db import DatabaseError

ROUTING_HINT = (
    "Seed or add in admin a business rule returning {'establishment': '<code>'} and an "
    "active national-default ROUTING binding to it (spec 0024 #2.5)."
)


@register(Tags.database)
def check_routing(app_configs, databases=None, **kwargs):
    """Warn when nothing routes cases; refuse a rule that names no active establishment."""
    if not databases:
        return []
    from apps.core.rules.exceptions import RuleError

    from .checks.contracts import ContractError
    from .checks.routing import RoutingNotBoundError, routed_establishment

    try:
        routed_establishment()
    except DatabaseError:
        # Not migrated yet: ``migrate`` runs database checks before it creates the tables.
        return []
    except RoutingNotBoundError:
        return [
            Warning(
                "No active ROUTING binding: every case submitted for scrutiny is refused (E09019).",
                hint=ROUTING_HINT,
                id="scrutiny.W002",
            )
        ]
    except (RuleError, ContractError) as exc:
        return [
            Error(
                f"The ROUTING rule cannot place a case: {exc}",
                hint=ROUTING_HINT,
                id="scrutiny.E003",
            )
        ]
    return []
