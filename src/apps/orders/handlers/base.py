"""The order item handler contract and its registry (spec 0039 #1.2).

A module whose thing an order item acts on registers an ``OrderItemHandler``
from its ``AppConfig.ready()``. Orders calls the handler and never imports the
module. A handler receives ids and values only, never an ``Order``.
"""

import datetime
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import ClassVar, Literal
from uuid import UUID


@dataclass(frozen=True)
class ItemContext:
    """What a handler may know about the order item it is asked about.

    ``hearing_id`` is the hearing the order is passed in, if any. It is never
    the hearing a process belongs to (``PRC-06``): that is ``listed_hearing_id``,
    the hearing the order lists — the one its ``HEARING`` step confirmed, else
    the case's scheduled hearing — or ``None`` when the case is not listed
    again. ``listed_hearing_id`` is set only for ``execute``, once the hearing
    step has run (#9.2); before triggering it is ``None``.

    ``item_id`` is empty while an item is being added; ``source`` is the
    ``ItemSource`` of the person or process adding it, empty when reading an
    item that already exists.

    ``order_date`` is the order's date once signed, else ``None`` (the business
    date then applies). ``moves_hearing_id`` is the scheduled hearing the order
    moves through its next hearing, if any.
    """

    case_id: UUID
    order_id: UUID
    hearing_id: UUID | None = None
    target_type: str = ""
    target_id: UUID | None = None
    item_id: UUID | None = None
    source: str = ""
    listed_hearing_id: UUID | None = None
    order_date: datetime.date | None = None
    moves_hearing_id: UUID | None = None


@dataclass(frozen=True)
class Problem:
    """Something wrong with an item: ``field`` is ``values.<key>`` or ``target_id``.

    ``code`` is this module's short code for its own checks (``REQUIRED``); a
    handler's problem carries its owning module's registered error code
    (``E12003``, ``E12020``), which the order's endpoints report as given (#11.6).
    """

    field: str
    code: str
    message: str


@dataclass(frozen=True)
class RunResult:
    """What one execution of an item's workflow did (``payload``: ids it created)."""

    status: Literal["DONE", "FAILED"]
    payload: dict = field(default_factory=dict)
    error_code: str = ""


class OrderItemHandler(ABC):
    """What an order item does, and what it needs, beyond its catalogue row."""

    item_codes: ClassVar[tuple[str, ...]]
    # A stand-in for a module that is not built yet; the real handler replaces it.
    placeholder: ClassVar[bool] = False

    def unavailable_reason(self, ctx: ItemContext) -> tuple[str, str] | None:
        """Return ``(code, message)`` if the item cannot be added to this order now (``ITM-03``)."""
        return None

    def validate_target(self, ctx: ItemContext) -> list[Problem]:
        """Check the application a contextual item names (``ITM-04``)."""
        return []

    def defaults(self, ctx: ItemContext) -> dict:
        """Return preselected values, only where nothing has to be guessed (``VAR-02``, ``VAR-03``)."""
        return {}

    def asked(self, ctx: ItemContext, values: dict) -> set[str] | None:
        """The keys asked for these values (``VAR-05``), or ``None`` when every field is.

        A field not asked is not checked, and is not mandatory.
        """
        return None

    def validate(self, ctx: ItemContext, values: dict, *, complete: bool) -> list[Problem]:
        """Check the values: shape on every save, completeness at *Mark complete* (``CMP-02``)."""
        return []

    def summary(self, ctx: ItemContext, values: dict) -> str:
        """The item's line in lists."""
        return ""

    @abstractmethod
    def execute(self, ctx: ItemContext, values: dict, *, run_id: UUID) -> RunResult:
        """Run the item's workflow once the order is triggered.

        Called in a Dramatiq actor and idempotent on ``run_id``: a redelivered run
        returns the first result and creates nothing twice.
        """


class DuplicateHandler(Exception):  # noqa: N818
    """A second handler was registered for an item code."""


_registry: dict[str, OrderItemHandler] = {}


def register(handler):
    """Register ``handler`` for each of its item codes.

    A second handler for a code is refused, unless the one there is a
    ``placeholder``: the owning module's real handler replaces it.
    """
    for code in handler.item_codes:
        current = _registry.get(code)
        if current is not None and not current.placeholder:
            raise DuplicateHandler(f"{code} already has a handler ({type(current).__name__}).")
    for code in handler.item_codes:
        _registry[code] = handler


def unregister(code):
    """Remove the handler of ``code`` (tests)."""
    _registry.pop(code, None)


def get(code):
    """Return the handler registered for ``code``, or ``None``."""
    return _registry.get(code)


def registered():
    """Return ``{code: handler}`` for every registered handler."""
    return dict(_registry)
