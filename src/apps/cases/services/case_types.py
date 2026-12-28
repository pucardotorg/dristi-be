"""Everything that differs between case types, in one place.

Each case type declares its detail table, its details sections, the documents
it accepts and the evidence it accepts with an ``evidence_info`` schema for
each. The endpoints read from here, so a new case type is a new entry in
``CASE_TYPES`` (plus its detail model), not new endpoints (spec 0021 §1).

The code lists are closed sets (spec 0020 §9.4): the upload checklist and the
completeness gate depend on them, so they live in code, not in runtime
configuration.

Adding a document or evidence type: add it to the enum below (the shared
vocabulary, with its label), then list it under each case type that accepts it.

The frontend's drop-downs for the evidence choice lists (``ReturnReason`` and
the rest) are seeded into public configuration from
``data/seed/core/public_configurations.toml`` (issue #247). Changing one of
those enums means changing that file too; a test fails until they match.
"""

from calendar import monthrange
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, timedelta

import jsonschema
from django.apps import apps
from django.db import models

from apps.api import errors as api_errors


class CaseType(models.TextChoices):
    """Dispute types."""

    CHEQUE_BOUNCE = "CHEQUE_BOUNCE", "Cheque bounce"


class DocumentType(models.TextChoices):
    """Every case-level document type, across case types (spec 0020 §9.3)."""

    BOUNCED_CHEQUE = "BOUNCED_CHEQUE", "Bounced cheque"
    RETURN_MEMO = "RETURN_MEMO", "Return memo"
    LEGAL_DEMAND_NOTICE = "LEGAL_DEMAND_NOTICE", "Legal demand notice"
    PROOF_OF_DISPATCH = "PROOF_OF_DISPATCH", "Proof of dispatch"
    PROOF_OF_DELIVERY_OF_DEMAND_NOTICE = (
        "PROOF_OF_DELIVERY_OF_DEMAND_NOTICE",
        "Proof of delivery of demand notice",
    )
    REPLY_TO_DEMAND_NOTICE = "REPLY_TO_DEMAND_NOTICE", "Reply to demand notice"
    PROOF_OF_DEBT = "PROOF_OF_DEBT", "Proof of debt"
    AFFIDAVIT = "AFFIDAVIT", "Affidavit"
    VAKALATNAMA = "VAKALATNAMA", "Vakalatnama"
    POA_DOCUMENT = "POA_DOCUMENT", "POA document"
    OTHER_SUPPORTING_DOCUMENT = "OTHER_SUPPORTING_DOCUMENT", "Other supporting document"
    IDENTITY_PROOF = "IDENTITY_PROOF", "Identity proof"
    # A loan agreement, invoice or ledger showing the transaction behind the debt.
    PROOF_OF_TRANSACTION = "PROOF_OF_TRANSACTION", "Proof of transaction"


class EvidenceType(models.TextChoices):
    """Every evidence type, across case types (spec 0021 §5.2)."""

    CHEQUE = "CHEQUE", "Cheque"
    RETURN_MEMO = "RETURN_MEMO", "Return memo"
    LEGAL_DEMAND_NOTICE = "LEGAL_DEMAND_NOTICE", "Legal demand notice"


# The type an evidence item's own scan must be (spec 0020 §11.4).
EVIDENCE_SCAN_TYPES = {
    EvidenceType.CHEQUE: DocumentType.BOUNCED_CHEQUE,
    EvidenceType.RETURN_MEMO: DocumentType.RETURN_MEMO,
    EvidenceType.LEGAL_DEMAND_NOTICE: DocumentType.LEGAL_DEMAND_NOTICE,
}

# Documents that belong to one party, with the roles that party may hold. Role
# codes, not ``ParticipantRole``, which is defined in the models.
PARTY_DOCUMENT_ROLES = {
    DocumentType.IDENTITY_PROOF: ("COMPLAINANT", "POA_HOLDER"),
    DocumentType.VAKALATNAMA: ("COMPLAINANT", "ACCUSED"),
    DocumentType.POA_DOCUMENT: ("COMPLAINANT", "ACCUSED"),
}

# Documents that support one evidence item, with the evidence types it may be:
# a demand notice's dispatch, delivery or reply papers. An evidence item's own
# scan is linked the other way, by ``case_evidence.case_document``
# (``EVIDENCE_SCAN_TYPES``), so it is recorded in one place only.
EVIDENCE_DOCUMENT_TYPES = {
    DocumentType.PROOF_OF_DISPATCH: (EvidenceType.LEGAL_DEMAND_NOTICE,),
    DocumentType.PROOF_OF_DELIVERY_OF_DEMAND_NOTICE: (EvidenceType.LEGAL_DEMAND_NOTICE,),
    DocumentType.REPLY_TO_DEMAND_NOTICE: (EvidenceType.LEGAL_DEMAND_NOTICE,),
}


class ReturnReason(models.TextChoices):
    """Why the bank returned the cheque unpaid, from the return memo."""

    FUNDS_INSUFFICIENT = "FUNDS_INSUFFICIENT", "Funds insufficient"
    EXCEEDS_ARRANGEMENT = "EXCEEDS_ARRANGEMENT", "Exceeds arrangement"
    ACCOUNT_CLOSED = "ACCOUNT_CLOSED", "Account closed"
    PAYMENT_STOPPED_BY_DRAWER = "PAYMENT_STOPPED_BY_DRAWER", "Payment stopped by drawer"
    SIGNATURE_DIFFERS = "SIGNATURE_DIFFERS", "Drawer's signature differs / incomplete"
    AMOUNT_MISMATCH = "AMOUNT_MISMATCH", "Amount in words and figures differ"
    REFER_TO_DRAWER = "REFER_TO_DRAWER", "Refer to drawer"
    POST_DATED_OR_STALE = "POST_DATED_OR_STALE", "Cheque post-dated / stale"


