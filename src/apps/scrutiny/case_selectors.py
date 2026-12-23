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
from apps.cases.services.case_types import DocumentType, EvidenceType

from . import ports

# Party lists: complainants, then accused.
PARTY_ROLES = (ParticipantRole.COMPLAINANT, ParticipantRole.ACCUSED)
# A cheque is valid for three months from its date (RBI; SCR-08a).
CHEQUE_VALIDITY_MONTHS = 3
NOTICE_WINDOW_DAYS = 30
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


def _parties(participants):
    """Return ``"A v. B"``: the first party of each side, "and others" when there are more."""
    names = defaultdict(list)
    for participant in participants:
        names[participant.role].append(participant.name_at_filing)

    def side(role):
        listed = names[role]
        if not listed:
            return ""
        return f"{listed[0]} and others" if len(listed) > 1 else listed[0]

    return f"{side(ParticipantRole.COMPLAINANT)} v. {side(ParticipantRole.ACCUSED)}"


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
    records = defaultdict(dict)
    for item in CaseEvidence.objects.active().filter(case=case).select_related("case_document"):
        records[item.ordinal][item.evidence_type] = item.evidence_info
    return [records[ordinal] for ordinal in sorted(records)]


def _date(value):
    return datetime.date.fromisoformat(value) if value else None


def _cheque_valid_until(cheque_date):
    return ports.add_months(cheque_date, CHEQUE_VALIDITY_MONTHS) - datetime.timedelta(days=1)


