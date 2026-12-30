"""What scrutiny needs from modules that are not built yet (spec 0024 #1.1, #2.2, #2.3).

Spec 0024 relies on the 0011 workflow engine and its tasks and on a contract
``apps.cases`` does not expose yet. Every call scrutiny makes to them goes
through this module, so each stand-in below is replaced here, and only here,
when the real one lands:

* Workflow — ``Case.status`` is moved directly, as ``apps.cases.services.filing``
  does (spec 0021 §7, option a). A round opens when a case is saved in a stage
  status (``receivers``), not on ``state_entered``.
* Tasks — none yet: a case is on a list while its round is open, and *start*
  is the claim.
* Establishment — not here: the ``ROUTING`` business rule names it
  (``checks/routing.py``, #2.5).
* Cases contract — the cheque-bounce field catalogue and date chain below,
  one registration type and no oath. Which fields apply is not a stand-in:
  the case type's schema says (``CaseTypeConfig.applies``).

Court access is not a stand-in: services check actions with
``apps.organizations.access`` (spec 0029 #10.1).
  The correction scope is ``apps.cases.services.correction``'s.
"""

import calendar
import re
from collections import defaultdict
from dataclasses import dataclass

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.api.errors import BusinessError, define
from apps.cases import errors as case_errors
from apps.cases.access import is_court_reader, require_case_editor, require_filing_reader
from apps.cases.models import (
    PARTICIPANT_ORDERING,
    POA_MANDATE_ORDERING,
    REPRESENTATION_ORDERING,
    Case,
    CaseDocument,
    CaseEvidence,
    CaseParticipant,
    CaseStatus,
    ComplaintSigningPackage,
    ContactType,
    ParticipantRole,
    PoaMandate,
    Representation,
    SigningPackageStatus,
)
from apps.cases.services import case_types, correction, fees, numbering
from apps.cases.services.case_types import (
    AdrPreference,
    DocumentType,
    EvidenceType,
    ModeOfService,
    NatureOfDebt,
    NonDeliveryReason,
    PaymentStatus,
    ReturnReason,
    get_config,
)
from apps.cases.services.contacts import contacts_of, load_contacts, permanent_and_current
from apps.cases.services.filing import return_to_signing
from apps.organizations import selectors as court
from apps.parties.models import EntityType, Gender

from . import errors as scrutiny_errors
from .enums import RoundStage

# Workflow

# The case status of each stage's workflow state.
STAGE_STATUS = {
    RoundStage.SCRUTINY: CaseStatus.UNDER_SCRUTINY,
    RoundStage.REGISTRATION: CaseStatus.PENDING_REGISTRATION,
}
STATUS_STAGE = {status: stage for stage, status in STAGE_STATUS.items()}


def lock_case(case_id):
    """Return the case with its row locked until the transaction ends."""
    return Case.objects.select_for_update().get(pk=case_id)


# The 0011 engine's stale-version error (spec 0011 #9.5), defined here until
# apps.workflows exists and owns it; the code is the one 0011 allocates.
WORKFLOW_STALE = define(
    "E08005", "The case has changed since you loaded it. Reload and try again.", status=412
)


def workflow_version(case):
    """Return the case's version for ``If-Match``; 0011 will give its instance version."""
    return int(case.updated_at.timestamp() * 1_000_000)


def filing_side_case(case_id, user):
    """Return the case if ``user`` may read it as its filing side, or raise NotFound.

    The case's court staff may read it too (``RLE-06``, ``apps.cases.access``);
    the accused side never does (#8.4).
    """
    return require_filing_reader(case_id, user)


def court_reader(user, case):
    """Whether ``user`` reads ``case`` as its court staff (``RLE-06``, ``apps.cases.access``)."""
    return is_court_reader(user, case)


def filing_side_case_for_action(case_id, user):
    """Return the case if ``user`` is on its filing side (``ROLE-01``–``ROLE-05``), or raise NotFound."""
    return require_case_editor(case_id, user, editable=False)


def move_case(case, status):
    """Move the locked ``case`` to ``status``."""
    case.status = status
    case.save()


# Refused by ``send_to_signing`` while the corrected filing is incomplete (spec 0021 §6.3).
FILING_INCOMPLETE = case_errors.FILING_INCOMPLETE


def send_to_signing(case, oaths_to_record=()):
    """Send the locked, corrected ``case`` to be signed again; cases clears the signatures.

    Cases asks again at signing only for ``oaths_to_record``. Refused with
    ``FILING_INCOMPLETE`` if the correction left the filing incomplete.
    """
    return_to_signing(case, oaths_to_record)


# Court establishment and courtrooms (#2.5)


@dataclass(frozen=True)
class RegistrationType:
    """One way a state registers a case, with its own number series (``SCR-13``)."""

    code: str
    label: str


