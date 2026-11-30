"""The lifecycle (spec 0039 #4, #6.7, #7, #9.1): send, move back, complete, trigger."""

import pytest

from apps.api.errors import BusinessError
from apps.hearings.models import Hearing
from apps.orders import court_actions, signals
from apps.orders.enums import OrderStatus, TaskKey
from apps.orders.models import Order, OrderWorkflowRun
from apps.orders.services import common, drafting, items, lifecycle, next_hearing, signing

from .factories import TODAY, code, mark_roll

pytestmark = pytest.mark.django_db


def names(calls, kind):
    return [(args[1], kwargs.get("action")) for name, args, kwargs in calls if name == kind]


def sign(order, signer):
    """Record a signature the way a DSC module would: nothing e-sign specific."""
    return signing.record_signed_file(order.pk, "signed-file-1", "DSC", actor=signer)


# -- send for signing ------------------------------------------------------------------


def test_send_needs_text(order, hearing, staff, setter):
    next_hearing.set_next_hearing(order.pk, state="NOT_LISTED_AGAIN", actor=setter)
    mark_roll(hearing, staff)
    for blank in ("", "<p>&nbsp;</p>", "<p> </p>"):
        drafting.edit_text(order.pk, blank, actor=staff)
        with pytest.raises(BusinessError) as excinfo:
            lifecycle.send_for_signing(order.pk, actor=staff)
        assert code(excinfo) == "E14005"


def test_send_needs_a_settled_next_hearing(order, hearing, staff):
    drafting.edit_text(order.pk, "<p>Heard.</p>", actor=staff)
    mark_roll(hearing, staff)
    with pytest.raises(BusinessError) as excinfo:
        lifecycle.send_for_signing(order.pk, actor=staff)
    assert code(excinfo) == "E14006"


def test_send_needs_complete_attendance_in_a_hearing(order, staff, setter):
    drafting.edit_text(order.pk, "<p>Heard.</p>", actor=staff)
    next_hearing.set_next_hearing(order.pk, state="NOT_LISTED_AGAIN", actor=setter)
    with pytest.raises(BusinessError) as excinfo:
        lifecycle.send_for_signing(order.pk, actor=staff)
    assert code(excinfo) == "E14007"


def test_an_order_outside_a_hearing_needs_no_attendance(case, staff, setter):
    order = drafting.create_outside_hearing(case_id=case.pk, actor=staff)
    drafting.edit_text(order.pk, "<p>Cognizance taken.</p>", actor=staff)
    next_hearing.set_next_hearing(order.pk, state="NOT_LISTED_AGAIN", actor=setter)
    assert lifecycle.send_for_signing(order.pk, actor=staff).status == OrderStatus.SENT_FOR_SIGNING


def test_sending_opens_sign_and_fill_tasks_and_closes_the_draft_task(ready, staff, record_ports):
    lifecycle.send_for_signing(ready.pk, actor=staff)
    assert (TaskKey.DRAFT_ORDER, None) in names(record_ports, "complete_task")
    assert [role for _, role in names(record_ports, "open_task")][-2:] == [
        court_actions.SIGN,
        court_actions.FILL_DATA,
    ]


def test_order_data_need_not_be_filled_to_send(ready, staff):
    items.add(ready.pk, "COST", actor=staff)  # mandatory fields empty
    ready.refresh_from_db()
    assert lifecycle.send_for_signing(ready.pk, actor=staff).status == OrderStatus.SENT_FOR_SIGNING


def test_complete_data_opens_no_fill_task(ready, staff, record_ports):
    items.add(ready.pk, "JUDGEMENT", actor=staff)
    lifecycle.mark_complete(ready.pk, actor=staff)
    record_ports.clear()
    lifecycle.send_for_signing(ready.pk, actor=staff)
    assert TaskKey.FILL_ORDER_DATA not in [
        args[1] for n, args, _ in record_ports if n == "open_task"
    ]


def test_only_a_draft_can_be_sent_and_the_error_names_what_is_allowed(ready, staff):
    lifecycle.send_for_signing(ready.pk, actor=staff)
    with pytest.raises(BusinessError) as excinfo:
        lifecycle.send_for_signing(ready.pk, actor=staff)
    assert code(excinfo) == "E14001"
    assert excinfo.value.allowed_actions == [
        "edit_title",
        "change_type",
        "link_document",
        "move_to_draft",
        "sign",
        "add_item",
        "edit_item",
        "remove_item",
        "confirm_item",
        "mark_complete",
        "edit_diary_entry",
    ]


