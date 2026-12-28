"""Read models and read access (spec 0024 #7, #8.4, #10)."""

import uuid

import pytest
from django.contrib.auth.models import AnonymousUser
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import NotFound

from apps.api.errors import BusinessError
from apps.cases.models import (
    Case,
    CaseEvidence,
    CaseParticipant,
    CaseStatus,
    ComplaintSigningPackage,
    ParticipantRole,
    PhysicalSignReason,
    Representation,
    SigningPackageStatus,
)
from apps.cases.services.case_types import (
    EvidenceType,
    ModeOfService,
    NonDeliveryReason,
    ReturnReason,
)
from apps.cases.signals import case_oath_recorded
from apps.parties.models import Person
from apps.parties.tests.factories import make_institution
from apps.scrutiny import case_selectors, permissions, ports, selectors
from apps.scrutiny import court_actions as actions
from apps.scrutiny.enums import FlagStatus, FlagTarget, ResponseKind, RoundStage, RoutingReason
from apps.scrutiny.models import ScrutinyFlag, ScrutinyRound
from apps.scrutiny.serializers import RegistrationSummarySerializer, ScrutinyDetailSerializer
from apps.scrutiny.services import flags, responses, rounds
from apps.users.models import AdvocateProfile, ApprovalStatus

from .factories import (
    add_address,
    add_cheque,
    add_courtroom,
    add_notice,
    code,
    correct_amount,
    draft_field,
    enter,
    make_case,
    make_establishment,
    make_user,
    open_round,
    place_at,
    set_cause_of_action,
)

pytestmark = pytest.mark.django_db


def list_rows(user, **kwargs):
    if "establishment_ids" not in kwargs:
        kwargs["establishment_ids"] = permissions.require_court_reader(user, actions.SCRUTINY_STAGE)
    found = selectors.scrutiny_list(user, **kwargs)
    return found["counts"], selectors.scrutiny_rows(found["rounds"])


def send_back_and_resubmit(case, officer, filer, explain=True):
    flag = draft_field(case, officer, "CHQ-2[0]", note="Amount reads ₹50,25,000.")[0]
    rounds.send_back(case.pk, officer)
    if explain:
        responses.explain(case.pk, flag.pk, filer, "The amount is right.")
    else:
        correct_amount(case, filer)
    responses.submit_correction(case.pk, filer)
    enter(case, CaseStatus.UNDER_SCRUTINY)
    return flag


def add_party(case, role, name, ordinal):
    participant = CaseParticipant.objects.create(
        case=case,
        person=Person.objects.create(name=name),
        role=role,
        ordinal=ordinal,
        name_at_filing=name,
        resides_within_jurisdiction=True if role == ParticipantRole.ACCUSED else None,
    )
    add_address(participant)
    return participant


def add_institution_party(case, role, ordinal, institution, person, designation=None):
    """Add a row of ``institution``, held by ``person`` acting for it, as a party write does."""
    return CaseParticipant.objects.create(
        case=case,
        person=Person.objects.create(name=person),
        institution=institution,
        role=role,
        ordinal=ordinal,
        name_at_filing=person,
        entity_name_at_filing=institution.entity_name,
        designation_at_filing=designation,
        resides_within_jurisdiction=True if role == ParticipantRole.ACCUSED else None,
    )


# Access (#8.4)


def test_court_reader_needs_a_court_role(case, officer, filer):
    assert permissions.court_case(case.pk, officer)[0] == case
    with pytest.raises(NotFound):
        permissions.court_case(case.pk, filer)
    with pytest.raises(BusinessError) as excinfo:
        permissions.require_court_reader(filer, actions.SCRUTINY_STAGE)
    assert code(excinfo) == "E09008"


def test_case_never_in_scrutiny_is_not_found(officer, filer):
    from apps.cases.models import Case
    from apps.cases.services.case_types import CaseType

    draft = Case.objects.create(case_type=CaseType.CHEQUE_BOUNCE, created_by=filer)
    with pytest.raises(NotFound):
        permissions.court_case(draft.pk, officer)


def test_filing_side_reads_only_its_own_case(case, filer, officer):
    assert permissions.filing_case(case.pk, filer) == case
    with pytest.raises(NotFound):
        permissions.filing_case(case.pk, make_user())


# Scrutiny list (#7.1)


def test_tabs_counts_and_stages(case, officer, filer, establishment):
    sent_back = make_case(filer, establishment, filing_number="F/EST/2026/00002")
    draft_field(sent_back, officer, "CHQ-1[0]")
    rounds.send_back(sent_back.pk, officer)
    forwarded = make_case(filer, establishment, filing_number="F/EST/2026/00003")
    rounds.forward(forwarded.pk, officer)

    counts, rows = list_rows(officer)
    assert counts == {"registry": 1, "advocate": 1, "closed": 1}
    assert [(row["filing_number"], row["stage"]) for row in rows] == [
        ("F/EST/2026/00001", "AWAITING_SCRUTINY")
    ]
    _, rows = list_rows(officer, tab="advocate")
    assert (rows[0]["stage"], rows[0]["reason"]) == ("SENT_BACK", "Sent back with 1 item")
    _, rows = list_rows(officer, tab="closed")
    assert rows[0]["stage"] == "FORWARDED"


def test_claimed_and_search(case, officer, filer, establishment):
    other = make_case(filer, establishment, filing_number="F/EST/2026/00009")
    rounds.start(case.pk, officer, RoundStage.SCRUTINY)
    _, rows = list_rows(officer, claimed="me")
    assert [row["case_id"] for row in rows] == [case.pk]
    assert rows[0]["stage"] == "UNDER_SCRUTINY"
    assert rows[0]["with"]["name"] == "Biju B"
    _, rows = list_rows(officer, claimed="unassigned")
    assert [row["case_id"] for row in rows] == [other.pk]
    _, rows = list_rows(officer, search="00009")
    assert [row["case_id"] for row in rows] == [other.pk]


@pytest.mark.parametrize(
    ("explain", "reason"), [(True, "1 item contested"), (False, "All items answered")]
)
def test_rescrutiny_reason(case, officer, filer, explain, reason):
    send_back_and_resubmit(case, officer, filer, explain=explain)
    _, rows = list_rows(officer)
    assert (rows[0]["stage"], rows[0]["reason"], rows[0]["round"]) == (
        "AWAITING_RESCRUTINY",
        reason,
        2,
    )


