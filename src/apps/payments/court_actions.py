"""The collection desk's court actions (spec 0017 Access, PY-1).

Each is held at a court establishment, never per courtroom: the counter serves
the whole establishment, and a filing fee is paid before the case has a
courtroom. ``group`` is the PRD role the actions come from, a display label for
admin and seed authors: no code checks it. ``court-roles.md`` has no Fee
collector role yet (spec 0032 Q-2).

They replace the Django permissions of spec 0032 #4.7: ``access.py`` checks
them at the court of the request's cases, for the REST collection desk and
``CollectionAdmin`` alike (spec 0017 Access PY-2, PY-4).
"""

from apps.organizations.court_actions import define
from apps.organizations.enums import CourtLevel

EST = CourtLevel.ESTABLISHMENT
GROUP = "Fee collector"

VIEW_COLLECTIONS = define(
    "payments.view_collections",
    EST,
    "Look up and list counter payment requests and the collection register",
    group=GROUP,
)
RECORD_COLLECTION = define(
    "payments.record_collection",
    EST,
    "Record that the money for an open payment request was received",
    group=GROUP,
)
RECORD_LATE_COLLECTION = define(
    "payments.record_late_collection",
    EST,
    "Record money taken against a payment request that is no longer open",
    group=GROUP,
)
CANCEL_COLLECTION = define(
    "payments.cancel_collection",
    EST,
    "Cancel an open payment request on the payer's behalf",
    group=GROUP,
)

ALL = (VIEW_COLLECTIONS, RECORD_COLLECTION, RECORD_LATE_COLLECTION, CANCEL_COLLECTION)
