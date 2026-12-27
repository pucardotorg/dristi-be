"""Rounds, flags, decisions and responses through the services (spec 0024 #3–#6, #10)."""

import datetime
import uuid

import pytest
from django.utils import timezone
from rest_framework.exceptions import NotFound, ValidationError

from apps.api.errors import BusinessError
from apps.cases.models import (
    Case,
    CaseEvidence,
    CaseNumberSeries,
    CaseParticipant,
    CaseStatus,
    ParticipantRole,
)
from apps.cases.services import filing, participants
from apps.cases.services import services as case_services
from apps.cases.services.case_types import CaseType, EvidenceType, get_config
from apps.scrutiny import case_selectors, ports
from apps.scrutiny.enums import (
    DocumentIssue,
    FlagStatus,
    FlagTarget,
    ResponseKind,
    RoundDecision,
    RoundStage,
    RoutingReason,
)
from apps.scrutiny.models import ScrutinyFlagResponse, ScrutinyRound
from apps.scrutiny.services import flags, responses, rounds

from .factories import (
    SCRUTINY_OFFICER,
    add_cheque,
    add_courtroom,
    add_notice,
    code,
    correct_amount,
    draft_field,
    enter,
    field,
    make_case,
    make_user,
    open_round,
    set_cause_of_action,
)

pytestmark = pytest.mark.django_db


# Rounds (#4.1)


def test_entering_scrutiny_opens_round_one(case, establishment):
    round_ = open_round(case)
    assert (round_.stage, round_.number, round_.establishment_id) == (
        RoundStage.SCRUTINY,
        1,
        establishment.pk,
    )
    case.save()
    assert ScrutinyRound.objects.filter(case=case).count() == 1


def test_start_records_first_starter_only(case, officer, establishment):
    other = make_user(SCRUTINY_OFFICER, at=establishment)
    rounds.start(case.pk, officer, RoundStage.SCRUTINY)
    rounds.start(case.pk, other, RoundStage.SCRUTINY)
    assert open_round(case).started_by == officer


def test_actions_need_the_stage_role(case, registerer):
    with pytest.raises(BusinessError) as excinfo:
        rounds.start(case.pk, registerer, RoundStage.SCRUTINY)
    assert code(excinfo) == "E09008"
    with pytest.raises(BusinessError) as excinfo:
        rounds.start(case.pk, registerer, RoundStage.REGISTRATION)
    assert code(excinfo) == "E09001"


# Flags (#3.2, #3.3)


def test_field_flag_marks_its_own_cheques_dates_and_every_notice(case, officer):
    """A notice is tied to no cheque, so a cheque's return leads to them all (efiling LDN-2)."""
    add_cheque(case, 2, delivered=False)
    created = draft_field(case, officer, "CHQ-8[1]")
    refs = [flag.target_ref for flag in created]
    assert refs == [
        "CHQ-8[1]",
        "CHQ-9[1]",
        "LDN-2[0]",
        "LDN-2[1]",
        "LDN-6[0]",
        "LDN-7[1]",
        "JUR-9",
        "JUR-10",
    ]
    source = created[0]
    assert source.value_at_flag == "2026-05-02"
    assert all(flag.auto_marked_by == source for flag in created[1:])
    assert created[1].note == "Marked because Date of presentation was flagged"


@pytest.mark.parametrize("ref", ["CHQ-9[0]", "CHQ-9[1]"])
def test_either_cheques_return_marks_the_one_notice(case, officer, ref):
    add_cheque(case, 2, notice=False)
    refs = [flag.target_ref for flag in draft_field(case, officer, ref)]
    assert refs == [ref, "LDN-2[0]", "LDN-6[0]", "JUR-9", "JUR-10"]


def test_cheque_return_marks_notices_beyond_the_cheques(case, officer):
    """Notice 3 is marked though there is one cheque and no notice 2 (removed)."""
    add_notice(case, 3)
    refs = [flag.target_ref for flag in draft_field(case, officer, "CHQ-9[0]")]
    assert refs == [
        "CHQ-9[0]",
        "LDN-2[0]",
        "LDN-2[2]",
        "LDN-6[0]",
        "LDN-6[2]",
        "JUR-9",
        "JUR-10",
    ]


def test_cheque_return_marks_the_case_dates_without_a_notice(case, officer):
    CaseEvidence.objects.filter(case=case, evidence_type=EvidenceType.LEGAL_DEMAND_NOTICE).delete()
    refs = [flag.target_ref for flag in draft_field(case, officer, "CHQ-9[0]")]
    assert refs == ["CHQ-9[0]", "JUR-9", "JUR-10"]


def test_undelivered_notice_marks_its_return_date(case, officer):
    add_cheque(case, 2, delivered=False)
    refs = [flag.target_ref for flag in draft_field(case, officer, "LDN-2[1]")]
    assert refs == ["LDN-2[1]", "LDN-7[1]", "JUR-9", "JUR-10"]


def test_delay_field_marked_only_when_delay_applies(case, officer):
    set_cause_of_action(case, "2026-01-01")
    refs = [flag.target_ref for flag in draft_field(case, officer, "LDN-6[0]")]
    assert refs == ["LDN-6[0]", "JUR-9", "JUR-10", "JUR-11"]


@pytest.mark.parametrize("ref", ["JUR-9", "JUR-10", "JUR-11"])
def test_computed_date_is_marked_through_the_chain_only(case, officer, ref):
    set_cause_of_action(case, "2026-01-01")
    with pytest.raises(BusinessError) as excinfo:
        draft_field(case, officer, ref)
    assert (code(excinfo), field(excinfo)) == ("E09024", "target_ref")


def correct_evidence(case, filer, evidence_type, **values):
    """Change the first record's ``evidence_type`` item as the filer would, through apps.cases."""
    item = CaseEvidence.objects.active().get(case=case, evidence_type=evidence_type, ordinal=1)
    case_services.update_evidence(item, filer, evidence_info={**item.evidence_info, **values})