def test_rows_take_a_fixed_number_of_queries(officer, filer, establishment):
    def queries_for(count):
        for number in range(count):
            make_case(filer, establishment, filing_number=f"F/Q/{count}/{number}")
        found = selectors.scrutiny_list(
            officer, establishment_ids=[establishment.pk], search=f"F/Q/{count}/"
        )["rounds"]
        with CaptureQueriesContext(connection) as context:
            rows = selectors.scrutiny_rows(found)
        assert len(rows) == count
        return len(context)

    assert queries_for(2) == queries_for(6)


# Scrutiny detail (#7.2)


def test_detail_marks_flagged_fields_and_actions(case, officer, officer_registerer, document):
    flag = draft_field(case, officer, "CHQ-2[0]")[0]
    round_ = open_round(case)
    detail = selectors.scrutiny_detail(case, round_, officer)
    cheque = next(section for section in detail["sections"] if section["id"] == "CHQ")
    amount = next(field for field in cheque["groups"][0]["fields"] if field["ref"] == "CHQ-2[0]")
    assert (cheque["groups"][0]["title"], amount["value"], amount["flag_id"]) == (
        "Cheque 1",
        5205000,
        flag.pk,
    )
    jurisdiction = next(section for section in detail["sections"] if section["id"] == "JUR")
    flaggable = {field["ref"]: field["flaggable"] for field in jurisdiction["groups"][0]["fields"]}
    assert (amount["flaggable"], flaggable["JUR-9"], flaggable["JUR-1"]) == (True, False, True)
    assert document.pk in {item["document_id"] for item in detail["bundle"]}
    assert [item["id"] for item in detail["flags"]["draft"]] == [flag.pk]
    assert isinstance(detail["alerts"], list)
    assert "oaths" not in detail
    assert detail["allowed_actions"] == ["start", "flag", "send_back", "forward"]
    as_both = selectors.scrutiny_detail(case, round_, officer_registerer)["allowed_actions"]
    assert "register" in as_both and "forward" not in as_both


def test_detail_shows_why_the_case_was_signed_on_paper(case, officer):
    def paper_upload():
        detail = selectors.scrutiny_detail(case, open_round(case), officer)
        return ScrutinyDetailSerializer(detail).data.get("paper_upload")

    assert paper_upload() is None
    uploaded_at = timezone.now()
    ComplaintSigningPackage.objects.create(
        case=case,
        signing_round=1,
        status=SigningPackageStatus.COMPLETE,
        physical_reason=PhysicalSignReason.OTHER,
        physical_reason_note="Complainant has no Aadhaar-linked mobile number",
        physical_uploaded_at=uploaded_at,
    )
    assert paper_upload() == {
        "reason": "OTHER",
        "reason_note": "Complainant has no Aadhaar-linked mobile number",
        "given_at": serializers.DateTimeField().to_representation(uploaded_at),
    }
    # Signed digitally after a correction: the earlier paper upload no longer applies.
    ComplaintSigningPackage.objects.create(
        case=case, signing_round=2, status=SigningPackageStatus.COMPLETE
    )
    assert paper_upload() is None


def test_detail_shows_every_cheque_value_in_the_forms_order(case, officer):
    detail = selectors.scrutiny_detail(case, open_round(case), officer)
    cheque = next(section for section in detail["sections"] if section["id"] == "CHQ")
    (first,) = cheque["groups"]
    scans = {
        item.evidence_type: item.case_document_id
        for item in CaseEvidence.objects.active().filter(case=case, ordinal=1)
    }
    on_cheque, on_memo = scans[EvidenceType.CHEQUE], scans[EvidenceType.RETURN_MEMO]
    shown = [
        (
            field["ref"],
            field["label"],
            field["value"],
            field["source_document_id"],
            field["flaggable"],
        )
        for field in first["fields"]
    ]
    assert shown == [
        ("CHQ-1[0]", "Date on cheque", "2026-05-01", on_cheque, True),
        ("CHQ-2[0]", "Amount", 5205000, on_cheque, True),
        ("CHQ-3[0]", "Cheque number", "123456", on_cheque, True),
        ("CHQ-5[0]", "IFSC code", "SBIN0001234", on_cheque, True),
        ("CHQ-6[0]", "Bank name", "SBI", on_cheque, True),
        ("CHQ-7[0]", "Bank branch", "Kochi", on_cheque, True),
        ("CHQ-7a[0]", "Bank account number", "30012345678", on_cheque, True),
        ("CHQ-8[0]", "Date of presentation", "2026-05-02", on_memo, True),
        ("CHQ-9[0]", "Date of return", "2026-05-05", on_memo, True),
        ("CHQ-10[0]", "Return reason", "FUNDS_INSUFFICIENT", on_memo, True),
    ]


def test_detail_shows_last_rounds_answers_and_what_is_raised_again(case, officer, filer):
    flag = send_back_and_resubmit(case, officer, filer)
    detail = selectors.scrutiny_detail(case, open_round(case), officer)
    assert "carried" not in detail["flags"]
    assert detail["flags"]["draft"] == []
    (sent,) = detail["flags"]["raised_last_round"]
    assert (sent["id"], sent["raised_again_flag_id"]) == (flag.pk, None)
    assert sent["responses"][0]["contested"] is True
    assert detail["round"]["summary"].startswith("2 rounds · 1 item open since ")

    (draft,) = flags.raise_again(case.pk, flag.pk, officer)
    detail = selectors.scrutiny_detail(case, open_round(case), officer)
    assert [item["id"] for item in detail["flags"]["draft"]] == [draft.pk]
    assert detail["flags"]["draft"][0]["carried_from"] == flag.pk
    assert detail["flags"]["raised_last_round"][0]["raised_again_flag_id"] == draft.pk
    assert detail["round"]["summary"].startswith("2 rounds · 1 item open since ")


# Registration (#7.3, #7.4)


