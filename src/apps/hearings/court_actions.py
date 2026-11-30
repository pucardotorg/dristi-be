"""The court actions hearings owns (spec 0029 #3.3).

Only ``hearings.set_next`` is declared so far, because orders checks it when the
next hearing is set from an order or in bulk (spec 0039 #2.1, ``ROL-03``,
``PLC-04``). Hearings' own endpoints still read the placeholder groups of
``apps/hearings/ports.py``; declaring the rest (``hearings.start``, ``.end``,
``.pass_over``) and switching those checks is hearings' move to spec 0029.
"""

from apps.organizations.court_actions import define
from apps.organizations.enums import CourtLevel

SET_NEXT = define(
    "hearings.set_next",
    CourtLevel.COURTROOM,
    "Set the next hearing",
    group="Next hearing setter",
)
