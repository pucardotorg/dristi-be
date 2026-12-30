"""Stand-ins for the ``apps.cases`` selectors scrutiny reads (spec 0024 #1.1).

``get_case_summaries``, ``get_filing_view``, ``get_bundle``,
``get_registration_summary``, ``paper_upload_reason``, ``plugin.checklist`` and
``plugin.check_facts``
are not exposed by ``apps.cases`` yet. These build the same shapes from the
case's rows, so the read models of #7 work now; each is replaced by the
cases function of the same name when it lands. Writes stay in ``ports``.
"""

import datetime
from collections import defaultdict

from django.db.models import Prefetch
from django.utils import timezone

from apps.cases.models import (
    PARTICIPANT_ORDERING,
    Case,
    CaseDocument,
    CaseEvidence,
    CaseParticipant,
    ComplaintSigningPackage,
    ParticipantRole,
    Representation,
    SigningPackageStatus,
)
from apps.cases.services.case_types import (
    DocumentType,
    EvidenceType,
    ModeOfService,
    NonDeliveryReason,
    ReturnReason,
)

from . import ports

# Party lists: complainants, then accused.
PARTY_ROLES = (ParticipantRole.COMPLAINANT, ParticipantRole.ACCUSED)
# A cheque is valid for three months from its date (RBI; SCR-08a).
CHEQUE_VALIDITY_MONTHS = 3
# The proofs filed for a demand notice, each linked to it (efiling DCM-4, DCM-5).
NOTICE_PROOFS = (DocumentType.PROOF_OF_DISPATCH, DocumentType.PROOF_OF_DELIVERY_OF_DEMAND_NOTICE)
# The return memo facts the rule needs to check a cheque's dishonour, and what
# the officer is told is missing when a cheque has none.
DISHONOUR_FACTS = {
    "presented_on": "date of presentation",
    "returned_on": "date of return",
    "return_reason": "return reason",
}

CHECKLIST = (
    "Names match across cheque, ID and notice",
    "Cheque details match the instrument",
    "Notice within 30 days of return memo",
    "Filing within limitation or condonation prayed",
    "Jurisdiction consistent with addresses",
    "Signatures on complaint and affidavit",
    "All documents legible and the right ones",
)

# What a numbered record of each section is called on the detail screen.
RECORD_TITLES = {
    "LIT": "Complainant",
    "ADV": "Advocate",
    "ACC": "Accused",
    "WIT": "Witness",
    "CHQ": "Cheque",
    "LDN": "Notice",
}


def _local_date(moment):
    return timezone.localdate(moment) if moment else None


def _party_list(participants):
    """Return the complainants and the accused, in filing order (efiling ``SYN-1/2``).

    An institution is one party however many rows it has. Each row holds a
    person acting for it (``name_at_filing``), so it is named by its own name;
    an accused institution's persons are its persons responsible (``SYN-2a``).
    """
    sides = {role: [] for role in PARTY_ROLES}
    institutions = {}
    for participant in participants:
        if participant.role not in sides:
            continue
        if participant.institution_id is None:
            party = _party(participant, ports.INDIVIDUAL, participant.name_at_filing)
            sides[participant.role].append(party)
            continue
        key = (participant.role, participant.institution_id)
        if key not in institutions:
            name = ports.party_name(participant)
            institutions[key] = _party(participant, ports.INSTITUTION, name)
            sides[participant.role].append(institutions[key])
        if participant.person_id and participant.role == ParticipantRole.ACCUSED:
            institutions[key]["persons_responsible"].append(
                {
                    "name": participant.name_at_filing,
                    "designation": participant.designation_at_filing,
                }
            )
    return {
        "complainants": sides[ParticipantRole.COMPLAINANT],
        "accused": sides[ParticipantRole.ACCUSED],
    }


def _party(participant, kind, name):
    """Return a party; an accused one has a list of its persons responsible, empty for a person."""
    party = {"type": kind, "name": name}
    if participant.role == ParticipantRole.ACCUSED:
        party["persons_responsible"] = []
    return party


def _parties(participants):
    """Return ``"A v. B"``: the first party of each side, "and others" when there are more."""
    sides = _party_list(participants)

    def side(parties):
        if not parties:
            return ""
        name = parties[0]["name"]
        return f"{name} and others" if len(parties) > 1 else name

    return f"{side(sides['complainants'])} v. {side(sides['accused'])}"


def _advocate_name(representation):
    profile = representation.advocate
    return f"Adv. {profile.name or profile.user.name}"