class NatureOfDebt(models.TextChoices):
    """The debt or liability the cheque was given for."""

    LOAN_OR_ADVANCE_REPAYMENT = "LOAN_OR_ADVANCE_REPAYMENT", "Loan / advance repayment"
    GOODS_SUPPLIED = "GOODS_SUPPLIED", "Payment for goods supplied"
    SERVICES_RENDERED = "SERVICES_RENDERED", "Payment for services rendered"
    BUSINESS_OR_TRADE_TRANSACTION = "BUSINESS_OR_TRADE_TRANSACTION", "Business / trade transaction"
    BORROWED_MONEY_REPAYMENT = "BORROWED_MONEY_REPAYMENT", "Repayment of borrowed money"
    OTHER_LIABILITY = "OTHER_LIABILITY", "Other liability"


class ModeOfService(models.TextChoices):
    """How the legal demand notice was sent."""

    REGISTERED_POST = "REGISTERED_POST", "Registered post (RPAD)"
    SPEED_POST = "SPEED_POST", "Speed post"
    COURIER = "COURIER", "Courier"
    EMAIL = "EMAIL", "Email"
    HAND_DELIVERY = "HAND_DELIVERY", "Hand delivery"
    FAX = "FAX", "Fax"


class NonDeliveryReason(models.TextChoices):
    """Why the legal demand notice came back undelivered."""

    ADDRESSEE_NOT_AVAILABLE = "ADDRESSEE_NOT_AVAILABLE", "Addressee not available"
    REFUSED = "REFUSED", "Refused to accept"
    ADDRESS_INCOMPLETE_OR_INCORRECT = (
        "ADDRESS_INCOMPLETE_OR_INCORRECT",
        "Address incomplete / incorrect",
    )
    LEFT_WITHOUT_INSTRUCTIONS = "LEFT_WITHOUT_INSTRUCTIONS", "Left without instructions"
    UNCLAIMED = "UNCLAIMED", "Unclaimed"
    LOST_IN_TRANSIT = "LOST_IN_TRANSIT", "Item lost in transit"
    OTHER = "OTHER", "Other"


class PaymentStatus(models.TextChoices):
    """Whether the drawer has paid part of the cheque amount."""

    PART_PAYMENT = "PART_PAYMENT", "Part Payment"
    NO_PAYMENT_MADE = "NO_PAYMENT_MADE", "No Payment Made"


# Parts of a filing that are neither an evidence type, a details section nor a
# participant role, as ``CaseTypeConfig.correction_sections`` names them.
DOCUMENTS_PART = "DOCUMENTS"
ADVOCATES_PART = "ADVOCATES"
# The case's affidavit (``Case.affidavit``), its one value keyed ``affidavit``.
AFFIDAVIT_PART = "AFFIDAVIT"


