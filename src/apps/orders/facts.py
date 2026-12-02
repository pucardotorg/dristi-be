"""What an order's items are checked against, read once for a screen of many items (#6.3, #10.2).

The order screen and its live view check every item, and each check reads the
case's people (``apps.cases.selectors.order_context``) and the hearing purposes.
Inside ``read_once()`` each is read once for the whole screen instead of once per
item and field. Outside it every call reads afresh, so a service that changes
the case never sees a stale value. The memo lives in a context variable and ends
with the block, so nothing outlives one request.
"""

import contextvars
from contextlib import contextmanager

from apps.cases import selectors as case_selectors
from apps.hearings.models import HearingPurpose

_memo = contextvars.ContextVar("orders_facts", default=None)


@contextmanager
def read_once():
    """Within the block, read each case's people and the active hearing purposes once."""
    token = _memo.set({})
    try:
        yield
    finally:
        _memo.reset(token)


def _remembered(key, read):
    memo = _memo.get()
    if memo is None:
        return read()
    if key not in memo:
        memo[key] = read()
    return memo[key]


def order_context(case_id):
    """The case's people and facts an order reads (``apps.cases.selectors.order_context``)."""
    return _remembered(("case", case_id), lambda: case_selectors.order_context(case_id))


def active_purpose_codes():
    """The codes of the active hearing purposes."""
    return _remembered(
        ("purposes",),
        lambda: frozenset(HearingPurpose.objects.active().values_list("code", flat=True)),
    )