# -- move back ---------------------------------------------------------------------------


def test_moving_back_clears_the_signing_and_swaps_the_tasks(ready, staff, record_ports):
    lifecycle.send_for_signing(ready.pk, actor=staff)
    Order.objects.filter(pk=ready.pk).update(signing_file_id="prepared")
    record_ports.clear()
    order = lifecycle.move_to_draft(ready.pk, actor=staff)
    assert order.status == OrderStatus.DRAFT
    assert order.signing_file_id == ""
    assert {args[1] for n, args, _ in record_ports if n == "expire_task"} == {
        TaskKey.SIGN_ORDER,
        TaskKey.FILL_ORDER_DATA,
    }
    assert [args[1] for n, args, _ in record_ports if n == "open_task"] == [TaskKey.DRAFT_ORDER]


def test_move_back_is_refused_after_signing(ready, staff, signer):
    lifecycle.send_for_signing(ready.pk, actor=staff)
    sign(ready, signer)
    with pytest.raises(BusinessError) as excinfo:
        lifecycle.move_to_draft(ready.pk, actor=staff)
    assert code(excinfo) == "E14016"


def test_a_resend_resets_complete_data_and_keeps_its_values(ready, staff):
    item = items.add(
        ready.pk,
        "COST",
        actor=staff,
        values={
            "amount": "9.00",
            "paying_party": "ACCUSED",
            "receiving_party": "COURT",
            "pay_by": "2026-12-01",
        },
    )
    lifecycle.mark_complete(ready.pk, actor=staff)
    lifecycle.send_for_signing(ready.pk, actor=staff)
    lifecycle.move_to_draft(ready.pk, actor=staff)
    order = lifecycle.send_for_signing(ready.pk, actor=staff)
    assert order.data_complete is False
    item.refresh_from_db()
    assert item.values["amount"] == "9.00"


# -- completion and triggering --------------------------------------------------------------------


def test_signing_an_order_with_incomplete_data_does_not_trigger_it(ready, staff, signer):
    lifecycle.send_for_signing(ready.pk, actor=staff)
    order = sign(ready, signer)
    assert order.status == OrderStatus.SIGNED
    assert order.signed_by == signer
    assert order.triggered_at is None
    assert not OrderWorkflowRun.objects.filter(order=order).exists()


def test_completing_data_on_a_signed_order_triggers_it(ready, staff, signer):
    lifecycle.send_for_signing(ready.pk, actor=staff)
    sign(ready, signer)
    order = lifecycle.mark_complete(ready.pk, actor=staff)
    assert order.status == OrderStatus.TRIGGERED
    assert order.triggered_at is not None


def test_signing_an_order_with_complete_data_triggers_it(ready, staff, signer):
    lifecycle.mark_complete(ready.pk, actor=staff)
    lifecycle.send_for_signing(ready.pk, actor=staff)
    order = sign(ready, signer)
    assert order.status == OrderStatus.TRIGGERED


@pytest.mark.parametrize("sign_first", [True, False])
def test_sign_and_complete_in_either_order_trigger_exactly_once(
    hearing, order, staff, signer, setter, django_capture_on_commit_callbacks, sign_first
):
    drafting.edit_text(order.pk, "<p>x</p>", actor=staff)
    next_hearing.set_next_hearing(
        order.pk, state="LISTED", date=TODAY.replace(day=19), purpose="APPEARANCE", actor=setter
    )
    mark_roll(hearing, staff)
    received = []
    receiver = lambda **kw: received.append(kw["order_id"])  # noqa: E731
    signals.order_triggered.connect(receiver, weak=False)
    try:
        with django_capture_on_commit_callbacks(execute=False) as callbacks:
            if sign_first:
                lifecycle.send_for_signing(order.pk, actor=staff)
                sign(order, signer)
                lifecycle.mark_complete(order.pk, actor=staff)
            else:
                lifecycle.mark_complete(order.pk, actor=staff)
                lifecycle.send_for_signing(order.pk, actor=staff)
                sign(order, signer)
            # Marking complete again, or signing again, is refused: no second trigger.
            with pytest.raises(BusinessError) as again:
                lifecycle.mark_complete(order.pk, actor=staff)
            assert code(again) == "E14001"
            with pytest.raises(BusinessError) as twice:
                sign(order, signer)
            assert code(twice) == "E14001"
        assert received == []  # nothing is sent before the commit
        for callback in callbacks:
            callback()
    finally:
        signals.order_triggered.disconnect(receiver)
    assert received == [order.pk]
    assert OrderWorkflowRun.objects.filter(order=order, step="HEARING").count() == 1