@dataclass(frozen=True)
class CaseTypeConfig:
    """What one case type accepts.

    ``document_types`` are the types uploadable through the case documents
    endpoint, VAKALATNAMA and POA_DOCUMENT included (spec 0021 §3.4). A
    document can be linked to the party it belongs to (``PARTY_DOCUMENT_ROLES``)
    or the evidence item it supports (``EVIDENCE_DOCUMENT_TYPES``), or be an
    evidence item's own scan (``EVIDENCE_SCAN_TYPES``).
    """

    detail_model: str
    # Details section (a JSON column on the detail model) -> its schema.
    section_schemas: dict[str, dict]
    document_types: tuple[str, ...]
    evidence_schemas: dict[str, dict] = field(default_factory=dict)
    # Details section -> rules JSON Schema cannot express, called with the
    # section's data; returns ``SchemaError``s. ``section_checks`` hold on every
    # save; ``section_completeness_checks`` only in the completeness check, as
    # they ask for something missing.
    section_checks: dict[str, Callable[[dict], list]] = field(default_factory=dict)
    section_completeness_checks: dict[str, Callable[[dict], list]] = field(default_factory=dict)
    # Evidence type -> rules JSON Schema cannot express within one item, called
    # with its ``evidence_info``; returns ``SchemaError``s. They hold on every
    # save: a date order inside one item contradicts itself even in a draft.
    evidence_checks: dict[str, Callable[[dict], list]] = field(default_factory=dict)
    # Rules between evidence items, which a save of one item cannot judge as the
    # others may not be filed yet: called with the case's active evidence in
    # ordinal order; returns ``(evidence type, message)`` pairs. Only the
    # completeness check runs it.
    evidence_set_checks: Callable[[list], list[tuple[str, str]]] | None = None
    # Rules between the details sections and the evidence, such as a date in a
    # section derived from evidence dates: called with the sections (as
    # ``get_detail_sections`` returns them) and the case's active evidence in
    # ordinal order; returns ``(section, SchemaError)`` pairs. Only the
    # completeness check runs it, for the same reason as ``evidence_set_checks``.
    details_evidence_checks: Callable[[dict, list], list[tuple[str, "SchemaError"]]] | None = None
    # The completeness check (spec 0021 §6.3) requires at least one of each.
    required_document_types: tuple[str, ...] = ()
    required_evidence_types: tuple[str, ...] = ()
    # Where the date the cause of action arose is stored, which the cases list
    # shows: (lookup from a case to a JSON field, key in it); ``None`` when the
    # case type records none.
    cause_of_action_date_key: tuple[str, str] | None = None
    # What the court's correction scope (spec 0024 #5.1) names. Each part of the
    # filing a write changes (an evidence type, a details section, a participant
    # role, ``DOCUMENTS_PART``, ``ADVOCATES_PART`` or ``AFFIDAVIT_PART``) -> the
    # court's section code.
    correction_sections: dict[str, str] = field(default_factory=dict)
    # (part, key) -> the court's field id, for each value it can flag on its own.
    # An evidence value's ref carries the record index, ``CHQ-3[0]``. A key of
    # ``list.column`` names one value of each record in a list.
    correction_fields: dict[tuple[str, str], str] = field(default_factory=dict)
    # Field ids decided together: a scope opening one of them for a record
    # opens the others for that record too. Only those the schemas' conditions
    # do not already make (``condition_groups``).
    correction_groups: tuple[tuple[str, ...], ...] = ()
    # (details section, key) -> how the case derives that value from its
    # evidence rather than the filer typing it: called with the case's active
    # evidence in ordinal order; returns the value, or ``None`` while it cannot
    # be derived. It is stored on every write that can change it, and whatever
    # the filer sends for it is replaced.
    derived_details: dict[tuple[str, str], Callable[[list], object]] = field(default_factory=dict)
    # Details section -> the field ids the filer must be able to write in
    # correction, given the section's data: called when a derived value changes
    # there, as that can make the filing need a value the court did not open
    # (a filing now late needs the delay prayer). Added to the scope's ``required``.
    correction_required: dict[str, Callable[[dict], tuple[str, ...]]] = field(default_factory=dict)

    @property
    def sections(self):
        """Return the details section names."""
        return tuple(self.section_schemas)

    def applies(self, part, data, key):
        """Whether ``key`` of ``part`` applies to its values ``data``.

        A key applies unless its schema requires it only for an answer to
        another key (``_required_when``), and ``data`` gives a different one or
        none. A list of records is one key (``other_complaints``).
        """
        schema = self.section_schemas.get(part) or self.evidence_schemas.get(part) or {}
        answers = [(answer, value) for answer, value, keys in _dependencies(schema) if key in keys]
        return not answers or any(data.get(answer) == value for answer, value in answers)

    def applicable(self, part, data):
        """Return ``data`` without the values of ``part`` that an answer in it rules out.

        A delivered notice keeps no return date, for one. A value whose answer
        is not given yet is kept, so a partly filled draft loses nothing;
        ``applies`` says no to that one, as it is not to be shown.
        """
        if not isinstance(data, dict):
            return data
        schema = self.section_schemas.get(part) or self.evidence_schemas.get(part) or {}
        answers = {}
        for answer, value, keys in _dependencies(schema):
            for key in keys:
                answers.setdefault(key, []).append((answer, value))

        def ruled_out(key):
            rules = answers.get(key, ())
            return bool(rules) and all(
                answer in data and data[answer] != value for answer, value in rules
            )

        return {key: value for key, value in data.items() if not ruled_out(key)}

    def condition_groups(self):
        """Return each answer a condition turns on with the keys depending on it, as field ids.

        Changing the answer changes which of them apply, so a correction scope
        opens them together, as it does ``correction_groups``.
        """
        field_ids = {}
        for (part, key), field_id in self.correction_fields.items():
            # A list's columns (``other_complaints.court``) belong to the list.
            field_ids.setdefault((part, key.split(".")[0]), []).append(field_id)
        groups = []
        for part, schema in (*self.section_schemas.items(), *self.evidence_schemas.items()):
            keys_of = {}
            for answer, _value, keys in _dependencies(schema):
                keys_of.setdefault(answer, [answer]).extend(keys)
            groups.extend(
                tuple(field_id for key in keys for field_id in field_ids.get((part, key), ()))
                for keys in keys_of.values()
            )
        return tuple(groups)

    def get_detail_model(self):
        """Return the type-specific detail model class."""
        return apps.get_model(self.detail_model)


def _date():
    return {"type": "string", "format": "date"}


# Matches text with at least one visible character; ``schema_errors`` reports a
# mismatch as a blank field.
_NOT_BLANK = r"\S"


def _text():
    """Free text with at least one visible character, so a blank answer is not one."""
    return {"type": "string", "pattern": _NOT_BLANK}


def _choice(choices):
    """One of ``choices``' codes; each option carries its label as ``title``, for clients."""
    return {"oneOf": [{"const": value, "title": label} for value, label in choices.choices]}


def _ifsc():
    return {"type": "string", "pattern": "^[A-Z]{4}0[A-Z0-9]{6}$"}


def _rich_text():
    """Editor output; may be empty when the field is optional."""
    return {"type": "string"}


def _required_when(field, value, fields):
    """Require ``fields`` when ``field`` is ``value``.

    Several rules on one object go in an ``allOf`` list, since an object has
    only one ``if``. This is where a value is declared to depend on another
    answer: ``CaseTypeConfig.applies``, ``applicable`` and ``condition_groups``
    read it.
    """
    return {
        "if": {"properties": {field: {"const": value}}, "required": [field]},
        "then": {"required": fields},
    }