def test_registration_list_and_detail(officer, registerer, filer, establishment):
    # Presented after the cheque's validity (SCR-08a).
    case = make_case(filer, establishment, cheque_date="2026-01-01", presented="2026-05-02")
    rounds.forward(case.pk, officer)
    rows = selectors.registration_rows(
        selectors.registration_list(registerer, establishment_ids=[establishment.pk])
    )
    assert (rows[0]["case_id"], rows[0]["courtroom"]["name"]) == (case.pk, "Main courtroom")

    round_ = open_round(case)
    detail = selectors.registration_detail(case, round_, registerer)
    assert detail["scrutiny"]["cleared_by"]["name"] == "Biju B"
    assert detail["scrutiny"]["round_count"] == 1
    presented = next(line for line in detail["timeline"] if line["step"] == "PRESENTED")
    assert (presented["qualifier"], presented["warning"]) == (
        "beyond 3 months of the cheque date",
        True,
    )
    assert detail["allowed_actions"] == ["start", "register", "send_back"]


def test_details_prefill_the_courtroom_chosen_earlier(
    case, officer, registerer, filer, establishment
):
    first = add_courtroom(establishment, "Courtroom 1")
    second = add_courtroom(establishment, "Courtroom 2")
    detail = selectors.scrutiny_detail(case, open_round(case), officer)
    assert detail["courtroom"] is None
    assert [room["name"] for room in detail["courtrooms"]] == [
        "Courtroom 1",
        "Courtroom 2",
        "Main courtroom",
    ]

    rounds.forward(case.pk, officer, courtroom_id=second.pk)
    detail = selectors.registration_detail(case, open_round(case), registerer)
    assert detail["courtroom"] == {"id": second.pk, "name": "Courtroom 2"}
    assert len(detail["courtrooms"]) == 3

    rounds.registration_send_back(case.pk, registerer, "Re-check the affidavit.")
    correct_amount(case, filer, 2)
    responses.submit_correction(case.pk, filer)
    enter(case, CaseStatus.UNDER_SCRUTINY)
    detail = selectors.scrutiny_detail(case, open_round(case), officer)
    assert detail["courtroom"] == {"id": second.pk, "name": "Courtroom 2"}

    # A deactivated choice is not pre-filled, nor offered.
    second.is_active = False
    second.save()
    detail = selectors.scrutiny_detail(case, open_round(case), officer)
    assert detail["courtroom"] is None
    assert first.pk in {room["id"] for room in detail["courtrooms"]}
    assert second.pk not in {room["id"] for room in detail["courtrooms"]}


def test_registration_detail_needs_a_forwarded_case(case, officer):
    with pytest.raises(NotFound):
        selectors.registration_detail(case, open_round(case), officer)


# History (#7.5)


def test_history_tells_the_rounds(case, officer, filer):
    rounds.start(case.pk, officer, RoundStage.SCRUTINY)
    send_back_and_resubmit(case, officer, filer)
    found = selectors.history(case)
    assert [entry["text"] for entry in found["entries"]][1:] == [
        "Routed to scrutiny",
        "Scrutiny started · Biju B",
        "Sent back with 1 item · round 1",
        "Resubmitted · 1 item answered",
        "Returned to scrutiny · 1 item contested",
    ]
    sent_back = next(entry for entry in found["entries"] if entry["kind"] == "SENT_BACK")
    [item] = sent_back["items"]
    # The workbench scrolls to the item by its ref, as on the flag.
    assert item["target_ref"] == "CHQ-2[0]"
    assert item["note"] == "Amount reads ₹50,25,000."
    assert item["value_at_flag"] == 5205000
    assert (item["answer"]["kind"], item["answer"]["note"]) == (
        ResponseKind.EXPLAINED,
        "The amount is right.",
    )
    assert item["answer"]["text"].startswith("explained ")
    filer_view = selectors.history(case, for_filer=True)
    assert "Scrutiny started" in [entry["text"] for entry in filer_view["entries"]]


def test_history_counts_a_date_kept_after_its_source_is_withdrawn(case, officer):
    source, presented, *_ = draft_field(case, officer, "CHQ-1[0]")
    flags.edit(case.pk, presented.pk, officer, note="Presentation date looks wrong too.")
    flags.withdraw(case.pk, source.pk, officer)
    rounds.send_back(case.pk, officer)

    sent_back = next(e for e in selectors.history(case)["entries"] if e["kind"] == "SENT_BACK")

    assert sent_back["text"] == "Sent back with 1 item · round 1"
    assert [item["flag_id"] for item in sent_back["items"]] == [presented.pk]


def _sent_back_answer(case):
    entry = next(e for e in selectors.history(case)["entries"] if e["kind"] == "SENT_BACK")
    return entry["items"][0]["answer"]


def test_history_items_read_their_answer_in_that_round(case, officer, filer):
    flag = draft_field(case, officer, "CHQ-2[0]")[0]
    rounds.send_back(case.pk, officer)
    assert (_sent_back_answer(case)["kind"], _sent_back_answer(case)["text"]) == (
        None,
        "not answered",
    )
    correct_amount(case, filer)
    day = selectors._day(flag.responses.get().responded_at)
    assert _sent_back_answer(case)["text"] == f"corrected {day}"
    # Put back to the flagged value, the item is unanswered again.
    correct_amount(case, filer, 5205000)
    assert _sent_back_answer(case)["text"] == "not answered"


def test_history_reads_an_oath_answer(case, officer, filer, monkeypatch):
    monkeypatch.setattr(ports, "oath_required", lambda case: True)
    monkeypatch.setattr(ports, "oaths", lambda case: [{"id": "oath-1", "complainant": "Prateek"}])
    monkeypatch.setattr(ports, "send_to_signing", lambda case, oaths_to_record=(): None)
    flag = flags.draft(
        case.pk, officer, target_type=FlagTarget.OATH, target_ref="oath-1", note="Inaudible."
    )[0]
    rounds.send_back(case.pk, officer)
    responses.explain(case.pk, flag.pk, filer, "The recording is clear.")
    assert _sent_back_answer(case)["text"].startswith("kept as filed ")
    responses.will_rerecord(case.pk, flag.pk, filer)
    assert _sent_back_answer(case)["text"] == "to be recorded again at signing"
    responses.submit_correction(case.pk, filer)
    case_oath_recorded.send(sender=None, case_id=case.pk, oath_id="oath-1", actor=filer)
    assert _sent_back_answer(case)["text"].startswith("re-recorded ")


# Filer correction view (#7.6)


