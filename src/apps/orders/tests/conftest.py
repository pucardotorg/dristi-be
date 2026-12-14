"""Fixtures shared by the orders tests.

Courts, cases and users come from the hearings test builders; dates are fixed the
way the product fixes them (``listing.hold`` then ``confirm``), never by writing rows.
"""

import pytest

from apps.hearings.tests.conftest import (  # noqa: F401  (fixtures re-exported)
    advocate_user,
    business_date,
    case,
    complainant_user,
    courtroom,
    establishment,
    foreign_court,
    no_query_cache,
    other_case,
    sibling_courtroom,
    stranger,
    third_case,
)
from apps.orders.handlers import base
from apps.orders.handlers.base import OrderItemHandler, RunResult

from .factories import DRAFTER, FILLER, SETTER, SIGNER, all_roles, make_staff


@pytest.fixture
def drafter(courtroom):  # noqa: F811
    return make_staff(DRAFTER, court=courtroom, name="Drafter")


@pytest.fixture
def filler(courtroom):  # noqa: F811
    return make_staff(FILLER, court=courtroom, name="Filler")


@pytest.fixture
def setter(courtroom):  # noqa: F811
    return make_staff(SETTER, court=courtroom, name="Setter")


@pytest.fixture
def signer(courtroom):  # noqa: F811
    return make_staff(SIGNER, court=courtroom, name="Signer")


@pytest.fixture
def staff(courtroom):  # noqa: F811
    """Staff of ``courtroom`` holding every order role and the hearing controller role there."""
    return make_staff(*all_roles(), court=courtroom, name="All roles")


class AnyApplication(OrderItemHandler):
    """*Application action* taking any application: orders' tests need no applications."""

    item_codes = ("APPLICATION_ACTION",)

    def execute(self, ctx, values, *, run_id):
        return RunResult("DONE")


@pytest.fixture(autouse=True)
def any_application(monkeypatch):
    """Stand in for ``apps.applications``' handler, which needs real applications."""
    monkeypatch.setitem(base._registry, "APPLICATION_ACTION", AnyApplication())


@pytest.fixture(autouse=True)
def record_ports(monkeypatch):
    """Record what the stand-ins for 0011 are asked, so tests assert on it."""
    from apps.orders import ports

    calls = []

    def recorder(name):
        def record(*args, **kwargs):
            calls.append((name, args, kwargs))
            return f"ref:{name}"

        return record

    for name in (
        "open_task",
        "complete_task",
        "expire_task",
        "open_item_task",
        "complete_item_task",
        "complete_case_task",
        "dispatch_stage_event",
        "record_outcome",
    ):
        monkeypatch.setattr(ports, name, recorder(name))
    return calls


@pytest.fixture
def hearing(case, staff):  # noqa: F811
    """A started hearing of ``case``, today."""
    from .factories import started_hearing

    return started_hearing(case, staff)


@pytest.fixture
def order(hearing, drafter):
    """The draft order of ``hearing``."""
    from apps.orders.services import drafting

    return drafting.create_in_hearing(hearing_id=hearing.pk, actor=drafter)[0]


@pytest.fixture
def ready(hearing, order, staff):
    """A hearing order ready to send for signing: text written, next hearing set, roll marked."""
    from apps.orders.services import drafting, next_hearing

    from .factories import TODAY, mark_roll

    drafting.edit_text(order.pk, "<p>Heard. Called again on the next date.</p>", actor=staff)
    next_hearing.set_next_hearing(
        order.pk,
        state="LISTED",
        date=TODAY.replace(day=19),
        purpose="EVIDENCE_OF_COMPLAINANT",
        actor=staff,
    )
    mark_roll(hearing, staff)
    order.refresh_from_db()
    return order