REGISTRATION_TYPES = (RegistrationType("CC", "Criminal complaint"),)


def courtrooms(establishment_id):
    """Return the establishment's active courtrooms, by name (``SCR-16``)."""
    return list(court.courtrooms(establishment_id))


def registration_types(establishment_id):
    """Return the state's registration types."""
    return REGISTRATION_TYPES


def place_case(case, establishment_id):
    """Record on ``case`` the establishment it was filed at (spec 0029 #10.3).

    Its court staff read it from then on (``RLE-06``). An update, not a save:
    this runs while a round opens on the case's own ``post_save``, and must not
    open another or change the version the filer holds.
    """
    if case.establishment_id != establishment_id:
        Case.objects.filter(pk=case.pk).update(establishment_id=establishment_id)
        case.establishment_id = establishment_id


def set_court(case, courtroom_id):
    """Store the courtroom the Scrutiny officer chose on the locked ``case``."""
    case.court_id = courtroom_id
    case.save()


def register_case(case, registration_type, actor):
    """Number the locked ``case`` from its type's series and move it on to cognizance.

    Refuses ``409 E09020`` if the number was taken outside the series at the
    same moment, which rolls the whole decision back.
    """
    now = timezone.now()
    case.case_number = numbering.next_case_number(registration_type, now.year)
    case.registered_at = now
    case.status = CaseStatus.REGISTERED
    try:
        with transaction.atomic():
            case.save()
    except IntegrityError:
        if Case.objects.filter(case_number=case.case_number).exclude(pk=case.pk).exists():
            raise BusinessError(scrutiny_errors.CASE_NUMBER_TAKEN) from None
        raise


# Oath and documents


def oath_required(case):
    """Whether the state requires an oath; none does until per-state configuration lands."""
    return False


def oaths(case):
    """Return the case's oaths, one per complainant."""
    return []


def is_generated(document):
    """Whether ``document`` is generated (synopsis, complaint); none is a ``CaseDocument`` yet."""
    return False


def generated_documents(case):
    """Return ``(name, page)`` for each generated document of the case, in bundle order.

    The complaint and its affidavit are generated together and signed as one
    file: the latest signing package's current file, which
    ``GET /cases/{id}/complaint-pdf/`` serves. The affidavit's page is the one
    its signatures are on. No synopsis is generated yet. Empty before the case
    was first sent for signing.
    """
    package = (
        ComplaintSigningPackage.objects.filter(case=case)
        .exclude(status=SigningPackageStatus.SUPERSEDED)
        .order_by("-signing_round")
        .first()
    )
    if package is None or package.current_file_id is None:
        return []
    return [("Complaint", 1), ("Affidavit", package.affidavit_page or None)]


def active_document(case, document_id):
    """Return the active document ``document_id`` of the case, or None."""
    return CaseDocument.objects.active().filter(case=case, pk=document_id).first()


# The case-type plugin: fields, sections and the date chain (#3.2, #3.3, #3.4)

SECTIONS = {
    "LIT": "Litigant details",
    "ADV": "Advocate details",
    "ACC": "Accused details",
    "CHQ": "Cheque details",
    "LDN": "Legal demand notice",
    "JUR": "Jurisdiction and limitation",
    "PRY": "Prayer",
    "WIT": "Witnesses",
    # The complaint's affidavit, which the form shows on a screen of its own
    # (PRD PRY-4); its one field keeps its PRD id.
    "AFF": "Affidavit",
    "DCM": "Documents",
}
DOCUMENTS_SECTION = "DCM"
# The sections of parties. A party is written whole, never one value at a time
# (spec 0021 §7), so a field flag in one opens its whole party (#5.1).
PARTY_SECTIONS = ("LIT", "ADV", "ACC", "WIT")
# The party sections whose records are written one at a time, so a field flag
# opens only its record (``ACC[1]``). An advocate is only added or removed,
# never edited, so a field flag on one opens the whole ``ADV`` section.
RECORD_SECTIONS = ("LIT", "ACC", "WIT")


@dataclass(frozen=True)
class Field:
    """One field of a case shown to the officer, at one record index."""

    ref: str
    label: str
    section: str
    value: object = None
    # The case document the value was read from.
    document_id: object = None
    # What the filer declared instead of giving the value.
    declaration: str | None = None