@pytest.mark.parametrize(
    ("ref", "evidence_type", "key", "value"),
    [
        ("CHQ-3[0]", EvidenceType.CHEQUE, "cheque_number", "654321"),
        ("CHQ-10[0]", EvidenceType.RETURN_MEMO, "return_reason", "ACCOUNT_CLOSED"),
    ],
)
def test_cheque_value_is_flagged_and_corrected_on_its_own(
    case, officer, filer, ref, evidence_type, key, value
):
    flag = draft_field(case, officer, ref, note="Does not match the document.")[0]
    rounds.send_back(case.pk, officer)
    correct_evidence(case, filer, evidence_type, **{key: value})
    response = ScrutinyFlagResponse.objects.get(flag=flag)
    assert (response.kind, response.value_after, response.flag.status) == (
        ResponseKind.CORRECTED,
        value,
        FlagStatus.RESPONDED,
    )


def test_flagged_ifsc_opens_the_bank_name_and_branch_it_fills(case, officer, filer):
    draft_field(case, officer, "CHQ-5[0]", note="Wrong branch.")
    rounds.send_back(case.pk, officer)
    correct_evidence(
        case,
        filer,
        EvidenceType.CHEQUE,
        ifsc_code="CNRB0001234",
        bank_name="Canara Bank",
        bank_branch="Ernakulam",
    )
    with pytest.raises(BusinessError) as excinfo:
        correct_evidence(case, filer, EvidenceType.CHEQUE, bank_account_number="30098765432")
    assert (code(excinfo), field(excinfo)) == ("E07029", "evidence_info.bank_account_number")


@pytest.mark.parametrize(
    ("kwargs", "expected_code", "expected_field"),
    [
        (
            {"target_type": FlagTarget.FIELD, "target_ref": "CHQ-2[5]", "note": "x"},
            "E09003",
            "target_ref",
        ),
        (
            {"target_type": FlagTarget.SECTION, "target_ref": "OTH", "note": "x"},
            "E09003",
            "target_ref",
        ),
        (
            {"target_type": FlagTarget.DOCUMENT, "target_ref": "not-a-uuid", "note": "x"},
            "E09003",
            "target_ref",
        ),
        (
            {"target_type": FlagTarget.FIELD, "target_ref": "CHQ-2[0]", "note": "  "},
            "E09004",
            "note",
        ),
        ({"target_type": FlagTarget.OATH, "target_ref": "x", "note": "x"}, "E09016", "target_ref"),
    ],
)
def test_draft_refuses(case, officer, kwargs, expected_code, expected_field):
    with pytest.raises(BusinessError) as excinfo:
        flags.draft(case.pk, officer, **kwargs)
    assert (code(excinfo), field(excinfo)) == (expected_code, expected_field)


def test_one_live_flag_per_target(case, officer):
    flags.draft(case.pk, officer, target_type=FlagTarget.SECTION, target_ref="LDN", note="x")
    with pytest.raises(BusinessError) as excinfo:
        flags.draft(case.pk, officer, target_type=FlagTarget.SECTION, target_ref="LDN", note="y")
    assert code(excinfo) == "E09009"


def test_save_both_links_and_withdraws_independently(case, officer, document):
    field_flag, issue = draft_field(
        case,
        officer,
        "CHQ-2[0]",
        document_issue={"document_id": document.pk, "reason_code": DocumentIssue.BLURRY_UNREADABLE},
    )
    assert (issue.target_type, issue.linked_flag, field_flag.linked_flag) == (
        FlagTarget.DOCUMENT,
        field_flag,
        issue,
    )
    flags.withdraw(case.pk, field_flag.pk, officer)
    issue.refresh_from_db()
    assert issue.status == FlagStatus.DRAFT


def test_withdraw_keeps_edited_auto_marked_dates(case, officer):
    source, presented, *rest = draft_field(case, officer, "CHQ-1[0]")
    flags.edit(case.pk, presented.pk, officer, note="Presentation date looks wrong too.")
    flags.withdraw(case.pk, source.pk, officer)
    statuses = {flag.target_ref: flag.status for flag in open_round(case).flags.all()}
    assert statuses["CHQ-8[0]"] == FlagStatus.DRAFT
    assert {statuses[flag.target_ref] for flag in rest} == {FlagStatus.WITHDRAWN}
    # It stands on its own: no longer marked by the withdrawn source.
    presented.refresh_from_db()
    assert presented.auto_marked_by is None


def test_withdraw_takes_edited_computed_dates_with_it(case, officer):
    source, cause, *_ = draft_field(case, officer, "LDN-6[0]")
    flags.edit(case.pk, cause.pk, officer, note="Cause of action looks off.")
    flags.withdraw(case.pk, source.pk, officer)
    cause.refresh_from_db()
    assert (cause.target_ref, cause.status) == ("JUR-9", FlagStatus.WITHDRAWN)


def _live_marks(case):
    """Return the source of each live flag's mark by ref, None for one the officer drafted."""
    live = open_round(case).flags.exclude(status=FlagStatus.WITHDRAWN)
    return {flag.target_ref: flag.auto_marked_by for flag in live}


def test_withdraw_leaves_the_dates_another_flag_leads_to(case, officer):
    """Both cheques' returns lead to the one notice, so it is marked until neither is flagged."""
    add_cheque(case, 2, notice=False)
    first, *marked = draft_field(case, officer, "CHQ-8[0]")
    (second,) = draft_field(case, officer, "CHQ-9[1]")
    cause = next(flag for flag in marked if flag.target_ref == "JUR-9")
    flags.edit(case.pk, cause.pk, officer, note="Cause of action looks off.")

    flags.withdraw(case.pk, first.pk, officer)

    # Cheque 1's own return date goes; the shared dates move to cheque 2's flag.
    assert _live_marks(case) == {
        "CHQ-9[1]": None,
        "LDN-2[0]": second,
        "LDN-6[0]": second,
        "JUR-9": second,
        "JUR-10": second,
    }
    notes = dict(second.auto_marked_flags.values_list("target_ref", "note"))
    assert notes["LDN-2[0]"] == flags.auto_note(second) != flags.auto_note(first)
    assert notes["JUR-9"] == "Cause of action looks off."

    flags.withdraw(case.pk, second.pk, officer)
    assert _live_marks(case) == {}


