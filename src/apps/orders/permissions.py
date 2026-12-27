"""Who may read and act on orders (spec 0039 #2.1, #11.4; spec 0029).

* Court staff of a courtroom are the people on its list (spec 0029 #5.3) and
  read every order of it (``RLE-06``). Each action needs its court action there
  (``court_actions.py``); without it, ``403 E14019``.
* Parties read their case's signed orders and nothing else (``PUB-02``).
* Anyone else, staff of another courtroom included, is told the order does not
  exist (``404 E00105``), so the API never reveals one does.

Actions are read at the order's courtroom only, through
``apps.organizations.selectors``: an action held in another courtroom allows
nothing here (``RLE-02b``).
"""

from rest_framework.exceptions import NotFound

from apps.api.errors import BusinessError
from apps.cases.selectors import case_ids_visible_to
from apps.hearings import court_actions as hearing_actions
from apps.organizations import selectors as court

from . import court_actions as actions
from . import errors
from .enums import OrderStatus, RoznamaStatus
from .models import Order

DRAFT, FILL, SIGN, SET_NEXT = (
    actions.EDIT_TEXT,
    actions.FILL_DATA,
    actions.SIGN,
    hearing_actions.SET_NEXT,
)

# The court action(s) each step needs in the order's courtroom; any one is enough (#2.1, #11.1).
ACTION_GRANTS = {
    "create": (DRAFT,),
    "edit_text": (DRAFT,),
    "edit_title": (DRAFT, FILL),
    "change_type": (DRAFT,),
    "link_document": (DRAFT,),
    "send_for_signing": (actions.SEND_FOR_SIGNING,),
    "move_to_draft": (actions.MOVE_TO_DRAFT,),
    "discard": (actions.DISCARD_DRAFT,),
    "bulk_text": (DRAFT,),
    "add_item": (FILL,),
    "edit_item": (FILL,),
    "remove_item": (FILL,),
    "confirm_item": (FILL,),
    "edit_diary_entry": (FILL,),
    "mark_complete": (actions.MARK_DATA_COMPLETE,),
    "reopen": (actions.REOPEN_DATA,),
    "bulk_items": (FILL,),
    "set_next_hearing": (SET_NEXT,),
    "bulk_next_hearing": (SET_NEXT,),
    "sign": (SIGN,),
    "sign_roznama": (SIGN,),
}


def held_actions(user, court_id):
    """Return the court action codes ``user`` is allowed in the courtroom, and none elsewhere."""
    return court.actions_of(user, court_id)


def is_staff(user, court_id):
    """Whether ``user`` is on the courtroom's list, and so reads its orders (``RLE-06``)."""
    return court_id is not None and court.is_court_reader(user, None, court_id)


def is_staff_anywhere(user):
    """Whether ``user`` is on any courtroom's list: the catalogue belongs to no one courtroom."""
    return court.courtrooms_of(user).exists()


def drafts_anywhere(user):
    """Whether ``user`` drafts orders in some courtroom: templates are a person's (``TMP-13``)."""
    return any(grant.action == DRAFT.code for grant in court.grants_of(user))


def action_grants(action, order=None):
    """The court actions ``action`` needs; ``order`` decides the one that depends on its state.

    The order signer also edits the diary entry, but only of a triggered order: a
    Gujarat Roznama awaiting its signature (#2.1, ``RZN-04``). Before triggering
    the entry is order data, the order data filler's alone (``ROL-02``).
    """
    if action == "edit_diary_entry" and order is not None and order.status == OrderStatus.TRIGGERED:
        return (FILL, SIGN)
    return ACTION_GRANTS[action]


def role_error(action, order=None):
    """The ``403 E14019`` naming the roles ``action`` needs."""
    names = " or ".join(
        dict.fromkeys(grant.group.lower() for grant in action_grants(action, order))
    )
    return BusinessError(
        errors.ROLE_REQUIRED, f"You need the {names} role in this courtroom to do this."
    )


def permits(held, action, order=None):
    """Whether the action codes ``held`` allow ``action`` (on ``order``, see ``action_grants``)."""
    return any(grant.code in held for grant in action_grants(action, order))


def require_role(user, court_id, action):
    """Refuse ``user`` unless they hold the court action ``action`` needs in the courtroom (``E14019``).

    Court staff without it get ``403``; someone with no access to the courtroom
    at all gets the same ``403`` on an endpoint that names the courtroom, as
    there is no hidden order to protect.
    """
    held = held_actions(user, court_id)
    if not permits(held, action):
        raise role_error(action)
    return held


def allowed_for_roles(steps, held, order=None):
    """The ``allowed_actions`` the caller's court actions permit (#10.2, ``ROL-06``)."""
    return [step for step in steps if permits(held, step, order)]


def is_party(user, case_id):
    """Whether ``user`` has an active relationship with the case (spec 0003)."""
    return case_ids_visible_to(user).filter(pk=case_id).exists()


def visible_order(user, order_id, *, with_actions=True):
    """Return ``(order, held, is_staff)`` for an order the caller may see, or raise ``NotFound``.

    Staff see every order of their courtroom; a party sees a signed one only.
    """
    order = (
        Order.objects.select_related("order_type", "court", "case", "hearing")
        .filter(pk=order_id)
        .first()
    )
    if order is None:
        raise NotFound("Order not found.")
    if is_staff(user, order.court_id):
        held = held_actions(user, order.court_id) if with_actions else frozenset()
        return order, held, True
    if order.status in (OrderStatus.SIGNED, OrderStatus.TRIGGERED) and is_party(
        user, order.case_id
    ):
        return order, frozenset(), False
    raise NotFound("Order not found.")


def actionable_order(user, order_id, action):
    """Return ``(order, held)`` for an action on the order.

    Not visible: ``404``. A party, or staff without the role: ``403 E14019``.
    """
    order, held, staff = visible_order(user, order_id)
    if not staff or not permits(held, action, order):
        raise role_error(action, order)
    return order, held


def can_sign_via_esign(*, user, entity_type, entity_id, organization_id=None, file_id=None):
    """The ``ORDER`` authorizer for ``apps.esign`` (#8.1; spec 0015 Access): a signer, on an order awaiting signing.

    An unknown order, or one the orders read rule hides from the caller (staff
    of another courtroom included, ``RLE-02b``), is ``NotFound`` (``404 E00105``).
    A visible order is refused (``False``, ``403 E03005``) unless the user is
    allowed ``orders.sign`` in its courtroom and the order is
    ``SENT_FOR_SIGNING`` — or, in Gujarat, is a triggered order whose Roznama
    awaits its signature (#8.4). ``file_id`` must be the document the order (or
    its Roznama) is about to sign. Compares ids only.
    """
    if not _is_uuid(entity_id):
        raise NotFound("Order not found.")
    order, held, staff = visible_order(user, str(entity_id))
    if not staff or not permits(held, "sign"):
        return False
    roznama = getattr(order, "roznama", None)
    if order.status == OrderStatus.SENT_FOR_SIGNING:
        expected = order.signing_file_id
    elif (
        order.status == OrderStatus.TRIGGERED
        and roznama is not None
        and roznama.status == RoznamaStatus.AWAITING_SIGNATURE
    ):
        expected = roznama.signing_file_id
    else:
        return False
    # Only the current file: a signature on any other could never be recorded (#8.1), so
    # once ``signing_file_id`` is cleared even a retry is refused and the order is signed again.
    return bool(expected) and str(file_id or "") == expected


def _is_uuid(value):
    import uuid

    try:
        uuid.UUID(str(value))
    except ValueError:
        return False
    return True