# PRD field id -> (label, the evidence type it is read from and its key), in
# the form's order. A record's fields carry its number less one: cheque 1 and
# its return memo, matched by number, are ``CHQ-x[0]``; demand notice 1 is
# ``LDN-x[0]``, tied to no cheque (a notice may cover several, and the counts
# may differ). CHQ-4 (bank details same as the previous cheque) is not stored:
# the bank is copied onto each cheque.
_EVIDENCE_FIELDS = {
    "CHQ-1": ("Date on cheque", EvidenceType.CHEQUE, "cheque_date"),
    "CHQ-2": ("Amount", EvidenceType.CHEQUE, "amount"),
    "CHQ-3": ("Cheque number", EvidenceType.CHEQUE, "cheque_number"),
    "CHQ-5": ("IFSC code", EvidenceType.CHEQUE, "ifsc_code"),
    "CHQ-6": ("Bank name", EvidenceType.CHEQUE, "bank_name"),
    "CHQ-7": ("Bank branch", EvidenceType.CHEQUE, "bank_branch"),
    "CHQ-7a": ("Bank account number", EvidenceType.CHEQUE, "bank_account_number"),
    "CHQ-8": ("Date of presentation", EvidenceType.RETURN_MEMO, "presentation_date"),
    "CHQ-9": ("Date of return", EvidenceType.RETURN_MEMO, "return_date"),
    "CHQ-10": ("Return reason", EvidenceType.RETURN_MEMO, "return_reason"),
    "LDN-1": ("Nature of debt/liability", EvidenceType.LEGAL_DEMAND_NOTICE, "nature_of_debt"),
    "LDN-1a": (
        "Nature of debt/liability — other",
        EvidenceType.LEGAL_DEMAND_NOTICE,
        "nature_of_debt_other",
    ),
    "LDN-2": ("Dispatch of demand notice", EvidenceType.LEGAL_DEMAND_NOTICE, "dispatch_date"),
    "LDN-3": ("Mode of service", EvidenceType.LEGAL_DEMAND_NOTICE, "mode_of_service"),
    "LDN-4": ("Tracking number", EvidenceType.LEGAL_DEMAND_NOTICE, "tracking_number"),
    "LDN-5": ("Whether delivered?", EvidenceType.LEGAL_DEMAND_NOTICE, "is_delivered"),
    "LDN-6": ("Delivery of demand notice", EvidenceType.LEGAL_DEMAND_NOTICE, "delivery_date"),
    "LDN-7": ("Return of demand notice", EvidenceType.LEGAL_DEMAND_NOTICE, "return_date"),
    "LDN-8": ("Reason for non-delivery", EvidenceType.LEGAL_DEMAND_NOTICE, "non_delivery_reason"),
    "LDN-9": (
        "Has the accused replied to the demand notice?",
        EvidenceType.LEGAL_DEMAND_NOTICE,
        "accused_replied",
    ),
    "LDN-10": (
        "Has the Drawer made full or part payment due under the cheque?",
        EvidenceType.LEGAL_DEMAND_NOTICE,
        "payment_status",
    ),
    "LDN-11": (
        "How much payment has already been made?",
        EvidenceType.LEGAL_DEMAND_NOTICE,
        "part_payment_amount",
    ),
}
_MEMO_FIELDS = ("CHQ-8", "CHQ-9", "CHQ-10")
# Where the cheque bounce case is heard and whether another complaint is
# pending (PRD §11): field id -> (label, jurisdiction key). Each is shown when
# the case type says its key applies (``CaseTypeConfig.applies``).
_JURISDICTION_FIELDS = {
    "JUR-1": (
        "Did the Payee (Complainant) deposit the cheque in their bank account?",
        "cheque_deposited_by_payee",
    ),
    "JUR-2": ("IFSC Code (complainant's branch)", "payee_ifsc_code"),
    "JUR-3": ("Bank Name", "payee_bank_name"),
    "JUR-4": ("Bank Branch", "payee_bank_branch"),
    "JUR-5": ("Police Station of bank branch", "payee_bank_police_station"),
    "JUR-6a": ("Police Station of Drawer (Accused) bank branch", "drawer_bank_police_station"),
    "JUR-6b": (
        "Is there any other cheque dishonour complaint pending between the same parties?",
        "other_complaints_pending",
    ),
}
# The case's other correctable fields, each shown by its own rule in ``fields``.
_OTHER_LABELS = {
    "JUR-7": "Court",
    "JUR-8": "Case Number",
    "JUR-9": "Cause of action",
    "JUR-12": "Delay condonation prayer",
}
DELAY_FIELDS = ("JUR-11", "JUR-12")

# Each date and the dates that must follow it (VAL-01/02). LDN-6 applies to a
# delivered notice and LDN-7 to an undelivered one, never both.
DATE_CHAIN = {
    "CHQ-1": ("CHQ-8",),
    "CHQ-8": ("CHQ-9",),
    "CHQ-9": ("LDN-2",),
    "LDN-2": ("LDN-6", "LDN-7"),
    "LDN-6": ("JUR-9",),
    "LDN-7": ("JUR-9",),
    "JUR-9": ("JUR-10",),
    "JUR-10": ("JUR-11",),
}
# Worked out from other dates, never entered (PRD JUR-9…11: auto, uneditable).
# The filer cannot correct one, so it is marked only through the chain, by
# flagging the date it comes from (#3.3).
COMPUTED_FIELDS = ("JUR-9", "JUR-10", "JUR-11")
# A PRD field id may carry a letter (``LIT-18a``), then the record index.
_REF = re.compile(r"^(?P<id>[A-Z]{3}-\d+[a-z]?)(?:\[(?P<index>\d+)\])?$")