def get_case_summaries(case_ids):
    """Return list-row facts for each case, by id, in a fixed number of queries."""
    cases = Case.objects.filter(pk__in=list(case_ids)).prefetch_related(
        Prefetch(
            "participants",
            queryset=CaseParticipant.objects.active()
            .filter(role__in=PARTY_ROLES)
            .order_by(*PARTICIPANT_ORDERING),
            to_attr="party_rows",
        ),
        Prefetch(
            "representations",
            queryset=Representation.objects.active()
            .filter(case_participant__role=ParticipantRole.COMPLAINANT)
            .select_related("advocate__user")
            .order_by("from_date"),
            to_attr="advocate_rows",
        ),
    )
    summaries = {}
    for case in cases:
        advocates = list(dict.fromkeys(_advocate_name(row) for row in case.advocate_rows))
        summaries[case.pk] = {
            "id": case.pk,
            "filing_number": case.filing_number,
            "case_number": case.case_number,
            "parties": _parties(case.party_rows),
            "case_type": {"key": case.case_type, "label": case.get_case_type_display()},
            "advocates": advocates,
            "advocate": advocates[0] if advocates else None,
            "submitted_at": _local_date(case.filed_at),
            "status": case.status,
        }
    return summaries


def get_case_summary(case):
    """Return the list-row facts of one case."""
    return get_case_summaries([case.pk])[case.pk]


def get_filing_view(case, catalogue):
    """Return the filed values by section and record, each with the document it was read from."""
    groups = defaultdict(dict)
    for field in catalogue.values():
        _field_id, index = ports.split_ref(field.ref)
        if index is None:
            title = ports.SECTIONS[field.section]
        else:
            title = f"{RECORD_TITLES.get(field.section, field.section)} {index + 1}"
        groups[field.section].setdefault(title, []).append(
            {
                "ref": field.ref,
                "label": field.label,
                "value": field.value,
                "value_label": ports.value_label(field.ref, field.value),
                "declaration": field.declaration,
                "source_document_id": field.document_id,
                "flaggable": ports.flaggable(field.ref),
            }
        )
    return [
        {
            "id": section,
            "title": title,
            "groups": [
                {"title": group, "fields": fields} for group, fields in groups[section].items()
            ],
        }
        for section, title in ports.SECTIONS.items()
        if section in groups
    ]


def get_bundle(case):
    """Return the numbered case bundle: generated documents first, then uploads.

    A generated document has no ``document_id``: it is a page of the signed
    complaint (``ports.generated_documents``), never flagged itself (``DOC-01``).
    """
    generated = [
        {
            "kind": "GENERATED",
            "name": name,
            "document_id": None,
            "page": page,
            "poor_scan": False,
        }
        for name, page in ports.generated_documents(case)
    ]
    documents = CaseDocument.objects.active().filter(case=case).order_by("created_at")
    uploads = [
        {
            "kind": "SCAN",
            "name": document.get_document_type_display(),
            "document_id": document.pk,
            "page": None,
            "poor_scan": bool(document.additional_details.get("poor_scan")),
        }
        for document in documents
    ]
    return [{"no": number, **item} for number, item in enumerate(generated + uploads, start=1)]


def paper_upload_reason(case):
    """Return why the case was signed on paper and when, or None if it was signed digitally.

    Read from the last completed signing, so a case signed digitally after a
    correction no longer shows an earlier paper upload (``SCR-15``, ``SIG-10``).
    """
    package = (
        ComplaintSigningPackage.objects.filter(case=case, status=SigningPackageStatus.COMPLETE)
        .order_by("-signing_round")
        .first()
    )
    if package is None or package.physical_uploaded_at is None:
        return None
    return {
        "reason": package.physical_reason,
        "reason_note": package.physical_reason_note,
        "given_at": package.physical_uploaded_at,
    }


def checklist(case):
    """Return the *What to check* items; display only."""
    return list(CHECKLIST)


def _evidence(case):
    """Return the case's cheques and its demand notices, each in number order.

    A cheque is ``(ordinal, record)``, the record holding the infos of the
    cheque and of its return memo, the memo of the same number. A notice is its
    ``CaseEvidence`` row, tied to no cheque: one notice may cover several
    cheques, and the counts may differ.
    """
    cheques, notices = defaultdict(dict), []
    for item in CaseEvidence.objects.active().filter(case=case).order_by("ordinal"):
        if item.evidence_type == EvidenceType.LEGAL_DEMAND_NOTICE:
            notices.append(item)
        else:
            cheques[item.ordinal][item.evidence_type] = item.evidence_info
    return sorted(cheques.items()), notices