def _dependencies(schema):
    """Return ``schema``'s ``_required_when`` rules as ``(answer key, value, keys)``.

    Any other ``allOf`` rule declares no dependency and is skipped.
    """
    found = []
    for rule in schema.get("allOf", ()):
        properties = rule.get("if", {}).get("properties", {})
        keys = rule.get("then", {}).get("required")
        if len(properties) != 1 or not keys or "const" not in [*properties.values()][0]:
            continue
        ((answer, test),) = properties.items()
        found.append((answer, test["const"], tuple(keys)))
    return found


def _object(required, properties, **extra):
    """A strict schema: unknown keys are rejected, so a typo is a 400, not lost data."""
    return {
        "type": "object",
        "required": required,
        "properties": properties,
        "additionalProperties": False,
        **extra,
    }


# A cheque bounce complaint is due within one month of the cause of action
# (NI Act s.142(b)); one filed later needs a reason for the court to condone the delay.


def limitation_deadline(arose):
    """Return the last day to file without condonation: one calendar month after ``arose``.

    The same day of the next month, or that month's last day when it is
    shorter (31 January gives 28 or 29 February).
    """
    year, month = (arose.year + 1, 1) if arose.month == 12 else (arose.year, arose.month + 1)
    return date(year, month, min(arose.day, monthrange(year, month)[1]))


def _filing_dates(data):
    """Return ``(arose, filed)`` from ``data``, or ``None`` when either is missing or malformed."""
    try:
        return (
            date.fromisoformat(data["cause_of_action_date"]),
            date.fromisoformat(data["complaint_filing_date"]),
        )
    except (KeyError, TypeError, ValueError):
        # Missing or malformed: the schema reports it.
        return None


def _delay_fields(data):
    """Return the delay fields (JUR-11, JUR-12) a late filing needs answered (PRD REF-05, REF-06)."""
    return ("JUR-11", "JUR-12") if _filed_late(data) else ()


def _filing_date_errors(data):
    """Refuse a complaint filing date before the cause of action: the two contradict each other."""
    dates = _filing_dates(data)
    if dates and dates[1] < dates[0]:
        return [
            SchemaError(
                "complaint_filing_date",
                "The complaint filing date cannot be before the cause of action date.",
                "minimum",
            )
        ]
    return []


def _filed_late(data):
    """Whether ``data`` gives a complaint filing date after the limitation period."""
    dates = _filing_dates(data)
    return dates is not None and dates[1] > limitation_deadline(dates[0])


def _condonation_errors(data):
    """Require a ``condonation_reason`` for a complaint filed after the limitation period."""
    if not _filed_late(data) or "condonation_reason" in data:
        return []
    return [
        SchemaError(
            "",
            "'condonation_reason' is a required property: the complaint is filed more "
            "than one month after the cause of action.",
            "required",
        )
    ]


def _relief_errors(data):
    """Refuse relief whose rendered text is empty, such as an editor's ``<p><br></p>``."""
    # Imported here: the models import this module.
    from apps.cases.models import has_visible_text

    return [
        SchemaError(field, api_errors.BLANK.message, "blank")
        for field in ("interim_relief", "final_relief")
        if isinstance(data.get(field), str) and not has_visible_text(data[field])
    ]


def _date_of(info, key):
    """Return ``info[key]`` as a date, or ``None`` when it is missing or malformed."""
    try:
        return date.fromisoformat(info[key])
    except (KeyError, TypeError, ValueError):
        # Missing or malformed: the schema reports it.
        return None


def _return_memo_errors(info):
    """Refuse a return date before the presentation date (CHQ-9 >= CHQ-8): one memo's own dates."""
    presented, returned = _date_of(info, "presentation_date"), _date_of(info, "return_date")
    if presented and returned and returned < presented:
        return [
            SchemaError(
                "return_date",
                "The return date cannot be before the presentation date.",
                "minimum",
            )
        ]
    return []


def _demand_notice_errors(info):
    """Refuse what contradicts the notice itself.

    A delivery or return date before the dispatch date (LDN-6, LDN-7 >= LDN-2),
    and a description of the nature of debt when another listed nature is
    chosen (LDN-1), which would leave a stale one behind.
    """
    problems = []
    nature = info.get("nature_of_debt")
    if (
        "nature_of_debt_other" in info
        and nature is not None
        and nature != NatureOfDebt.OTHER_LIABILITY
    ):
        problems.append(
            SchemaError(
                "nature_of_debt_other",
                "Only when the nature of debt is Other liability.",
                "not_applicable",
            )
        )
    dispatched = _date_of(info, "dispatch_date")
    if dispatched is None:
        return problems
    return problems + [
        SchemaError(
            key,
            f"The {label} date cannot be before the dispatch date.",
            "minimum",
        )
        for key, label in (("delivery_date", "delivery"), ("return_date", "return"))
        if (day := _date_of(info, key)) and day < dispatched
    ]