def test_triggering_locks_attendance_and_expires_the_draft_task(
    ready, staff, signer, hearing, record_ports
):
    lifecycle.send_for_signing(ready.pk, actor=staff)
    sign(ready, signer)
    lifecycle.mark_complete(ready.pk, actor=staff)
    assert Hearing.objects.get(pk=hearing.pk).attendance_locked_at is not None
    assert TaskKey.DRAFT_ORDER in [args[1] for n, args, _ in record_ports if n == "expire_task"]


def test_a_triggered_order_accepts_nothing_more(ready, staff, signer):
    lifecycle.send_for_signing(ready.pk, actor=staff)
    sign(ready, signer)
    lifecycle.mark_complete(ready.pk, actor=staff)
    for action in (
        lambda: drafting.edit_text(ready.pk, "<p>x</p>", actor=staff),
        lambda: drafting.edit_title(ready.pk, "x", actor=staff),
        lambda: drafting.change_type(ready.pk, "NORMAL", actor=staff),
        lambda: items.add(ready.pk, "BAIL", actor=staff),
        lambda: lifecycle.reopen(ready.pk, actor=staff),
        lambda: drafting.discard(ready.pk, actor=staff),
    ):
        with pytest.raises(BusinessError) as excinfo:
            action()
        assert code(excinfo) in ("E14001", "E14016")


def test_a_held_date_that_can_no_longer_be_confirmed_stops_completion_of_a_signed_order(
    ready, staff, signer, settings
):
    from apps.hearings.models import CourtCalendarEntry

    lifecycle.send_for_signing(ready.pk, actor=staff)
    sign(ready, signer)
    CourtCalendarEntry.objects.create(
        court=ready.court, date=ready.next_hearing_date, entry_type="HOLIDAY", reason="Closed"
    )
    with pytest.raises(BusinessError) as excinfo:
        lifecycle.mark_complete(ready.pk, actor=staff)
    assert code(excinfo) == "E10006"
    assert Order.objects.get(pk=ready.pk).status == OrderStatus.SIGNED


def test_reopen_is_possible_only_before_signing(ready, staff, signer):
    lifecycle.mark_complete(ready.pk, actor=staff)
    assert lifecycle.reopen(ready.pk, actor=staff).data_complete is False
    lifecycle.send_for_signing(ready.pk, actor=staff)
    sign(ready, signer)
    lifecycle.mark_complete(ready.pk, actor=staff)  # triggers
    with pytest.raises(BusinessError) as excinfo:
        lifecycle.reopen(ready.pk, actor=staff)
    assert code(excinfo) == "E14016"


def test_pending_stages_are_read_from_the_facts(ready, staff, signer):
    assert common.stages(ready) == ["DRAFTING"]
    lifecycle.send_for_signing(ready.pk, actor=staff)
    ready.refresh_from_db()
    assert common.stages(ready) == ["AWAITING_SIGNATURE", "ORDER_DATA_TO_FILL"]
    sign(ready, signer)
    ready.refresh_from_db()
    assert common.stages(ready) == ["ORDER_DATA_TO_FILL"]
    lifecycle.mark_complete(ready.pk, actor=staff)
    ready.refresh_from_db()
    assert common.stages(ready) == ["TRIGGERED"]


def test_marking_a_discarded_order_complete_is_refused(order, staff):
    Order.objects.filter(pk=order.pk).update(status=OrderStatus.DISCARDED, data_complete=True)
    with pytest.raises(BusinessError) as excinfo:
        lifecycle.mark_complete(order.pk, actor=staff)
    assert code(excinfo) == "E14001"


# -- workflow enqueueing does not depend on signal receivers ----------------------------


def test_a_failing_order_triggered_receiver_does_not_skip_the_workflow_enqueue(
    ready, staff, signer, monkeypatch, django_capture_on_commit_callbacks
):
    from apps.orders.tasks import run_order_workflows

    enqueued = []
    monkeypatch.setattr(run_order_workflows, "send", lambda order_id: enqueued.append(order_id))

    def failing(**kwargs):
        raise RuntimeError("receiver failed")

    lifecycle.send_for_signing(ready.pk, actor=staff)
    sign(ready, signer)
    signals.order_triggered.connect(failing, weak=False)
    try:
        # Callbacks run as Django runs them on commit; the signal's is robust, so it is logged.
        with django_capture_on_commit_callbacks(execute=True):
            lifecycle.mark_complete(ready.pk, actor=staff)
    finally:
        signals.order_triggered.disconnect(failing)
    assert enqueued == [str(ready.pk)]
    assert Order.objects.get(pk=ready.pk).status == OrderStatus.TRIGGERED


