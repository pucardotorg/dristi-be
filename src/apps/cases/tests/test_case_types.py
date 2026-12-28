"""Consistency checks for the case type registry."""

from datetime import date

import pytest

from apps.cases.models import ParticipantRole
from apps.cases.services.case_types import (
    CASE_TYPES,
    EVIDENCE_DOCUMENT_TYPES,
    EVIDENCE_SCAN_TYPES,
    PARTY_DOCUMENT_ROLES,
    CaseType,
    DocumentType,
    EvidenceType,
    draft_schema,
    evidence_errors,
    limitation_deadline,
    notice_late,
    section_errors,
)


def test_every_case_type_is_configured():
    assert set(CASE_TYPES) == set(CaseType.values)


@pytest.mark.parametrize("case_type", list(CASE_TYPES))
def test_configured_codes_are_known(case_type):
    config = CASE_TYPES[case_type]

    assert set(config.document_types) <= set(DocumentType.values)
    assert set(config.evidence_schemas) <= set(EvidenceType.values)


@pytest.mark.parametrize("case_type", list(CASE_TYPES))
def test_sections_are_detail_model_fields(case_type):
    config = CASE_TYPES[case_type]
    field_names = {field.name for field in config.get_detail_model()._meta.fields}

    assert set(config.sections) <= field_names


def test_document_link_rules_use_known_codes():
    assert set(EVIDENCE_SCAN_TYPES) == set(EvidenceType.values)
    assert set(EVIDENCE_SCAN_TYPES.values()) <= set(DocumentType.values)
    for roles in PARTY_DOCUMENT_ROLES.values():
        assert set(roles) <= set(ParticipantRole.values)
    for evidence_types in EVIDENCE_DOCUMENT_TYPES.values():
        assert set(evidence_types) <= set(EvidenceType.values)


def test_an_evidence_scan_is_linked_from_the_evidence_only():
    """A scan in both tables could be recorded on two links that disagree."""
    assert not set(EVIDENCE_SCAN_TYPES.values()) & set(EVIDENCE_DOCUMENT_TYPES)


@pytest.mark.parametrize(
    ("arose", "deadline"),
    [
        (date(2025, 1, 10), date(2025, 2, 10)),  # 31 days: still in time
        (date(2025, 2, 1), date(2025, 3, 1)),  # 28 days: a day later is late
        (date(2025, 1, 31), date(2025, 2, 28)),  # a shorter month ends on its last day
        (date(2024, 1, 31), date(2024, 2, 29)),  # leap year
        (date(2024, 12, 15), date(2025, 1, 15)),  # across the year end
    ],
)
def test_the_limitation_period_is_one_calendar_month(arose, deadline):
    assert limitation_deadline(arose) == deadline


@pytest.mark.parametrize(
    ("dispatched", "returns", "late"),
    [
        (date(2026, 3, 4), [date(2026, 2, 2)], False),  # 30 days after the return: in time
        (date(2026, 3, 5), [date(2026, 2, 2)], True),  # 31 days: late
        (date(2026, 2, 2), [date(2026, 2, 2)], False),  # dispatched the day it was returned
        # Measured from the latest return on or before the dispatch: in time for cheque 2.
        (date(2026, 2, 20), [date(2026, 1, 1), date(2026, 2, 10)], False),
        # A cheque returned after the dispatch is not measured from.
        (date(2026, 2, 20), [date(2026, 1, 1), date(2026, 3, 10)], True),
        (date(2026, 2, 20), [None, date(2026, 2, 10)], False),  # a missing return is skipped
        # Cannot be told: no cheque returned by the dispatch, or no dates.
        (date(2026, 2, 20), [date(2026, 3, 10)], None),
        (date(2026, 2, 20), [None], None),
        (date(2026, 2, 20), [], None),
        (None, [date(2026, 2, 2)], None),
    ],
)
def test_a_notice_is_late_after_30_days_from_the_last_return_before_it(dispatched, returns, late):
    """PRD LDN-2: more than 30 days after the return of every cheque returned on or before it."""
    assert notice_late(dispatched, returns) is late


def _keys(schema, found=None):
    """Return every key used anywhere in ``schema``."""
    found = set() if found is None else found
    if isinstance(schema, dict):
        for key, value in schema.items():
            found.add(key)
            _keys(value, found)
    elif isinstance(schema, list):
        for item in schema:
            _keys(item, found)
    return found


@pytest.mark.parametrize("case_type", list(CASE_TYPES))
def test_draft_schemas_ask_for_nothing(case_type):
    config = CASE_TYPES[case_type]
    schemas = [*config.section_schemas.values(), *config.evidence_schemas.values()]

    for schema in schemas:
        draft = draft_schema(schema)
        assert not {"required", "allOf"} & _keys(draft)
        # Everything else, the format rules included, is kept.
        assert draft["properties"].keys() == schema["properties"].keys()
        assert draft["additionalProperties"] is False


