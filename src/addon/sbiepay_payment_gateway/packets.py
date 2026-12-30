"""SBIePay packet encoding: field cleaning, amounts and Other Details (spec 0043 #4).

These functions are pure and independently testable. They never raise a
``ProviderError`` — the request builder maps a bad amount to
``SBIEPAY_AMOUNT_INVALID`` — so that encoding stays a transport concern and the
addon never rounds a court fee (spec 0043 #4.7).
"""

import re
from decimal import Decimal

from . import constants

# Allowed characters in a cleaned packet value (spec 0043 #4.4): letters, digits
# and the guide's set ``_ . @ / space , - : '``. The pipe, equals and caret that
# delimit packets, and anything else, are removed. The hyphen is last so it is a
# literal, not a range.
_DISALLOWED = re.compile(r"[^A-Za-z0-9_.@/ ,:'-]")


def clean(value: str, max_len: int) -> str:
    """Strip disallowed characters and truncate to ``max_len`` (spec 0043 #4.4)."""

    return _DISALLOWED.sub("", value or "")[:max_len]


def format_amount(amount: Decimal) -> str:
    """Format a positive ``Decimal`` with exactly two decimals, never rounding.

    Raises :class:`ValueError` when the amount is not positive or carries more
    than two decimal places (``12.509`` is a caller bug, not something to round;
    spec 0043 #4.7). ``775`` -> ``"775.00"``, ``12.5`` -> ``"12.50"``.
    """

    if amount <= 0:
        raise ValueError("The SBIePay posting amount must be greater than zero.")
    exponent = amount.as_tuple().exponent
    if isinstance(exponent, int) and exponent < -constants.AMOUNT_DECIMAL_PLACES:
        raise ValueError("The SBIePay posting amount carries more than two decimal places.")
    return f"{amount:.{constants.AMOUNT_DECIMAL_PLACES}f}"


def pipe_join(fields: list[str]) -> str:
    """Join Transaction-packet fields with ``|`` (spec 0043 #4.3)."""

    return "|".join(fields)


def build_other_details(
    reference: str,
    demand_numbers: tuple[str, ...],
    *,
    max_fields: int = constants.OTHER_DETAILS_MAX_FIELDS,
    max_len: int = constants.OTHER_DETAILS_MAX_LEN,
) -> str:
    """Build the caret-delimited Other Details field (spec 0043 #4.4).

    ``^DRISTI^<reference>^<demand>^<demand>^…^`` — at most ``max_fields``
    caret-delimited fields and ``max_len`` characters, carets at both ends. When
    the demand numbers do not fit, they are cut and the last field becomes
    ``AND N MORE``. Correlation never depends on this field, so a hard truncation
    of a pathological reference is acceptable.
    """

    head = [constants.OTHER_DETAILS_TAG, clean(reference, max_len)]
    demands = [clean(str(number), max_len) for number in demand_numbers]

    full = head + demands
    wrapped = _wrap(full)
    if len(full) <= max_fields and len(wrapped) <= max_len:
        return wrapped

    total = len(demands)
    for keep in range(total - 1, -1, -1):
        fields = head + demands[:keep] + [f"AND {total - keep} MORE"]
        candidate = _wrap(fields)
        if len(fields) <= max_fields and len(candidate) <= max_len:
            return candidate

    return _wrap(head)[:max_len]


def _wrap(fields: list[str]) -> str:
    """Join with ``^`` and add a caret at both ends."""

    return "^" + "^".join(fields) + "^"


def split_fee_gst(value: str) -> tuple[str, str]:
    """Split a ``Total Fee^GST`` pair, e.g. ``"4.50^0.81"`` -> ``("4.50", "0.81")``."""

    fee, separator, gst = (value or "").partition(constants.FEE_GST_SEPARATOR)
    return (fee.strip(), gst.strip()) if separator else (fee.strip(), "")
