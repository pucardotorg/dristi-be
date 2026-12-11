"""Which court establishment a filed case goes to: the ROUTING business rule (spec 0024 #2.5).

Advocate and clerk registrations are approved at the same court
(``registration_establishment``, spec 0029 #10.2). The rule is bound like the checks (``ScrutinyRuleBinding``, decision
``ROUTING``) and returns an establishment's **code**, which is the same in every
environment, rather than its id. Unlike the checks, routing fails closed: a
case is never placed when the rule cannot name an active court establishment.
"""

import logging

from django.core.exceptions import ValidationError
from django.utils import timezone

from apps.cases.services.case_types import CaseType
from apps.core.rules.exceptions import RuleError, RuleNotFound
from apps.core.rules.services import BusinessRuleService
from apps.organizations import selectors as court
from apps.organizations.models import Organization
from apps.scrutiny.enums import Decision

from .contracts import DATE, ContractError, _validate, _validator
from .resolver import resolve_binding

logger = logging.getLogger(__name__)

ROUTING_INPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "case_type": {"type": "string", "minLength": 1},
        "filed_on": DATE,
    },
    "required": ["case_type", "filed_on"],
    "additionalProperties": False,
}

ROUTING_OUTPUT_SCHEMA = {
    "type": "object",
    "properties": {"establishment": {"type": "string", "minLength": 1}},
    "required": ["establishment"],
    "additionalProperties": False,
}

# Used for the admin dry run, the policy report and the startup checks.
SAMPLE_INPUT = {"case_type": "CHEQUE_BOUNCE", "filed_on": "2026-07-04"}

_INPUT = _validator(ROUTING_INPUT_SCHEMA)
_OUTPUT = _validator(ROUTING_OUTPUT_SCHEMA)


class RoutingNotBoundError(Exception):
    """No active ROUTING binding: nothing says where cases go."""


def facts(case):
    """Return the ROUTING input for ``case``.

    Not ``case.court_id``: that is the courtroom chosen at Forward or Register
    (``SCR-16``), empty when the case is routed; the filer picks no court.
    """
    filed_at = case.filed_at or timezone.now()
    return {
        "case_type": case.case_type,
        "filed_on": timezone.localdate(filed_at).isoformat(),
    }


def establishment_for(case):
    """Return the active court establishment the bound rule sends ``case`` to, or None.

    None, with the reason logged at error, for no binding, a missing or inactive
    rule, an evaluation or contract failure, or a code that is not an active
    court establishment. The caller refuses the submission (``E09019``).
    """
    try:
        return _evaluate(BusinessRuleService.evaluate, _bound_rule_code(), facts(case))
    except (RoutingNotBoundError, RuleNotFound, RuleError, ContractError) as exc:
        logger.error(
            "event=SCRUTINY_ROUTING_FAILED case=%s reason=%s", getattr(case, "pk", None), exc
        )
        return None


def registration_establishment():
    """Return the active court establishment advocate and clerk registrations go to, or None.

    The court where cases go (account creation PRD ``REG-23b``; spec 0029
    #10.2): the bound rule's answer for a cheque bounce case filed today, so one
    rule names the deployment's court for both. None, with the reason logged at
    error, as for ``establishment_for``; the caller refuses to route (``E02003``).
    """
    payload = {
        "case_type": CaseType.CHEQUE_BOUNCE.value,
        "filed_on": timezone.localdate().isoformat(),
    }
    try:
        return _evaluate(BusinessRuleService.evaluate, _bound_rule_code(), payload)
    except (RoutingNotBoundError, RuleNotFound, RuleError, ContractError) as exc:
        logger.error("event=REGISTRATION_ROUTING_FAILED reason=%s", exc)
        return None


def dry_run(rule_code, payload=None):
    """Return the establishment the active rule ``rule_code`` names for a sample.

    Raises ``RuleNotFound`` for a missing or inactive rule, another
    ``RuleError`` when evaluation fails, or ``ContractError`` for a result
    that breaks the contract or names no active court establishment.
    """
    return _dry_run_rule(BusinessRuleService.get_rule(rule_code), payload)


def routed_establishment():
    """Return the establishment the bound rule names for the sample (startup checks).

    Raises ``RoutingNotBoundError`` when nothing is bound, otherwise as ``dry_run``.
    """
    return dry_run(_bound_rule_code())


def check_rule_edit(rule, original_code):
    """Refuse a BusinessRule admin edit that would leave filed cases nowhere to go.

    Registered with ``apps.core.rules.forms.register_save_check``. Binding a
    rule dry-runs it (``admin.py``), but the bound rule can be edited later;
    routing fails closed, so such an edit would refuse every submission
    (``E09019``). Only the rule the active ROUTING binding names is checked:
    it may not be renamed or deactivated, and must still name an active court
    establishment for the sample.
    """
    binding = resolve_binding(Decision.ROUTING, None)
    if binding is None or binding.rule_code not in (original_code, rule.code):
        return
    bound = f"This rule is bound to {Decision.ROUTING}, so every filed case goes where it says."
    if original_code == binding.rule_code and rule.code != binding.rule_code:
        raise ValidationError({"code": f"{bound} Bind another rule before renaming it."})
    if not rule.is_active:
        raise ValidationError({"is_active": f"{bound} Bind another rule before deactivating it."})
    try:
        _dry_run_rule(rule)
    except (RuleError, ContractError) as exc:
        raise ValidationError({"rule_expression": f"{bound} {exc}"}) from exc


def check_rule_delete(rule):
    """Return why ``rule`` may not be deleted in admin: it is the bound ROUTING rule.

    Registered with ``apps.core.rules.forms.register_delete_check``.
    """
    binding = resolve_binding(Decision.ROUTING, None)
    if binding is not None and binding.rule_code == rule.code:
        return f"Bound to {Decision.ROUTING}: bind another rule before deleting it."
    return None


def is_routing_binding(binding):
    """Whether ``binding`` is the active ROUTING binding, the one every filed case goes by.

    The binding admin refuses to deactivate, re-purpose or delete it, which
    would refuse every submission (``E09019``); its rule is changed instead.
    """
    return binding.pk is not None and binding == resolve_binding(Decision.ROUTING, None)


def _dry_run_rule(rule, payload=None):
    # ``rule`` may be unsaved: the admin checks an edit before it is stored.
    return _evaluate(
        lambda _code, payload: BusinessRuleService.dry_run(rule, payload),
        rule.code,
        SAMPLE_INPUT if payload is None else payload,
    )


def _bound_rule_code():
    # One deployment, one establishment (RLE-00): only the national default is read.
    binding = resolve_binding(Decision.ROUTING, None)
    if binding is None:
        raise RoutingNotBoundError("no active ROUTING binding")
    return binding.rule_code


def _evaluate(run, rule_code, payload):
    _validate(_INPUT, payload, "ROUTING input")
    result = run(rule_code, payload)["result"]
    _validate(_OUTPUT, result, "ROUTING output")
    code = result["establishment"]
    named = Organization.objects.filter(code=code).first()
    establishment = court.active_establishment_of(named.pk) if named else None
    if establishment is None or establishment.pk != named.pk:
        raise ContractError(
            f"Rule {rule_code} names {code!r}, which is not an active court establishment."
        )
    return establishment