def test_withdraw_does_not_bring_back_a_mark_the_officer_removed(case, officer):
    add_cheque(case, 2, notice=False)
    first, dispatch, *_ = draft_field(case, officer, "CHQ-9[0]")
    draft_field(case, officer, "CHQ-9[1]")
    flags.withdraw(case.pk, dispatch.pk, officer)
    flags.withdraw(case.pk, first.pk, officer)
    assert set(_live_marks(case)) == {"CHQ-9[1]", "LDN-6[0]", "JUR-9", "JUR-10"}


# Send back, correction and re-scrutiny (#4.3, #5, #4.5)


def test_send_back_needs_a_draft(case, officer):
    with pytest.raises(BusinessError) as excinfo:
        rounds.send_back(case.pk, officer)
    assert code(excinfo) == "E09005"


def test_send_back_raises_drafts_and_opens_scope(case, officer):
    set_cause_of_action(case, "2026-01-01")
    draft_field(case, officer, "JUR-12")
    round_ = rounds.send_back(case.pk, officer)
    case.refresh_from_db()
    assert case.status == CaseStatus.PENDING_CORRECTION
    assert round_.decision == RoundDecision.SENT_BACK
    assert {flag.status for flag in round_.flags.all()} == {FlagStatus.RAISED}
    scope = ports.correction_scope(case)
    assert scope["fields"] == ["JUR-12"]
    assert scope["required"] == ["JUR-11", "JUR-12"]


def test_correction_round_trip(case, officer, filer):
    flag = draft_field(case, officer, "CHQ-2[0]")[0]
    rounds.send_back(case.pk, officer)
    with pytest.raises(BusinessError) as excinfo:
        responses.submit_correction(case.pk, filer)
    assert code(excinfo) == "E09022"
    assert str(flag.pk) in str(excinfo.value.detail)
    with pytest.raises(BusinessError) as excinfo:
        responses.explain(case.pk, flag.pk, filer, " ")
    assert (code(excinfo), field(excinfo)) == ("E09011", "note")
    responses.explain(case.pk, flag.pk, filer, "The amount is right.")
    responses.submit_correction(case.pk, filer)
    case.refresh_from_db()
    assert case.status == CaseStatus.PENDING_SIGN

    enter(case, CaseStatus.UNDER_SCRUTINY)
    second = open_round(case)
    assert (second.number, second.routing_reason) == (2, RoutingReason.RESUBMITTED)
    # Nothing is copied: the answered flag waits for the officer's decision (#4.1).
    assert not second.flags.exists()
    flag.refresh_from_db()
    assert flag.status == FlagStatus.RESPONDED
    assert ports.correction_scope(case) is None

    rounds.forward(case.pk, officer)
    flag.refresh_from_db()
    assert (flag.status, flag.resolved_by) == (FlagStatus.RESOLVED, officer)


def test_correction_clears_the_signatures(case, officer, filer):
    signer = CaseParticipant.objects.get(case=case, role=ParticipantRole.COMPLAINANT)
    CaseParticipant.objects.filter(pk=signer.pk).update(has_signed=True)
    flag = draft_field(case, officer, "CHQ-2[0]")[0]
    rounds.send_back(case.pk, officer)
    responses.explain(case.pk, flag.pk, filer, "The amount is right.")
    responses.submit_correction(case.pk, filer)

    signer.refresh_from_db()
    assert (signer.has_signed, signer.signature_document_id) == (False, None)
    with pytest.raises(ValidationError) as excinfo:
        filing.submit_for_payment(case.pk, filer)
    assert excinfo.value.detail[f"participants.{signer.pk}"][0].code == "E07006"


def test_field_change_answers_the_section_flag(case, officer, filer):
    flags.draft(case.pk, officer, target_type=FlagTarget.SECTION, target_ref="CHQ", note="x")
    round_ = rounds.send_back(case.pk, officer)
    correct_amount(case, filer)
    response = ScrutinyFlagResponse.objects.get(flag__round=round_)
    assert (response.kind, response.value_after, response.flag.status) == (
        ResponseKind.CORRECTED,
        5025000,
        FlagStatus.RESPONDED,
    )


def test_a_section_change_answers_the_section_flag(case, officer, filer):
    flags.draft(case.pk, officer, target_type=FlagTarget.SECTION, target_ref="PRY", note="x")
    round_ = rounds.send_back(case.pk, officer)
    case_services.save_details_section(
        case.pk,
        filer,
        "adr_other_prayer",
        {
            "adr_preference": "NO",
            "interim_relief": "Direct the accused to pay interim compensation.",
            "final_relief": "Pay the cheque amount.",
        },
    )
    response = ScrutinyFlagResponse.objects.get(flag__round=round_)
    assert (response.kind, response.value_after, response.flag.status) == (
        ResponseKind.CORRECTED,
        "Pay the cheque amount.",
        FlagStatus.RESPONDED,
    )


def test_a_refused_change_answers_nothing(case, officer, filer):
    draft_field(case, officer, "CHQ-1[0]")
    round_ = rounds.send_back(case.pk, officer)
    with pytest.raises(BusinessError) as excinfo:
        correct_amount(case, filer)
    assert (code(excinfo), field(excinfo)) == ("E07029", "evidence_info.amount")
    assert not ScrutinyFlagResponse.objects.filter(flag__round=round_).exists()