def split_ref(ref):
    """Return ``(field id, record index or None)`` for a field ref, or None if malformed."""
    match = _REF.match(ref)
    if match is None:
        return None
    index = match.group("index")
    return match.group("id"), None if index is None else int(index)


def flaggable(ref):
    """Whether the officer may flag field ``ref`` directly: not a computed date."""
    parts = split_ref(ref)
    return parts is not None and parts[0] not in COMPUTED_FIELDS


def detail(case):
    """Return the case-type detail row, created empty if missing."""
    model = get_config(case.case_type).get_detail_model()
    return model.objects.get_or_create(case=case)[0]


def _evidence_field_shown(config, field_id, info):
    """Whether an evidence item shows ``field_id``: the case type says its key applies to ``info``.

    The delivery date stays shown while the notice says neither delivered nor
    returned, so the officer can flag it as missing.
    """
    if field_id == "LDN-6":
        return info.get("is_delivered") is not False
    _label, evidence_type, key = _EVIDENCE_FIELDS[field_id]
    return config.applies(evidence_type, info, key)


def fields(case, today=None):
    """Return every field of the case that applies to it, by ref.

    Not every one can be flagged on its own: see ``flaggable``.
    """
    config = get_config(case.case_type)
    catalogue = {}
    records = defaultdict(dict)
    for item in CaseEvidence.objects.active().filter(case=case):
        records[item.ordinal][item.evidence_type] = item
    # Each record's fields in the form's order, whichever item a field is read from.
    for ordinal in sorted(records):
        record = records[ordinal]
        for field_id, (label, evidence_type, key) in _EVIDENCE_FIELDS.items():
            ref = f"{field_id}[{ordinal - 1}]"
            item = record.get(evidence_type)
            if item is None:
                # A cheque filed without its return memo keeps the memo's
                # fields, empty, so the officer can see them missing.
                if field_id in _MEMO_FIELDS and EvidenceType.CHEQUE in record:
                    catalogue[ref] = Field(ref, label, "CHQ")
                continue
            if _evidence_field_shown(config, field_id, item.evidence_info):
                value = item.evidence_info.get(key)
                catalogue[ref] = Field(ref, label, field_id[:3], value, item.case_document_id)
    row = detail(case)
    jurisdiction = getattr(row, "jurisdiction_limitation", {}) or {}
    for field_id, (label, key) in _JURISDICTION_FIELDS.items():
        if config.applies("jurisdiction_limitation", jurisdiction, key):
            catalogue[field_id] = Field(field_id, label, "JUR", jurisdiction.get(key))
    if config.applies("jurisdiction_limitation", jurisdiction, "other_complaints"):
        # Repeatable per pending complaint, and written as one list (JUR-7/8).
        complaints = jurisdiction.get("other_complaints") or []
        catalogue["JUR-7"] = Field(
            "JUR-7",
            _OTHER_LABELS["JUR-7"],
            "JUR",
            [complaint.get("court") for complaint in complaints],
        )
        catalogue["JUR-8"] = Field(
            "JUR-8",
            _OTHER_LABELS["JUR-8"],
            "JUR",
            [complaint.get("case_number") for complaint in complaints],
        )
    catalogue["JUR-9"] = Field(
        "JUR-9", _OTHER_LABELS["JUR-9"], "JUR", jurisdiction.get("cause_of_action_date")
    )
    filed_on = case.filed_at and timezone.localdate(case.filed_at).isoformat()
    catalogue["JUR-10"] = Field("JUR-10", "Filing date", "JUR", filed_on)
    if delay_applicable(case, today):
        catalogue["JUR-11"] = Field("JUR-11", "Delay", "JUR")
        # Shown only while delay applies (efiling JUR-12): a reason stored
        # when it does not is left over from earlier dates.
        catalogue["JUR-12"] = Field(
            "JUR-12", _OTHER_LABELS["JUR-12"], "JUR", jurisdiction.get("condonation_reason")
        )
    for field in _party_fields(case):
        catalogue[field.ref] = field
    prayer = getattr(row, "adr_other_prayer", {}) or {}
    for field_id, (label, key) in _PRAYER_FIELDS.items():
        catalogue[field_id] = Field(field_id, label, "PRY", prayer.get(key))
    catalogue[AFFIDAVIT_FIELD] = Field(AFFIDAVIT_FIELD, AFFIDAVIT_LABEL, "AFF", case.affidavit)
    return catalogue


