"""The state's filing fee rules: their contract and their evaluation (payment-logic.md).

Every fee head, amount, condition, cap, slab and account is per-state
configuration (``PMT-01``), and each state is its own deployment. So the
amounts live in two business rules (spec 0019), seeded from the state's
``data/seed/<state>/payments/`` directory under the same codes everywhere:

- ``FILING_UPFRONT_PROCESSES``: whether upfront process payment is offered
  (``PMT-05``), and for each process type offered its rounds payable upfront
  and default (``PMT-08``, ``PAY-10``, ``PAY-11``). A default may depend on the
  case (Kerala's notice on delay condonation), so it is evaluated when asked.
- ``FILING_FEES``: the bill's lines, from the facts of the case.

The case computes the facts; the rule never recomputes the law. Both sides are
checked against the contracts below as well as the rule's own schemas, so a
rule that drifts from the contract cannot reach a bill.
"""

import logging
from dataclasses import dataclass, field

from jsonschema import Draft202012Validator

from apps.api.errors import BusinessError
from apps.core.rules.exceptions import RuleError
from apps.core.rules.services import BusinessRuleService

from .. import errors
from ..models import UpfrontProcessType

logger = logging.getLogger(__name__)

FEES_RULE = "FILING_FEES"
UPFRONT_RULE = "FILING_UPFRONT_PROCESSES"
RULE_CODES = (FEES_RULE, UPFRONT_RULE)

COUNT = {"type": "integer", "minimum": 0}
PROCESS_TYPE = {"enum": list(UpfrontProcessType.values)}

UPFRONT_INPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "case_type": {"type": "string", "minLength": 1},
        # A Delay Condonation Application applies, against today (REF-04).
        "delay_condonation": {"type": "boolean"},
    },
    "required": ["case_type", "delay_condonation"],
    "additionalProperties": False,
}

UPFRONT_OUTPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "offered": {"type": "boolean"},
        "process_types": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "process_type": PROCESS_TYPE,
                    "min_rounds": COUNT,
                    "max_rounds": {"type": "integer", "minimum": 1},
                    "default_rounds": COUNT,
                },
                "required": ["process_type", "min_rounds", "max_rounds", "default_rounds"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["offered", "process_types"],
    "additionalProperties": False,
}

FEES_INPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "case_type": {"type": "string", "minLength": 1},
        # Distinct advocates acting for the complainants; a party in person is
        # never one (PMT-02).
        "advocate_count": COUNT,
        # Each active complainant, with the advocates acting for them, for the
        # heads calculated per complainant.
        "complainants": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "ordinal": {"type": "integer", "minimum": 1},
                    "advocate_count": COUNT,
                },
                "required": ["ordinal", "advocate_count"],
                "additionalProperties": False,
            },
        },
        # The sum of every cheque's amount, for the complaint fee slab.
        "cheque_total": {"type": "number", "minimum": 0},
        "delay_condonation": {"type": "boolean"},
        # Affidavits filed with the complaint: the sworn affidavit, each party
        # in person's affidavit, and each uploaded affidavit (payment-logic Q-6).
        "affidavit_count": COUNT,
        # Upfront process rounds, one row per accused and process type paid for.
        "processes": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "case_participant_id": {"type": "string", "minLength": 1},
                    "accused_ordinal": {"type": "integer", "minimum": 1},
                    "process_type": PROCESS_TYPE,
                    "description": {"type": "string", "minLength": 1},
                    "rounds": {"type": "integer", "minimum": 1},
                    "addresses": {"type": "integer", "minimum": 1},
                },
                "required": [
                    "case_participant_id",
                    "accused_ordinal",
                    "process_type",
                    "description",
                    "rounds",
                    "addresses",
                ],
                "additionalProperties": False,
            },
        },
    },
    "required": [
        "case_type",
        "advocate_count",
        "complainants",
        "cheque_total",
        "delay_condonation",
        "affidavit_count",
        "processes",
    ],
    "additionalProperties": False,
}

