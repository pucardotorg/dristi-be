"""Move the cheque amount's stored field refs from ``CHQ-3`` to ``CHQ-2`` (issue #524).

The amount was flagged as ``CHQ-3[n]``; the e-filing PRD numbers it ``CHQ-2``
and gives ``CHQ-3`` to the cheque number. Field flags and the correction scopes
of cases in correction still hold the old refs, which now read as the cheque
number. Run once on each server straight after deploying the renumber; running
it again changes nothing. Remove this command once every server has run it.

An amount flag is told from a cheque number flag by its label: every amount
flag made before the renumber is labelled "Cheque amount", a cheque number
flag "Cheque number".
"""

import re
from collections import defaultdict

from django.core.management.base import BaseCommand
from django.db import transaction

from apps.cases.services.case_types import CASE_TYPES
from apps.cases.services.correction import SCOPE_KEY
from apps.scrutiny.enums import FlagTarget
from apps.scrutiny.models import ScrutinyFlag

OLD_LABEL = "Cheque amount"
OLD_REF = re.compile(r"^CHQ-3(\[\d+\])$")
# The scope lists that hold field refs.
SCOPE_LISTS = ("fields", "required")


def renumber(ref):
    """Return ``ref`` with the amount's old id replaced, or ``ref`` unchanged."""
    return OLD_REF.sub(r"CHQ-2\1", ref) if isinstance(ref, str) else ref


class Command(BaseCommand):
    help = (
        "Rewrite the cheque amount's field refs from CHQ-3[n] to CHQ-2[n] on scrutiny "
        "flags and on the correction scopes of cases in correction. One-off (issue #524)."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Report what would change without saving anything.",
        )

    def handle(self, *args, dry_run=False, **options):
        with transaction.atomic():
            flags = list(
                ScrutinyFlag.objects.select_for_update()
                .filter(
                    target_type=FlagTarget.FIELD,
                    target_ref__regex=r"^CHQ-3\[[0-9]+\]$",
                    target_label=OLD_LABEL,
                )
                .select_related("round")
                .order_by("created_at")
            )
            # The amount refs each round flagged, which its correction scope may hold.
            amount_refs = defaultdict(set)
            for flag in flags:
                amount_refs[str(flag.round_id)].add(flag.target_ref)
            scopes = self._scopes(amount_refs)
            self._flags(flags)
            if dry_run:
                transaction.set_rollback(True)
        verb = "Would rewrite" if dry_run else "Rewrote"
        self.stdout.write(
            self.style.SUCCESS(
                f"{verb} {len(flags)} flag(s) and {scopes} correction scope(s) from CHQ-3 to CHQ-2."
            )
        )

    def _flags(self, flags):
        for flag in flags:
            new_ref = renumber(flag.target_ref)
            self.stdout.write(
                f"flag {flag.pk} (case {flag.round.case_id}, round {flag.round.number}): "
                f"{flag.target_ref} -> {new_ref}"
            )
            flag.target_ref = new_ref
            flag.save(update_fields=["target_ref", "updated_at"])

    def _scopes(self, amount_refs):
        """Rewrite the amount refs in open correction scopes; return how many changed."""
        count = 0
        models = {config.get_detail_model() for config in CASE_TYPES.values()}
        for model in models:
            rows = model.objects.select_for_update().filter(additional_details__has_key=SCOPE_KEY)
            for row in rows.order_by("pk"):
                scope = row.additional_details[SCOPE_KEY]
                old = amount_refs.get(str(scope.get("round_id")), set())
                changed = False
                for key in SCOPE_LISTS:
                    refs = scope.get(key) or []
                    renumbered = [renumber(ref) if ref in old else ref for ref in refs]
                    if renumbered != refs:
                        self.stdout.write(
                            f"scope of case {row.case_id}: {key} {refs} -> {renumbered}"
                        )
                        scope[key] = renumbered
                        changed = True
                if changed:
                    row.save(update_fields=["additional_details", "updated_at"])
                    count += 1
        return count
