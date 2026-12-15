"""Bounded values of the pending-task store (spec 0041 #2).

This is the task slice of 0011: the engine's own values (its reference types
and the ``STATE_EXITED`` / ``WINDOW_CLOSED`` closed reasons) land with the
engine. Here only the values this slice uses are defined.
"""

from django.db import models


class TaskStatus(models.TextChoices):
    """Where a task is in its lifecycle (#2.4)."""

    OPEN = "OPEN", "Open"
    COMPLETED = "COMPLETED", "Completed"
    EXPIRED = "EXPIRED", "Expired"
    ARCHIVED = "ARCHIVED", "Archived"


# A task in one of these is closed: it never reopens (handover §3).
CLOSED_STATUSES = (TaskStatus.COMPLETED, TaskStatus.EXPIRED)


class TaskSide(models.TextChoices):
    """Which side of the court a task definition belongs to (attribute, 0011 #2.5)."""

    COURT = "COURT", "Court"
    CITIZEN = "CITIZEN", "Citizen"
    SYSTEM = "SYSTEM", "System"


class TaskCategory(models.TextChoices):
    """The citizen-side grouping a task falls under (attribute 6); court side has none."""

    PAY = "PAY", "Pay"
    SIGN = "SIGN", "Sign"
    FILE_SUBMIT = "FILE_SUBMIT", "File/Submit"
    OTHERS = "OTHERS", "Others"


class TaskVisibility(models.TextChoices):
    """Who may see a task (attribute 10, #6)."""

    USERS_ONLY = "USERS_ONLY", "Users only"
    SAME_SIDE = "SAME_SIDE", "Same side of case"
    COURTROOM = "COURTROOM", "Courtroom"


class ReferenceType(models.TextChoices):
    """What a task points at on its case (#2.2)."""

    CASE_PARTICIPANT = "CASE_PARTICIPANT", "Case participant"
    ADVOCATE = "ADVOCATE", "Advocate"
    # An advocate's signing slot for one complainant (spec 0044 #10).
    REPRESENTATION = "REPRESENTATION", "Representation"
    FILING_DEMAND = "FILING_DEMAND", "Filing demand"


class CaseSide(models.TextChoices):
    """The side of a case a task is served to, for ``SAME_SIDE`` visibility (#2.2)."""

    COMPLAINANT = "COMPLAINANT", "Complainant"
    ACCUSED = "ACCUSED", "Accused"


class ClosedReason(models.TextChoices):
    """Why an expired task closed (#2.2)."""

    SUPERSEDED = "SUPERSEDED", "Superseded"
    NO_LONGER_RELEVANT = "NO_LONGER_RELEVANT", "No longer relevant"
