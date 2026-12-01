"""Stand-ins for the handlers of modules that are not built yet (spec 0039 #9.3).

``apps.processes`` (spec 0028) owns the process items and ``apps.applications``
(spec 0033) the application items and *Bail*. Until they register their own
handler, these keep the catalogue consistent: the item can be drafted and its
order data completed, and its step fails with ``HANDLER_MODULE_NOT_AVAILABLE``
when the order is triggered. The step stays ``FAILED`` and is retried from the
admin once the module has registered its handler (#9.2). A placeholder is
replaced, never duplicated, by the real registration.
"""

from .. import field_schema, ports
from .base import OrderItemHandler, Problem, RunResult

MODULE_NOT_AVAILABLE = "HANDLER_MODULE_NOT_AVAILABLE"


class ModulePendingHandler(OrderItemHandler):
    """Fails honestly instead of pretending an unbuilt module did its work."""

    placeholder = True
    module = ""

    def execute(self, ctx, values, *, run_id):
        return RunResult("FAILED", {"module": self.module}, MODULE_NOT_AVAILABLE)


class ProcessPendingHandler(ModulePendingHandler):
    """The process items, until ``apps.processes`` registers them (spec 0028).

    The values are those spec 0028 #5.1 takes: one ``recipients`` entry per
    person, plus the item's other fields. The checks here are the few this
    module can make without the processes masters; the real handler replaces
    them with its own, reported with its own codes (``E12002``-``E12006``,
    ``E12017``, ``E12020``).
    """

    module = "processes"
    item_codes = (
        "ISSUE_OF_SUMMONS",
        "ISSUE_OF_PROCLAMATION",
        "ISSUE_OF_ATTACHMENT",
        "ISSUE_OF_MISCELLANEOUS_PROCESS",
    )

    def defaults(self, ctx):
        """The accused, where there is exactly one, with the complainant taking steps (``AUT-02``).

        With several accused none is preselected: the recipient is chosen (``AUT-05``,
        #6.3). Once the accused has joined, ``AUT-06`` preselects the one
        witness not yet examined instead; joining and examination are not recorded
        yet (``apps.cases.selectors.OrderContext``), so the accused rule always applies.
        """
        from apps.cases.models import ParticipantRole

        from ..facts import order_context

        accused = order_context(ctx.case_id).of_role(ParticipantRole.ACCUSED)
        if len(accused) != 1:
            return {}
        (party,) = accused
        return {
            "recipients": [
                {
                    "recipient_id": str(party.id),
                    "recipient_type": "ACCUSED",
                    "party_taking_steps": "COMPLAINANT",
                }
            ]
        }

    def validate(self, ctx, values, *, complete):
        problems = self._not_in_case(ctx, values.get("recipients"))
        recipients = values.get("recipients")
        if complete and isinstance(recipients, list):
            for index, recipient in enumerate(recipients):
                if isinstance(recipient, dict) and not recipient.get("channels"):
                    problems.append(
                        Problem(
                            f"values.recipients[{index}].channels",
                            "REQUIRED",
                            "Choose at least one delivery channel.",
                        )
                    )
        return problems

    @staticmethod
    def _not_in_case(ctx, recipients):
        """A recipient who is not a party or witness of the case."""
        from apps.cases.models import ParticipantRole

        from ..facts import order_context

        chosen = {
            index: field_schema.canonical_id(recipient["recipient_id"])
            for index, recipient in enumerate(recipients if isinstance(recipients, list) else [])
            # An entry or id of the wrong shape is already refused by the field's own check.
            if isinstance(recipient, dict) and field_schema.is_uuid(recipient.get("recipient_id"))
        }
        if not chosen:
            return []
        context = order_context(ctx.case_id)
        people = {
            str(party.id)
            for role in (ParticipantRole.ACCUSED, ParticipantRole.COMPLAINANT)
            for party in context.of_role(role)
        } | {str(party.id) for party in context.witnesses}
        return [
            Problem(
                f"values.recipients[{index}].recipient_id",
                "NOT_IN_CASE",
                "This person is not a party or witness of the case.",
            )
            for index, recipient_id in chosen.items()
            if recipient_id not in people
        ]


class NoticePendingHandler(ProcessPendingHandler):
    """*Issue of notice*: its notice type defaults to the only one there is (catalogue #12)."""

    item_codes = ("ISSUE_OF_NOTICE",)

    def defaults(self, ctx):
        return {"notice_type": "DELAY_CONDONATION", **super().defaults(ctx)}


class WarrantPendingHandler(ProcessPendingHandler):
    """*Issue of warrants*: a bailable warrant needs its bond amount and sureties (catalogue #10).

    The catalogue makes both mandatory only for a bailable warrant, which a
    ``mandatory`` flag cannot say; so the rule is the handler's, at completion
    (#6.3). ``apps.processes`` refuses the same with ``E12020``.
    """

    item_codes = ("ISSUE_OF_WARRANTS",)
    BAILABLE = "BAILABLE"
    BOND_FIELDS = {"bond_amount": "Bond amount", "sureties": "Number of sureties"}

    def validate(self, ctx, values, *, complete):
        problems = super().validate(ctx, values, complete=complete)
        warrant_type = values.get("warrant_type")
        if not complete or not warrant_type:
            # A missing warrant type is the catalogue's mandatory check.
            return problems
        for key, label in self.BOND_FIELDS.items():
            given = values.get(key) not in (None, "")
            if warrant_type == self.BAILABLE and not given:
                problems.append(
                    Problem(
                        f"values.{key}", "REQUIRED", f"{label} is required for a bailable warrant."
                    )
                )
            elif warrant_type != self.BAILABLE and given:
                problems.append(
                    Problem(
                        f"values.{key}",
                        "NOT_ALLOWED",
                        f"A non-bailable warrant takes no {label.lower()}.",
                    )
                )
        return problems


class ApplicationPendingHandler(ModulePendingHandler):
    """Application action and Bail, until ``apps.applications`` registers them (spec 0033)."""

    module = "applications"
    item_codes = ("APPLICATION_ACTION", "BAIL")

    def validate_target(self, ctx):
        # Applications are not modelled yet, so the target can be checked for shape
        # only (the service has already required a UUID).
        return (
            []
            if ctx.target_id
            else [Problem("target_id", "REQUIRED", "Choose the application this item applies to.")]
        )


class WithdrawalPendingHandler(ModulePendingHandler):
    """Withdrawal of case may arise from an application; its decision belongs to applications."""

    module = "applications"
    item_codes = ("WITHDRAWAL_OF_CASE",)

    def execute(self, ctx, values, *, run_id):
        # Withdrawal ends the case through the STAGE step alone; only an application
        # decision (reached from one) needs the applications module.
        if not ctx.target_id:
            return RunResult("DONE")
        return super().execute(ctx, values, run_id=run_id)


PLACEHOLDERS = (
    ProcessPendingHandler,
    NoticePendingHandler,
    WarrantPendingHandler,
    ApplicationPendingHandler,
    WithdrawalPendingHandler,
)

__all__ = ["PLACEHOLDERS", "MODULE_NOT_AVAILABLE", "ports"]
