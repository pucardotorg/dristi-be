"""The shape of an order item's fields and of the values given for them (spec 0039 #6.3).

Pure: no database, no case. Checks that need the case (a person is in it, a
purpose is active) are the services'.
"""

import datetime
import re
from decimal import Decimal, InvalidOperation

from .enums import FieldInput

FIELD_KEYS = {
    "key",
    "label",
    "input",
    "options",
    "mandatory",
    "party_types",
    "master",
    "asked_when",
}
KEY_RE = re.compile(r"[a-z][a-z0-9_]*")
DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
MAX_TEXT = 2000
MAX_AMOUNT = Decimal("99999999.99")
MAX_INTEGER = 9999
# The sides a process recipient's party taking steps may be (spec 0028 #5.1, ``PRC-07``).
SIDES = ("COMPLAINANT", "ACCUSED")
# The party types a process recipient may be (spec 0028 #3.3, #5.1, ``PRC-02``, ``SVC-01``).
RECIPIENT_TYPES = ("ACCUSED", "ACCUSED_PERSON_IN_CHARGE", "WITNESS", "COMPLAINANT")


def schema_errors(schema):
    """Return why ``schema`` is not a valid ``field_schema``; ``[]`` when it is."""
    if not isinstance(schema, dict) or set(schema) - {"fields"}:
        return ['A field schema is an object with a single "fields" list.']
    fields = schema.get("fields")
    if not isinstance(fields, list):
        return ['"fields" must be a list.']
    errors, seen = [], set()
    for index, field in enumerate(fields):
        where = f"fields[{index}]"
        if not isinstance(field, dict):
            errors.append(f"{where} must be an object.")
            continue
        if unknown := set(field) - FIELD_KEYS:
            errors.append(f"{where} has unknown keys: {', '.join(sorted(unknown))}.")
        key = field.get("key")
        if not isinstance(key, str) or not KEY_RE.fullmatch(key):
            errors.append(f"{where}.key must be lower snake case.")
        elif key in seen:
            errors.append(f"{where}.key {key!r} is used twice.")
        else:
            seen.add(key)
        label = field.get("label")
        if not isinstance(label, str) or not label.strip():
            errors.append(f"{where}.label must be a non-empty string.")
        if field.get("input") not in FieldInput.values:
            errors.append(f"{where}.input must be one of {', '.join(FieldInput.values)}.")
        if field.get("input") == FieldInput.ENUM and not (
            _string_list(field.get("options")) and all(field["options"])
        ):
            errors.append(
                f"{where}.options must be a non-empty list of non-empty strings for an ENUM field."
            )
        if "party_types" in field and not _string_list(field["party_types"], allow_empty=True):
            errors.append(f"{where}.party_types must be a list of strings.")
        if field.get("input") == FieldInput.MASTER and not field.get("master"):
            errors.append(f"{where}.master is required for a MASTER field.")
        if "mandatory" in field and not isinstance(field["mandatory"], bool):
            errors.append(f"{where}.mandatory must be true or false.")
        if "asked_when" in field and not _asked_when_ok(field["asked_when"], seen - {key}):
            errors.append(
                f'{where}.asked_when must be {{"field": <an earlier key>, "equals": <a value>}}.'
            )
    return errors


def _asked_when_ok(condition, earlier):
    """A hint for screens: ask the field when an earlier field has a value (``VAR-05``).

    The handler's ``asked`` hook decides; this only lets a screen show the field.
    """
    return (
        isinstance(condition, dict)
        and set(condition) == {"field", "equals"}
        and condition["field"] in earlier
        and isinstance(condition["equals"], str | bool | int)
    )


def _string_list(value, *, allow_empty=False):
    return (
        isinstance(value, list)
        and (allow_empty or bool(value))
        and all(isinstance(item, str) for item in value)
    )


def fields_of(schema):
    """Return the schema's fields as ``{key: field}``."""
    return {field["key"]: field for field in (schema or {}).get("fields", [])}


def editable_fields(schema):
    """The fields a person answers: everything but ``RECORD`` fields, read from the record."""
    return {
        key: field
        for key, field in fields_of(schema).items()
        if field["input"] != FieldInput.RECORD
    }


def is_blank(value):
    """Whether a value counts as unanswered."""
    return value is None or value == "" or value == [] or value == {}