def _evidence_set_errors(evidence):
    """Return the date rules that span evidence items, as ``(evidence type, message)`` pairs.

    A return memo is matched to its cheque by ordinal: each cheque needs its
    own memo (PRD CHQ-8..10, DCM-2) and each memo its cheque. A demand notice
    is matched to none: it needs some cheque returned by its dispatch date.
    """
    problems = []
    cheques = {item.ordinal: item for item in evidence if item.evidence_type == EvidenceType.CHEQUE}
    memos = [item for item in evidence if item.evidence_type == EvidenceType.RETURN_MEMO]
    memo_ordinals = {memo.ordinal for memo in memos}
    for ordinal in sorted(cheques.keys() - memo_ordinals):
        problems.append((EvidenceType.RETURN_MEMO, f"Cheque #{ordinal} has no return memo."))
    for memo in memos:
        if memo.ordinal not in cheques:
            problems.append(
                (
                    EvidenceType.RETURN_MEMO,
                    f"Return memo #{memo.ordinal} has no cheque of the same number.",
                )
            )
    for memo in memos:
        cheque = cheques.get(memo.ordinal)
        dated = _date_of(cheque.evidence_info, "cheque_date") if cheque else None
        presented = _date_of(memo.evidence_info, "presentation_date")
        if dated and presented and presented < dated:
            problems.append(
                (
                    EvidenceType.RETURN_MEMO,
                    f"Return memo #{memo.ordinal}: the presentation date cannot be before "
                    f"the date of cheque #{cheque.ordinal}.",
                )
            )
    returned = [day for memo in memos if (day := _date_of(memo.evidence_info, "return_date"))]
    for notice in evidence:
        if notice.evidence_type != EvidenceType.LEGAL_DEMAND_NOTICE:
            continue
        dispatched = _date_of(notice.evidence_info, "dispatch_date")
        # With no return date given, the memo's own missing value is reported.
        if dispatched and returned and not any(day <= dispatched for day in returned):
            problems.append(
                (
                    EvidenceType.LEGAL_DEMAND_NOTICE,
                    f"Demand notice #{notice.ordinal}: at least one cheque must have been "
                    "returned on or before the dispatch date.",
                )
            )
    return problems


# The drawer has 15 days from service of the demand notice to pay (NI Act
# s.138(c)); the cause of action arises the day after they run out: service
# + 16 days (PRD JUR-9: served 25 Oct, cause of action 10 Nov).
CAUSE_OF_ACTION_DAYS_AFTER_SERVICE = 16


def service_date(info):
    """Return when a demand notice was served: its delivery date, or its return date if undelivered.

    ``None`` when undecided or the date is missing; the notice's own check reports that.
    """
    delivered = info.get("is_delivered")
    if delivered is True:
        return _date_of(info, "delivery_date")
    if delivered is False:
        return _date_of(info, "return_date")
    return None


# A demand notice dispatched later than this after the cheque's return is
# warned about, never refused (PRD LDN-2).
NOTICE_DAYS_AFTER_RETURN = 30


def notice_late(dispatched, returns):
    """Whether a demand notice was dispatched late (PRD LDN-2).

    Late is more than 30 days after the return of every cheque returned on or
    before the dispatch date. A notice is tied to no cheque, so it is measured
    from the latest of those returns. ``None`` when that cannot be told: no
    dispatch date, or no cheque returned by then (``_evidence_set_errors``
    refuses such a filing).
    """
    returned = [day for day in returns if dispatched and day and day <= dispatched]
    if not returned:
        return None
    return dispatched > max(returned) + timedelta(days=NOTICE_DAYS_AFTER_RETURN)


def _earliest_service(evidence):
    """Return ``(date, ordinal)`` of the earliest served demand notice, or ``None`` if none is.

    With several notices, the earliest service counts (PRD JUR-9, JUR-11).
    """
    served = [
        (day, notice.ordinal)
        for notice in evidence
        if notice.evidence_type == EvidenceType.LEGAL_DEMAND_NOTICE
        and (day := service_date(notice.evidence_info))
    ]
    return min(served) if served else None


def _cause_of_action_date(evidence):
    """Return the cause of action (JUR-9): the earliest service + 16 days, as stored; or ``None``."""
    served = _earliest_service(evidence)
    if served is None:
        return None
    return (served[0] + timedelta(days=CAUSE_OF_ACTION_DAYS_AFTER_SERVICE)).isoformat()


def _cause_of_action_errors(sections, evidence):
    """Refuse a cause of action date other than 16 days after the demand notice's service.

    The cause of action arises the day after the drawer's 15 days to pay run
    out, so it is exactly that day: neither earlier nor later. The server keeps
    it so (``derived_details``); this reports one written another way.
    """
    arose = _date_of(sections.get("jurisdiction_limitation") or {}, "cause_of_action_date")
    served = _earliest_service(evidence)
    if arose is None or served is None:
        return []
    earliest, ordinal = served
    expected = earliest + timedelta(days=CAUSE_OF_ACTION_DAYS_AFTER_SERVICE)
    if arose == expected:
        return []
    return [
        (
            "jurisdiction_limitation",
            SchemaError(
                "cause_of_action_date",
                f"The cause of action date must be {CAUSE_OF_ACTION_DAYS_AFTER_SERVICE} days after "
                f"the service of demand notice #{ordinal} on {earliest.isoformat()}: "
                f"{expected.isoformat()}.",
                "const",
            ),
        )
    ]