def test_a_failing_order_signed_receiver_does_not_skip_the_workflow_enqueue(
    ready, staff, signer, monkeypatch, django_capture_on_commit_callbacks
):
    from apps.orders.tasks import run_order_workflows

    enqueued = []
    monkeypatch.setattr(run_order_workflows, "send", lambda order_id: enqueued.append(order_id))

    def failing(**kwargs):
        raise RuntimeError("receiver failed")

    # Data complete first: the signature triggers, after ``order_signed`` is queued.
    lifecycle.mark_complete(ready.pk, actor=staff)
    lifecycle.send_for_signing(ready.pk, actor=staff)
    signals.order_signed.connect(failing, weak=False)
    try:
        with django_capture_on_commit_callbacks(execute=True):
            sign(ready, signer)
    finally:
        signals.order_signed.disconnect(failing)
    assert enqueued == [str(ready.pk)]
    assert Order.objects.get(pk=ready.pk).status == OrderStatus.TRIGGERED


def test_triggering_enqueues_the_workflows_once_and_still_sends_the_signal(
    ready, staff, signer, monkeypatch, django_capture_on_commit_callbacks
):
    from apps.orders.tasks import run_order_workflows

    events = []
    monkeypatch.setattr(
        run_order_workflows, "send", lambda order_id: events.append(("enqueue", order_id))
    )
    receiver = lambda **kw: events.append(("signal", str(kw["order_id"])))  # noqa: E731

    lifecycle.send_for_signing(ready.pk, actor=staff)
    sign(ready, signer)
    signals.order_triggered.connect(receiver, weak=False)
    try:
        with django_capture_on_commit_callbacks(execute=True):
            lifecycle.mark_complete(ready.pk, actor=staff)
    finally:
        signals.order_triggered.disconnect(receiver)
    assert events == [("enqueue", str(ready.pk)), ("signal", str(ready.pk))]


def test_marking_complete_data_complete_again_changes_nothing(ready, staff):
    lifecycle.mark_complete(ready.pk, actor=staff)
    before = Order.objects.get(pk=ready.pk)
    again = lifecycle.mark_complete(ready.pk, actor=staff)
    assert again.data_complete is True
    assert (again.data_version, again.data_completed_at) == (
        before.data_version,
        before.data_completed_at,
    )


def test_reopening_while_sent_for_signing_opens_a_fill_order_data_task(ready, staff, record_ports):
    lifecycle.mark_complete(ready.pk, actor=staff)
    lifecycle.send_for_signing(ready.pk, actor=staff)
    assert (TaskKey.FILL_ORDER_DATA, court_actions.FILL_DATA) not in names(
        record_ports, "open_task"
    )
    order = lifecycle.reopen(ready.pk, actor=staff)
    assert (order.status, order.data_complete) == (OrderStatus.SENT_FOR_SIGNING, False)
    assert (TaskKey.FILL_ORDER_DATA, court_actions.FILL_DATA) in names(record_ports, "open_task")


def test_reopening_a_draft_opens_no_task(ready, staff, record_ports):
    lifecycle.mark_complete(ready.pk, actor=staff)
    record_ports.clear()
    lifecycle.reopen(ready.pk, actor=staff)
    assert names(record_ports, "open_task") == []


def test_a_roll_that_cannot_be_locked_stops_the_trigger_and_writes_no_runs(
    ready, staff, signer, monkeypatch
):
    from apps.hearings import errors as hearing_errors
    from apps.hearings.exceptions import HearingError

    def refuse(hearing_id, actor):
        raise HearingError(error=hearing_errors.INVALID_TRANSITION)

    lifecycle.send_for_signing(ready.pk, actor=staff)
    sign(ready, signer)
    monkeypatch.setattr(lifecycle.courtroom, "lock_attendance", refuse)
    with pytest.raises(BusinessError) as excinfo:
        lifecycle.mark_complete(ready.pk, actor=staff)
    assert code(excinfo) == "E10001"
    order = Order.objects.get(pk=ready.pk)
    assert (order.status, order.data_complete) == (OrderStatus.SIGNED, False)
    assert not OrderWorkflowRun.objects.filter(order=order).exists()
