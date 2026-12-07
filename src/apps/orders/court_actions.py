"""The court actions orders check (spec 0029 #3.3, spec 0039 #2.1).

Each is held at a courtroom: a role assigned at Courtroom A allows nothing at
Courtroom B (``RLE-02b``). ``group`` is the PRD role the action comes from, a
display label for admin and seed authors: no code checks it.

Setting the next hearing is ``hearings.set_next``, declared by its owner in
``apps/hearings/court_actions.py``.
"""

from apps.organizations.court_actions import define
from apps.organizations.enums import CourtLevel

ROOM = CourtLevel.COURTROOM

# Order drafter (``ROL-01``): create a draft, edit its text, title and type, link
# documents, bulk text, and keep their own templates (``TMP-13``).
EDIT_TEXT = define(
    "orders.edit_text", ROOM, "Draft orders and edit their text", group="Order drafter"
)
SEND_FOR_SIGNING = define(
    "orders.send_for_signing", ROOM, "Send an order for signing", group="Order drafter"
)
MOVE_TO_DRAFT = define(
    "orders.move_to_draft", ROOM, "Move an order back to draft", group="Order drafter"
)
DISCARD_DRAFT = define("orders.discard_draft", ROOM, "Discard a draft order", group="Order drafter")

# Order data filler (``ROL-02``): add, edit, remove and confirm order items, set the
# diary entry, edit the title, bulk order items.
FILL_DATA = define(
    "orders.fill_data", ROOM, "Fill order data: items and diary entry", group="Order data filler"
)
MARK_DATA_COMPLETE = define(
    "orders.mark_data_complete", ROOM, "Mark order data complete", group="Order data filler"
)
REOPEN_DATA = define(
    "orders.reopen_data", ROOM, "Reopen completed order data", group="Order data filler"
)

# Order signer (``ROL-04``): sign orders and, in Gujarat, Roznamas (``RZN-02``).
SIGN = define("orders.sign", ROOM, "Sign orders and Roznamas", group="Order signer")

DRAFTER = (EDIT_TEXT, SEND_FOR_SIGNING, MOVE_TO_DRAFT, DISCARD_DRAFT)
DATA_FILLER = (FILL_DATA, MARK_DATA_COMPLETE, REOPEN_DATA)
ALL = (*DRAFTER, *DATA_FILLER, SIGN)