def _date(value):
    return datetime.date.fromisoformat(value) if value else None


def _cheque_valid_until(cheque_date):
    return ports.add_months(cheque_date, CHEQUE_VALIDITY_MONTHS) - datetime.timedelta(days=1)


def _cheque_facts(records):
    """Return each cheque's facts, leaving out the ones the filing does not have.

    ``index`` is the cheque's number less one, as its field refs count it
    (``CHQ-9[0]``), so they still match when a removed cheque left a gap.
    """
    cheques = []
    for ordinal, record in records:
        cheque = record.get(EvidenceType.CHEQUE, {})
        memo = record.get(EvidenceType.RETURN_MEMO, {})
        cheque_date = _date(cheque.get("cheque_date"))
        facts = {
            "index": ordinal - 1,
            "cheque_date": cheque.get("cheque_date"),
            "presented_on": memo.get("presentation_date"),
            "valid_until": cheque_date and _cheque_valid_until(cheque_date).isoformat(),
            "returned_on": memo.get("return_date"),
            "amount": cheque.get("amount"),
            "return_reason": memo.get("return_reason"),
        }
        cheques.append({key: value for key, value in facts.items() if value is not None})
    return cheques


def _missing_dishonour(cheque):
    return [label for key, label in DISHONOUR_FACTS.items() if key not in cheque]


def check_facts(case, today):
    """Return the ``CHECKS`` rule input (#2.4): legal facts computed here, never by the rule.

    A cheque without its dishonour details cannot be checked, so it is left
    out; ``missing_facts_alerts`` tells the officer instead of the whole check
    failing on the contract. Each demand notice is checked on its own, as it is
    tied to no cheque.
    """
    records, notices = _evidence(case)
    cheques = [cheque for cheque in _cheque_facts(records) if not _missing_dishonour(cheque)]
    returns = _return_dates(records)
    proofs = _notice_proofs(case)
    complainant = (
        CaseParticipant.objects.active()
        .filter(case=case, role=ParticipantRole.COMPLAINANT)
        .select_related("institution")
        .order_by("ordinal")
        .first()
    )
    institution = complainant.institution if complainant else None
    jurisdiction = getattr(ports.detail(case), "jurisdiction_limitation", {}) or {}
    return {
        "case_type": case.case_type,
        "today": today.isoformat(),
        "cheques": cheques,
        "notices": [_notice_facts(notice, returns, proofs[notice.pk]) for notice in notices],
        "cause_of_action_on": jurisdiction.get("cause_of_action_date"),
        "filed_on": (_local_date(case.filed_at) or today).isoformat(),
        "delay_applicable": ports.delay_applicable(case, today),
        "delay_prayer_present": ports.delay_prayer_present(case),
        "complainant_is_institution": institution is not None,
        "complainant_cin_or_pan_present": bool(
            institution and (institution.cin or institution.pan)
        ),
    }


def _return_dates(records):
    """Return each cheque's date of return, ``None`` where it has none."""
    return [
        _date(record.get(EvidenceType.RETURN_MEMO, {}).get("return_date")) for _, record in records
    ]


def _notice_proofs(case):
    """Return the types of the proofs linked to each demand notice, by its id."""
    proofs = defaultdict(set)
    linked = CaseDocument.objects.active().filter(
        case=case, document_type__in=NOTICE_PROOFS, case_evidence__isnull=False
    )
    for notice_id, document_type in linked.values_list("case_evidence_id", "document_type"):
        proofs[notice_id].add(document_type)
    return proofs


def _notice_facts(notice, returns, proofs):
    """Return a demand notice's facts: its dates, whether it was sent late, and its own proofs.

    ``index`` is its number less one, as its field refs count it (``LDN-2[0]``).
    Late is the case type's rule (efiling ``LDN-2``), measured from the cheques'
    ``returns``; ``None`` when it cannot be told.
    """
    info = notice.evidence_info
    served = ports.service_date(info)
    return {
        "index": notice.ordinal - 1,
        "dispatched_on": info.get("dispatch_date"),
        "served_on": served and served.isoformat(),
        "delivered": bool(info.get("is_delivered")),
        "late": ports.notice_late(_date(info.get("dispatch_date")), returns),
        "postal_receipt_uploaded": DocumentType.PROOF_OF_DISPATCH in proofs,
        "delivery_proof_uploaded": DocumentType.PROOF_OF_DELIVERY_OF_DEMAND_NOTICE in proofs,
    }