@pytest.mark.parametrize(
    ("part", "data", "key", "applies"),
    [
        # A value applies for the answer it depends on, and not for another or none.
        (EvidenceType.LEGAL_DEMAND_NOTICE, {"is_delivered": False}, "return_date", True),
        (EvidenceType.LEGAL_DEMAND_NOTICE, {"is_delivered": True}, "return_date", False),
        (EvidenceType.LEGAL_DEMAND_NOTICE, {}, "return_date", False),
        # A value that depends on no answer always applies.
        (EvidenceType.LEGAL_DEMAND_NOTICE, {}, "tracking_number", True),
        # A list of records is one key.
        ("jurisdiction_limitation", {"other_complaints_pending": True}, "other_complaints", True),
    ],
)
def test_a_value_applies_for_the_answer_it_depends_on(part, data, key, applies):
    config = CASE_TYPES[CaseType.CHEQUE_BOUNCE]

    assert config.applies(part, data, key) is applies


_SERVICE = {"delivery_date": "2024-02-05", "return_date": "2024-02-06"}
_PAYEE = {
    "payee_ifsc_code": "SBIN0001234",
    "payee_bank_name": "SBI",
    "payee_bank_branch": "Kochi",
    "payee_bank_police_station": "Kochi South",
}
_BRANCHES = {**_PAYEE, "drawer_bank_police_station": "Ernakulam Central"}
_COMPLAINTS = {"other_complaints": [{"court": "JMFC Kochi", "case_number": "CC/1/2024"}]}


@pytest.mark.parametrize(
    ("part", "answer", "values", "cleared"),
    [
        (
            EvidenceType.LEGAL_DEMAND_NOTICE,
            {"is_delivered": True},
            {**_SERVICE, "non_delivery_reason": "REFUSED"},
            {"return_date", "non_delivery_reason"},
        ),
        (
            EvidenceType.LEGAL_DEMAND_NOTICE,
            {"is_delivered": False},
            {**_SERVICE, "non_delivery_reason": "REFUSED"},
            {"delivery_date"},
        ),
        (
            EvidenceType.LEGAL_DEMAND_NOTICE,
            {"nature_of_debt": "GOODS_SUPPLIED"},
            {"nature_of_debt_other": "Rent arrears"},
            {"nature_of_debt_other"},
        ),
        (
            EvidenceType.LEGAL_DEMAND_NOTICE,
            {"nature_of_debt": "OTHER_LIABILITY"},
            {"nature_of_debt_other": "Rent arrears"},
            set(),
        ),
        (
            EvidenceType.LEGAL_DEMAND_NOTICE,
            {"payment_status": "NO_PAYMENT_MADE"},
            {"part_payment_amount": 1000},
            {"part_payment_amount"},
        ),
        (
            EvidenceType.LEGAL_DEMAND_NOTICE,
            {"payment_status": "PART_PAYMENT"},
            {"part_payment_amount": 1000},
            set(),
        ),
        (
            "jurisdiction_limitation",
            {"cheque_deposited_by_payee": True},
            _BRANCHES,
            {"drawer_bank_police_station"},
        ),
        ("jurisdiction_limitation", {"cheque_deposited_by_payee": False}, _BRANCHES, set(_PAYEE)),
        (
            "jurisdiction_limitation",
            {"other_complaints_pending": False},
            _COMPLAINTS,
            {"other_complaints"},
        ),
        ("jurisdiction_limitation", {"other_complaints_pending": True}, _COMPLAINTS, set()),
        # An answer not given yet rules nothing out: a draft keeps what is filled in.
        (EvidenceType.LEGAL_DEMAND_NOTICE, {}, _SERVICE, set()),
        ("jurisdiction_limitation", {}, {**_BRANCHES, **_COMPLAINTS}, set()),
        # A reason for delay depends on dates, not on an answer, so it is never cleared.
        ("jurisdiction_limitation", {}, {"condonation_reason": "Illness"}, set()),
    ],
)
def test_an_answer_clears_the_values_it_rules_out(part, answer, values, cleared):
    config = CASE_TYPES[CaseType.CHEQUE_BOUNCE]
    data = {**answer, **values}

    kept = config.applicable(part, data)

    assert kept == {key: value for key, value in data.items() if key not in cleared}


@pytest.mark.parametrize("case_type", list(CASE_TYPES))
def test_an_empty_section_or_evidence_item_is_a_valid_draft_but_not_complete(case_type):
    config = CASE_TYPES[case_type]

    for section, schema in config.section_schemas.items():
        assert section_errors(config, section, {}, complete=False) == []
        if schema.get("required"):
            assert section_errors(config, section, {})
    for evidence_type in config.evidence_schemas:
        assert evidence_errors(config, evidence_type, {}, complete=False) == []
        assert evidence_errors(config, evidence_type, {})


def test_a_draft_still_refuses_malformed_values():
    config = CASE_TYPES[CaseType.CHEQUE_BOUNCE]

    problems = evidence_errors(config, EvidenceType.CHEQUE, {"cheque_number": "12"}, complete=False)

    assert [problem.path for problem in problems] == ["cheque_number"]
