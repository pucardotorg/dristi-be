"""*Application action* through the order module, end to end (spec 0033 #8, issue #366)."""

import datetime

import pytest

from apps.applications import ports
from apps.applications.models import Application
from apps.applications.services import expiry
from apps.applications.tests.factories import TODAY, pass_order, schedule_hearing, submitted
from apps.orders.models import Order, OrderWorkflowRun
from apps.orders.services import (
    drafting,
    items,
    lifecycle,
    next_hearing,
    signing,
    triggering,
)
from apps.orders.tests.factories import all_roles, make_staff
from apps.organizations.enums import CourtLevel

pytestmark = pytest.mark.django_db

DAY = datetime.timedelta(days=1)
D20 = TODAY + 8 * DAY


@pytest.fixture
def staff(world, courtroom):
    for court, level in (
        (courtroom.parent, CourtLevel.ESTABLISHMENT),
        (courtroom, CourtLevel.COURTROOM),
    ):
        court.court_level = level
        court.save(update_fields=["court_level"])
    return make_staff(*all_roles(), court=courtroom, name="All roles")


def order_for(application, staff):
    return drafting.create_outside_hearing(
        case_id=application.case_id,
        actor=staff,
        preset={"kind": "APPLICATION", "application_id": str(application.pk)},
    )


def sign(order, staff, values, *, listed=None):
    """Answer the item, then complete, send and sign: the order triggers, its runs pending."""
    (item,) = order.items.filter(item_type__code="APPLICATION_ACTION")
    items.update(order.pk, item.pk, {**item.values, **values}, actor=staff)
    drafting.edit_text(order.pk, "<p>Ordered.</p>", actor=staff)
    if listed:
        next_hearing.set_next_hearing(
            order.pk, state="LISTED", date=listed, purpose="APPEARANCE", actor=staff
        )
    else:
        next_hearing.set_next_hearing(order.pk, state="NOT_LISTED_AGAIN", actor=staff)
    lifecycle.mark_complete(order.pk, actor=staff)
    lifecycle.send_for_signing(order.pk, actor=staff)
    signing.record_signed_file(order.pk, "signed", "DSC", actor=staff)


def trigger(order, staff, values, **kwargs):
    sign(order, staff, values, **kwargs)
    triggering.run(order.pk)
    return OrderWorkflowRun.objects.get(
        order=order, order_item__item_type__code="APPLICATION_ACTION"
    )


def postpone(world):
    hearing = schedule_hearing(world.case, TODAY + 9 * DAY)
    application = submitted(
        world,
        "POSTPONE_HEARING",
        data={"reason_code": "ILLNESS", "proposed_date": (TODAY + 22 * DAY).isoformat()},
        hearing_id=hearing.pk,
    )
    return hearing, application


def test_the_preset_adds_the_item_with_its_defaults(world, staff):
    application = submitted(world)
    (item,) = order_for(application, staff).items.all()
    assert item.item_type.code == "APPLICATION_ACTION"
    assert item.values["onboard"] is True and item.values["decides"] is False
    assert item.values["application_number"] == application.application_number


def test_an_unanswered_question_stops_completion(world, staff):
    application = submitted(world)
    order = order_for(application, staff)
    (item,) = order.items.all()
    items.update(order.pk, item.pk, {**item.values, "decides": True}, actor=staff)
    problems = items.completion_problems(Order.objects.get(pk=order.pk))
    assert ("items[1].values.outcome", "REQUIRED") in [(f, c) for f, _, c in problems]
    # The date question is not asked when the order decides: no problem on it.
    assert not any(f.endswith("bring_back_on") for f, _, _ in problems)


def test_a_signed_order_onboards_the_application(world, staff):
    application = submitted(world)
    values = {"bring_back_on": D20.isoformat(), "respond_by": (D20 - DAY).isoformat()}
    run = trigger(order_for(application, staff), staff, values)
    assert run.status == "DONE", run.error_code
    application = Application.objects.get(pk=application.pk)
    assert application.status == "PENDING_DECISION"
    assert (application.decision_date, application.respond_by) == (D20, D20 - DAY)


def test_a_signed_order_dismisses_the_application(world, staff):
    application = submitted(world)
    values = {"onboard": False, "decides": True, "outcome": "DISMISSED"}
    run = trigger(order_for(application, staff), staff, values)
    assert run.status == "DONE", run.error_code
    assert Application.objects.get(pk=application.pk).status == "DISMISSED"


def test_the_item_is_not_offered_without_a_pending_application(world, staff):
    application = submitted(world)
    order = order_for(application, staff)
    trigger(order, staff, {"onboard": False, "decides": True, "outcome": "DISMISSED"})
    other = drafting.create_outside_hearing(case_id=application.case_id, actor=staff)
    (row,) = [r for r in items.catalogue(other) if r["code"] == "APPLICATION_ACTION"]
    assert row["unavailable_reason"]["code"] == "NO_PENDING_APPLICATION"


def test_a_live_order_is_the_applications_pending_order(world, staff):
    application = submitted(world)
    order = order_for(application, staff)
    live = ports.live_items_targeting([application.pk])[application.pk]
    assert (live["id"], live["status"]) == (order.pk, "DRAFT")
    trigger(order, staff, {"onboard": False, "decides": True, "outcome": "DISMISSED"})
    assert ports.live_items_targeting([application.pk]) == {}


def test_accepting_a_postpone_moves_the_hearing_in_the_same_order(
    world, staff, django_capture_on_commit_callbacks
):
    _, application = postpone(world)
    pass_order(application, onboard=True, bring_back_on=TODAY + 7 * DAY, respond=False)
    order = order_for(application, staff)
    accept = {"decides": True, "outcome": "ACCEPTED"}
    # The hearing step's commit fires its move signal before the item's step runs.
    with django_capture_on_commit_callbacks(execute=True):
        run = trigger(order, staff, accept, listed=TODAY + 22 * DAY)
    assert run.status == "DONE", run.error_code
    assert Application.objects.get(pk=application.pk).status == "ACCEPTED"


def test_a_triggered_order_still_to_run_keeps_its_application_from_expiring(world, staff):
    hearing, application = postpone(world)
    order = order_for(application, staff)
    sign(order, staff, {"bring_back_on": (TODAY + 5 * DAY).isoformat(), "respond": False})
    assert Order.objects.get(pk=order.pk).status == "TRIGGERED"
    assert application.pk in ports.live_items_targeting([application.pk])
    assert expiry.expire_for_hearing(hearing.pk, "HEARING_MOVED") == 0
    triggering.run(order.pk)
    assert ports.live_items_targeting([application.pk]) == {}