def missing_facts_alerts(case):
    """Return a ``DISHONOUR_DETAILS_MISSING`` alert for each cheque the checks had to skip.

    Raised here rather than by the rule, which never sees such a cheque. It
    sits under the cheque's presentation date, return date and return reason,
    shown empty (#2.4, #3.2). Only cheques count: a demand notice is no cheque's.
    """
    alerts = []
    records, _notices = _evidence(case)
    for cheque in _cheque_facts(records):
        missing = _missing_dishonour(cheque)
        if not missing:
            continue
        index = cheque["index"]
        listed = " and ".join(
            [", ".join(missing[:-1]), missing[-1]] if len(missing) > 1 else missing
        )
        alerts.append(
            {
                "code": "DISHONOUR_DETAILS_MISSING",
                "severity": "WARNING",
                "field_refs": [f"CHQ-8[{index}]", f"CHQ-9[{index}]", f"CHQ-10[{index}]"],
                "message": f"Cheque {index + 1} is missing its {listed}; "
                "the checks on its dishonour were skipped.",
            }
        )
    return alerts


def get_registration_summary(case):
    """Return the *Register case* summary: parties, cheques, dishonour, notices, cause, prayer.

    The synopsis's values (efiling §15), a drop-down's label next to its code.
    The demand notices are listed on their own, each once (``SYN-14…21``): a
    notice is tied to no cheque.
    """
    records, notices = _evidence(case)
    detail = ports.detail(case)
    jurisdiction = getattr(detail, "jurisdiction_limitation", {}) or {}
    prayer = getattr(detail, "adr_other_prayer", {}) or {}
    participants = (
        CaseParticipant.objects.active()
        .filter(case=case, role__in=PARTY_ROLES)
        .order_by(*PARTICIPANT_ORDERING)
    )
    cheques = [
        record[EvidenceType.CHEQUE] for _, record in records if EvidenceType.CHEQUE in record
    ]
    return {
        "parties": _party_list(participants),
        "cheques": [_cheque_summary(record) for _, record in records],
        "demand_notices": [_notice_summary(notice.evidence_info) for notice in notices],
        "cause_of_action": {
            "arose_on": jurisdiction.get("cause_of_action_date"),
            "jurisdiction": _jurisdiction_basis(jurisdiction, cheques[0] if cheques else {}),
            "other_complaints_pending": jurisdiction.get("other_complaints_pending"),
            "other_complaints": _other_complaints(jurisdiction),
        },
        "prayer": {
            "final_relief": prayer.get("final_relief"),
            "interim_relief": prayer.get("interim_relief"),
        },
    }


def _choice_label(choices, code):
    """Return a drop-down value as the filer saw it, ``None`` when unanswered."""
    return dict(choices.choices).get(code, code)


def _cheque_summary(record):
    """Return a cheque as drawn and its dishonour."""
    cheque = record.get(EvidenceType.CHEQUE, {})
    memo = record.get(EvidenceType.RETURN_MEMO, {})
    return {
        "cheque_date": cheque.get("cheque_date"),
        "amount": cheque.get("amount"),
        "number": cheque.get("cheque_number"),
        "drawn_on": {
            "bank": cheque.get("bank_name"),
            "branch": cheque.get("bank_branch"),
            "account_number": cheque.get("bank_account_number"),
        },
        "dishonour": {
            "presented_on": memo.get("presentation_date"),
            "returned_on": memo.get("return_date"),
            "return_reason": memo.get("return_reason"),
            "return_reason_label": _choice_label(ReturnReason, memo.get("return_reason")),
        },
    }


def _notice_summary(notice):
    """Return when and how a demand notice was sent, and what became of it.

    The delivery date and the reply apply only to a delivered notice, the
    return date and reason only to one that was not (efiling ``LDN-5``): ones
    stored before the filer answered otherwise are not shown.
    """
    delivered = notice.get("is_delivered") is True
    undelivered = notice.get("is_delivered") is False
    reason = notice.get("non_delivery_reason") if undelivered else None
    return {
        "dispatched_on": notice.get("dispatch_date"),
        "mode": notice.get("mode_of_service"),
        "mode_label": _choice_label(ModeOfService, notice.get("mode_of_service")),
        "tracking_number": notice.get("tracking_number"),
        "delivered": notice.get("is_delivered"),
        "delivered_on": notice.get("delivery_date") if delivered else None,
        "replied": notice.get("accused_replied") if delivered else None,
        "returned_on": notice.get("return_date") if undelivered else None,
        "non_delivery_reason": reason,
        "non_delivery_reason_label": _choice_label(NonDeliveryReason, reason),
    }


