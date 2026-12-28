"""Answering every flag, raising again and settling at the decision (spec 0024 #4.5, #5.2, #5.3, #10)."""

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.api.errors import BusinessError
from apps.cases.models import CaseEvidence, CaseStatus
from apps.cases.services import services as case_services
from apps.cases.services.case_types import EvidenceType
from apps.cases.signals import case_oath_recorded
from apps.scrutiny import ports, selectors
from apps.scrutiny.enums import DocumentIssue, FlagStatus, FlagTarget, ResponseKind
from apps.scrutiny.models import ScrutinyRound
from apps.scrutiny.serializers import HistorySerializer, ScrutinyDetailSerializer
from apps.scrutiny.services import flags, responses, rounds

from .factories import code, correct_amount, draft_field, enter, open_round

pytestmark = pytest.mark.django_db

FLAGGED_AMOUNT = 5205000


@pytest.fixture
def in_memory_files(settings):
    settings.STORAGES = {
        **settings.STORAGES,
        "files": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
    }


def flag_document(case, officer, document, **kwargs):
    return flags.draft(
        case.pk,
        officer,
        target_type=FlagTarget.DOCUMENT,
        target_ref=str(document.pk),
        reason_code=DocumentIssue.BLURRY_UNREADABLE,
        **kwargs,
    )[0]


def replace(document_id, filer):
    upload = SimpleUploadedFile("scan.pdf", b"%PDF-1.4 fake", "application/pdf")
    return case_services.replace_document(document_id, filer, upload)


def resubmit(case, filer):
    responses.submit_correction(case.pk, filer)
    enter(case, CaseStatus.UNDER_SCRUTINY)


def status_of(flag):
    flag.refresh_from_db()
    return flag.status


# Responses (#5.2)


def test_setting_the_flagged_value_back_unanswers_the_flag(case, officer, filer):
    flag = draft_field(case, officer, "CHQ-2[0]")[0]
    assert flag.value_at_flag == FLAGGED_AMOUNT
    rounds.send_back(case.pk, officer)
    correct_amount(case, filer)
    assert status_of(flag) == FlagStatus.RESPONDED
    correct_amount(case, filer, FLAGGED_AMOUNT)
    assert status_of(flag) == FlagStatus.RAISED
    assert flag.responses.count() == 2
    correct_amount(case, filer, 1)
    assert status_of(flag) == FlagStatus.RESPONDED


def test_a_section_flag_is_not_unanswered_by_a_value(case, officer, filer):
    flag = flags.draft(
        case.pk, officer, target_type=FlagTarget.SECTION, target_ref="CHQ", note="x"
    )[0]
    rounds.send_back(case.pk, officer)
    responses.record_field_change(case.pk, None, "CHQ", None, None, filer)
    assert status_of(flag) == FlagStatus.RESPONDED


def test_a_second_replacement_is_recorded(case, officer, filer, document, in_memory_files):
    flag = flag_document(case, officer, document)
    rounds.send_back(case.pk, officer)
    first = replace(document.pk, filer)
    second = replace(first.pk, filer)
    assert status_of(flag) == FlagStatus.RESPONDED
    assert [response.document_id for response in flag.responses.all()] == [first.pk, second.pk]


def test_a_replacement_after_an_explanation_is_recorded(
    case, officer, filer, document, in_memory_files
):
    flag = flag_document(case, officer, document)
    rounds.send_back(case.pk, officer)
    first = replace(document.pk, filer)
    responses.explain(case.pk, flag.pk, filer, "This is the clearest scan.")
    second = replace(first.pk, filer)
    assert [response.kind for response in flag.responses.all()] == [
        ResponseKind.REUPLOADED,
        ResponseKind.EXPLAINED,
        ResponseKind.REUPLOADED,
    ]
    assert flag.responses.last().document_id == second.pk


def test_putting_the_flagged_document_back_unanswers_the_flag(
    case, officer, filer, document, in_memory_files
):
    flag = flag_document(case, officer, document)
    rounds.send_back(case.pk, officer)
    upload = replace(document.pk, filer)
    assert status_of(flag) == FlagStatus.RESPONDED
    # cases has no restore yet; it would announce the original replacing the upload.
    responses.record_document_replaced(case.pk, upload.pk, document.pk, filer)
    assert status_of(flag) == FlagStatus.RAISED