def test_field_catalogue_matches_the_case_type():
    """Every value scrutiny reads is one a write in apps.cases maps back to the same ref."""
    config = get_config(CaseType.CHEQUE_BOUNCE)
    for field_id, (_label, evidence_type, key) in ports._EVIDENCE_FIELDS.items():
        assert config.correction_fields[(evidence_type, key)] == field_id
    for field_id, (_label, key) in ports._JURISDICTION_FIELDS.items():
        assert config.correction_fields[("jurisdiction_limitation", key)] == field_id
    jurisdiction = "jurisdiction_limitation"
    assert config.correction_fields[(jurisdiction, "other_complaints.court")] == "JUR-7"
    assert config.correction_fields[(jurisdiction, "other_complaints.case_number")] == "JUR-8"
    assert config.correction_fields[("jurisdiction_limitation", "cause_of_action_date")] == "JUR-9"
    assert set(config.correction_sections.values()) == set(ports.SECTIONS)


# Filed values ``ports.fields`` shows outside its field tables, with their field ids.
SHOWN_OUTSIDE_THE_TABLES = {
    # One list of pending complaints, shown as its courts and its case numbers.
    ("jurisdiction_limitation", "other_complaints"): ("JUR-7", "JUR-8"),
    ("jurisdiction_limitation", "cause_of_action_date"): ("JUR-9",),
    # JUR-10 is read from the case's filing date, which this mirrors.
    ("jurisdiction_limitation", "complaint_filing_date"): ("JUR-10",),
    ("jurisdiction_limitation", "condonation_reason"): ("JUR-12",),
}
# Filed values deliberately not shown to scrutiny, with the reason. None today;
# CHQ-4 (same bank as the previous cheque) is not stored at all.
NOT_SHOWN = {}


def test_every_filed_value_is_shown_to_scrutiny():
    """A value the filing form stores is a scrutiny field, or is listed in ``NOT_SHOWN``.

    Fails when a field is added to the form and not to ``ports``, as the cheque
    number, bank and return reason once were (issue #524).
    """
    config = get_config(CaseType.CHEQUE_BOUNCE)
    shown = {(evidence_type, key) for _label, evidence_type, key in ports._EVIDENCE_FIELDS.values()}
    shown |= {
        ("jurisdiction_limitation", key) for _label, key in ports._JURISDICTION_FIELDS.values()
    }
    shown |= {("adr_other_prayer", key) for _label, key in ports._PRAYER_FIELDS.values()}
    shown |= set(SHOWN_OUTSIDE_THE_TABLES)
    filed = {
        (part, key)
        for schemas in (config.evidence_schemas, config.section_schemas)
        for part, schema in schemas.items()
        for key in schema["properties"]
    }
    assert filed - shown - set(NOT_SHOWN) == set()
    assert set(NOT_SHOWN) | set(SHOWN_OUTSIDE_THE_TABLES) <= filed


def notice_of(case):
    return CaseEvidence.objects.get(case=case, evidence_type=EvidenceType.LEGAL_DEMAND_NOTICE)


def test_a_notice_shows_the_values_its_answers_call_for(case):
    shown = {ref for ref in ports.fields(case) if ref.startswith("LDN-")}
    assert shown == {f"LDN-{n}[0]" for n in (1, 2, 3, 4, 5, 6, 9, 10)}

    notice = notice_of(case)
    info = {k: v for k, v in notice.evidence_info.items() if k != "delivery_date"}
    notice.evidence_info = {
        **info,
        "nature_of_debt": "OTHER_LIABILITY",
        "nature_of_debt_other": "Rent arrears",
        "is_delivered": False,
        "return_date": info["dispatch_date"],
        "non_delivery_reason": "UNCLAIMED",
        "payment_status": "PART_PAYMENT",
        "part_payment_amount": 1000,
    }
    notice.save()

    catalogue = ports.fields(case)
    shown = {ref for ref in catalogue if ref.startswith("LDN-")}
    assert shown == {f"LDN-{n}[0]" for n in ("1", "1a", 2, 3, 4, 5, 7, 8, 9, 10, 11)}
    assert catalogue["LDN-1a[0]"].value == "Rent arrears"
    assert catalogue["LDN-11[0]"].value == 1000
    assert catalogue["LDN-8[0]"].document_id == notice.case_document_id


def test_jurisdiction_shows_the_values_its_answers_call_for(case):
    set_cause_of_action(case, timezone.localdate().isoformat())
    shown = {ref for ref in ports.fields(case) if ref.startswith("JUR-")}
    assert shown == {"JUR-1", "JUR-6a", "JUR-6b", "JUR-9", "JUR-10"}

    row = ports.detail(case)
    row.jurisdiction_limitation = {
        **row.jurisdiction_limitation,
        "cheque_deposited_by_payee": True,
        "payee_ifsc_code": "SBIN0001234",
        "payee_bank_name": "State Bank of India",
        "payee_bank_branch": "Kochi",
        "payee_bank_police_station": "Kochi South",
        "other_complaints_pending": True,
        "other_complaints": [
            {"court": "JMFC Kochi", "case_number": "CC/12/2024"},
            {"court": "JMFC Aluva", "case_number": "CC/7/2025"},
        ],
    }
    row.save()

    catalogue = ports.fields(case)
    shown = {ref for ref in catalogue if ref.startswith("JUR-")}
    assert shown == {f"JUR-{n}" for n in (1, 2, 3, 4, 5, "6b", 7, 8, 9, 10)}
    assert catalogue["JUR-2"].value == "SBIN0001234"
    assert catalogue["JUR-7"].value == ["JMFC Kochi", "JMFC Aluva"]
    assert catalogue["JUR-8"].value == ["CC/12/2024", "CC/7/2025"]


def test_document_replacement_answers_its_flag(case, officer, filer, document):
    flags.draft(
        case.pk,
        officer,
        target_type=FlagTarget.DOCUMENT,
        target_ref=str(document.pk),
        reason_code=DocumentIssue.PAGE_MISSING,
    )
    rounds.send_back(case.pk, officer)
    response = responses.record_document_replaced(case.pk, document.pk, document.pk, filer)
    assert response.kind == ResponseKind.REUPLOADED