def _other_complaints(jurisdiction):
    """Return the court and case number of each other complaint pending (efiling ``JUR-7/8``).

    Empty when the filer answered that none is pending, even if a list is stored.
    """
    if not jurisdiction.get("other_complaints_pending"):
        return []
    return [
        {"court": complaint.get("court"), "case_number": complaint.get("case_number")}
        for complaint in jurisdiction.get("other_complaints") or []
    ]


def _jurisdiction_basis(jurisdiction, first_cheque):
    """Return the s.142(2) branch, whose branch it is, and its police station.

    The complainant's branch when the payee deposited the cheque, otherwise the
    branch the first cheque is drawn on, since the drawer's police station is
    asked once for the case (efiling ``JUR-1``, ``SYN-23``). A value stored for
    the other basis no longer applies, so it is not shown.
    """
    deposited = jurisdiction.get("cheque_deposited_by_payee")
    if deposited is True:
        return {
            "branch_of": ParticipantRole.COMPLAINANT,
            "bank_branch": jurisdiction.get("payee_bank_branch"),
            "police_station": jurisdiction.get("payee_bank_police_station"),
        }
    if deposited is False:
        return {
            "branch_of": ParticipantRole.ACCUSED,
            "bank_branch": first_cheque.get("bank_branch"),
            "police_station": jurisdiction.get("drawer_bank_police_station"),
        }
    return {"branch_of": None, "bank_branch": None, "police_station": None}


def get_registration_timeline(case, scrutiny_entered_on, cleared_on, today):
    """Return the *Register case* timeline, one line per step.

    A cheque's steps come once per cheque, with its place in the summary's
    cheques as ``cheque_index``; a demand notice's once per notice, with its
    place in the summary's notices as ``notice_index``, as a notice is tied to
    no cheque. The statutory qualifier under a step takes ``warning`` only when
    the step is outside its window (``SCR-08a``, ``LDN-2``); no warning stops
    an action.
    """
    lines = []
    jurisdiction = getattr(ports.detail(case), "jurisdiction_limitation", {}) or {}
    records, notices = _evidence(case)
    for index, (_ordinal, record) in enumerate(records):
        cheque = record.get(EvidenceType.CHEQUE, {})
        memo = record.get(EvidenceType.RETURN_MEMO, {})
        dated, presented = _date(cheque.get("cheque_date")), _date(memo.get("presentation_date"))
        late_presentation = bool(dated and presented and presented > _cheque_valid_until(dated))
        lines += [
            _line("CHEQUE_DATED", dated, index),
            _line(
                "PRESENTED",
                presented,
                index,
                _qualifier(
                    dated and presented,
                    late_presentation,
                    "within 3 months of the cheque date",
                    "beyond 3 months of the cheque date",
                ),
                late_presentation,
            ),
            _line("RETURNED", _date(memo.get("return_date")), index),
        ]
    returns = _return_dates(records)
    for index, notice in enumerate(notices):
        info = notice.evidence_info
        sent = _date(info.get("dispatch_date"))
        late = ports.notice_late(sent, returns)
        lines += [
            _line(
                "NOTICE_SENT",
                sent,
                qualifier=_qualifier(
                    late is not None,
                    late,
                    "within 30 days of the return",
                    "beyond 30 days of the return",
                ),
                warning=bool(late),
                notice_index=index,
            ),
            _line("NOTICE_SERVED", ports.service_date(info), notice_index=index),
        ]
    filed, cause = _local_date(case.filed_at), _date(jurisdiction.get("cause_of_action_date"))
    delayed = ports.delay_applicable(case, filed) if filed else False
    lines += [
        _line("CAUSE_OF_ACTION", cause),
        _line(
            "COMPLAINT_FILED",
            filed,
            None,
            _qualifier(
                filed and cause,
                delayed,
                "within 1 month of the cause of action",
                "beyond 1 month of the cause of action",
            ),
            delayed,
        ),
        _line("SCRUTINY", scrutiny_entered_on),
        _line(
            "WAITING",
            cleared_on,
            None,
            cleared_on and f"{(today - cleared_on).days} days since scrutiny cleared it",
        ),
    ]
    return lines


def _qualifier(measurable, late, within, beyond):
    """Return the statutory qualifier, or None when either date it compares is missing."""
    if not measurable:
        return None
    return beyond if late else within


def _line(step, on, cheque_index=None, qualifier=None, warning=False, notice_index=None):
    return {
        "step": step,
        "date": on,
        "cheque_index": cheque_index,
        "notice_index": notice_index,
        "qualifier": qualifier,
        "warning": warning,
    }