@pytest.fixture
def oaths(monkeypatch):
    monkeypatch.setattr(ports, "oath_required", lambda case: True)
    monkeypatch.setattr(
        ports,
        "oaths",
        lambda case: [
            {"id": "oath-1", "complainant": "Prateek"},
            {"id": "oath-2", "complainant": "Asha"},
        ],
    )


@pytest.fixture
def signing(monkeypatch):
    """Capture the oaths scrutiny asks cases to record again at signing."""
    sent = []

    def send_to_signing(case, oaths_to_record=()):
        sent.append(list(oaths_to_record))
        case.status = CaseStatus.PENDING_SIGN
        case.save()

    monkeypatch.setattr(ports, "send_to_signing", send_to_signing)
    return sent


def flag_oath(case, officer, oath_id="oath-1"):
    return flags.draft(
        case.pk, officer, target_type=FlagTarget.OATH, target_ref=oath_id, note="Inaudible."
    )[0]


def kinds(flag):
    return [response.kind for response in flag.responses.all()]


def test_a_recording_during_correction_does_not_answer_an_oath(case, officer, filer, oaths):
    flag = flag_oath(case, officer)
    rounds.send_back(case.pk, officer)
    case_oath_recorded.send(sender=None, case_id=case.pk, oath_id="oath-1", actor=filer)
    assert status_of(flag) == FlagStatus.RAISED
    assert kinds(flag) == []


def test_record_again_at_signing_answers_an_oath(case, officer, filer, oaths):
    flag = flag_oath(case, officer)
    rounds.send_back(case.pk, officer)
    responses.will_rerecord(case.pk, flag.pk, filer)
    assert status_of(flag) == FlagStatus.RESPONDED
    # Switching to keep as filed and back keeps the latest answer.
    responses.explain(case.pk, flag.pk, filer, "The recording is clear.")
    responses.will_rerecord(case.pk, flag.pk, filer)
    assert status_of(flag) == FlagStatus.RESPONDED
    assert kinds(flag) == [
        ResponseKind.WILL_RERECORD,
        ResponseKind.EXPLAINED,
        ResponseKind.WILL_RERECORD,
    ]


def test_only_an_oath_flag_is_recorded_again(case, officer, filer):
    flag = draft_field(case, officer, "CHQ-2[0]")[0]
    rounds.send_back(case.pk, officer)
    with pytest.raises(BusinessError) as excinfo:
        responses.will_rerecord(case.pk, flag.pk, filer)
    assert code(excinfo) == "E09023"
    assert status_of(flag) == FlagStatus.RAISED


def test_resubmission_asks_only_for_the_oaths_to_record_again(case, officer, filer, oaths, signing):
    again = flag_oath(case, officer, "oath-1")
    kept = flag_oath(case, officer, "oath-2")
    rounds.send_back(case.pk, officer)
    responses.explain(case.pk, again.pk, filer, "Clear.")
    responses.will_rerecord(case.pk, again.pk, filer)
    responses.will_rerecord(case.pk, kept.pk, filer)
    responses.explain(case.pk, kept.pk, filer, "The recording is clear.")
    responses.submit_correction(case.pk, filer)
    assert signing == [["oath-1"]]


def test_the_oath_recorded_at_signing_is_noted_on_its_flag(case, officer, filer, oaths, signing):
    again = flag_oath(case, officer, "oath-1")
    kept = flag_oath(case, officer, "oath-2")
    rounds.send_back(case.pk, officer)
    responses.will_rerecord(case.pk, again.pk, filer)
    responses.explain(case.pk, kept.pk, filer, "The recording is clear.")
    responses.submit_correction(case.pk, filer)
    for oath_id in ("oath-1", "oath-2", "other"):
        case_oath_recorded.send(sender=None, case_id=case.pk, oath_id=oath_id, actor=filer)
    assert (status_of(again), kinds(again)) == (
        FlagStatus.RESPONDED,
        [ResponseKind.WILL_RERECORD, ResponseKind.RERECORDED],
    )
    # Kept as filed: a recording is not asked for, and one made anyway is not noted.
    assert kinds(kept) == [ResponseKind.EXPLAINED]
    # A second recording of the same oath is not noted twice.
    case_oath_recorded.send(sender=None, case_id=case.pk, oath_id="oath-1", actor=filer)
    assert kinds(again) == [ResponseKind.WILL_RERECORD, ResponseKind.RERECORDED]


def test_a_first_recording_is_ignored(case, filer):
    case_oath_recorded.send(sender=None, case_id=case.pk, oath_id="oath-1", actor=filer)