def field_changes(case, moment):
    """Return what the filer's correction changed since ``moment``, in the form's order (``SCR-17``).

    Each is a field's ref, label and section with its value before and after,
    flagged or not: an answer changed also shows the values it cleared, which
    ``fields`` no longer lists. A party is written whole, so its fields are not
    compared.
    """
    labels = {
        **{field_id: row[0] for field_id, row in _EVIDENCE_FIELDS.items()},
        **{field_id: row[0] for field_id, row in _JURISDICTION_FIELDS.items()},
        **_OTHER_LABELS,
        **{field_id: row[0] for field_id, row in _PRAYER_FIELDS.items()},
        AFFIDAVIT_FIELD: AFFIDAVIT_LABEL,
    }
    sections, order = list(SECTIONS), list(labels)

    def position(change):
        field_id, index = split_ref(change.ref)
        return sections.index(_section_of(field_id)), index or 0, order.index(field_id)

    return [
        {
            "ref": change.ref,
            "label": labels[split_ref(change.ref)[0]],
            "section_id": _section_of(split_ref(change.ref)[0]),
            "before": change.old,
            "before_label": value_label(change.ref, change.old),
            "after": change.new,
            "after_label": value_label(change.ref, change.new),
        }
        for change in sorted(correction.changes_since(case, moment), key=position)
    ]


def _section_of(field_id):
    """Return the section of ``field_id``: its prefix, but for the affidavit's screen of its own."""
    return "AFF" if field_id == AFFIDAVIT_FIELD else field_id[:3]


# Parties, prayer and affidavit (#7.2). A party's ref carries its place among
# its role's parties: ``LIT-4[1]`` is complainant 2's name, ``ACC-2[0]``
# accused 1's. The values are the case's frozen copies (``*_at_filing``) and
# its contacts, as the complaint prints them (``DOC-01``).

_PRAYER_FIELDS = {
    "PRY-5": ("Settle through alternative dispute resolution?", "adr_preference"),
    "PRY-1": ("Other details", "other_details"),
    "PRY-2": ("Interim relief", "interim_relief"),
    "PRY-3": ("Final relief", "final_relief"),
}
AFFIDAVIT_FIELD, AFFIDAVIT_LABEL = "PRY-4", "Affidavit"
INDIVIDUAL, INSTITUTION = "INDIVIDUAL", "INSTITUTION"
_PARTY_TYPES = {INDIVIDUAL: "Individual", INSTITUTION: "Institution"}
# Each drop-down field's labels by code, as the complaint prints them (``DOC-05``).
_VALUE_LABELS = {
    "LIT-2": _PARTY_TYPES,
    "LIT-5a": dict(Gender.choices),
    "LIT-17": dict(EntityType.choices),
    "LIT-24a": dict(Gender.choices),
    "ACC-1": _PARTY_TYPES,
    "ACC-4": dict(EntityType.choices),
    "CHQ-10": dict(ReturnReason.choices),
    "LDN-1": dict(NatureOfDebt.choices),
    "LDN-3": dict(ModeOfService.choices),
    "LDN-8": dict(NonDeliveryReason.choices),
    "LDN-10": dict(PaymentStatus.choices),
    "PRY-5": dict(AdrPreference.choices),
}
# What the officer reads beside a field the filer left empty by declaration.
CONTACT_UNKNOWN = "The filer declared that they know neither a mobile number nor an email address."
NO_CIN_OR_PAN = "The filer declared that they are not giving a CIN or PAN."
MOBILE, EMAIL = ContactType.MOBILE_NUMBER, ContactType.EMAIL
ADDRESS = ContactType.ADDRESS
# The PRD's address composite (efiling §5). The police station is not part of
# it: it is a field of its own, per address, for an accused (ACC-13), an
# accused's representative (ACC-23) and a witness (WIT-8).
_ADDRESS_KEYS = ("line1", "city", "district", "state", "pincode")


def value_label(ref, value):
    """Return the label of drop-down field ``ref``'s ``value``, as the filer saw it.

    ``None`` for any other field or target, and for an empty or unknown value.
    """
    parts = split_ref(ref)
    if parts is None or not isinstance(value, str):
        return None
    return _VALUE_LABELS.get(parts[0], {}).get(value)


def party_name(participant):
    """Return the name a party goes by: an institution's own, not the person acting for it.

    An institution's row holds that person's name in ``name_at_filing``.
    """
    return participant.entity_name_at_filing or participant.name_at_filing