def test_corrections_group_items_and_say_what_is_open(case, officer, filer, document):
    flags.draft(
        case.pk,
        officer,
        target_type=FlagTarget.DOCUMENT,
        target_ref=str(document.pk),
        reason_code="BLURRY_UNREADABLE",
    )
    draft_field(case, officer, "PRY-2")
    assert selectors.corrections(case)["open"] is False
    rounds.send_back(case.pk, officer)
    case.refresh_from_db()
    view = selectors.corrections(case)
    assert (view["open"], view["mode"], view["round"]) == (True, "MARKED", 1)
    assert [item["target_ref"] for item in view["flags"]] == ["PRY-2"]
    assert view["flags"][0]["open"] is True
    assert view["document_issues"][0]["target_ref"] == str(document.pk)


@pytest.mark.parametrize(
    ("ref", "opened"),
    [
        ("CHQ-2[0]", {"CHQ-2[0]"}),
        ("CHQ-5[0]", {"CHQ-5[0]", "CHQ-6[0]", "CHQ-7[0]"}),
        ("LDN-1[0]", {"LDN-1[0]", "LDN-1a[0]"}),
        ("LDN-5[0]", {"LDN-5[0]", "LDN-6[0]", "LDN-7[0]", "LDN-8[0]"}),
        ("LDN-10[0]", {"LDN-10[0]", "LDN-11[0]"}),
        ("JUR-1", {"JUR-1", "JUR-2", "JUR-3", "JUR-4", "JUR-5", "JUR-6a"}),
        ("JUR-6b", {"JUR-6b", "JUR-7", "JUR-8"}),
    ],
)
def test_corrections_open_the_fields_a_flagged_answer_controls(case, officer, ref, opened):
    draft_field(case, officer, ref)
    rounds.send_back(case.pk, officer)
    case.refresh_from_db()
    view = selectors.corrections(case)
    assert set(view["open_refs"]) - set(ports.correction_scope(case)["required"]) == opened
    assert (view["open_sections"], view["open_records"]) == ([], [])


def test_corrections_leave_out_what_the_filer_cannot_edit(case, officer):
    # Filed late, so the delay is marked too and its reason is needed.
    set_cause_of_action(case, "2026-01-01")
    draft_field(case, officer, "LDN-6[0]")
    rounds.send_back(case.pk, officer)
    case.refresh_from_db()
    view = selectors.corrections(case)
    assert {"JUR-9", "JUR-10", "JUR-11"} <= {item["target_ref"] for item in view["flags"]}
    assert set(view["open_refs"]) == {"LDN-5[0]", "LDN-6[0]", "LDN-7[0]", "LDN-8[0]", "JUR-12"}


def test_corrections_open_whole_sections_and_parties(case, officer):
    flags.draft(
        case.pk, officer, target_type=FlagTarget.SECTION, target_ref="LDN", note="Check these."
    )
    draft_field(case, officer, "LIT-4[0]")
    rounds.send_back(case.pk, officer)
    case.refresh_from_db()
    view = selectors.corrections(case)
    assert (view["open_sections"], view["open_records"]) == (["LDN"], ["LIT[0]"])


def test_corrections_open_nothing_once_resubmitted(case, officer, filer):
    flag = draft_field(case, officer, "JUR-1")[0]
    rounds.send_back(case.pk, officer)
    responses.explain(case.pk, flag.pk, filer, "Correct as filed.")
    responses.submit_correction(case.pk, filer)
    case.refresh_from_db()
    view = selectors.corrections(case)
    assert (view["open"], view["open_refs"]) == (False, [])


def test_corrections_after_registration_send_back(case, officer, registerer):
    rounds.forward(case.pk, officer)
    rounds.registration_send_back(case.pk, registerer, "Re-check the affidavit.")
    case.refresh_from_db()
    view = selectors.corrections(case)
    assert (view["mode"], view["comment"]) == ("ALL", "Re-check the affidavit.")
    assert (view["open_refs"], view["open_sections"], view["open_records"]) == ([], [], [])


def test_cheque_without_its_return_memo_is_flaggable_not_a_broken_check(case, officer):
    CaseEvidence.objects.create(
        case=case,
        evidence_type=EvidenceType.CHEQUE,
        ordinal=2,
        evidence_info={"cheque_date": "2026-05-01", "amount": 100},
    )
    detail = selectors.scrutiny_detail(case, open_round(case), officer)
    missing = [alert for alert in detail["alerts"] if alert["code"] == "DISHONOUR_DETAILS_MISSING"]
    assert [(alert["field_refs"], alert["message"]) for alert in missing] == [
        (
            ["CHQ-8[1]", "CHQ-9[1]", "CHQ-10[1]"],
            "Cheque 2 is missing its date of presentation, date of return and return reason; "
            "the checks on its dishonour were skipped.",
        )
    ]
    assert "CHECKS_UNAVAILABLE" not in [alert["code"] for alert in detail["alerts"]]
    facts = case_selectors.check_facts(case, timezone.localdate())
    assert [cheque["index"] for cheque in facts["cheques"]] == [0]
    cheque = next(section for section in detail["sections"] if section["id"] == "CHQ")
    second = next(group for group in cheque["groups"] if group["title"] == "Cheque 2")
    assert [(field["ref"], field["value"]) for field in second["fields"]] == [
        ("CHQ-1[1]", "2026-05-01"),
        ("CHQ-2[1]", 100),
        ("CHQ-3[1]", None),
        ("CHQ-5[1]", None),
        ("CHQ-6[1]", None),
        ("CHQ-7[1]", None),
        ("CHQ-7a[1]", None),
        # The return memo's fields, empty: the cheque has none.
        ("CHQ-8[1]", None),
        ("CHQ-9[1]", None),
        ("CHQ-10[1]", None),
    ]
    flag = draft_field(case, officer, "CHQ-8[1]", note="No return memo for cheque 2.")[0]
    assert (flag.target_label, flag.value_at_flag) == ("Date of presentation", None)


def test_timeline_has_no_qualifier_for_a_missing_date(officer, filer, establishment):
    case = make_case(filer, establishment)
    CaseEvidence.objects.filter(case=case, evidence_type=EvidenceType.RETURN_MEMO).delete()
    lines = {
        line["step"]: line
        for line in case_selectors.get_registration_timeline(case, None, None, timezone.localdate())
    }
    assert (lines["PRESENTED"]["qualifier"], lines["NOTICE_SENT"]["qualifier"]) == (None, None)
    assert lines["COMPLAINT_FILED"]["qualifier"] == "within 1 month of the cause of action"