CASE_TYPES = {
    CaseType.CHEQUE_BOUNCE: CaseTypeConfig(
        detail_model="cases.ChequeBounceCase",
        cause_of_action_date_key=("cheque_bounce__jurisdiction_limitation", "cause_of_action_date"),
        section_schemas={
            # Which court can hear the case, and whether the complaint is in time.
            "jurisdiction_limitation": _object(
                # The cause of action date is derived (``derived_details``): a
                # notice without its service date is reported on the notice.
                required=[
                    "cheque_deposited_by_payee",
                    "other_complaints_pending",
                    "complaint_filing_date",
                ],
                properties={
                    # Jurisdiction follows the branch where the cheque was
                    # presented and the complainant holds the account.
                    "cheque_deposited_by_payee": {"type": "boolean"},
                    "payee_ifsc_code": _ifsc(),
                    "payee_bank_name": _text(),
                    "payee_bank_branch": _text(),
                    # Police station of the payee's branch when the payee
                    # deposited the cheque, otherwise of the drawer's.
                    "payee_bank_police_station": _text(),
                    "drawer_bank_police_station": _text(),
                    # Another S.138 complaint pending between the same parties,
                    # and each one's court and case number (PRD JUR-7/8).
                    "other_complaints_pending": {"type": "boolean"},
                    "other_complaints": {
                        "type": "array",
                        "minItems": 1,
                        "items": _object(
                            required=["court", "case_number"],
                            properties={"court": _text(), "case_number": _text()},
                        ),
                    },
                    # Service of the demand notice + 16 days (PRD JUR-9): set
                    # by the server, never by the filer.
                    "cause_of_action_date": _date(),
                    "complaint_filing_date": _date(),
                    # Why the complaint is late; required when it is filed
                    # after the limitation period (``_condonation_errors``).
                    "condonation_reason": _text(),
                },
                allOf=[
                    _required_when(
                        "cheque_deposited_by_payee",
                        True,
                        [
                            "payee_ifsc_code",
                            "payee_bank_name",
                            "payee_bank_branch",
                            "payee_bank_police_station",
                        ],
                    ),
                    _required_when(
                        "cheque_deposited_by_payee", False, ["drawer_bank_police_station"]
                    ),
                    _required_when("other_complaints_pending", True, ["other_complaints"]),
                ],
            ),
            # Willingness to settle, other details for the court, and the relief sought.
            "adr_other_prayer": _object(
                required=["adr_preference", "interim_relief", "final_relief"],
                properties={
                    "adr_preference": {"enum": ["YES", "NO", "MAYBE"]},
                    "other_details": _rich_text(),
                    "interim_relief": _text(),
                    "final_relief": _text(),
                },
            ),
        },
        section_checks={"jurisdiction_limitation": _filing_date_errors},
        section_completeness_checks={
            "jurisdiction_limitation": _condonation_errors,
            "adr_other_prayer": _relief_errors,
        },
        evidence_checks={
            EvidenceType.RETURN_MEMO: _return_memo_errors,
            EvidenceType.LEGAL_DEMAND_NOTICE: _demand_notice_errors,
        },
        evidence_set_checks=_evidence_set_errors,
        details_evidence_checks=_cause_of_action_errors,
        derived_details={
            ("jurisdiction_limitation", "cause_of_action_date"): _cause_of_action_date,
        },
        correction_required={"jurisdiction_limitation": _delay_fields},
        document_types=(
            DocumentType.BOUNCED_CHEQUE,
            DocumentType.RETURN_MEMO,
            DocumentType.LEGAL_DEMAND_NOTICE,
            DocumentType.PROOF_OF_DISPATCH,
            DocumentType.PROOF_OF_DELIVERY_OF_DEMAND_NOTICE,
            DocumentType.REPLY_TO_DEMAND_NOTICE,
            DocumentType.PROOF_OF_DEBT,
            DocumentType.AFFIDAVIT,
            DocumentType.VAKALATNAMA,
            DocumentType.POA_DOCUMENT,
            DocumentType.OTHER_SUPPORTING_DOCUMENT,
            DocumentType.IDENTITY_PROOF,
            DocumentType.PROOF_OF_TRANSACTION,
        ),
        # At least one of each. The per-party and per-notice rules (identity
        # proof, vakalatnama, POA document, proof of dispatch) are in the
        # completeness check (spec 0021 §6.3).
        required_document_types=(
            DocumentType.BOUNCED_CHEQUE,
            DocumentType.RETURN_MEMO,
            DocumentType.LEGAL_DEMAND_NOTICE,
        ),
        required_evidence_types=(
            EvidenceType.CHEQUE,
            EvidenceType.RETURN_MEMO,
            EvidenceType.LEGAL_DEMAND_NOTICE,
        ),
        # One RETURN_MEMO per cheque, matched to it by ordinal: cheque #1, return
        # memo #1. A LEGAL_DEMAND_NOTICE is not tied to any cheque: one notice
        # may cover several cheques, and the count need not match.
        evidence_schemas={
            # As written on the cheque leaf, plus the drawer's bank and account.
            EvidenceType.CHEQUE: _object(
                required=[
                    "cheque_date",
                    "amount",
                    "cheque_number",
                    "ifsc_code",
                    "bank_name",
                    "bank_branch",
                    "bank_account_number",
                ],
                properties={
                    "cheque_date": _date(),
                    "amount": {"type": "number", "exclusiveMinimum": 0},
                    # The six-digit number, not the full MICR line.
                    "cheque_number": {"type": "string", "pattern": "^[0-9]{6}$"},
                    "ifsc_code": _ifsc(),
                    "bank_name": _text(),
                    "bank_branch": _text(),
                    # The drawer's account the cheque is drawn on (PRD CHQ-7a).
                    "bank_account_number": {"type": "string", "pattern": "^[0-9]{9,18}$"},
                },
            ),
            # From the memo the bank issued when the cheque was dishonoured.
            EvidenceType.RETURN_MEMO: _object(
                required=["presentation_date", "return_date", "return_reason"],
                properties={
                    "presentation_date": _date(),
                    "return_date": _date(),
                    "return_reason": _choice(ReturnReason),
                },
            ),
            EvidenceType.LEGAL_DEMAND_NOTICE: _object(
                required=[
                    "nature_of_debt",
                    "dispatch_date",
                    "mode_of_service",
                    "is_delivered",
                    "accused_replied",
                    "payment_status",
                ],
                properties={
                    # Nature of debt (LDN-1), described in the filer's words
                    # when none of the listed natures fits.
                    "nature_of_debt": _choice(NatureOfDebt),
                    "nature_of_debt_other": _text(),
                    # Legal demand notice
                    "dispatch_date": _date(),
                    "mode_of_service": _choice(ModeOfService),
                    "tracking_number": _text(),
                    "is_delivered": {"type": "boolean"},
                    # The 15-day payment window runs from this date.
                    "delivery_date": _date(),
                    # When an undelivered notice came back to the delivery agency.
                    "return_date": _date(),
                    "non_delivery_reason": _choice(NonDeliveryReason),
                    "accused_replied": {"type": "boolean"},
                    # Payment against the cheque
                    "payment_status": _choice(PaymentStatus),
                    "part_payment_amount": {"type": "number", "exclusiveMinimum": 0},
                },
                allOf=[
                    _required_when(
                        "nature_of_debt",
                        NatureOfDebt.OTHER_LIABILITY.value,
                        ["nature_of_debt_other"],
                    ),
                    # A delivered notice needs its delivery date; an undelivered
                    # one, when it came back and why.
                    _required_when("is_delivered", True, ["delivery_date"]),
                    _required_when("is_delivered", False, ["return_date", "non_delivery_reason"]),
                    _required_when(
                        "payment_status", PaymentStatus.PART_PAYMENT.value, ["part_payment_amount"]
                    ),
                ],
            ),
        },
        # Participant roles are spelt out: the models import this module.
        correction_sections={
            "COMPLAINANT": "LIT",
            "POA_HOLDER": "LIT",
            ADVOCATES_PART: "ADV",
            "ACCUSED": "ACC",
            EvidenceType.CHEQUE: "CHQ",
            EvidenceType.RETURN_MEMO: "CHQ",
            EvidenceType.LEGAL_DEMAND_NOTICE: "LDN",
            "jurisdiction_limitation": "JUR",
            "adr_other_prayer": "PRY",
            "WITNESS": "WIT",
            AFFIDAVIT_PART: "AFF",
            DOCUMENTS_PART: "DCM",
        },
        correction_fields={
            (EvidenceType.CHEQUE, "cheque_date"): "CHQ-1",
            (EvidenceType.CHEQUE, "amount"): "CHQ-2",
            (EvidenceType.CHEQUE, "cheque_number"): "CHQ-3",
            (EvidenceType.CHEQUE, "ifsc_code"): "CHQ-5",
            (EvidenceType.CHEQUE, "bank_name"): "CHQ-6",
            (EvidenceType.CHEQUE, "bank_branch"): "CHQ-7",
            (EvidenceType.CHEQUE, "bank_account_number"): "CHQ-7a",
            (EvidenceType.RETURN_MEMO, "presentation_date"): "CHQ-8",
            (EvidenceType.RETURN_MEMO, "return_date"): "CHQ-9",
            (EvidenceType.RETURN_MEMO, "return_reason"): "CHQ-10",
            (EvidenceType.LEGAL_DEMAND_NOTICE, "nature_of_debt"): "LDN-1",
            (EvidenceType.LEGAL_DEMAND_NOTICE, "nature_of_debt_other"): "LDN-1a",
            (EvidenceType.LEGAL_DEMAND_NOTICE, "dispatch_date"): "LDN-2",
            (EvidenceType.LEGAL_DEMAND_NOTICE, "mode_of_service"): "LDN-3",
            (EvidenceType.LEGAL_DEMAND_NOTICE, "tracking_number"): "LDN-4",
            (EvidenceType.LEGAL_DEMAND_NOTICE, "is_delivered"): "LDN-5",
            (EvidenceType.LEGAL_DEMAND_NOTICE, "delivery_date"): "LDN-6",
            (EvidenceType.LEGAL_DEMAND_NOTICE, "return_date"): "LDN-7",
            (EvidenceType.LEGAL_DEMAND_NOTICE, "non_delivery_reason"): "LDN-8",
            (EvidenceType.LEGAL_DEMAND_NOTICE, "accused_replied"): "LDN-9",
            (EvidenceType.LEGAL_DEMAND_NOTICE, "payment_status"): "LDN-10",
            (EvidenceType.LEGAL_DEMAND_NOTICE, "part_payment_amount"): "LDN-11",
            ("jurisdiction_limitation", "cheque_deposited_by_payee"): "JUR-1",
            ("jurisdiction_limitation", "payee_ifsc_code"): "JUR-2",
            ("jurisdiction_limitation", "payee_bank_name"): "JUR-3",
            ("jurisdiction_limitation", "payee_bank_branch"): "JUR-4",
            ("jurisdiction_limitation", "payee_bank_police_station"): "JUR-5",
            ("jurisdiction_limitation", "drawer_bank_police_station"): "JUR-6a",
            ("jurisdiction_limitation", "other_complaints_pending"): "JUR-6b",
            # Each pending complaint's court (JUR-7) and case number (JUR-8),
            # written as one list: each is the list of its values.
            ("jurisdiction_limitation", "other_complaints.court"): "JUR-7",
            ("jurisdiction_limitation", "other_complaints.case_number"): "JUR-8",
            ("jurisdiction_limitation", "cause_of_action_date"): "JUR-9",
            ("jurisdiction_limitation", "condonation_reason"): "JUR-12",
            ("adr_other_prayer", "adr_preference"): "PRY-5",
            ("adr_other_prayer", "other_details"): "PRY-1",
            ("adr_other_prayer", "interim_relief"): "PRY-2",
            ("adr_other_prayer", "final_relief"): "PRY-3",
            (AFFIDAVIT_PART, "affidavit"): "PRY-4",
        },
        # The fields decided together are mostly the schemas' conditions
        # (``condition_groups``); only those no condition makes are listed.
        correction_groups=(
            # The drawer's bank: the IFSC lookup fills in the bank name and
            # branch, so correcting one of them may change all three.
            ("CHQ-5", "CHQ-6", "CHQ-7"),
        ),
    ),
}