def _party_fields(case):
    """Return the fields of every active complainant, POA holder, advocate, accused and witness."""
    participants = load_contacts(
        CaseParticipant.objects.active()
        .filter(case=case)
        .select_related("person", "institution", "witness")
        .order_by(*PARTICIPANT_ORDERING)
    )
    proofs = {
        (row.case_participant_id, row.document_type): row.pk
        for row in CaseDocument.objects.active()
        .filter(case=case, case_participant__isnull=False)
        .order_by("created_at")
    }
    holders = {}
    for mandate in (
        PoaMandate.objects.active()
        .filter(case=case, poa_participant__is_active=True)
        .order_by(*POA_MANDATE_ORDERING)
    ):
        holders.setdefault(mandate.represented_participant_id, mandate.poa_participant_id)
    by_id = {participant.pk: participant for participant in participants}
    found = []
    for participant in participants:
        index = participant.ordinal - 1
        if participant.role == ParticipantRole.COMPLAINANT:
            holder = by_id.get(holders.get(participant.pk))
            rows = _complainant(participant, proofs) + _poa_holder(holder, proofs)
            found += _records("LIT", index, rows, _declarations(participant))
        elif participant.role == ParticipantRole.ACCUSED:
            found += _records("ACC", index, _accused(participant), _declarations(participant))
        elif participant.role == ParticipantRole.WITNESS:
            found += _records("WIT", index, _witness(participant))
    found += _advocate_fields(case, by_id, proofs)
    return found


def _records(section, index, rows, declarations=None):
    """Return ``rows`` as fields of record ``index``, each empty one with its declaration."""
    declarations = declarations or {}
    return [
        Field(
            f"{field_id}[{index}]",
            label,
            section,
            value,
            document_id,
            None if value else declarations.get(field_id),
        )
        for field_id, label, value, document_id in rows
    ]


def _declarations(participant):
    """Return what the filer declared instead of giving a value, by the PRD id of its field.

    An accused institution and the person responsible for it are declared
    separately (efiling #8).
    """
    institution = participant.institution
    if participant.role == ParticipantRole.COMPLAINANT:
        declared = institution is not None and institution.pan_cin_skip_declared
        return {"LIT-18a": NO_CIN_OR_PAN} if declared else {}
    own = ("ACC-6", "ACC-7") if institution is None else ("ACC-16", "ACC-17")
    found = {}
    if participant.contact_details_unknown_declared:
        found |= dict.fromkeys(own, CONTACT_UNKNOWN)
    if participant.institution_contact_details_unknown_declared:
        found |= dict.fromkeys(("ACC-6", "ACC-7"), CONTACT_UNKNOWN)
    return found


def _contact(rows, contact_type):
    """Return the primary value or address of ``contact_type`` in ``rows``, or None."""
    values = _contacts(rows, contact_type)
    return values[0] if values else None


def _address(row):
    """Return the address of the contact ``row`` as its parts, or None without one."""
    return {key: getattr(row.address, key) for key in _ADDRESS_KEYS} if row else None


def _contacts(rows, contact_type):
    """Return every value or address of ``contact_type`` in ``rows``, primary first."""
    return [
        _address(row) if row.address_id else row.value
        for row in rows
        if row.contact_type == contact_type
    ]


def _police_stations(rows):
    """Return the police station of each address in ``rows``, in the order ``_contacts`` lists them."""
    return [
        (row.address.police_station or None) if row.address_id else None
        for row in rows
        if row.contact_type == ADDRESS
    ]


def _disability(participant):
    return participant.person.disability_status if participant.person_id else None


def _complainant(participant, proofs):
    own, of_institution = contacts_of(participant)
    proof = proofs.get((participant.pk, DocumentType.IDENTITY_PROOF))
    institution = participant.institution
    rows = [
        ("LIT-1", "Party-in-person?", participant.is_party_in_person, None),
        ("LIT-2", "Complainant type", INSTITUTION if institution else INDIVIDUAL, None),
    ]
    if institution is None:
        rows += _individual(
            participant,
            own,
            proof,
            {
                "mobile": ("LIT-3", "Mobile number"),
                "email": ("LIT-6", "Email address"),
                "name": ("LIT-4", "Full name"),
                "age": ("LIT-5", "Age"),
                "gender": ("LIT-5a", "Gender"),
                "disability": ("LIT-5b", "Differently abled?"),
                "permanent": ("LIT-7", "Permanent address"),
                "same": ("LIT-8", "Is the current address the same as the permanent address?"),
                "current": ("LIT-9", "Current address"),
            },
        )
        poa_document = proofs.get((participant.pk, DocumentType.POA_DOCUMENT))
        rows.append(("LIT-10", "Power of attorney given?", participant.poa_given, poa_document))
    else:
        rows += [
            ("LIT-17", "Type of institution", institution.entity_type, None),
            ("LIT-18", "Institution name", participant.entity_name_at_filing, None),
            ("LIT-18a", "CIN or PAN", institution.cin or institution.pan, None),
            ("LIT-19", "Institution mobile number", _contact(of_institution, MOBILE), None),
            ("LIT-20", "Institution email address", _contact(of_institution, EMAIL), None),
            ("LIT-21", "Institution address", _contact(of_institution, ADDRESS), None),
        ]
        if participant.person_id:
            rows += [
                ("LIT-22", "Representative mobile number", _contact(own, MOBILE), None),
                ("LIT-23", "Representative full name", participant.name_at_filing, proof),
                ("LIT-24", "Representative age", participant.age_at_filing, proof),
                ("LIT-24a", "Representative gender", participant.gender_at_filing, None),
                ("LIT-24b", "Representative differently abled?", _disability(participant), None),
                ("LIT-25", "Representative email address", _contact(own, EMAIL), None),
                ("LIT-25a", "Representative designation", participant.designation_at_filing, None),
                ("LIT-26", "Representative address", _contact(own, ADDRESS), proof),
            ]
    if participant.is_party_in_person:
        affidavit = participant.party_in_person_affidavit
        rows.append(("LIT-27", "Party-in-person affidavit", affidavit, None))
    return rows