def test_raise_again_needs_a_flag_sent_back_last_round(case, officer):
    flag = draft_field(case, officer, "CHQ-2[0]")[0]
    with pytest.raises(BusinessError) as excinfo:
        flags.raise_again(case.pk, flag.pk, officer)
    assert code(excinfo) == "E09021"


# Forward and register (#4.4, #6)


def test_forward_and_register_follow_roles(case, officer, officer_registerer):
    with pytest.raises(BusinessError) as excinfo:
        rounds.forward(case.pk, officer_registerer)
    assert code(excinfo) == "E09007"
    with pytest.raises(BusinessError) as excinfo:
        rounds.register_at_scrutiny(case.pk, officer)
    assert code(excinfo) == "E09007"


def test_courtroom_required_when_there_are_several(case, officer, establishment):
    first = add_courtroom(establishment, "Courtroom 1")
    add_courtroom(establishment, "Courtroom 2")
    with pytest.raises(BusinessError) as excinfo:
        rounds.forward(case.pk, officer)
    assert (code(excinfo), field(excinfo)) == ("E09017", "courtroom_id")
    rounds.forward(case.pk, officer, courtroom_id=first.pk)
    case.refresh_from_db()
    assert (case.status, case.court) == (CaseStatus.PENDING_REGISTRATION, first)
    registration = open_round(case)
    assert (registration.stage, registration.courtroom_id) == (RoundStage.REGISTRATION, first.pk)


# The courtroom (SCR-16, PRD v3.8): chosen at Forward and at Register, an
# earlier choice pre-filled, never cleared by send back, final at registration.


def deactivate(room):
    room.is_active = False
    room.save()


def back_from_registration(case, registerer, filer):
    """Send a forwarded case back at Registration and bring it to Scrutiny again."""
    rounds.registration_send_back(case.pk, registerer, "Re-check the affidavit.")
    correct_amount(case, filer, 2)
    responses.submit_correction(case.pk, filer)
    case.refresh_from_db()  # saved below: a stale copy would write back its court
    enter(case, CaseStatus.UNDER_SCRUTINY)


def test_register_keeps_forwards_courtroom(case, officer, registerer, establishment):
    add_courtroom(establishment, "Courtroom 1")
    second = add_courtroom(establishment, "Courtroom 2")
    rounds.forward(case.pk, officer, courtroom_id=second.pk)
    registration = rounds.register(case.pk, registerer)
    case.refresh_from_db()
    assert (case.status, case.court_id, registration.courtroom_id) == (
        CaseStatus.REGISTERED,
        second.pk,
        second.pk,
    )


def test_register_changes_the_courtroom_under_register_alone(
    case, officer, registerer, establishment
):
    first = add_courtroom(establishment, "Courtroom 1")
    second = add_courtroom(establishment, "Courtroom 2")
    rounds.forward(case.pk, officer, courtroom_id=first.pk)
    registration = rounds.register(case.pk, registerer, courtroom_id=second.pk)
    case.refresh_from_db()
    forwarded = ScrutinyRound.objects.get(case=case, decision=RoundDecision.FORWARDED)
    assert (case.court_id, registration.courtroom_id, forwarded.courtroom_id) == (
        second.pk,
        second.pk,
        first.pk,
    )


@pytest.mark.parametrize("which", ["inactive", "elsewhere", "establishment", "unknown"])
def test_register_refuses_a_courtroom_not_active_here(
    case, officer, registerer, establishment, other_establishment, which
):
    first = add_courtroom(establishment, "Courtroom 1")
    add_courtroom(establishment, "Courtroom 2")
    rounds.forward(case.pk, officer, courtroom_id=first.pk)
    if which == "inactive":
        target = add_courtroom(establishment, "Courtroom 3")
        deactivate(target)
        target = target.pk
    elif which == "elsewhere":
        target = other_establishment.children.get().pk
    elif which == "establishment":
        target = establishment.pk
    else:
        target = uuid.uuid4()
    with pytest.raises(BusinessError) as excinfo:
        rounds.register(case.pk, registerer, courtroom_id=target)
    assert (code(excinfo), field(excinfo)) == ("E09017", "courtroom_id")
    case.refresh_from_db()
    assert (case.status, case.court_id) == (CaseStatus.PENDING_REGISTRATION, first.pk)
    assert open_round(case).stage == RoundStage.REGISTRATION


def test_register_refuses_forwards_courtroom_deactivated_since(
    case, officer, registerer, establishment
):
    first = add_courtroom(establishment, "Courtroom 1")
    second = add_courtroom(establishment, "Courtroom 2")
    rounds.forward(case.pk, officer, courtroom_id=first.pk)
    deactivate(first)
    with pytest.raises(BusinessError) as excinfo:
        rounds.register(case.pk, registerer)
    assert (code(excinfo), field(excinfo)) == ("E09017", "courtroom_id")
    rounds.register(case.pk, registerer, courtroom_id=second.pk)
    case.refresh_from_db()
    assert case.court_id == second.pk


def test_register_falls_back_to_the_only_active_courtroom(case, officer, registerer, establishment):
    main = establishment.children.get(name="Main courtroom")
    first = add_courtroom(establishment, "Courtroom 1")
    rounds.forward(case.pk, officer, courtroom_id=first.pk)
    deactivate(first)
    rounds.register(case.pk, registerer)
    case.refresh_from_db()
    assert case.court_id == main.pk


def test_registration_send_back_keeps_the_courtroom_and_prefills_it(
    case, officer, registerer, filer, establishment
):
    add_courtroom(establishment, "Courtroom 1")
    second = add_courtroom(establishment, "Courtroom 2")
    rounds.forward(case.pk, officer, courtroom_id=second.pk)
    back_from_registration(case, registerer, filer)
    case.refresh_from_db()
    # Send back does not clear it.
    assert case.court_id == second.pk
    round_ = open_round(case)
    assert (round_.stage, round_.courtroom_id) == (RoundStage.SCRUTINY, None)
    rounds.forward(case.pk, officer)
    assert open_round(case).courtroom_id == second.pk