def get_config(case_type):
    """Return the configuration for ``case_type``."""
    return CASE_TYPES[case_type]


@dataclass(frozen=True)
class SchemaError:
    """One way data breaks a schema.

    ``path`` locates the offending value (``cheque_number``, ``items[0].name``),
    empty for the object as a whole; jsonschema's ``message`` names the value
    but not where it was sent. ``keyword`` is the schema keyword that failed
    (``required``, ``pattern`` …).
    """

    path: str
    message: str
    keyword: str

    def __str__(self):
        return f"{self.path}: {self.message}" if self.path else self.message


def schema_errors(schema, data):
    """Return every way ``data`` breaks ``schema``; empty when it fits.

    Shared by the API (which reports them as a 400, each on its field path) and
    the models' ``clean()`` (so the admin, and any other write that validates,
    enforces the same rules).
    """
    validator = jsonschema.Draft202012Validator(schema, format_checker=jsonschema.FormatChecker())
    return [_schema_error(error) for error in validator.iter_errors(data)]


def _schema_error(error):
    """Convert a jsonschema error, reporting blank text as such rather than as a regex mismatch."""
    path = _path(error.absolute_path)
    if error.validator == "pattern" and error.validator_value == _NOT_BLANK:
        return SchemaError(path, api_errors.BLANK.message, "blank")
    return SchemaError(path, error.message, error.validator)