@pytest.mark.parametrize("delivered", [True, False])
def test_a_notice_is_served_when_delivered_or_returned(filer, establishment, delivered):
    """The date of service is the delivery date, or the return date when undelivered (efiling JUR-9)."""
    case = make_case(filer, establishment, delivered=delivered)
    notice = CaseEvidence.objects.get(case=case, evidence_type=EvidenceType.LEGAL_DEMAND_NOTICE)
    served = notice.evidence_info["delivery_date" if delivered else "return_date"]
    if not delivered:
        # Left from before the filer answered that the notice was not delivered.
        notice.evidence_info["delivery_date"] = "2026-01-01"
        notice.save()
    today = timezone.localdate()

    lines = {
        line["step"]: line
        for line in case_selectors.get_registration_timeline(case, None, None, today)
    }
    assert lines["NOTICE_SERVED"]["date"].isoformat() == served
    assert case_selectors.check_facts(case, today)["notices"][0]["served_on"] == served


def _evidence_steps(case, today):
    """Return the timeline's cheque and notice lines as ``(step, cheque_index, notice_index)``."""
    return [
        (line["step"], line["cheque_index"], line["notice_index"])
        for line in case_selectors.get_registration_timeline(case, None, None, today)
        if line["cheque_index"] is not None or line["notice_index"] is not None
    ]


def _alerts(case, officer, *codes):
    """Return the scrutiny detail's alerts of ``codes`` as ``(code, field_refs)``."""
    detail = selectors.scrutiny_detail(case, open_round(case), officer)
    return [
        (alert["code"], alert["field_refs"]) for alert in detail["alerts"] if alert["code"] in codes
    ]


def test_one_notice_for_two_cheques_is_listed_once(case, officer):
    """A notice is tied to no cheque: one may cover several (efiling SYN-14…21)."""
    add_cheque(case, 2, notice=False)
    today = timezone.localdate()

    summary = case_selectors.get_registration_summary(case)
    assert len(summary["cheques"]) == 2
    assert all("demand_notice" not in cheque for cheque in summary["cheques"])
    assert [notice["delivered"] for notice in summary["demand_notices"]] == [True]
    assert _evidence_steps(case, today) == [
        ("CHEQUE_DATED", 0, None),
        ("PRESENTED", 0, None),
        ("RETURNED", 0, None),
        ("CHEQUE_DATED", 1, None),
        ("PRESENTED", 1, None),
        ("RETURNED", 1, None),
        ("NOTICE_SENT", None, 0),
        ("NOTICE_SERVED", None, 0),
    ]
    facts = case_selectors.check_facts(case, today)
    assert [cheque["index"] for cheque in facts["cheques"]] == [0, 1]
    assert [(notice["index"], notice["late"]) for notice in facts["notices"]] == [(0, False)]
    assert case_selectors.missing_facts_alerts(case) == []
    notice_checks = ("NOTICE_AFTER_30_DAYS", "NO_POSTAL_RECEIPT", "NO_DELIVERY_PROOF")
    assert _alerts(case, officer, "CHECKS_UNAVAILABLE", *notice_checks) == []


def test_two_notices_for_one_cheque_are_each_checked(case, officer):
    """A second notice makes up no cheque, and each is measured on its own (efiling LDN-2)."""
    # 36 days after the cheque's return on 5 May; notice 1 went on 10 May.
    add_notice(case, 2, dispatched="2026-06-10")
    today = timezone.localdate()

    summary = case_selectors.get_registration_summary(case)
    assert (len(summary["cheques"]), len(summary["demand_notices"])) == (1, 2)
    assert _evidence_steps(case, today) == [
        ("CHEQUE_DATED", 0, None),
        ("PRESENTED", 0, None),
        ("RETURNED", 0, None),
        ("NOTICE_SENT", None, 0),
        ("NOTICE_SERVED", None, 0),
        ("NOTICE_SENT", None, 1),
        ("NOTICE_SERVED", None, 1),
    ]
    sent = [
        (line["qualifier"], line["warning"])
        for line in case_selectors.get_registration_timeline(case, None, None, today)
        if line["step"] == "NOTICE_SENT"
    ]
    assert sent == [("within 30 days of the return", False), ("beyond 30 days of the return", True)]
    # No "Cheque 2 is missing its …" for a number that only has a notice.
    assert case_selectors.missing_facts_alerts(case) == []
    assert _alerts(case, officer, "NOTICE_AFTER_30_DAYS", "DISHONOUR_DETAILS_MISSING") == [
        ("NOTICE_AFTER_30_DAYS", ["LDN-2[1]"])
    ]


def test_a_notice_is_measured_from_the_last_cheque_returned_before_it(case, officer):
    """Late only when more than 30 days after every cheque returned by then (efiling LDN-2)."""
    # Cheque 2 came back on 20 June and the one notice went 5 days later: more
    # than 30 days after cheque 1's return on 5 May, but in time for cheque 2.
    add_cheque(case, 2, presented="2026-06-15", returned="2026-06-20", notice=False)
    notice = CaseEvidence.objects.get(case=case, evidence_type=EvidenceType.LEGAL_DEMAND_NOTICE)
    notice.evidence_info["dispatch_date"] = "2026-06-25"
    notice.save()
    today = timezone.localdate()

    assert [n["late"] for n in case_selectors.check_facts(case, today)["notices"]] == [False]
    sent = next(
        line
        for line in case_selectors.get_registration_timeline(case, None, None, today)
        if line["step"] == "NOTICE_SENT"
    )
    assert (sent["qualifier"], sent["warning"]) == ("within 30 days of the return", False)
    assert _alerts(case, officer, "NOTICE_AFTER_30_DAYS") == []