def test_prefilled_courtroom_can_be_changed_at_forward(
    case, officer, registerer, filer, establishment
):
    first = add_courtroom(establishment, "Courtroom 1")
    second = add_courtroom(establishment, "Courtroom 2")
    rounds.forward(case.pk, officer, courtroom_id=second.pk)
    back_from_registration(case, registerer, filer)
    rounds.forward(case.pk, officer, courtroom_id=first.pk)
    case.refresh_from_db()
    assert (case.court_id, open_round(case).courtroom_id) == (first.pk, first.pk)


def test_prefill_survives_a_further_scrutiny_send_back(
    case, officer, registerer, filer, establishment
):
    add_courtroom(establishment, "Courtroom 1")
    second = add_courtroom(establishment, "Courtroom 2")
    rounds.forward(case.pk, officer, courtroom_id=second.pk)
    back_from_registration(case, registerer, filer)
    draft_field(case, officer, "CHQ-2[0]")
    rounds.send_back(case.pk, officer)
    correct_amount(case, filer, 3)
    responses.submit_correction(case.pk, filer)
    enter(case, CaseStatus.UNDER_SCRUTINY)
    rounds.forward(case.pk, officer)
    assert open_round(case).courtroom_id == second.pk


def test_register_at_scrutiny_uses_the_prefilled_courtroom(
    case, officer, registerer, officer_registerer, filer, establishment
):
    add_courtroom(establishment, "Courtroom 1")
    second = add_courtroom(establishment, "Courtroom 2")
    rounds.forward(case.pk, officer, courtroom_id=second.pk)
    back_from_registration(case, registerer, filer)
    decided = rounds.register_at_scrutiny(case.pk, officer_registerer)
    case.refresh_from_db()
    assert (case.status, case.court_id, decided.courtroom_id) == (
        CaseStatus.REGISTERED,
        second.pk,
        second.pk,
    )


def test_nothing_prefilled_before_any_forward(case, officer, filer, establishment):
    add_courtroom(establishment, "Courtroom 1")
    draft_field(case, officer, "CHQ-2[0]")
    rounds.send_back(case.pk, officer)
    correct_amount(case, filer)
    responses.submit_correction(case.pk, filer)
    enter(case, CaseStatus.UNDER_SCRUTINY)
    with pytest.raises(BusinessError) as excinfo:
        rounds.forward(case.pk, officer)
    assert (code(excinfo), field(excinfo)) == ("E09017", "courtroom_id")


def test_prefilled_courtroom_deactivated_must_be_chosen_again(
    case, officer, registerer, filer, establishment
):
    first = add_courtroom(establishment, "Courtroom 1")
    second = add_courtroom(establishment, "Courtroom 2")
    rounds.forward(case.pk, officer, courtroom_id=second.pk)
    back_from_registration(case, registerer, filer)
    deactivate(second)
    with pytest.raises(BusinessError) as excinfo:
        rounds.forward(case.pk, officer)
    assert (code(excinfo), field(excinfo)) == ("E09017", "courtroom_id")
    rounds.forward(case.pk, officer, courtroom_id=first.pk)
    assert open_round(case).courtroom_id == first.pk


def test_no_flag_goes_past_scrutiny(case, officer, officer_registerer, registerer, filer):
    flag = draft_field(case, officer, "CHQ-2[0]")[0]
    rounds.send_back(case.pk, officer)
    responses.explain(case.pk, flag.pk, filer, "The amount is right.")
    responses.submit_correction(case.pk, filer)
    enter(case, CaseStatus.UNDER_SCRUTINY)
    new = draft_field(case, officer, "CHQ-1[0]")[0]
    for decide, actor in (
        (rounds.forward, officer),
        (rounds.register_at_scrutiny, officer_registerer),
    ):
        with pytest.raises(BusinessError) as excinfo:
            decide(case.pk, actor)
        assert code(excinfo) == "E09006"
    flags.withdraw(case.pk, new.pk, officer)
    (again,) = flags.raise_again(case.pk, flag.pk, officer)
    with pytest.raises(BusinessError) as excinfo:
        rounds.forward(case.pk, officer)
    assert code(excinfo) == "E09006"
    flags.withdraw(case.pk, again.pk, officer)

    rounds.forward(case.pk, officer)
    flag.refresh_from_db()
    assert flag.status == FlagStatus.RESOLVED
    assert not open_round(case).flags.exists()
    rounds.register(case.pk, registerer)
    case.refresh_from_db()
    assert case.status == CaseStatus.REGISTERED
    assert case.case_number == f"CC/1/{timezone.now().year}"


def test_register_at_scrutiny(case, officer_registerer):
    round_ = rounds.register_at_scrutiny(case.pk, officer_registerer)
    case.refresh_from_db()
    assert (round_.decision, case.status) == (RoundDecision.REGISTERED, CaseStatus.REGISTERED)
    assert not ScrutinyRound.objects.filter(case=case, stage=RoundStage.REGISTRATION).exists()


# Case numbers (#6.1, #9.4)


def test_cases_in_one_series_get_consecutive_numbers(
    case, filer, establishment, officer_registerer
):
    second = make_case(filer, establishment, filing_number="F/EST/2026/00002")
    rounds.register_at_scrutiny(case.pk, officer_registerer)
    rounds.register_at_scrutiny(second.pk, officer_registerer)
    year = timezone.now().year
    case.refresh_from_db()
    second.refresh_from_db()
    assert (case.case_number, second.case_number) == (f"CC/1/{year}", f"CC/2/{year}")
    assert CaseNumberSeries.objects.get(series="CC", year=year).last_number == 2


