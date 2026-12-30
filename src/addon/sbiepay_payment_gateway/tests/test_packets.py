"""Packet-encoding tests: cleaning, amounts and Other Details (spec 0043 #4, #17)."""

from decimal import Decimal

import pytest

from addon.sbiepay_payment_gateway import packets


def test_clean_keeps_allowed_characters():
    assert packets.clean("a.b_c@d/e f,g-h:i'j", 100) == "a.b_c@d/e f,g-h:i'j"


def test_clean_removes_packet_delimiters():
    assert packets.clean("a|b=c^d", 100) == "abcd"


def test_clean_removes_other_specials_and_truncates():
    assert packets.clean("héllo#world!", 100) == "hlloworld"
    assert packets.clean("abcdef", 3) == "abc"


def test_format_amount_two_decimals():
    assert packets.format_amount(Decimal("775")) == "775.00"
    assert packets.format_amount(Decimal("12.5")) == "12.50"
    assert packets.format_amount(Decimal("12.50")) == "12.50"


def test_format_amount_refuses_three_decimals_never_rounds():
    with pytest.raises(ValueError):
        packets.format_amount(Decimal("12.509"))


def test_format_amount_refuses_non_positive():
    with pytest.raises(ValueError):
        packets.format_amount(Decimal("0"))
    with pytest.raises(ValueError):
        packets.format_amount(Decimal("-5.00"))


def test_other_details_caret_layout():
    result = packets.build_other_details("PAY-1", ("DMD-1", "DMD-2"))
    assert result == "^DRISTI^PAY-1^DMD-1^DMD-2^"
    assert result.startswith("^") and result.endswith("^")


def test_other_details_cleans_values():
    result = packets.build_other_details("PAY|1", ("DMD^2",))
    assert "|" not in result[1:-1].replace("^", "")  # carets are structure, not data
    assert result == "^DRISTI^PAY1^DMD2^"


def test_other_details_respects_field_limit_with_and_n_more():
    demands = tuple(f"D{n}" for n in range(40))
    result = packets.build_other_details("PAY-1", demands, max_fields=6)
    fields = result.strip("^").split("^")
    assert len(fields) <= 6
    assert fields[0] == "DRISTI"
    assert fields[-1].startswith("AND ") and fields[-1].endswith(" MORE")


def test_other_details_respects_length_limit():
    demands = tuple(f"DEMAND-NUMBER-{n:04d}" for n in range(60))
    result = packets.build_other_details("PAY-1", demands, max_len=80)
    assert len(result) <= 80
    assert result.endswith("^")


def test_split_fee_gst():
    assert packets.split_fee_gst("4.50^0.81") == ("4.50", "0.81")
    assert packets.split_fee_gst("4.50") == ("4.50", "")
    assert packets.split_fee_gst("") == ("", "")