def value_problem(field, value):
    """Return ``(code, message)`` if ``value`` has the wrong shape for ``field``; else ``None``."""
    if is_blank(value):
        return None
    kind = field["input"]
    label = field["label"]
    if kind == FieldInput.TEXT:
        if not isinstance(value, str) or len(value) > MAX_TEXT:
            return "INVALID", f"{label} must be text of at most {MAX_TEXT} characters."
    elif kind == FieldInput.BOOLEAN:
        if not isinstance(value, bool):
            return "INVALID", f"{label} must be true or false."
    elif kind == FieldInput.DATE:
        try:
            # ``fromisoformat`` also takes "20191204" and week dates (3.11+): insist on the format.
            if not isinstance(value, str) or not DATE_RE.fullmatch(value):
                raise ValueError
            datetime.date.fromisoformat(value)
        except ValueError:
            return "INVALID", f"{label} must be a date as YYYY-MM-DD."
    elif kind == FieldInput.AMOUNT:
        try:
            amount = Decimal(str(value)) if isinstance(value, str | int) else None
            if amount is None or not amount.is_finite() or amount <= 0 or amount > MAX_AMOUNT:
                raise InvalidOperation
            if amount != amount.quantize(Decimal("0.01")):
                raise InvalidOperation
        except InvalidOperation:
            return "INVALID", f"{label} must be an amount above zero with at most two decimals."
    elif kind == FieldInput.INTEGER:
        # ``True`` is an ``int`` in Python; a JSON boolean is not a number here.
        if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= MAX_INTEGER:
            return "INVALID", f"{label} must be a whole number from 1 to {MAX_INTEGER}."
    elif kind == FieldInput.ENUM:
        if value not in field["options"]:
            return "NOT_AN_OPTION", f"{label} must be one of {', '.join(field['options'])}."
    elif kind in (FieldInput.MASTER, FieldInput.HEARING_PURPOSE):
        if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", value):
            return "INVALID", f"{label} must be a code."
    elif kind == FieldInput.PARTY:
        if not is_uuid(value):
            return "INVALID", f"{label} must be the id of a person in the case."
    elif kind == FieldInput.PARTIES:
        if (
            not isinstance(value, list)
            or not all(is_uuid(item) for item in value)
            or len({_canonical(item) for item in value}) != len(value)
        ):
            return "INVALID", f"{label} must be a list of distinct ids of people in the case."
    elif kind == FieldInput.PROCESS_RECIPIENTS:
        if (
            not isinstance(value, list)
            or not all(_recipient_ok(item) for item in value)
            or len({_canonical(item["recipient_id"]) for item in value}) != len(value)
        ):
            return (
                "INVALID",
                f"{label} must list each person once, with their recipient_id, channels, "
                "addresses, added destinations and police station.",
            )
    return None


def canonical_id(value):
    """Return a valid id string in canonical lowercase form."""
    import uuid

    return str(uuid.UUID(str(value)))


_canonical = canonical_id


def is_uuid(value):
    """Whether ``value`` is an id given as a string."""
    import uuid

    try:
        uuid.UUID(str(value))
    except (TypeError, ValueError, AttributeError):
        return False
    return isinstance(value, str)


def _recipient_ok(item):
    """One recipient of a process item, in the shape spec 0028 #5.1 takes.

    Shape only: whether the person may be named, and whether the channels,
    destinations and police station hold, is the processes handler's to say.
    Keys this module does not know are left to that handler too.
    """
    if not isinstance(item, dict) or not is_uuid(item.get("recipient_id")):
        return False
    kind = item.get("recipient_type")
    side = item.get("party_taking_steps")
    station = item.get("police_station")
    destinations = item.get("new_destinations", [])
    return (
        (kind is None or kind in RECIPIENT_TYPES)
        and (side is None or side in SIDES)
        and _string_list(item.get("channels", []), allow_empty=True)
        and isinstance(item.get("addresses", []), list)
        and all(is_uuid(address) for address in item.get("addresses", []))
        and isinstance(destinations, list)
        and all(
            isinstance(each, dict) and isinstance(each.get("kind"), str) and "value" in each
            for each in destinations
        )
        and (station is None or isinstance(station, str))
    )