# Resubmission (#5.3)


def test_resubmission_lists_every_unanswered_flag(case, officer, filer):
    amount = draft_field(case, officer, "CHQ-2[0]")[0]
    prayer = flags.draft(
        case.pk, officer, target_type=FlagTarget.SECTION, target_ref="PRY", note="x"
    )[0]
    rounds.send_back(case.pk, officer)
    correct_amount(case, filer)
    with pytest.raises(BusinessError) as excinfo:
        responses.submit_correction(case.pk, filer)
    assert code(excinfo) == "E09022"
    assert str(prayer.pk) in str(excinfo.value.detail)
    assert str(amount.pk) not in str(excinfo.value.detail)


def test_chain_dates_are_answered_with_their_source(case, officer, filer):
    created = draft_field(case, officer, "CHQ-9[0]")
    source, marked = created[0], created[1:]
    assert marked and all(flag.auto_marked_by == source for flag in marked)
    rounds.send_back(case.pk, officer)
    assert {flag.pk for flag in responses.unanswered_flags(open_or_last(case))} == {
        flag.pk for flag in created
    }
    responses.explain(case.pk, source.pk, filer, "The date is right.")
    assert responses.unanswered_flags(open_or_last(case)) == []
    responses.submit_correction(case.pk, filer)


def open_or_last(case):
    return ScrutinyRound.objects.filter(case=case).order_by("-created_at").first()


# Raise again (#4.5)


def answered_and_back(case, officer, filer, ref="CHQ-2[0]"):
    flag = draft_field(case, officer, ref)[0]
    rounds.send_back(case.pk, officer)
    responses.explain(case.pk, flag.pk, filer, "It is right.")
    resubmit(case, filer)
    return flag


def test_raise_again_measures_from_the_value_now(case, officer, filer):
    flag = draft_field(case, officer, "CHQ-2[0]")[0]
    rounds.send_back(case.pk, officer)
    correct_amount(case, filer)
    resubmit(case, filer)
    (again,) = flags.raise_again(case.pk, flag.pk, officer)
    assert (again.value_at_flag, again.note, again.carried_from) == (5025000, flag.note, flag)
    assert again.status == FlagStatus.DRAFT
    flags.withdraw(case.pk, again.pk, officer)  # withdrawing undoes the raise
    rounds.forward(case.pk, officer)
    assert status_of(flag) == FlagStatus.RESOLVED


def test_raise_again_takes_a_new_note_and_refuses_a_duplicate(case, officer, filer):
    flag = answered_and_back(case, officer, filer)
    (again,) = flags.raise_again(case.pk, flag.pk, officer, note=" Still differs. ")
    assert again.note == "Still differs."
    with pytest.raises(BusinessError) as excinfo:
        flags.raise_again(case.pk, flag.pk, officer)
    assert code(excinfo) == "E09009"
    flags.withdraw(case.pk, again.pk, officer)
    draft_field(case, officer, "CHQ-2[0]")
    with pytest.raises(BusinessError) as excinfo:
        flags.raise_again(case.pk, flag.pk, officer)
    assert code(excinfo) == "E09009"


def test_only_the_previous_rounds_flags_can_be_raised_again(case, officer, filer):
    first = answered_and_back(case, officer, filer)
    second = draft_field(case, officer, "CHQ-1[0]")[0]
    rounds.send_back(case.pk, officer)
    responses.explain(case.pk, second.pk, filer, "It is right.")
    resubmit(case, filer)
    assert status_of(first) == FlagStatus.RESOLVED
    with pytest.raises(BusinessError) as excinfo:
        flags.raise_again(case.pk, first.pk, officer)
    assert code(excinfo) == "E09021"
    flags.raise_again(case.pk, second.pk, officer)


def test_nothing_from_a_registration_send_back_is_raised_again(case, officer, registerer, filer):
    flag = answered_and_back(case, officer, filer)
    rounds.forward(case.pk, officer)
    rounds.registration_send_back(case.pk, registerer, "Re-check the affidavit.")
    correct_amount(case, filer, 2)
    case.refresh_from_db()
    resubmit(case, filer)
    with pytest.raises(BusinessError) as excinfo:
        flags.raise_again(case.pk, flag.pk, officer)
    assert code(excinfo) == "E09021"