def test_each_notice_is_checked_for_its_own_proofs(case, officer):
    """A proof counts only for the notice it is linked to, delivered or not."""
    add_notice(case, 2, delivery_proof=False)
    add_notice(case, 3, delivered=False, dispatch_proof=False)

    notices = case_selectors.check_facts(case, timezone.localdate())["notices"]
    assert [
        (n["index"], n["delivered"], n["postal_receipt_uploaded"], n["delivery_proof_uploaded"])
        for n in notices
    ] == [(0, True, True, True), (1, True, True, False), (2, False, False, False)]
    assert _alerts(case, officer, "NO_POSTAL_RECEIPT", "NO_DELIVERY_PROOF") == [
        ("NO_POSTAL_RECEIPT", ["LDN-3[2]"]),
        ("NO_DELIVERY_PROOF", ["LDN-6[1]"]),
        ("NO_DELIVERY_PROOF", ["LDN-6[2]"]),
    ]


def test_refs_keep_the_number_of_a_removed_cheque(case):
    """A removed cheque's number is not reused, so the checks' refs count by number, as fields do."""
    CaseEvidence.objects.filter(case=case, ordinal=1).update(is_active=False)
    add_cheque(case, 2)
    CaseEvidence.objects.create(
        case=case,
        evidence_type=EvidenceType.CHEQUE,
        ordinal=3,
        evidence_info={"cheque_date": "2026-05-01", "amount": 100},
    )

    facts = case_selectors.check_facts(case, timezone.localdate())
    assert [cheque["index"] for cheque in facts["cheques"]] == [1]
    assert [notice["index"] for notice in facts["notices"]] == [1]
    missing = case_selectors.missing_facts_alerts(case)
    assert [alert["field_refs"] for alert in missing] == [["CHQ-8[2]", "CHQ-9[2]", "CHQ-10[2]"]]
    assert missing[0]["message"].startswith("Cheque 3 is missing")
    assert set(missing[0]["field_refs"]) <= set(ports.fields(case))


@pytest.mark.parametrize(
    ("deposited", "basis"),
    [
        (
            True,
            {"branch_of": "COMPLAINANT", "bank_branch": "MG Road", "police_station": "Kochi South"},
        ),
        (
            False,
            {"branch_of": "ACCUSED", "bank_branch": "Kochi", "police_station": "Ernakulam Central"},
        ),
        (None, {"branch_of": None, "bank_branch": None, "police_station": None}),
    ],
)
def test_summary_jurisdiction_follows_who_deposited_the_cheque(
    filer, establishment, deposited, basis
):
    """The complainant's branch when the payee deposited the cheque, else cheque 1's (JUR-1)."""
    case = make_case(filer, establishment)
    # The drawer's police station is asked once for the case, so a second cheque
    # drawn on another branch does not change the branch shown (SYN-23).
    add_cheque(case, 2)
    second = CaseEvidence.objects.get(case=case, evidence_type=EvidenceType.CHEQUE, ordinal=2)
    second.evidence_info = {**second.evidence_info, "bank_branch": "Aluva"}
    second.save()
    row = ports.detail(case)
    # Both bases stored, as when the filer changed the answer: only the one that applies is shown.
    row.jurisdiction_limitation = {
        **row.jurisdiction_limitation,
        "cheque_deposited_by_payee": deposited,
        "payee_bank_branch": "MG Road",
        "payee_bank_police_station": "Kochi South",
        "drawer_bank_police_station": "Ernakulam Central",
    }
    row.save()

    summary = case_selectors.get_registration_summary(case)
    assert summary["cause_of_action"]["jurisdiction"] == basis


def test_summary_lists_each_party_and_the_persons_responsible(case):
    """Every complainant and accused in filing order; an institution once (SYN-1/2, SYN-2a)."""
    CaseParticipant.objects.filter(case=case).delete()
    beta = make_institution(entity_name="Beta Finance Ltd")
    acme = make_institution(entity_name="Acme Traders Pvt Ltd")
    add_party(case, ParticipantRole.COMPLAINANT, "Prateek", 1)
    add_institution_party(case, ParticipantRole.COMPLAINANT, 2, acme, "Ravi Kumar", "Director")
    add_institution_party(case, ParticipantRole.ACCUSED, 1, beta, "Anil Menon", "Managing Director")
    add_party(case, ParticipantRole.ACCUSED, "Deepak", 2)
    add_institution_party(case, ParticipantRole.ACCUSED, 3, beta, "Priya Nair")
    # A PoA holder is not a party here.
    add_party(case, ParticipantRole.POA_HOLDER, "Holder", 1)

    assert case_selectors.get_registration_summary(case)["parties"] == {
        "complainants": [
            {"type": "INDIVIDUAL", "name": "Prateek"},
            {"type": "INSTITUTION", "name": "Acme Traders Pvt Ltd"},
        ],
        "accused": [
            {
                "type": "INSTITUTION",
                "name": "Beta Finance Ltd",
                "persons_responsible": [
                    {"name": "Anil Menon", "designation": "Managing Director"},
                    {"name": "Priya Nair", "designation": None},
                ],
            },
            {"type": "INDIVIDUAL", "name": "Deepak", "persons_responsible": []},
        ],
    }


@pytest.mark.parametrize("delivered", [True, False])
def test_summary_says_what_became_of_the_notice(filer, establishment, delivered):
    """Its delivery date and reply when delivered, else its return date and reason (LDN-5)."""
    case = make_case(filer, establishment, delivered=delivered)
    notice = CaseEvidence.objects.get(case=case, evidence_type=EvidenceType.LEGAL_DEMAND_NOTICE)
    # Both answers stored, as when the filer changed it: only the one that applies is shown.
    notice.evidence_info.update(
        dispatch_date="2025-12-20",
        delivery_date="2025-12-24",
        accused_replied=True,
        return_date="2026-01-01",
        non_delivery_reason="UNCLAIMED",
    )
    notice.save()

    summary = case_selectors.get_registration_summary(case)
    assert summary["demand_notices"] == [
        {
            "dispatched_on": "2025-12-20",
            "mode": "REGISTERED_POST",
            "mode_label": ModeOfService.REGISTERED_POST.label,
            "tracking_number": None,
            "delivered": delivered,
            "delivered_on": "2025-12-24" if delivered else None,
            "replied": True if delivered else None,
            "returned_on": None if delivered else "2026-01-01",
            "non_delivery_reason": None if delivered else "UNCLAIMED",
            "non_delivery_reason_label": None if delivered else NonDeliveryReason.UNCLAIMED.label,
        }
    ]


