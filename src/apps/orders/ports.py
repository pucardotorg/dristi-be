"""What orders need from modules that are not built yet (spec 0039 #1.1, #2.1, #12.1).

Spec 0039 relies on the 0011 workflow engine with its pending tasks and
case-stage events, and on a case outcome that ``apps.cases`` does not record.
Every call orders makes to them goes through this module, so each stand-in
below is replaced here, and only here, when the real one lands (the same arrangement as
``apps/hearings/ports.py`` and ``apps/scrutiny/ports.py``):

* Tasks — none yet: the three order tasks are logged, not stored. Pending orders
  never read tasks: its tabs come from the order's own facts (#4, ``PND-02``).
* Stage events — logged and sent as ``case_stage_event``; nothing moves a case
  stage until 0011 exists (``PUB-05``).
* Outcome — logged; ``Case`` has no outcome field yet.

Court access is not a stand-in: ``permissions`` checks court actions per
courtroom with ``apps.organizations.selectors`` (spec 0029).
"""

import logging

from django.dispatch import Signal

logger = logging.getLogger(__name__)

# Sent for each stage event, until 0011's ``CaseWorkflowService.dispatch`` exists.
case_stage_event = Signal()


# Pending tasks (#12.1)


def open_task(order_id, task_key, *, title, action=None, court_id=None):
    """Open a pending task for ``order_id``, for the holders of ``action`` in the courtroom.

    PLACEHOLDER: logged only. 0011 resolves the users through ``action_holders``
    (spec 0029 #10.4).
    """
    logger.info(
        "event=ORDER_TASK_OPENED order=%s task=%s title=%s action=%s",
        order_id,
        task_key,
        title,
        action,
    )


def complete_task(order_id, task_key):
    """Complete the order's open task ``task_key``. PLACEHOLDER: logged only."""
    logger.info("event=ORDER_TASK_COMPLETED order=%s task=%s", order_id, task_key)


def expire_task(order_id, task_key):
    """Expire the order's open task ``task_key``. PLACEHOLDER: logged only."""
    logger.info("event=ORDER_TASK_EXPIRED order=%s task=%s", order_id, task_key)


def open_item_task(order_id, item_id, task_key, *, side, due=None, detail=None):
    """Open a citizen-side task for an order item (#9.3). PLACEHOLDER: logged only.

    Returns the task reference the handler records in its run result.
    """
    reference = f"ORDER_ITEM:{item_id}:{task_key}"
    logger.info(
        "event=ORDER_ITEM_TASK_OPENED order=%s item=%s task=%s side=%s due=%s",
        order_id,
        item_id,
        task_key,
        side,
        due,
    )
    return reference


def complete_item_task(item_id, task_key):
    """Complete an item's citizen-side task. PLACEHOLDER: logged only."""
    logger.info("event=ORDER_ITEM_TASK_COMPLETED item=%s task=%s", item_id, task_key)


def complete_case_task(case_id, task_key):
    """Complete the case's open task ``task_key``, e.g. ``take_cognizance``. PLACEHOLDER."""
    logger.info("event=CASE_TASK_COMPLETED case=%s task=%s", case_id, task_key)


# Case stage and outcome (#9.4)


def dispatch_stage_event(case_id, event, context):
    """Dispatch a case-stage event; the 0011 definition decides what it means. PLACEHOLDER."""
    logger.info("event=CASE_STAGE_EVENT case=%s stage_event=%s context=%s", case_id, event, context)
    case_stage_event.send(sender=None, case_id=case_id, event=event, context=context)


def record_outcome(case_id, outcome, order_id):
    """Record the case outcome a case-closing item states. PLACEHOLDER: logged only."""
    logger.info("event=CASE_OUTCOME case=%s outcome=%s order=%s", case_id, outcome, order_id)


def current_stage(case_id):
    """Return the case's workflow stage as ``{"key", "label"}``, or ``None`` (#6.1).

    PLACEHOLDER: stages are not modelled until 0011.
    """
    return None