def test_a_document_raised_again_targets_the_latest_upload(
    case, officer, filer, document, in_memory_files
):
    flag = flag_document(case, officer, document)
    rounds.send_back(case.pk, officer)
    new = replace(document.pk, filer)
    resubmit(case, filer)
    (again,) = flags.raise_again(case.pk, flag.pk, officer)
    assert (again.target_ref, again.reason_code) == (str(new.pk), DocumentIssue.BLURRY_UNREADABLE)
    rounds.send_back(case.pk, officer)
    case.refresh_from_db()
    newer = replace(new.pk, filer)
    assert status_of(again) == FlagStatus.RESPONDED
    assert again.responses.get().document_id == newer.pk


def test_a_document_explained_after_its_upload_is_raised_again_on_the_upload(
    case, officer, filer, document, in_memory_files
):
    flag = flag_document(case, officer, document)
    rounds.send_back(case.pk, officer)
    new = replace(document.pk, filer)
    responses.explain(case.pk, flag.pk, filer, "This is the clearest scan.")
    resubmit(case, filer)
    (again,) = flags.raise_again(case.pk, flag.pk, officer)
    assert again.target_ref == str(new.pk)


def test_a_linked_issue_is_relinked_only_when_raised_again_too(case, officer, filer, document):
    field_flag, issue = flags.draft(
        case.pk,
        officer,
        target_type=FlagTarget.FIELD,
        target_ref="CHQ-2[0]",
        note="Amount differs.",
        document_issue={"document_id": str(document.pk), "reason_code": DocumentIssue.OTHER},
    )
    rounds.send_back(case.pk, officer)
    responses.explain(case.pk, field_flag.pk, filer, "It is right.")
    responses.explain(case.pk, issue.pk, filer, "It is legible.")
    resubmit(case, filer)
    (field_again,) = flags.raise_again(case.pk, field_flag.pk, officer)
    assert field_again.linked_flag is None
    (issue_again,) = flags.raise_again(case.pk, issue.pk, officer)
    field_again.refresh_from_db()
    assert (field_again.linked_flag, issue_again.linked_flag) == (issue_again, field_again)


# Settling the previous round (#4.5)


def test_send_back_settles_the_previous_round(case, officer, filer):
    kept = draft_field(case, officer, "CHQ-2[0]")[0]
    accepted = draft_field(case, officer, "CHQ-1[0]", note="Date differs.")[0]
    rounds.send_back(case.pk, officer)
    responses.explain(case.pk, kept.pk, filer, "It is right.")
    for flag in open_or_last(case).flags.filter(auto_marked_by__isnull=False):
        assert flag.auto_marked_by == accepted
    responses.explain(case.pk, accepted.pk, filer, "It is right.")
    resubmit(case, filer)

    (again,) = flags.raise_again(case.pk, kept.pk, officer)
    new = draft_field(case, officer, "LDN-2[0]")[0]
    rounds.send_back(case.pk, officer)
    assert status_of(kept) == FlagStatus.CARRIED
    assert status_of(accepted) == FlagStatus.RESOLVED
    assert accepted.resolved_by == officer
    assert (status_of(again), status_of(new)) == (FlagStatus.RAISED, FlagStatus.RAISED)
    assert set(ports.correction_scope(case)["fields"]) >= {"CHQ-2[0]", "LDN-2[0]"}
    assert "CHQ-1[0]" not in ports.correction_scope(case)["fields"]

    responses.explain(case.pk, again.pk, filer, "Still right.")
    responses.explain(case.pk, new.pk, filer, "Right.")
    resubmit(case, filer)
    rounds.forward(case.pk, officer)
    for flag in (kept, again, new):
        flag.refresh_from_db()
        assert (flag.status, flag.resolved_by) == (FlagStatus.RESOLVED, officer)
    assert kept.resolved_at == again.resolved_at


def test_register_at_scrutiny_settles_the_previous_round(case, officer, officer_registerer, filer):
    flag = draft_field(case, officer_registerer, "CHQ-2[0]")[0]
    rounds.send_back(case.pk, officer_registerer)
    correct_amount(case, filer)
    resubmit(case, filer)
    rounds.register_at_scrutiny(case.pk, officer_registerer)
    flag.refresh_from_db()
    assert (flag.status, flag.resolved_by) == (FlagStatus.RESOLVED, officer_registerer)


# What the correction changed (SCR-17)


def notice_of(case):
    return CaseEvidence.objects.active().get(
        case=case, evidence_type=EvidenceType.LEGAL_DEMAND_NOTICE, ordinal=1
    )


