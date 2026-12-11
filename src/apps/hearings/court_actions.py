"""The court actions hearings owns (spec 0029 #3.3).

Each is held at a courtroom: a role assigned at Courtroom A allows nothing at
Courtroom B (``RLE-02b``). ``group`` is the PRD role the action comes from, a
display label for admin and seed authors: no code checks it.

``hearings.set_next`` covers every move of a date, not only the next hearing
set from an order (spec 0039 #2.1, ``ROL-03``, ``PLC-04``): rescheduling,
cancelling a listing made in error, bulk moves and the court calendar were all
the next hearing setter's before court roles, and stay one action so that
role needs no new rows.
"""

from apps.organizations.court_actions import define
from apps.organizations.enums import CourtLevel

ROOM = CourtLevel.COURTROOM

# Hearing controller: runs the day's board.
START = define("hearings.start", ROOM, "Start a hearing", group="Hearing controller")
PASS_OVER = define("hearings.pass_over", ROOM, "Pass over a hearing", group="Hearing controller")
END = define("hearings.end", ROOM, "End a hearing", group="Hearing controller")
REORDER = define(
    "hearings.reorder", ROOM, "Reorder the day's cause list", group="Hearing controller"
)

SET_NEXT = define(
    "hearings.set_next",
    ROOM,
    "Set the next hearing",
    group="Next hearing setter",
)

# Marking the roll is order data: the order data filler records who appeared.
MARK_ATTENDANCE = define(
    "hearings.mark_attendance", ROOM, "Mark attendance at a hearing", group="Order data filler"
)

CONTROLLER = (START, PASS_OVER, END, REORDER)
ALL = (*CONTROLLER, SET_NEXT, MARK_ATTENDANCE)
