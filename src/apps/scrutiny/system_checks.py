"""Startup validation of where cases go (spec 0024 #2.5).

The ``ROUTING`` business rule names the establishment every case entering
scrutiny goes to, so a missing or broken rule refuses every submission for
scrutiny (``E09019``). These checks say so at startup instead of leaving filers
to find out after paying. They read the database, so they run with
``check --database`` (and before ``migrate``).

``scrutiny.W001``, ``E001`` and ``E002`` checked ``SCRUTINY_ESTABLISHMENT_ID``
when scrutiny routed by it; they are retired, not reused.
"""

import uuid

from django.conf import settings
from django.core.checks import Error, Tags, Warning, register
from django.db import DatabaseError

ROUTING_HINT = (
    "Seed or add in admin a business rule returning {'establishment': '<code>'} and an "
    "active national-default ROUTING binding to it (spec 0024 #2.5)."
)
HEARINGS_HINT = (
    "Set SCRUTINY_ESTABLISHMENT_ID to the id of the establishment the ROUTING rule names, "
    "until hearings moves to court roles."
)


@register(Tags.database)
def check_routing(app_configs, databases=None, **kwargs):
    """Warn when nothing routes cases; refuse a rule that names no active establishment.

    Also warn when hearings, which still scopes its roles by
    ``SCRUTINY_ESTABLISHMENT_ID``, would look at another establishment than the
    one cases are routed to.
    """
    if not databases:
        return []
    from apps.core.rules.exceptions import RuleError

    from .checks.contracts import ContractError
    from .checks.routing import RoutingNotBoundError, routed_establishment

    try:
        establishment = routed_establishment()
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
    return _hearings_mismatch(establishment)


def _hearings_mismatch(establishment):
    try:
        configured = uuid.UUID(str(settings.SCRUTINY_ESTABLISHMENT_ID))
    except ValueError:
        configured = None
    if configured == establishment.pk:
        return []
    shown = settings.SCRUTINY_ESTABLISHMENT_ID or "unset"
    return [
        Warning(
            f"Cases are routed to {establishment.code}, but hearings scopes its roles by "
            f"SCRUTINY_ESTABLISHMENT_ID ({shown}).",
            hint=HEARINGS_HINT,
            id="scrutiny.W003",
        )
    ]