def test_number_held_outside_the_series_is_skipped(case, filer, establishment, officer_registerer):
    year = timezone.now().year
    other = make_case(filer, establishment, filing_number="F/EST/2026/00002")
    Case.objects.filter(pk=other.pk).update(case_number=f"CC/1/{year}")
    rounds.register_at_scrutiny(case.pk, officer_registerer)
    case.refresh_from_db()
    assert case.case_number == f"CC/2/{year}"


def test_number_taken_at_the_same_moment_is_refused(
    case, filer, establishment, officer_registerer, monkeypatch
):
    other = make_case(filer, establishment, filing_number="F/EST/2026/00002")
    Case.objects.filter(pk=other.pk).update(case_number="CC/1/2026")
    # The series hands out a number another write took after numbering checked it.
    monkeypatch.setattr(ports.numbering, "next_case_number", lambda series, year: "CC/1/2026")
    with pytest.raises(BusinessError) as excinfo:
        rounds.register_at_scrutiny(case.pk, officer_registerer)
    assert code(excinfo) == "E09020"
    case.refresh_from_db()
    assert (case.status, case.case_number) == (CaseStatus.UNDER_SCRUTINY, None)
    assert open_round(case).decision == ""


def test_registration_type_required_when_there_are_several(case, officer, monkeypatch):
    monkeypatch.setattr(
        ports,
        "REGISTRATION_TYPES",
        (ports.RegistrationType("ECC", "eCC"), ports.RegistrationType("ECR", "eCR")),
    )
    with pytest.raises(BusinessError) as excinfo:
        rounds.forward(case.pk, officer)
    assert (code(excinfo), field(excinfo)) == ("E09018", "registration_type")
    assert rounds.forward(case.pk, officer, registration_type="ECR").registration_type == "ECR"


def test_registration_send_back_opens_everything(case, officer, registerer, filer):
    rounds.forward(case.pk, officer)
    with pytest.raises(BusinessError) as excinfo:
        rounds.registration_send_back(case.pk, registerer, " ")
    assert (code(excinfo), field(excinfo)) == ("E09010", "comment")
    round_ = rounds.registration_send_back(case.pk, registerer, "Re-check the affidavit.")
    case.refresh_from_db()
    assert (case.status, round_.comment) == (
        CaseStatus.PENDING_CORRECTION,
        "Re-check the affidavit.",
    )
    assert ports.correction_scope(case)["mode"] == "ALL"
    with pytest.raises(BusinessError) as excinfo:
        responses.submit_correction(case.pk, filer)
    assert code(excinfo) == "E09012"
    correct_amount(case, filer, 2)
    responses.submit_correction(case.pk, filer)
    enter(case, CaseStatus.UNDER_SCRUTINY)
    assert open_round(case).routing_reason == RoutingReason.RESUBMITTED


def test_an_incomplete_correction_is_not_resubmitted(case, officer, registerer, filer):
    signer = CaseParticipant.objects.get(case=case, role=ParticipantRole.COMPLAINANT)
    CaseParticipant.objects.filter(pk=signer.pk).update(has_signed=True)
    rounds.forward(case.pk, officer)
    rounds.registration_send_back(case.pk, registerer, "Re-check the evidence.")
    for evidence in CaseEvidence.objects.active().filter(case=case):
        case_services.remove_evidence(evidence, filer)

    with pytest.raises(ValidationError) as excinfo:
        responses.submit_correction(case.pk, filer)
    assert excinfo.value.detail["evidence.CHEQUE"][0].code == "E07005"
    case.refresh_from_db()
    signer.refresh_from_db()
    assert (case.status, signer.has_signed) == (CaseStatus.PENDING_CORRECTION, True)


def test_removing_the_only_complainant_is_not_resubmitted(case, officer, filer):
    flags.draft(case.pk, officer, target_type=FlagTarget.SECTION, target_ref="LIT", note="x")
    rounds.send_back(case.pk, officer)
    complainant = CaseParticipant.objects.get(case=case, role=ParticipantRole.COMPLAINANT)
    participants.remove_participant(complainant, filer)
    flag = ScrutinyRound.objects.get(case=case, decision=RoundDecision.SENT_BACK).flags.get()
    responses.explain(case.pk, flag.pk, filer, "Removed the complainant.")

    with pytest.raises(ValidationError) as excinfo:
        responses.submit_correction(case.pk, filer)
    assert excinfo.value.detail["participants.complainants"][0].code == "E07005"


def test_delay_is_measured_against_today(case):
    set_cause_of_action(case, (timezone.localdate() - datetime.timedelta(days=40)).isoformat())
    assert ports.delay_alert(case)


@pytest.mark.parametrize("reason", ["The accused asked for time to pay.", None])
def test_a_condonation_reason_answers_the_delay(case, officer, reason):
    """A late filing that gives its reason (JUR-12) raises no delay alert and needs nothing more (#3.4)."""
    today = timezone.localdate()
    set_cause_of_action(case, (today - datetime.timedelta(days=40)).isoformat())
    if reason:
        row = ports.detail(case)
        row.jurisdiction_limitation = {**row.jurisdiction_limitation, "condonation_reason": reason}
        row.save()

    assert ports.delay_applicable(case)
    assert ports.delay_alert(case) is (reason is None)
    assert case_selectors.check_facts(case, today)["delay_prayer_present"] is bool(reason)
    draft_field(case, officer, "PRY-2")
    rounds.send_back(case.pk, officer)
    assert ports.correction_scope(case)["required"] == ([] if reason else ["JUR-11", "JUR-12"])


