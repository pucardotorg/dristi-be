"""System checks for the request workflow (spec 0010 RQ-7).

``W001`` reads the database, so it is tagged ``database`` and runs with
``manage.py check --database default``. It is a warning, not an error:
``migrate`` runs database checks with ``fail_level=ERROR`` on every ``web``
start, so an error would stop the API after one staff change. Routing keeps
registrations safe meanwhile (they wait unrouted), so the check only alerts.
"""

from django.core.checks import Tags, Warning, register
from django.db import DatabaseError


@register(Tags.database)
def check_court_action_holders(app_configs, databases=None, **kwargs):
    """W001: an active request type's step names a court action nobody holds."""
    if not databases:
        return []
    try:
        return _steps_without_holders()
    except DatabaseError:
        # Not migrated yet: ``migrate`` runs database checks before it creates the columns.
        return []


def _steps_without_holders():
    from apps.organizations import selectors as court

    from . import court_actions
    from .models import ApprovalStep
    from .services import routing_establishment

    steps = list(
        ApprovalStep.objects.filter(request_type__is_active=True)
        .exclude(court_action="")
        .select_related("request_type")
        .order_by("request_type__code", "order")
    )
    if not steps:
        return []
    establishment = routing_establishment()
    held = {}
    warnings = []
    for step in steps:
        if step.court_action not in held:
            # An unknown code (a seed typo skips ``ApprovalStep.clean``) is held by no one.
            held[step.court_action] = bool(
                establishment is not None
                and court_actions.decision_actions(step.court_action)
                and court.action_holders(establishment.pk, step.court_action).exists()
            )
        if held[step.court_action]:
            continue
        where = (
            f"at {establishment.code}"
            if establishment is not None
            else "because the scrutiny ROUTING rule names no active court establishment"
        )
        warnings.append(
            Warning(
                f"Approval step {step} is routed by {step.court_action}, which no active "
                f"employee holds {where}.",
                hint="Requests of this type wait unrouted until someone does: give the action "
                "to a court role and assign it to an employee.",
                obj=step,
                id="dristi_requests.W001",
            )
        )
    return warnings