def changed_fields(case, officer):
    """Return the detail's ``field_changes`` as ``{ref: (before, after)}``, in their order."""
    detail = selectors.scrutiny_detail(case, open_round(case), officer)
    listed = ScrutinyDetailSerializer(detail).data["field_changes"]
    return {item["ref"]: (item["before"], item["after"]) for item in listed}


def answer_the_rest(case, filer):
    for flag in responses.unanswered_flags(ScrutinyRound.objects.filter(case=case).last()):
        responses.explain(case.pk, flag.pk, filer, "As filed.")


def change_return_reason(case, filer, reason):
    memo = CaseEvidence.objects.active().get(
        case=case, evidence_type=EvidenceType.RETURN_MEMO, ordinal=1
    )
    info = {**memo.evidence_info, "return_reason": reason}
    case_services.update_evidence(memo, filer, evidence_info=info)


def test_a_drop_down_reads_as_its_label_before_and_after(case, officer, filer):
    """The code stays next to it, wherever the flagged and corrected values are shown."""
    draft_field(case, officer, "CHQ-10[0]")
    rounds.send_back(case.pk, officer)
    change_return_reason(case, filer, "ACCOUNT_CLOSED")
    resubmit(case, filer)

    detail = ScrutinyDetailSerializer(
        selectors.scrutiny_detail(case, open_round(case), officer)
    ).data
    flag = detail["flags"]["raised_last_round"][0]
    assert (flag["value_at_flag"], flag["value_at_flag_label"]) == (
        "FUNDS_INSUFFICIENT",
        "Funds insufficient",
    )
    response = flag["responses"][0]
    assert (response["value_after"], response["value_after_label"]) == (
        "ACCOUNT_CLOSED",
        "Account closed",
    )
    change = detail["field_changes"][0]
    assert (change["before"], change["before_label"]) == (
        "FUNDS_INSUFFICIENT",
        "Funds insufficient",
    )
    assert (change["after"], change["after_label"]) == ("ACCOUNT_CLOSED", "Account closed")

    history = HistorySerializer(selectors.history(case)).data
    sent_back = next(entry for entry in history["entries"] if entry["kind"] == "SENT_BACK")
    assert sent_back["items"][0]["value_at_flag_label"] == "Funds insufficient"


def test_a_correction_under_a_section_flag_has_no_label(case, officer, filer):
    flag = flags.draft(
        case.pk, officer, target_type=FlagTarget.SECTION, target_ref="CHQ", note="Check these."
    )[0]
    rounds.send_back(case.pk, officer)
    change_return_reason(case, filer, "ACCOUNT_CLOSED")
    response = selectors.response_view(flag.responses.get())
    assert (response["value_after"], response["value_after_label"]) == ("ACCOUNT_CLOSED", None)


def test_a_first_scrutiny_has_no_field_changes(case, officer):
    assert changed_fields(case, officer) == {}


def test_field_changes_show_the_values_an_answer_cleared_and_opened(case, officer, filer):
    """Only "Delivered?" is flagged; the dates that went and came with it are shown too."""
    served = notice_of(case).evidence_info["delivery_date"]
    draft_field(case, officer, "LDN-5[0]")
    rounds.send_back(case.pk, officer)
    info = {**notice_of(case).evidence_info, "is_delivered": False}
    info.update(return_date=served, non_delivery_reason="REFUSED")
    case_services.update_evidence(notice_of(case), filer, evidence_info=info)
    answer_the_rest(case, filer)
    resubmit(case, filer)

    changes = changed_fields(case, officer)

    assert list(changes) == ["LDN-5[0]", "LDN-6[0]", "LDN-7[0]", "LDN-8[0]"]
    assert changes == {
        "LDN-5[0]": (True, False),
        "LDN-6[0]": (served, None),
        "LDN-7[0]": (None, served),
        "LDN-8[0]": (None, "REFUSED"),
    }
    item = selectors.scrutiny_detail(case, open_round(case), officer)["field_changes"][1]
    assert (item["label"], item["section_id"]) == ("Delivery of demand notice", "LDN")