def _poa_holder(holder, proofs):
    """Return the fields of the POA holder acting for a complainant, on that complainant's record."""
    if holder is None:
        return []
    own, _of_institution = contacts_of(holder)
    return _individual(
        holder,
        own,
        proofs.get((holder.pk, DocumentType.IDENTITY_PROOF)),
        {
            "mobile": ("LIT-11", "POA holder mobile number"),
            "email": ("LIT-13a", "POA holder email address"),
            "name": ("LIT-12", "POA holder full name"),
            "age": ("LIT-13", "POA holder age"),
            "permanent": ("LIT-14", "POA holder permanent address"),
            "same": (
                "LIT-15",
                "Is the POA holder's current address the same as the permanent address?",
            ),
            "current": ("LIT-16", "POA holder current address"),
        },
    )


def _individual(participant, own, proof, ids):
    """Return an individual's fields, under the PRD ids of their role in ``ids``.

    The permanent address comes first, and the current one only when it
    differs (efiling #5, *Address order*).
    """
    permanent, current = permanent_and_current(own)
    values = {
        "mobile": (_contact(own, MOBILE), None),
        "name": (participant.name_at_filing, proof),
        "age": (participant.age_at_filing, proof),
        "gender": (participant.gender_at_filing, None),
        "disability": (_disability(participant), None),
        "email": (_contact(own, EMAIL), None),
        "permanent": (_address(permanent), proof),
        "same": (current is None, None),
        "current": (_address(current), proof),
    }
    rows = []
    for key, (value, document_id) in values.items():
        if key not in ids or (key == "current" and current is None):
            continue
        field_id, label = ids[key]
        rows.append((field_id, label, value, document_id))
    return rows


def _accused(participant):
    own, of_institution = contacts_of(participant)
    institution = participant.institution
    rows = [("ACC-1", "Accused type", INSTITUTION if institution else INDIVIDUAL, None)]
    if institution is None:
        rows += [
            ("ACC-2", "Full name", participant.name_at_filing, None),
            ("ACC-6", "Mobile number", _contacts(own, MOBILE), None),
            ("ACC-7", "Email address", _contacts(own, EMAIL), None),
            ("ACC-8", "Addresses", _contacts(own, ADDRESS), None),
            ("ACC-13", "Police stations", _police_stations(own), None),
        ]
    else:
        rows += [
            ("ACC-4", "Type of institution", institution.entity_type, None),
            ("ACC-5", "Institution name", participant.entity_name_at_filing, None),
            ("ACC-6", "Mobile number", _contacts(of_institution, MOBILE), None),
            ("ACC-7", "Email address", _contacts(of_institution, EMAIL), None),
            ("ACC-8", "Addresses", _contacts(of_institution, ADDRESS), None),
            ("ACC-13", "Police stations", _police_stations(of_institution), None),
        ]
        if participant.person_id:
            rows += [
                ("ACC-14", "Representative full name", participant.name_at_filing, None),
                ("ACC-15", "Representative designation", participant.designation_at_filing, None),
                ("ACC-16", "Representative mobile number", _contacts(own, MOBILE), None),
                ("ACC-17", "Representative email address", _contacts(own, EMAIL), None),
                ("ACC-18", "Representative addresses", _contacts(own, ADDRESS), None),
                ("ACC-23", "Representative police stations", _police_stations(own), None),
            ]
    rows.append(
        (
            "ACC-24",
            "Resides within jurisdiction?",
            participant.resides_within_jurisdiction,
            None,
        )
    )
    return rows


