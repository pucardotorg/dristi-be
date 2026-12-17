"""The one-off move of the cheque amount's stored refs from CHQ-3 to CHQ-2 (issue #524)."""

from io import StringIO

import pytest
from django.core.management import call_command

from apps.cases.services.correction import SCOPE_KEY
from apps.scrutiny import ports
from apps.scrutiny.enums import FlagStatus
from apps.scrutiny.models import ScrutinyFlag
from apps.scrutiny.services import rounds

from .factories import correct_amount, draft_field

pytestmark = pytest.mark.django_db


def flagged_before_the_renumber(case, officer):
    """Send the amount back as it was stored before the renumber: ``CHQ-3[0]``."""
    flag = draft_field(case, officer, "CHQ-2[0]", note="Amount differs.")[0]
    rounds.send_back(case.pk, officer)
    ScrutinyFlag.objects.filter(pk=flag.pk).update(
        target_ref="CHQ-3[0]", target_label="Cheque amount"
    )
    row = ports.detail(case)
    scope = row.additional_details[SCOPE_KEY]
    scope["fields"] = ["CHQ-3[0]", "LDN-2[0]"]
    scope["required"] = ["CHQ-3[0]"]
    row.save()
    return flag


def run(*args):
    out = StringIO()
    call_command("scrutiny_renumber_cheque_amount", *args, stdout=out)
    return out.getvalue()


def scope_of(case):
    return ports.detail(case).additional_details[SCOPE_KEY]


def test_rewrites_flags_and_open_correction_scopes_once(case, officer, filer):
    flag = flagged_before_the_renumber(case, officer)
    assert "Rewrote 1 flag(s) and 1 correction scope(s)" in run()
    flag.refresh_from_db()
    scope = scope_of(case)
    assert (flag.target_ref, scope["fields"], scope["required"]) == (
        "CHQ-2[0]",
        ["CHQ-2[0]", "LDN-2[0]"],
        ["CHQ-2[0]"],
    )
    # The filer can now correct the amount, and that answers the flag.
    correct_amount(case, filer)
    flag.refresh_from_db()
    assert flag.status == FlagStatus.RESPONDED
    # Running again changes nothing.
    assert "Rewrote 0 flag(s) and 0 correction scope(s)" in run()


def test_dry_run_saves_nothing(case, officer):
    flag = flagged_before_the_renumber(case, officer)
    output = run("--dry-run")
    assert "Would rewrite 1 flag(s) and 1 correction scope(s)" in output
    assert "CHQ-3[0] -> CHQ-2[0]" in output
    flag.refresh_from_db()
    assert (flag.target_ref, scope_of(case)["fields"]) == ("CHQ-3[0]", ["CHQ-3[0]", "LDN-2[0]"])


def test_leaves_a_cheque_number_flag_alone(case, officer):
    flag = draft_field(case, officer, "CHQ-3[0]", note="Number differs.")[0]
    rounds.send_back(case.pk, officer)
    assert "Rewrote 0 flag(s) and 0 correction scope(s)" in run()
    flag.refresh_from_db()
    assert (flag.target_ref, scope_of(case)["fields"]) == ("CHQ-3[0]", ["CHQ-3[0]"])