LINE_SCHEMA = {
    "type": "object",
    "properties": {
        "charge_type": {"type": "string", "pattern": "^[A-Z0-9_]+$"},
        "description": {"type": "string", "minLength": 1, "maxLength": 255},
        # A line of 0 is left out, so a head that does not apply may return one.
        "unit_amount": {"type": "number", "minimum": 0},
        # The factors behind the quantity, shown as rate x factors (PAY-13).
        "quantity_breakdown": {
            "type": "object",
            "additionalProperties": {"type": "integer", "minimum": 1},
        },
        # The remittance head of account, where known (payment-logic.md §3).
        "account_head": {"type": "string", "maxLength": 64},
        # The rest of the remittance account, where known.
        "account": {"type": "object", "additionalProperties": {"type": "string"}},
        # Set on an upfront process line.
        "case_participant_id": {"type": "string"},
        "process_type": PROCESS_TYPE,
    },
    "required": ["charge_type", "description", "unit_amount"],
    "additionalProperties": False,
}

FEES_OUTPUT_SCHEMA = {
    "type": "object",
    "properties": {"lines": {"type": "array", "items": LINE_SCHEMA}},
    "required": ["lines"],
    "additionalProperties": False,
}

_VALIDATORS = {
    name: Draft202012Validator(schema)
    for name, schema in {
        "upfront_input": UPFRONT_INPUT_SCHEMA,
        "upfront_output": UPFRONT_OUTPUT_SCHEMA,
        "fees_input": FEES_INPUT_SCHEMA,
        "fees_output": FEES_OUTPUT_SCHEMA,
    }.items()
}


class ContractError(Exception):
    """Facts or a rule's result that break the contract above."""


def _check(name, value):
    error = next(iter(_VALIDATORS[name].iter_errors(value)), None)
    if error is not None:
        path = "".join(f"[{part}]" for part in error.absolute_path)
        raise ContractError(f"{name}{path}: {error.message}")


@dataclass(frozen=True)
class ProcessTypeOption:
    """One process type offered for upfront payment, with its rounds (``PAY-10``, ``PAY-11``)."""

    process_type: str
    min_rounds: int
    max_rounds: int
    default_rounds: int

    @property
    def label(self):
        """Return the process type's name."""
        return UpfrontProcessType(self.process_type).label


@dataclass(frozen=True)
class UpfrontOptions:
    """Whether upfront process payment is offered, and for which process types."""

    offered: bool
    process_types: tuple[ProcessTypeOption, ...] = field(default_factory=tuple)

    def get(self, process_type):
        """Return the option for ``process_type``, or None when it is not offered."""
        return next((o for o in self.process_types if o.process_type == process_type), None)


def _evaluate(code, facts, input_contract, output_contract):
    """Evaluate the rule ``code`` on ``facts``; any failure is ``FILING_FEES_NOT_CONFIGURED``.

    A missing, inactive or broken rule must not let a case through unpaid, nor
    show the filer a wrong bill, so the step is refused and logged instead.
    """
    try:
        _check(input_contract, facts)
        result = BusinessRuleService.evaluate(code, facts)["result"]
        _check(output_contract, result)
    except (RuleError, ContractError) as exc:
        logger.error("event=FILING_FEES_UNAVAILABLE rule=%s reason=%s", code, exc)
        raise BusinessError(errors.FILING_FEES_NOT_CONFIGURED) from exc
    return result


def upfront_options(case_type, delay_condonation):
    """Return the state's upfront process payment options for a case of ``case_type``."""
    result = _evaluate(
        UPFRONT_RULE,
        {"case_type": case_type, "delay_condonation": delay_condonation},
        "upfront_input",
        "upfront_output",
    )
    if not result["offered"]:
        return UpfrontOptions(offered=False)
    options = []
    seen = set()
    for row in result["process_types"]:
        # One row per process type: a second would bill the process twice.
        if row["process_type"] in seen:
            logger.error(
                "event=FILING_FEES_UNAVAILABLE rule=%s reason=process type %s listed twice",
                UPFRONT_RULE,
                row["process_type"],
            )
            raise BusinessError(errors.FILING_FEES_NOT_CONFIGURED)
        seen.add(row["process_type"])
        if not row["min_rounds"] <= row["default_rounds"] <= row["max_rounds"]:
            logger.error(
                "event=FILING_FEES_UNAVAILABLE rule=%s reason=default rounds of %s out of range",
                UPFRONT_RULE,
                row["process_type"],
            )
            raise BusinessError(errors.FILING_FEES_NOT_CONFIGURED)
        options.append(ProcessTypeOption(**row))
    return UpfrontOptions(offered=True, process_types=tuple(options))


def fee_lines(facts):
    """Return the bill's lines for ``facts``, as the ``FILING_FEES`` rule gives them."""
    return _evaluate(FEES_RULE, facts, "fees_input", "fees_output")["lines"]