def _cheque_facts(records):
    """Return each cheque's facts, leaving out the ones the filing does not have."""
    cheques = []
    for index, record in enumerate(records):
        cheque = record.get(EvidenceType.CHEQUE, {})
        memo = record.get(EvidenceType.RETURN_MEMO, {})
        cheque_date = _date(cheque.get("cheque_date"))
        facts = {
            "index": index,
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
    failing on the contract.
    """
    records = _evidence(case)
    cheques = [cheque for cheque in _cheque_facts(records) if not _missing_dishonour(cheque)]
    notice = records[0].get(EvidenceType.LEGAL_DEMAND_NOTICE, {}) if records else {}
    uploaded = set(
        CaseDocument.objects.active().filter(case=case).values_list("document_type", flat=True)
    )
    complainant = (
        CaseParticipant.objects.active()
        .filter(case=case, role=ParticipantRole.COMPLAINANT)
        .select_related("institution")
        .order_by("ordinal")
        .first()
    )
    institution = complainant.institution if complainant else None
    jurisdiction = getattr(ports.detail(case), "jurisdiction_limitation", {}) or {}
    served = ports.service_date(notice)
    return {
        "case_type": case.case_type,
        "today": today.isoformat(),
        "cheques": cheques,
        "notice": {
            "dispatched_on": notice.get("dispatch_date"),
            "served_on": served and served.isoformat(),
            "delivered": bool(notice.get("is_delivered")),
            "postal_receipt_uploaded": DocumentType.PROOF_OF_DISPATCH in uploaded,
            "delivery_proof_uploaded": DocumentType.PROOF_OF_DELIVERY_OF_DEMAND_NOTICE in uploaded,
        },
        "cause_of_action_on": jurisdiction.get("cause_of_action_date"),
        "filed_on": (_local_date(case.filed_at) or today).isoformat(),
        "delay_applicable": ports.delay_applicable(case, today),
        "delay_prayer_present": ports.delay_prayer_present(case),
        "complainant_is_institution": institution is not None,
        "complainant_cin_or_pan_present": bool(
            institution and (institution.cin or institution.pan)
        ),
    }


def missing_facts_alerts(case):
    """Return a ``DISHONOUR_DETAILS_MISSING`` alert for each cheque the checks had to skip.

    Raised here rather than by the rule, which never sees such a cheque. It
    sits under the cheque's presentation date, return date and return reason,
    shown empty (#2.4, #3.2).
    """
    alerts = []
    for cheque in _cheque_facts(_evidence(case)):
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
    """Return the *Register case* summary: parties, cheques, dishonour, notice, cause, prayer."""
    records = _evidence(case)
    detail = ports.detail(case)
    jurisdiction = getattr(detail, "jurisdiction_limitation", {}) or {}
    prayer = getattr(detail, "adr_other_prayer", {}) or {}
    return {
        "parties": get_case_summary(case)["parties"],
        "cheques": [
            {
                "amount": record.get(EvidenceType.CHEQUE, {}).get("amount"),
                "number": record.get(EvidenceType.CHEQUE, {}).get("cheque_number"),
                "drawn_on": {
                    "bank": record.get(EvidenceType.CHEQUE, {}).get("bank_name"),
                    "branch": record.get(EvidenceType.CHEQUE, {}).get("bank_branch"),
                },
                "dishonour": {
                    "presented_on": record.get(EvidenceType.RETURN_MEMO, {}).get(
                        "presentation_date"
                    ),
                    "return_reason": record.get(EvidenceType.RETURN_MEMO, {}).get("return_reason"),
                },
                "demand_notice": {
                    "mode": record.get(EvidenceType.LEGAL_DEMAND_NOTICE, {}).get("mode_of_service"),
                    "tracking_number": record.get(EvidenceType.LEGAL_DEMAND_NOTICE, {}).get(
                        "tracking_number"
                    ),
                    "replied": record.get(EvidenceType.LEGAL_DEMAND_NOTICE, {}).get(
                        "accused_replied"
                    ),
                },
            }
            for record in records
        ],
        "cause_of_action": {
            "jurisdiction": _jurisdiction_basis(jurisdiction),
            "other_complaints_pending": jurisdiction.get("other_complaints_pending"),
        },
        "prayer": {
            "final_relief": prayer.get("final_relief"),
            "interim_relief": prayer.get("interim_relief"),
        },
    }


def _jurisdiction_basis(jurisdiction):
    """Return the branch and police station that ground jurisdiction under s.142(2).

    The payee's branch when the payee deposited the cheque, otherwise the
    drawer's bank's police station (efiling ``JUR-1``). A value stored for the
    other basis no longer applies, so it is not shown.
    """
    if jurisdiction.get("cheque_deposited_by_payee"):
        return {
            "bank_branch": jurisdiction.get("payee_bank_branch"),
            "police_station": jurisdiction.get("payee_bank_police_station"),
        }
    return {"bank_branch": None, "police_station": jurisdiction.get("drawer_bank_police_station")}


def get_registration_timeline(case, scrutiny_entered_on, cleared_on, today):
    """Return the *Register case* timeline, one line per step and per cheque.

    The statutory qualifier under a step takes ``warning`` only when the step
    is outside its window (``SCR-08a``); no warning stops an action.
    """
    lines = []
    jurisdiction = getattr(ports.detail(case), "jurisdiction_limitation", {}) or {}
    for index, record in enumerate(_evidence(case)):
        cheque = record.get(EvidenceType.CHEQUE, {})
        memo = record.get(EvidenceType.RETURN_MEMO, {})
        notice = record.get(EvidenceType.LEGAL_DEMAND_NOTICE, {})
        dated, presented = _date(cheque.get("cheque_date")), _date(memo.get("presentation_date"))
        returned, sent = _date(memo.get("return_date")), _date(notice.get("dispatch_date"))
        late_presentation = bool(dated and presented and presented > _cheque_valid_until(dated))
        late_notice = bool(
            returned and sent and sent > returned + datetime.timedelta(days=NOTICE_WINDOW_DAYS)
        )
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
            _line("RETURNED", returned, index),
            _line(
                "NOTICE_SENT",
                sent,
                index,
                _qualifier(
                    returned and sent,
                    late_notice,
                    "within 30 days of the return",
                    "beyond 30 days of the return",
                ),
                late_notice,
            ),
            _line("NOTICE_SERVED", ports.service_date(notice), index),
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


def _line(step, on, cheque_index=None, qualifier=None, warning=False):
    return {
        "step": step,
        "date": on,
        "cheque_index": cheque_index,
        "qualifier": qualifier,
        "warning": warning,
    }