def test_summary_states_the_dates_of_the_cheque_and_of_the_cause_of_action(case):
    """The cheque's dates and return reason (SYN-4, SYN-10…12), and JUR-9 (SYN-22)."""
    cheque, memo = (
        CaseEvidence.objects.get(case=case, evidence_type=kind).evidence_info
        for kind in (EvidenceType.CHEQUE, EvidenceType.RETURN_MEMO)
    )
    row = ports.detail(case)
    row.jurisdiction_limitation = {
        **row.jurisdiction_limitation,
        "cause_of_action_date": "2026-01-09",
    }
    row.save()

    summary = case_selectors.get_registration_summary(case)
    assert summary["cheques"][0]["cheque_date"] == cheque["cheque_date"]
    assert summary["cheques"][0]["dishonour"] == {
        "presented_on": memo["presentation_date"],
        "returned_on": memo["return_date"],
        "return_reason": "FUNDS_INSUFFICIENT",
        "return_reason_label": ReturnReason.FUNDS_INSUFFICIENT.label,
    }
    assert summary["cause_of_action"]["arose_on"] == "2026-01-09"


@pytest.mark.parametrize(
    ("pending", "listed"),
    [(True, [{"court": "JFCM-I, Ernakulam", "case_number": "CC 12/2025"}]), (False, [])],
)
def test_summary_lists_other_complaints_only_when_pending(case, pending, listed):
    """Each one's court and case number (JUR-7, JUR-8); none once the filer answers No."""
    row = ports.detail(case)
    row.jurisdiction_limitation = {
        **row.jurisdiction_limitation,
        "other_complaints_pending": pending,
        # Stored either way, as when the filer changed the answer to No.
        "other_complaints": [{"court": "JFCM-I, Ernakulam", "case_number": "CC 12/2025"}],
    }
    row.save()

    cause = case_selectors.get_registration_summary(case)["cause_of_action"]
    assert (cause["other_complaints_pending"], cause["other_complaints"]) == (pending, listed)


def test_summary_serializer_renders_the_summary_unchanged(case):
    """The shape Swagger documents drops and changes nothing; a whole amount stays whole."""
    beta = make_institution(entity_name="Beta Finance Ltd")
    add_institution_party(case, ParticipantRole.ACCUSED, 2, beta, "Anil Menon", "Managing Director")
    row = ports.detail(case)
    row.jurisdiction_limitation = {
        **row.jurisdiction_limitation,
        "other_complaints_pending": True,
        "other_complaints": [{"court": "JFCM-I, Ernakulam", "case_number": "CC 12/2025"}],
    }
    row.save()

    summary = case_selectors.get_registration_summary(case)
    rendered = RegistrationSummarySerializer(summary).data
    assert rendered == summary
    cheque = rendered["cheques"][0]
    assert isinstance(cheque["amount"], int)
    assert cheque["drawn_on"] == {"bank": "SBI", "branch": "Kochi", "account_number": "30012345678"}


def test_rows_for_a_registration_send_back_and_a_registration(
    case, officer, registerer, filer, establishment
):
    rounds.forward(case.pk, officer)
    rounds.registration_send_back(case.pk, registerer, "Re-check the affidavit.")
    _, rows = list_rows(officer, tab="advocate")
    assert (rows[0]["stage"], rows[0]["reason"]) == ("SENT_BACK", "Sent back at registration")

    registered = make_case(filer, establishment, filing_number="F/EST/2026/00007")
    rounds.forward(registered.pk, officer)
    rounds.register(registered.pk, registerer)
    # The row follows the round's decision, not the case status.
    Case.objects.filter(pk=registered.pk).update(status=CaseStatus.UNDER_SCRUTINY)
    _, rows = list_rows(officer, tab="closed")
    assert [(row["stage"], row["reason"]) for row in rows] == [
        ("REGISTERED", f"CC/1/{timezone.now().year}")
    ]


# Edges of the read models


def test_actions_need_an_open_round_and_the_stage_actions(case, officer, registerer):
    scrutiny = {action.code for action in actions.SCRUTINY_STAGE}
    registration_codes = {action.code for action in actions.REGISTRATION_STAGE}
    round_ = open_round(case)
    assert selectors.allowed_actions(round_, registration_codes) == []
    rounds.forward(case.pk, officer)
    round_.refresh_from_db()
    assert selectors.allowed_actions(round_, scrutiny) == []
    registration = open_round(case)
    assert selectors.allowed_actions(registration, scrutiny) == []


def test_each_action_is_offered_on_its_own(case):
    round_ = open_round(case)
    assert selectors.allowed_actions(round_, {actions.SEND_BACK.code}) == ["start", "send_back"]
    # Choosing the courtroom is part of Forward, not an action of its own (SCR-16).
    assert selectors.allowed_actions(round_, {actions.FORWARD.code}) == ["start", "forward"]
    assert selectors.allowed_actions(round_, {actions.FLAG.code, actions.FORWARD.code}) == [
        "start",
        "flag",
        "forward",
    ]
    # Registering alone is not a scrutiny duty.
    assert selectors.allowed_actions(round_, {actions.REGISTER.code}) == []


def test_lists_filter_by_establishment(case, officer, registerer, filer, establishment):
    elsewhere = make_establishment("OTHER", "Other court")
    other = place_at(make_case(filer, elsewhere, filing_number="F/OTH/2026/00001"), elsewhere)
    assert open_round(other).establishment_id == elsewhere.pk
    _, rows = list_rows(officer, establishment_ids=[establishment.pk])
    assert [row["case_id"] for row in rows] == [case.pk]
    _, rows = list_rows(officer, establishment_ids=[establishment.pk, elsewhere.pk])
    assert {row["case_id"] for row in rows} == {case.pk, other.pk}

    rounds.forward(case.pk, officer)
    found = selectors.registration_list(
        registerer, establishment_ids=[establishment.pk], search="00001"
    )
    assert [round_.case_id for round_ in found] == [case.pk]
    assert not selectors.registration_list(registerer, establishment_ids=[elsewhere.pk])


def test_rescrutiny_after_a_registration_send_back_has_no_reason(case, officer, registerer, filer):
    rounds.forward(case.pk, officer)
    rounds.registration_send_back(case.pk, registerer, "Re-check the affidavit.")
    correct_amount(case, filer, 2)
    responses.submit_correction(case.pk, filer)
    enter(case, CaseStatus.UNDER_SCRUTINY)
    _, rows = list_rows(officer)
    assert (rows[0]["stage"], rows[0]["reason"]) == ("AWAITING_RESCRUTINY", "")