def _witness(participant):
    own, _of_institution = contacts_of(participant)
    witness = getattr(participant, "witness", None)
    return [
        ("WIT-1", "Full name", participant.name_at_filing, None),
        ("WIT-2", "Age", participant.age_at_filing, None),
        ("WIT-4", "Designation", participant.designation_at_filing, None),
        ("WIT-3", "What will the witness prove", witness and witness.what_will_witness_prove, None),
        ("WIT-5", "Mobile number", _contacts(own, MOBILE), None),
        ("WIT-6", "Email address", _contacts(own, EMAIL), None),
        ("WIT-7", "Addresses", _contacts(own, ADDRESS), None),
        ("WIT-8", "Police stations", _police_stations(own), None),
    ]


def _advocate_fields(case, participants, proofs):
    """Return each advocate's fields, numbered in the order of the parties they act for."""
    clients = {}
    for representation in (
        Representation.objects.active()
        .filter(case=case, case_participant__is_active=True)
        .select_related("advocate__user")
        .order_by(*REPRESENTATION_ORDERING)
    ):
        clients.setdefault(representation.advocate_id, (representation.advocate, []))
        clients[representation.advocate_id][1].append(representation.case_participant_id)
    found = []
    for index, (profile, client_ids) in enumerate(clients.values()):
        acting_for = [participants[pk] for pk in client_ids if pk in participants]
        # An institution is one party, however many of its rows the advocate acts for.
        names = list({p.institution_id or p.pk: party_name(p) for p in acting_for}.values())
        vakalatnama = next(
            (
                proofs[pk, DocumentType.VAKALATNAMA]
                for pk in client_ids
                if (pk, DocumentType.VAKALATNAMA) in proofs
            ),
            None,
        )
        rows = [
            ("ADV-4", "Full name", profile.name or profile.user.name, vakalatnama),
            ("ADV-3", "Bar registration", profile.bar_registration_id, vakalatnama),
            ("ADV-2", "Advocate for", names, vakalatnama),
        ]
        found += _records("ADV", index, rows)
    return found


def downstream(case, ref, catalogue):
    """Return the refs that follow ``ref`` in the date chain and apply to the case.

    A cheque's dates follow their own cheque, and a notice's their own notice:
    ``CHQ-8[1]`` leads to ``CHQ-9[1]``. A cheque's return leads to every demand
    notice, as a notice is tied to no cheque and is measured from all their
    returns (efiling ``LDN-2``). The jurisdiction dates are the case's.
    A date the case does not have is passed through, not a dead end, so the
    dates after it are still marked.
    """
    parts = split_ref(ref)
    if parts is None:
        return []
    # Without a notice the chain still passes through to the case's own dates.
    notices = [
        split_ref(field.ref)[1] for field in catalogue.values() if field.ref.startswith("LDN-2[")
    ] or [None]
    found, seen, queue = [], {parts}, [parts]
    while queue:
        field_id, index = queue.pop(0)
        for child in DATE_CHAIN.get(field_id, ()):
            if child.startswith("JUR"):
                indexes = [None]
            elif child == "LDN-2":
                indexes = notices
            else:
                indexes = [index]
            for child_index in indexes:
                if (child, child_index) in seen:
                    continue
                seen.add((child, child_index))
                queue.append((child, child_index))
                child_ref = child if child_index is None else f"{child}[{child_index}]"
                if child_ref in catalogue:
                    found.append(child_ref)
    return found


# Whether the filing month after the cause of action has passed, against today
# (``REF-04``): the rule cases bills the condonation fee by.
delay_applicable = fees.delay_condonation_applies


# When a demand notice was served: its delivery date, or its return date when
# it was not delivered (efiling JUR-9).
service_date = case_types.service_date


# Whether a demand notice was dispatched more than 30 days after the return of
# every cheque returned on or before it (efiling LDN-2).
notice_late = case_types.notice_late


def delay_prayer_present(case):
    """Whether the filing prays for condonation of delay: it gives a reason (``JUR-12``)."""
    jurisdiction = getattr(detail(case), "jurisdiction_limitation", {}) or {}
    return bool(jurisdiction.get("condonation_reason"))


def delay_alert(case, today=None):
    """Whether delay applies and no condonation is prayed for (#3.4)."""
    return delay_applicable(case, today) and not delay_prayer_present(case)


def add_months(day, months):
    """Return ``day`` moved by ``months``, clamped to the end of a shorter month."""
    index = day.month - 1 + months
    year, month = day.year + index // 12, index % 12 + 1
    return day.replace(
        year=year, month=month, day=min(day.day, calendar.monthrange(year, month)[1])
    )


# Correction scope (#5.1): cases stores it and checks every write against it

open_for_correction = correction.open_for_correction
close_correction = correction.close_correction
correction_scope = correction.get_scope


def open_refs(case, scope):
    """Return the field refs ``scope`` lets the filer edit (#7.6): none of ``COMPUTED_FIELDS``."""
    return correction.open_refs(case, scope).difference(COMPUTED_FIELDS)
