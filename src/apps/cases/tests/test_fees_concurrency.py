"""A payment notice racing the filer's own request to file (efiling §19, spec 0021 §8.1).

Real threads on real connections: ``select_for_update`` is a no-op on SQLite,
so these run only on PostgreSQL (CI sets ``DATABASE_URL``).
"""

import threading
import time

import pytest
from django.db import OperationalError, connection, connections

from apps.api.errors import BusinessError
from apps.cases import errors
from apps.cases.models import Case, CaseStatus, FilingDemand, FilingDemandStatus
from apps.cases.services import fees, filing
from apps.payments.models import Demand
from apps.payments.services import PaymentService

from .test_fees import signed_case

pytestmark = [
    pytest.mark.django_db(transaction=True),
    pytest.mark.skipif(
        connection.vendor != "postgresql", reason="row locks need PostgreSQL (spec 0017 #8)"
    ),
]

RACE_TIMEOUT_SECONDS = 30
# How long a thread holding its first lock waits for the other to take one too.
OVERLAP_SECONDS = 3


def race_holding_first_lock(*calls):
    """Run ``calls`` in threads, each pausing once it holds its first row lock.

    The pause lasts until every thread holds one, or ``OVERLAP_SECONDS`` when
    one is already waiting on a lock another holds. This makes the worst
    interleaving certain: two paths locking the same rows in opposite orders
    deadlock; paths sharing one order just queue. Returns each result or
    exception, and whether the race was seen: every thread held a lock at
    once, or a thread was seen waiting on a lock while another paused. A
    thread that never reached its lock leaves it unseen, so the caller can
    tell a real race from one thread finishing alone.
    """
    barrier = threading.Barrier(len(calls))
    results = [None] * len(calls)
    seen = threading.Event()

    def another_waits_on_a_lock(db_connection):
        """Poll, for up to ``OVERLAP_SECONDS``, for another backend waiting on a lock.

        On a cursor of its own, so the paused query's rows are left for its caller.
        """
        cursor = db_connection.connection.cursor()
        deadline = time.monotonic() + OVERLAP_SECONDS
        while time.monotonic() < deadline:
            cursor.execute(
                "SELECT 1 FROM pg_stat_activity WHERE datname = current_database() "
                "AND pid <> pg_backend_pid() AND wait_event_type = 'Lock'"
            )
            if cursor.fetchone():
                return True
            time.sleep(0.05)
        return False

    def run(index, call):
        paused = False

        def pause_after_first_lock(execute, sql, params, many, context):
            nonlocal paused
            result = execute(sql, params, many, context)
            if not paused and "FOR UPDATE" in sql:
                paused = True
                try:
                    barrier.wait(timeout=OVERLAP_SECONDS)
                    seen.set()
                except threading.BrokenBarrierError:
                    # Queued behind this lock, the other thread cannot reach
                    # the barrier: look for it waiting on the lock instead.
                    if another_waits_on_a_lock(context["connection"]):
                        seen.set()
            return result

        try:
            with connection.execute_wrapper(pause_after_first_lock):
                results[index] = call()
        except BaseException as exc:  # noqa: BLE001 - reported to the test
            results[index] = exc
        finally:
            connections.close_all()

    threads = [threading.Thread(target=run, args=(i, c), daemon=True) for i, c in enumerate(calls)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=RACE_TIMEOUT_SECONDS)
    stuck = [thread for thread in threads if thread.is_alive()]
    assert not stuck, f"{len(stuck)} worker(s) still running after {RACE_TIMEOUT_SECONDS}s"
    return results, seen.is_set()


@pytest.mark.usefixtures("case_routing")
def test_a_payment_notice_and_submit_for_scrutiny_do_not_deadlock(client, user, draft, pdf):
    signed_case(client, user, draft, pdf)
    filing_demand = FilingDemand.objects.get(case_id=draft)
    demand = Demand.objects.get(pk=filing_demand.demand_id)
    payment = PaymentService.create_payment(
        demand=demand,
        demand_item_ids=list(demand.items.values_list("pk", flat=True)),
        client_request_id="race",
        actor=user,
    ).payment
    # Paid in full; the notice has not run yet when the filer asks to file.
    PaymentService.confirm_payment(payment)

    (notice, request), raced = race_holding_first_lock(
        lambda: fees.on_payment_completed(demand.pk, True),
        lambda: filing.submit_for_scrutiny(draft, user),
    )

    assert raced, "the two never overlapped on a lock; the race was not exercised"
    for result in (notice, request):
        assert not isinstance(result, OperationalError), result
    # Whichever came second found the case already filed.
    if isinstance(request, BusinessError):
        assert request.error is errors.INVALID_STATUS_TRANSITION
        assert notice is True
    else:
        assert request.status == CaseStatus.UNDER_SCRUTINY
        assert notice is False
    case = Case.objects.get(pk=draft)
    assert case.status == CaseStatus.UNDER_SCRUTINY
    assert case.filed_at
    filing_demand.refresh_from_db()
    assert filing_demand.status == FilingDemandStatus.PAID