def test_detail_lists_oaths_where_the_state_requires_them(case, officer, monkeypatch):
    oath = {"id": "O1", "complainant": "Prateek"}
    monkeypatch.setattr(ports, "oath_required", lambda case: True)
    monkeypatch.setattr(ports, "oaths", lambda case: [oath])
    assert selectors.scrutiny_detail(case, open_round(case), officer)["oaths"] == [oath]


def test_list_names_parties_and_advocate(case):
    CaseParticipant.objects.filter(case=case).delete()
    first = add_party(case, ParticipantRole.COMPLAINANT, "Prateek", 1)
    add_party(case, ParticipantRole.COMPLAINANT, "Asha", 2)
    add_party(case, ParticipantRole.ACCUSED, "Deepak", 1)
    advocate = AdvocateProfile.objects.create(
        user=make_user(name="Meera Nair"),
        bar_registration_id="KL/1/2020",
        approval_status=ApprovalStatus.ACCEPTED,
    )
    Representation.objects.create(case=case, advocate=advocate, case_participant=first)
    summary = case_selectors.get_case_summaries([case.pk])[case.pk]
    assert (summary["parties"], summary["advocate"]) == (
        "Prateek and others v. Deepak",
        "Adv. Meera Nair",
    )


def test_list_names_an_institution_once_by_its_own_name(case):
    """Not by the person acting for it, nor once per person responsible (SYN-1/2)."""
    CaseParticipant.objects.filter(case=case).delete()
    acme = make_institution(entity_name="Acme Traders Pvt Ltd")
    beta = make_institution(entity_name="Beta Finance Ltd")
    add_institution_party(case, ParticipantRole.COMPLAINANT, 1, acme, "Ravi Kumar", "Director")
    add_institution_party(case, ParticipantRole.ACCUSED, 1, beta, "Anil Menon", "Managing Director")
    add_institution_party(case, ParticipantRole.ACCUSED, 2, beta, "Priya Nair")

    def parties():
        return case_selectors.get_case_summaries([case.pk])[case.pk]["parties"]

    assert parties() == "Acme Traders Pvt Ltd v. Beta Finance Ltd"
    add_party(case, ParticipantRole.ACCUSED, "Deepak", 3)
    assert parties() == "Acme Traders Pvt Ltd v. Beta Finance Ltd and others"


def test_search_finds_an_institution_by_its_own_name(case, officer, registerer, establishment):
    """The name the list shows, or the person acting for it (spec 0024 #7.1)."""
    CaseParticipant.objects.filter(case=case).delete()
    acme = make_institution(entity_name="Acme Traders Pvt Ltd")
    add_institution_party(case, ParticipantRole.COMPLAINANT, 1, acme, "Ravi Kumar", "Director")
    add_party(case, ParticipantRole.ACCUSED, "Deepak", 1)

    for text in ("acme traders", "Ravi"):
        counts, rows = list_rows(officer, search=text)
        assert ([row["case_id"] for row in rows], counts["registry"]) == ([case.pk], 1)
    assert list_rows(officer, search="Beta")[1] == []

    rounds.forward(case.pk, officer)
    found = selectors.registration_list(
        registerer, establishment_ids=[establishment.pk], search="acme traders"
    )
    assert [round_.case_id for round_ in found] == [case.pk]


def test_history_names_the_routing_reason(case):
    ScrutinyRound.objects.filter(case=case).delete()
    rounds.open_round(case, routing_reason=RoutingReason.RANDOM_CHECK)
    entries = selectors.history(case)["entries"]
    assert entries[1]["text"] == "Routed to scrutiny · Random check"


def test_history_has_no_open_items_once_settled(case, officer, filer):
    send_back_and_resubmit(case, officer, filer)
    rounds.forward(case.pk, officer)
    assert selectors.history(case)["summary"] == "3 rounds"


def test_history_through_registration(case, officer, registerer, filer, establishment):
    rounds.forward(case.pk, officer)
    rounds.registration_send_back(case.pk, registerer, "Re-check the affidavit.")
    correct_amount(case, filer, 2)
    responses.submit_correction(case.pk, filer)
    enter(case, CaseStatus.UNDER_SCRUTINY)
    room = add_courtroom(establishment, "Courtroom 1")
    rounds.forward(case.pk, officer, courtroom_id=room.pk)
    rounds.register(case.pk, registerer)
    case.refresh_from_db()
    entries = selectors.history(case)["entries"]
    returned = next(e for e in entries if e["kind"] == "SENT_BACK_AT_REGISTRATION")
    assert returned["comment"] == "Re-check the affidavit."
    assert [e["text"] for e in entries if e["kind"] in ("FORWARDED", "REGISTERED")] == [
        "Forwarded · Main courtroom",
        "Forwarded · Courtroom 1",
        f"Registered · CC/1/{timezone.now().year} · Courtroom 1",
    ]


def test_corrections_show_only_items_sent_to_the_filer(case, officer):
    withdrawn = draft_field(case, officer, "CHQ-2[0]")[0]
    flags.withdraw(case.pk, withdrawn.pk, officer)
    draft_field(case, officer, "PRY-2")
    round_ = rounds.send_back(case.pk, officer)
    # Send back raises every draft; one can only be added after it by hand, in the admin.
    ScrutinyFlag.objects.create(
        round=round_,
        target_type=FlagTarget.SECTION,
        target_ref="LDN",
        target_label="Notice",
        section_id="LDN",
        note="Court's own note.",
        status=FlagStatus.DRAFT,
    )
    case.refresh_from_db()
    assert [item["target_ref"] for item in selectors.corrections(case)["flags"]] == ["PRY-2"]


def test_anonymous_holds_no_court_action(case, establishment):
    assert permissions.actions_held(AnonymousUser(), establishment.pk) == frozenset()
    with pytest.raises(NotFound):
        permissions.court_case(case.pk, AnonymousUser())


def test_unknown_case_is_not_found_for_the_filing_side(filer):
    with pytest.raises(NotFound):
        permissions.filing_case(uuid.uuid4(), filer)