def test_date_chain_passes_through_missing_dates(case, officer):
    # No return memo for cheque 2: its memo dates are there, empty, to be flagged as
    # missing, and the notice and jurisdiction dates after them are still marked.
    CaseEvidence.objects.create(
        case=case,
        evidence_type=EvidenceType.CHEQUE,
        ordinal=2,
        evidence_info=CaseEvidence.objects.get(
            case=case, ordinal=1, evidence_type=EvidenceType.CHEQUE
        ).evidence_info,
    )
    refs = [flag.target_ref for flag in draft_field(case, officer, "CHQ-1[1]")]
    assert refs == [
        "CHQ-1[1]",
        "CHQ-8[1]",
        "CHQ-9[1]",
        "LDN-2[0]",
        "LDN-6[0]",
        "JUR-9",
        "JUR-10",
    ]


# Refusals and quiet paths


def test_document_issue_rides_only_on_a_field_flag(case, officer, document):
    with pytest.raises(BusinessError) as excinfo:
        flags.draft(
            case.pk,
            officer,
            target_type=FlagTarget.SECTION,
            target_ref="CHQ",
            note="x",
            document_issue={"document_id": document.pk, "reason_code": DocumentIssue.PAGE_MISSING},
        )
    assert (code(excinfo), field(excinfo)) == ("E09003", "document_issue")


def test_generated_document_is_not_flaggable(case, officer, document, monkeypatch):
    monkeypatch.setattr(ports, "is_generated", lambda document: True)
    with pytest.raises(BusinessError) as excinfo:
        flags.draft(
            case.pk,
            officer,
            target_type=FlagTarget.DOCUMENT,
            target_ref=str(document.pk),
            reason_code=DocumentIssue.PAGE_MISSING,
        )
    assert (code(excinfo), field(excinfo)) == ("E09013", "target_ref")


def test_oath_flag_where_the_state_requires_one(case, officer, monkeypatch):
    monkeypatch.setattr(ports, "oath_required", lambda case: True)
    monkeypatch.setattr(ports, "oaths", lambda case: [{"id": "O1", "complainant": "Prateek"}])
    flag = flags.draft(case.pk, officer, target_type=FlagTarget.OATH, target_ref="O1", note="x")[0]
    assert flag.target_label == "Oath of Prateek"
    with pytest.raises(BusinessError) as excinfo:
        flags.draft(case.pk, officer, target_type=FlagTarget.OATH, target_ref="O2", note="x")
    assert code(excinfo) == "E09003"


def test_auto_mark_skips_a_date_already_flagged(case, officer):
    own = draft_field(case, officer, "CHQ-9[0]", note="Return date?")[0]
    created = draft_field(case, officer, "CHQ-8[0]")
    assert "CHQ-9[0]" not in [flag.target_ref for flag in created]
    own.refresh_from_db()
    assert own.auto_marked_by is None


def test_edit_changes_a_documents_reason(case, officer, document):
    flag = flags.draft(
        case.pk,
        officer,
        target_type=FlagTarget.DOCUMENT,
        target_ref=str(document.pk),
        reason_code=DocumentIssue.PAGE_MISSING,
    )[0]
    edited = flags.edit(case.pk, flag.pk, officer, reason_code=DocumentIssue.BLURRY_UNREADABLE)
    assert edited.reason_code == DocumentIssue.BLURRY_UNREADABLE


def test_unknown_flag_is_not_found(case, officer):
    with pytest.raises(NotFound):
        flags.withdraw(case.pk, uuid.uuid4(), officer)


def test_changes_outside_correction_are_ignored(case, filer, document):
    assert responses.record_field_change(case.pk, "CHQ-2[0]", "CHQ", 1, 2, filer) is None
    assert responses.record_field_change(uuid.uuid4(), "CHQ-2[0]", "CHQ", 1, 2, filer) is None
    assert responses.record_document_replaced(case.pk, document.pk, document.pk, filer) is None


def test_changes_to_unflagged_targets_are_not_answers(case, officer, filer, document):
    draft_field(case, officer, "CHQ-2[0]")
    rounds.send_back(case.pk, officer)
    assert responses.record_field_change(case.pk, "LDN-1[0]", "LDN", 1, 2, filer) is None
    assert responses.record_field_change(case.pk, None, "LDN", None, None, filer) is None
    assert responses.record_document_replaced(case.pk, document.pk, document.pk, filer) is None


def test_explain_needs_a_known_case_and_flag(case, officer, filer):
    with pytest.raises(NotFound):
        responses.explain(uuid.uuid4(), uuid.uuid4(), filer, "Right.")
    draft_field(case, officer, "CHQ-2[0]")
    rounds.send_back(case.pk, officer)
    with pytest.raises(NotFound):
        responses.explain(case.pk, uuid.uuid4(), filer, "Right.")


def test_no_round_for_a_case_in_no_stage(filer, establishment):
    case = Case.objects.create(
        case_type=CaseType.CHEQUE_BOUNCE, created_by=filer, court=establishment
    )
    assert rounds.open_round(case) is None


def test_raising_a_chain_date_again_marks_its_dates_again(case, officer, filer):
    source = draft_field(case, officer, "CHQ-9[0]")[0]
    rounds.send_back(case.pk, officer)
    responses.explain(case.pk, source.pk, filer, "The date is right.")
    responses.submit_correction(case.pk, filer)
    enter(case, CaseStatus.UNDER_SCRUTINY)
    created = flags.raise_again(case.pk, source.pk, officer)
    marked = {flag.target_ref: flag for flag in created}
    assert marked["CHQ-9[0]"].carried_from == source
    assert marked["LDN-2[0]"].auto_marked_by == marked["CHQ-9[0]"]


def test_forward_needs_the_scrutiny_officer_role(case, registerer):
    with pytest.raises(BusinessError) as excinfo:
        rounds.forward(case.pk, registerer)
    assert code(excinfo) == "E09008"


def test_plugin_edges(case):
    assert ports.oaths(case) == []
    assert ports.split_ref("not a ref") is None
    assert ports.downstream(case, "not a ref", ports.fields(case)) == []
    row = ports.detail(case)
    row.jurisdiction_limitation = {}
    row.save()
    assert ports.delay_applicable(case) is False
