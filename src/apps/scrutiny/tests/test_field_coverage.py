"""Every value filed on a case reaches the Scrutiny officer, or is listed as left out.

The case type's filing schemas are walked key by key, so a key added to a
schema fails here until it is shown under its PRD field id and mapped for
correction (``correction_fields``), or listed in ``NOT_SHOWN`` with why.
Party fields come from the participant models, not these schemas, and are not
walked here.
"""

import datetime
import itertools

import pytest
from django.utils import timezone

from apps.cases.models import CaseEvidence
from apps.cases.services.case_types import CaseType, get_config
from apps.scrutiny import ports

from .factories import draft_field

pytestmark = pytest.mark.django_db

CONFIG = get_config(CaseType.CHEQUE_BOUNCE)
SCHEMAS = {**CONFIG.section_schemas, **CONFIG.evidence_schemas}

# (part, key) of a filed value the officer is not shown -> why.
NOT_SHOWN = {
    ("jurisdiction_limitation", "complaint_filing_date"): (
        "JUR-10 shows the day the case was filed (Case.filed_at), not the date the form sends."
    ),
}


def _keys(schema):
    """Yield each key of an object ``schema``; a list of records yields ``list.column`` per column."""
    for key, prop in schema["properties"].items():
        columns = prop.get("items", {}).get("properties")
        if prop.get("type") == "array" and columns:
            yield from (f"{key}.{column}" for column in columns)
        else:
            yield key


FILED = [(part, key) for part, schema in SCHEMAS.items() for key in _keys(schema)]
SHOWN = [item for item in FILED if item in CONFIG.correction_fields]


def test_every_filed_value_is_shown_or_listed_as_left_out():
    mapped = set(CONFIG.correction_fields)
    unaccounted = [item for item in FILED if item not in mapped and item not in NOT_SHOWN]
    assert unaccounted == [], (
        "Show these to scrutiny (apps.scrutiny.ports) and map them in correction_fields, "
        "or add them to NOT_SHOWN with why."
    )
    # An exclusion of a value no longer filed, or now shown, is out of date.
    assert [item for item in NOT_SHOWN if item not in FILED or item in mapped] == []


@pytest.mark.parametrize(("part", "key"), SHOWN)
def test_a_filed_value_is_shown_under_its_field_id_and_can_be_flagged(case, officer, part, key):
    filed = _file_every_value(case, part, key)
    field_id = CONFIG.correction_fields[(part, key)]
    ref = f"{field_id}[0]" if part in CONFIG.evidence_schemas else field_id

    catalogue = ports.fields(case)
    assert ref in catalogue
    assert catalogue[ref].value == _value(filed[part], key)
    # A computed date is flagged through the date it comes from instead.
    if field_id not in ports.COMPUTED_FIELDS:
        assert draft_field(case, officer, ref)[0].target_ref == ref


def _file_every_value(case, part, key):
    """Give every schema key a value on the case, its details and first record, with ``key``'s condition met.

    Each value is distinct, so a field showing another key's value fails. The
    dates are months back, so the complaint is late and its delay fields apply.
    Returns the values by part.
    """
    counter = itertools.count(1)
    filed = {}
    for name, schema in SCHEMAS.items():
        filed[name] = {
            prop_key: _sample(prop, prop_key, next(counter))
            for prop_key, prop in schema["properties"].items()
        }
    condition = _condition(SCHEMAS[part], key)
    if condition is not None:
        filed[part][condition[0]] = condition[1]
    for evidence_type in CONFIG.evidence_schemas:
        updated = CaseEvidence.objects.filter(
            case=case, evidence_type=evidence_type, ordinal=1
        ).update(evidence_info=filed[evidence_type])
        assert updated == 1
    row = ports.detail(case)
    for section in CONFIG.section_schemas:
        setattr(row, section, filed[section])
    row.save()
    return filed


def _sample(prop, key, n):
    """Return a value ``n`` for a key of schema ``prop``, unlike any other key's."""
    if "oneOf" in prop:
        return prop["oneOf"][0]["const"]
    if "enum" in prop:
        return prop["enum"][0]
    if prop.get("type") == "boolean":
        return True
    if prop.get("type") == "number":
        return 1000 + n
    if prop.get("format") == "date":
        return (timezone.localdate() - datetime.timedelta(days=200 - n)).isoformat()
    if prop.get("type") == "array":
        columns = prop["items"]["properties"]
        return [{column: f"{key}.{column} {row}" for column in columns} for row in (1, 2)]
    return f"{key} {n}"


def _condition(schema, key):
    """Return ``(field, value)`` that ``schema`` requires ``key`` for (``allOf``), or None."""
    name = key.split(".")[0]
    for rule in schema.get("allOf", ()):
        if name in rule["then"]["required"]:
            ((field, test),) = rule["if"]["properties"].items()
            return field, test["const"]
    return None


def _value(data, key):
    """Return ``key``'s value in ``data``; a ``list.column`` key gives each record's value."""
    if "." in key:
        records, column = key.split(".")
        return [record[column] for record in data[records]]
    return data[key]
