"""The state's advocate signing rule: its contract and its evaluation (spec 0044 #4).

``SIG-03`` asks every complainant (or their PoA holder) **and one advocate for
each complainant** to sign the filing. Whether advocates sign, how many of a
complainant's advocates must sign, and whether an advocate for several
complainants signs once or once for each, is per-state configuration: one
business rule (spec 0019), ``ADVOCATE_SIGNING``, seeded from the state's own
``data/seed/<state>/signing/`` directory under the same code everywhere.

The case computes the facts; the rule decides. Both sides are checked against
the contracts below as well as the rule's own schemas, so a rule that drifts
from the contract cannot decide a signing round. With **no** rule at all the
state has not chosen, so the default the PRD and spec 0041 D11 give applies
(``SIG-03``: advocates sign, one per complainant, one block each); an
environment deployed before the rule was seeded keeps working. A rule that
exists but cannot be evaluated fails closed: the case does not enter signing
(``E07052``), since a broken rule must not decide who signs.
"""

import logging
from dataclasses import dataclass

from jsonschema import Draft202012Validator

from apps.api.errors import BusinessError
from apps.core.rules.exceptions import RuleError, RuleNotFound
from apps.core.rules.services import BusinessRuleService

from .. import errors
from ..models import ParticipantRole, Representation

logger = logging.getLogger(__name__)

RULE_CODE = "ADVOCATE_SIGNING"

# How many advocate signatures a round needs (spec 0044 #4.2).
ONE_PER_LITIGANT = "ONE_PER_LITIGANT"
EVERY_ADVOCATE = "EVERY_ADVOCATE"
ONE_PER_CASE = "ONE_PER_CASE"
COVERAGES = (ONE_PER_LITIGANT, EVERY_ADVOCATE, ONE_PER_CASE)

# How an advocate's signature blocks are laid out (spec 0044 #4.2).
PER_ADVOCATE = "PER_ADVOCATE"
PER_REPRESENTATION = "PER_REPRESENTATION"
BLOCKS = (PER_ADVOCATE, PER_REPRESENTATION)

COUNT = {"type": "integer", "minimum": 0}

INPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "case_type": {"type": "string", "minLength": 1},
        # Distinct active advocates acting for the complainants.
        "advocate_count": COUNT,
        "complainants": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "ordinal": {"type": "integer", "minimum": 1},
                    "is_institution": {"type": "boolean"},
                    "has_poa_holder": {"type": "boolean"},
                    "is_party_in_person": {"type": "boolean"},
                    "advocate_count": COUNT,
                },
                "required": [
                    "ordinal",
                    "is_institution",
                    "has_poa_holder",
                    "is_party_in_person",
                    "advocate_count",
                ],
                "additionalProperties": False,
            },
        },
    },
    "required": ["case_type", "advocate_count", "complainants"],
    "additionalProperties": False,
}

OUTPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "advocate_signs": {"type": "boolean"},
        "coverage": {"enum": list(COVERAGES)},
        "block": {"enum": list(BLOCKS)},
    },
    "required": ["advocate_signs", "coverage", "block"],
    "additionalProperties": False,
}

_VALIDATORS = {
    "input": Draft202012Validator(INPUT_SCHEMA),
    "output": Draft202012Validator(OUTPUT_SCHEMA),
}


class ContractError(Exception):
    """Facts or a rule's result that break the contract above."""


def _check(side, value):
    error = next(iter(_VALIDATORS[side].iter_errors(value)), None)
    if error is not None:
        path = "".join(f"[{part}]" for part in error.absolute_path)
        raise ContractError(f"{side}{path}: {error.message}")


@dataclass(frozen=True)
class AdvocatePolicy:
    """What the state's rule decided for one signing round (spec 0044 #4.2)."""

    advocate_signs: bool
    coverage: str = ONE_PER_LITIGANT
    block: str = PER_ADVOCATE

    def as_dict(self):
        """The policy as stored on a signing package (``signing_policy``)."""
        return {
            "advocate_signs": self.advocate_signs,
            "coverage": self.coverage,
            "block": self.block,
        }

    @classmethod
    def from_dict(cls, value):
        """The policy a package stored; a package built before advocates signed has none.

        An empty value reads as "advocates do not sign", so a round that began
        without advocate slots finishes as it started (spec 0044 #4.4).
        """
        if not value:
            return NO_ADVOCATES
        return cls(
            advocate_signs=bool(value.get("advocate_signs")),
            coverage=value.get("coverage", ONE_PER_LITIGANT),
            block=value.get("block", PER_ADVOCATE),
        )


NO_ADVOCATES = AdvocatePolicy(advocate_signs=False)

# No rule seeded: SIG-03 and spec 0041 D11, one advocate signature per
# complainant, one block per advocate (spec 0044 #4.5).
DEFAULT_POLICY = AdvocatePolicy(advocate_signs=True, coverage=ONE_PER_LITIGANT, block=PER_ADVOCATE)


def facts(case):
    """Return the rule's input for ``case``: its complainants and their advocates."""
    from ..models import CaseParticipant, PoaMandate

    complainants = list(
        CaseParticipant.objects.active()
        .filter(case=case, role=ParticipantRole.COMPLAINANT)
        .order_by("ordinal", "pk")
        .only("pk", "ordinal", "institution_id", "is_party_in_person")
    )
    advocates_of = {}
    for client_id, advocate_id in (
        Representation.objects.active()
        .filter(case=case, case_participant__in=complainants)
        .values_list("case_participant_id", "advocate_id")
    ):
        advocates_of.setdefault(client_id, set()).add(advocate_id)
    with_poa = set(
        PoaMandate.objects.active()
        .filter(case=case, represented_participant__in=complainants)
        .values_list("represented_participant_id", flat=True)
    )
    return {
        "case_type": case.case_type,
        "advocate_count": len(set().union(*advocates_of.values())) if advocates_of else 0,
        "complainants": [
            {
                "ordinal": c.ordinal,
                "is_institution": c.institution_id is not None,
                "has_poa_holder": c.pk in with_poa,
                "is_party_in_person": c.is_party_in_person,
                "advocate_count": len(advocates_of.get(c.pk, ())),
            }
            for c in complainants
        ],
    }


def evaluate(payload):
    """Evaluate ``ADVOCATE_SIGNING`` on ``payload``; raise ``RuleError`` or ``ContractError``."""
    _check("input", payload)
    result = BusinessRuleService.evaluate(RULE_CODE, payload)["result"]
    _check("output", result)
    return AdvocatePolicy(**result)


def advocate_policy(case):
    """Return the state's advocate signing policy for ``case``.

    No active rule: ``DEFAULT_POLICY`` (``SIG-03``, D11), logged once per call.
    A rule that exists but fails (broken, or a result outside the contract) is
    ``ADVOCATE_SIGNING_RULE_UNAVAILABLE`` and is logged: the case must not
    enter signing under the wrong signatories.
    """
    try:
        return evaluate(facts(case))
    except RuleNotFound:
        logger.warning("event=ADVOCATE_SIGNING_RULE_DEFAULTED case=%s", case.pk)
        return DEFAULT_POLICY
    except (RuleError, ContractError) as exc:
        logger.error("event=ADVOCATE_SIGNING_RULE_UNAVAILABLE case=%s reason=%s", case.pk, exc)
        raise BusinessError(errors.ADVOCATE_SIGNING_RULE_UNAVAILABLE) from exc
