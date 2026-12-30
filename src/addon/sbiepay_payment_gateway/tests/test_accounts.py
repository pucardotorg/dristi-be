"""Multiaccount settlement-split tests (spec 0043 #4.5, #17)."""

from decimal import Decimal

import pytest

from addon.sbiepay_payment_gateway import accounts, constants
from apps.payments.providers.base import ProviderPermanentError

from .base import make_line


def test_maps_by_account_head_first():
    line = make_line("100.00", charge_type="COURT_FEE", account_head="HEAD-1")
    account_map = {"HEAD-1": "ACCT-HEAD", "COURT_FEE": "ACCT-TYPE"}
    identifier = accounts.resolve_identifier(line, account_map)
    assert identifier == "ACCT-HEAD"


def test_maps_by_charge_type_when_no_head():
    line = make_line("100.00", charge_type="COURT_FEE")
    assert accounts.resolve_identifier(line, {"COURT_FEE": "ACCT-TYPE"}) == "ACCT-TYPE"


def test_unmapped_charge_raises():
    line = make_line("100.00", charge_type="APPLICATION_FEE")
    with pytest.raises(ProviderPermanentError) as caught:
        accounts.resolve_identifier(line, {"COURT_FEE": "ACCT"})
    assert caught.value.code == constants.SBIEPAY_ACCOUNT_UNMAPPED


def test_groups_sums_and_orders_deterministically():
    lines = [
        make_line("50.00", charge_type="COURT_FEE"),
        make_line("25.00", charge_type="COURT_FEE"),
        make_line("30.00", charge_type="ADVOCATE_WELFARE_FUND"),
    ]
    account_map = {"COURT_FEE": "ZZZ-COURT", "ADVOCATE_WELFARE_FUND": "AAA-AWF"}
    packet, instructions = accounts.build_account_packet(
        lines, account_map=account_map, total=Decimal("105.00")
    )
    # Ordered by identifier: AAA before ZZZ (determinism, spec 0017 #9.2 rule 2).
    assert [i.identifier for i in instructions] == ["AAA-AWF", "ZZZ-COURT"]
    assert packet == "30.00|INR|AAA-AWF||75.00|INR|ZZZ-COURT"


def test_amount_inconsistency_raises():
    lines = [make_line("50.00", charge_type="COURT_FEE")]
    with pytest.raises(ProviderPermanentError) as caught:
        accounts.build_account_packet(
            lines, account_map={"COURT_FEE": "ACCT"}, total=Decimal("60.00")
        )
    assert caught.value.code == constants.SBIEPAY_AMOUNT_INCONSISTENT