def test_field_changes_compare_the_first_value_with_the_last(case, officer, filer):
    draft_field(case, officer, "CHQ-2[0]")
    draft_field(case, officer, "CHQ-3[0]")
    rounds.send_back(case.pk, officer)
    correct_amount(case, filer, 1)
    correct_amount(case, filer, 5025000)
    cheque = CaseEvidence.objects.active().get(case=case, evidence_type=EvidenceType.CHEQUE)
    for number in ("999999", "123456"):
        # Changed, then put back.
        case_services.update_evidence(
            cheque, filer, evidence_info={**cheque.evidence_info, "cheque_number": number}
        )
        cheque.refresh_from_db()
    answer_the_rest(case, filer)
    resubmit(case, filer)

    assert changed_fields(case, officer) == {"CHQ-2[0]": (FLAGGED_AMOUNT, 5025000)}


def test_field_changes_cover_sections_and_the_affidavit_in_form_order(case, officer, filer):
    row = ports.detail(case)
    complaints = [{"court": "JMFC Kochi", "case_number": "CC/1/2024"}]
    section = {
        **row.jurisdiction_limitation,
        "other_complaints_pending": True,
        "other_complaints": complaints,
    }
    row.jurisdiction_limitation = section
    row.save()
    for ref in ("PRY-4", "PRY-3", "JUR-6b"):
        draft_field(case, officer, ref)
    rounds.send_back(case.pk, officer)
    case_services.save_affidavit(case.pk, filer, "<p>Corrected.</p>")
    prayer = {**row.adr_other_prayer, "final_relief": "Convict the accused."}
    case_services.save_details_section(case.pk, filer, "adr_other_prayer", prayer)
    case_services.save_details_section(
        case.pk, filer, "jurisdiction_limitation", {**section, "other_complaints_pending": False}
    )
    case.refresh_from_db()
    resubmit(case, filer)
    case.refresh_from_db()

    changes = changed_fields(case, officer)

    assert list(changes) == ["JUR-6b", "JUR-7", "JUR-8", "PRY-3", "PRY-4"]
    assert changes["JUR-8"] == (["CC/1/2024"], [])
    assert changes["PRY-4"] == ("<p>The facts above are true.</p>", "<p>Corrected.</p>")


def test_field_changes_leave_out_a_value_that_never_applied(case, officer, filer):
    """A return date left on a delivered notice was never shown, so its going is not either."""
    notice = notice_of(case)
    notice.evidence_info = {**notice.evidence_info, "return_date": "2026-05-20"}
    notice.save()
    draft_field(case, officer, "LDN-4[0]")
    rounds.send_back(case.pk, officer)
    info = {**notice.evidence_info, "tracking_number": "RR000000000IN"}
    case_services.update_evidence(notice, filer, evidence_info=info)
    resubmit(case, filer)

    assert "return_date" not in notice_of(case).evidence_info
    assert changed_fields(case, officer) == {"LDN-4[0]": (None, "RR000000000IN")}


def test_field_changes_are_measured_from_the_last_send_back(case, officer, filer):
    draft_field(case, officer, "CHQ-2[0]")
    rounds.send_back(case.pk, officer)
    correct_amount(case, filer, 1)
    resubmit(case, filer)
    draft_field(case, officer, "CHQ-3[0]")
    sent_back = rounds.send_back(case.pk, officer)
    # With the filer again: nothing is listed until they resubmit.
    case.refresh_from_db()
    assert selectors.scrutiny_detail(case, sent_back, officer)["field_changes"] == []
    cheque = CaseEvidence.objects.active().get(case=case, evidence_type=EvidenceType.CHEQUE)
    info = {**cheque.evidence_info, "cheque_number": "999999"}
    case_services.update_evidence(cheque, filer, evidence_info=info)
    resubmit(case, filer)

    assert changed_fields(case, officer) == {"CHQ-3[0]": ("123456", "999999")}


def test_field_changes_list_each_value_of_an_added_and_a_removed_item(case, officer, filer):
    flags.draft(
        case.pk, officer, target_type=FlagTarget.SECTION, target_ref="LDN", note="Wrong notice."
    )
    rounds.send_back(case.pk, officer)
    old = notice_of(case)
    info = {**old.evidence_info, "tracking_number": "RR000000000IN"}
    case_services.add_evidence(
        case.pk, filer, evidence_type=EvidenceType.LEGAL_DEMAND_NOTICE, evidence_info=info
    )
    case_services.remove_evidence(old, filer)
    enter(case, CaseStatus.UNDER_SCRUTINY)

    changes = changed_fields(case, officer)

    assert changes["LDN-2[0]"] == (info["dispatch_date"], None)
    assert changes["LDN-2[1]"] == (None, info["dispatch_date"])
    assert "LDN-7[0]" not in changes