def draft_schema(schema):
    """Return ``schema`` without its ``required`` rules, to check data still being filled in.

    A filer may save any part of a section or evidence item (spec 0021 §6.3):
    what is sent must be well-formed, but nothing has to be sent. ``required``
    lists are dropped at every level, and so is ``allOf``, which holds only the
    conditional ``_required_when`` rules. The completeness check uses the full
    schema.
    """
    if isinstance(schema, list):
        return [draft_schema(item) for item in schema]
    if not isinstance(schema, dict):
        return schema
    return {
        key: draft_schema(value)
        for key, value in schema.items()
        if key not in ("required", "allOf")
    }


def without_blanks(data, schema):
    """Return ``data`` with each ``""`` value of a key ``schema`` knows left out, at any depth.

    A form sends an input left empty as ``""``, which in a details section or
    ``evidence_info`` means not given (spec 0021 §6.4): it is dropped before
    the data is checked and stored, so a save of a partly filled form is not
    refused as blank or malformed, and the completeness check reports the key
    as missing. A key the schema does not declare is kept, so it is still
    refused as unknown.
    """
    if isinstance(data, dict):
        properties = schema.get("properties", {})
        return {
            key: without_blanks(value, properties.get(key, {}))
            for key, value in data.items()
            if not (value == "" and key in properties)
        }
    if isinstance(data, list):
        return [without_blanks(item, schema.get("items", {})) for item in data]
    return data


def section_errors(config, section, data, *, complete=True):
    """Return every way ``data`` breaks ``section``'s schema and checks; empty when it fits.

    With ``complete`` off, as on a save, missing values are not errors: only
    the draft schema and the checks that hold on every save apply. The checks
    run only on data that fits the schema's shape (an object).
    """
    schema = config.section_schemas[section]
    problems = schema_errors(schema if complete else draft_schema(schema), data)
    if not isinstance(data, dict):
        return problems
    checks = [config.section_checks.get(section)]
    if complete:
        checks.append(config.section_completeness_checks.get(section))
    for check in filter(None, checks):
        problems += check(data)
    return problems


def evidence_errors(config, evidence_type, evidence_info, *, complete=True):
    """Return every way ``evidence_info`` breaks its evidence type's schema; empty when it fits.

    With ``complete`` off, as on a save, missing values are not errors. The
    checks on one item hold either way, on data that fits the schema's shape.
    """
    schema = config.evidence_schemas[evidence_type]
    problems = schema_errors(schema if complete else draft_schema(schema), evidence_info)
    check = config.evidence_checks.get(evidence_type)
    if check and isinstance(evidence_info, dict):
        problems += check(evidence_info)
    return problems


def _path(parts):
    """Build a spec 0000 §9.1 field path: dotted keys, indexed list elements."""
    path = ""
    for part in parts:
        if isinstance(part, int):
            path += f"[{part}]"
        else:
            path += f".{part}" if path else str(part)
    return path


def get_description(case_type):
    """Return what ``case_type`` accepts, for clients to build their forms from."""
    config = get_config(case_type)
    return {
        "case_type": case_type,
        "label": CaseType(case_type).label,
        "sections": [
            {"code": code, "schema": schema} for code, schema in config.section_schemas.items()
        ],
        "document_types": [
            {"code": code, "label": DocumentType(code).label} for code in config.document_types
        ],
        "required_document_types": list(config.required_document_types),
        "required_evidence_types": list(config.required_evidence_types),
        "evidence_types": [
            {"code": code, "label": EvidenceType(code).label, "schema": schema}
            for code, schema in config.evidence_schemas.items()
        ],
    }
