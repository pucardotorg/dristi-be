"""Scrutiny, registration and filer-correction endpoints (spec 0024 #8, #10 API)."""

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APIClient

from apps.cases.models import Case, CaseDocument, CaseEvidence, CaseStatus
from apps.cases.services.case_types import DocumentType, EvidenceType
from apps.scrutiny import ports
from apps.scrutiny.enums import DocumentIssue, FlagStatus, FlagTarget, ResponseKind
from apps.scrutiny.services import flags
from apps.users.models import RegistrationStatus, Role, User

from .factories import (
    CASE_REGISTERER,
    SCRUTINY_OFFICER,
    add_courtroom,
    draft_field,
    grant,
    make_case,
    make_user,
    open_round,
)

pytestmark = pytest.mark.django_db


def client_for(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def error_codes(response):
    """Return a standard error body as ``{field: [code, ...]}`` (spec 0000 §9.1)."""
    codes = {}
    for error in response.json()["errors"]:
        codes.setdefault(error.get("field"), []).append(error["code"])
    return codes


def url(case, *parts):
    return "/".join(["/api/v1/scrutiny/cases", str(case.pk), *parts]) + "/"


def registration_url(case, *parts):
    return "/".join(["/api/v1/registration/cases", str(case.pk), *parts]) + "/"


def filer_url(case, *parts):
    return "/".join(["/api/v1/cases", str(case.pk), *parts]) + "/"


def version(case):
    case.refresh_from_db()
    return str(ports.workflow_version(case))


# Lists and reads


def test_scrutiny_list(case, officer):
    response = client_for(officer).get("/api/v1/scrutiny/cases/")
    assert response.status_code == 200
    body = response.json()
    assert (body["count"], body["counts"]) == (1, {"registry": 1, "advocate": 0, "closed": 0})
    row = body["results"][0]
    assert (row["case_id"], row["stage"], row["with"]) == (str(case.pk), "AWAITING_SCRUTINY", None)
    assert "meta" in body


def test_lists_need_a_court_role(case):
    # A citizen never gets this far (users test_employees, the employee gate).
    employee = User.objects.create_employee("+919800000103", "court-passphrase", name="Clerk")
    for path in ("/api/v1/scrutiny/cases/", "/api/v1/registration/cases/"):
        response = client_for(employee).get(path)
        assert (response.status_code, error_codes(response)) == (403, {None: ["E09008"]})


def test_employee_reaches_the_lists_without_accepting_terms(case, establishment):
    """The terms are asked of citizens only (spec 0042 #4, ``REG-06``)."""
    employee = User.objects.create_employee("+919800000101", "court-passphrase", name="Clerk")
    grant(employee, establishment, SCRUTINY_OFFICER, CASE_REGISTERER)
    assert employee.terms_version_accepted is None

    for path in ("/api/v1/scrutiny/cases/", "/api/v1/registration/cases/"):
        assert client_for(employee).get(path).status_code == 200


def test_citizen_without_current_terms_is_still_refused(case):
    citizen = User.objects.create_user(
        "+919800000102", role=Role.LITIGANT, registration_status=RegistrationStatus.COMPLETE
    )
    response = client_for(citizen).get("/api/v1/scrutiny/cases/")
    assert (response.status_code, error_codes(response)) == (403, {None: ["E01007"]})


def test_list_refuses_an_unknown_tab(case, officer):
    response = client_for(officer).get("/api/v1/scrutiny/cases/", {"tab": "archive"})
    assert (response.status_code, error_codes(response)) == (400, {"tab": ["E00005"]})


def test_detail_carries_its_version(case, officer):
    response = client_for(officer).get(url(case))
    assert response.status_code == 200
    assert response["ETag"] == f'"{response.json()["workflow_version"]}"'
    assert response.json()["allowed_actions"][0] == "start"


def test_outsiders_are_told_the_case_does_not_exist(case, filer):
    # One case's routes are not employee-gated, so a citizen gets 404 too (0040 A-1).
    for path in (url(case), url(case, "history"), registration_url(case)):
        response = client_for(filer).get(path)
        assert (response.status_code, error_codes(response)) == (404, {None: ["E00105"]})


# Flags


def test_draft_returns_the_marked_dates(case, officer):
    response = client_for(officer).post(
        url(case, "flags"),
        {"target_type": FlagTarget.FIELD, "target_ref": "CHQ-9[0]", "note": "Return date?"},
        format="json",
    )
    assert response.status_code == 201
    refs = [flag["target_ref"] for flag in response.json()["data"]]
    assert refs == ["CHQ-9[0]", "LDN-2[0]", "LDN-6[0]", "JUR-9", "JUR-10"]


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        (
            {"target_type": "FIELD", "target_ref": "XYZ-1[0]", "note": "x"},
            {"target_ref": ["E09003"]},
        ),
        ({"target_type": "SECTION", "target_ref": "LDN"}, {"note": ["E09004"]}),
        ({"target_type": "PARTY", "target_ref": "LDN", "note": "x"}, {"target_type": ["E00005"]}),
    ],
)
def test_draft_refusals(case, officer, body, expected):
    response = client_for(officer).post(url(case, "flags"), body, format="json")
    assert error_codes(response) == expected


def test_draft_needs_the_scrutiny_officer_role(case, registerer):
    response = client_for(registerer).post(
        url(case, "flags"), {"target_type": "SECTION", "target_ref": "LDN", "note": "x"}
    )
    assert (response.status_code, error_codes(response)) == (403, {None: ["E09008"]})


def test_edit_and_withdraw_a_draft(case, officer):
    flag = draft_field(case, officer, "CHQ-3[0]")[0]
    client = client_for(officer)
    response = client.patch(url(case, "flags", str(flag.pk)), {"note": "Amount?"}, format="json")
    assert (response.status_code, response.json()["note"]) == (200, "Amount?")
    response = client.delete(url(case, "flags", str(flag.pk)))
    assert response.status_code == 204
    flag.refresh_from_db()
    assert flag.status == FlagStatus.WITHDRAWN


def test_raised_flag_cannot_be_edited(case, officer):
    flag = draft_field(case, officer, "CHQ-3[0]")[0]
    client = client_for(officer)
    client.post(url(case, "send-back"))
    enter_scrutiny_again(case, officer)
    response = client.patch(url(case, "flags", str(flag.pk)), {"note": "x"}, format="json")
    assert error_codes(response) == {None: ["E09002"]}


def enter_scrutiny_again(case, officer):
    case.refresh_from_db()
    case.status = CaseStatus.UNDER_SCRUTINY
    case.save()


# Decisions


def test_send_back_checks_if_match(case, officer):
    draft_field(case, officer, "CHQ-3[0]")
    client = client_for(officer)
    response = client.post(url(case, "send-back"), HTTP_IF_MATCH="1")
    assert (response.status_code, error_codes(response)) == (412, {None: ["E08005"]})
    response = client.post(url(case, "send-back"), HTTP_IF_MATCH=f'"{version(case)}"')
    assert response.status_code == 200
    assert response.json()["case_status"] == CaseStatus.PENDING_CORRECTION
    assert response.json()["round"]["decision"] == "SENT_BACK"


def test_send_back_needs_a_draft(case, officer):
    response = client_for(officer).post(url(case, "send-back"))
    assert (response.status_code, error_codes(response)) == (400, {None: ["E09005"]})


def test_forward_follows_roles_and_courtrooms(case, officer, officer_registerer, establishment):
    response = client_for(officer_registerer).post(url(case, "forward"), {}, format="json")
    assert (response.status_code, error_codes(response)) == (409, {None: ["E09007"]})

    room = add_courtroom(establishment, "Courtroom 1")
    client = client_for(officer)
    response = client.post(url(case, "forward"), {}, format="json")
    assert error_codes(response) == {"courtroom_id": ["E09017"]}
    response = client.post(url(case, "forward"), {"courtroom_id": str(room.pk)}, format="json")
    assert (response.status_code, response.json()["case_status"]) == (
        200,
        CaseStatus.PENDING_REGISTRATION,
    )


def test_register_at_scrutiny_numbers_the_case(case, officer_registerer):
    response = client_for(officer_registerer).post(url(case, "register"), {}, format="json")
    assert response.status_code == 200
    assert response.json()["case_number"].startswith("CC/1/")


def test_register_number_taken_at_the_same_moment_is_409(
    case, filer, establishment, officer_registerer, monkeypatch
):
    # A number taken outside numbering after the series handed it out.
    other = make_case(filer, establishment, filing_number="F/EST/2026/00002")
    Case.objects.filter(pk=other.pk).update(case_number="CC/1/2026")
    monkeypatch.setattr(ports.numbering, "next_case_number", lambda series, year: "CC/1/2026")
    response = client_for(officer_registerer).post(url(case, "register"), {}, format="json")
    assert (response.status_code, error_codes(response)) == (409, {None: ["E09020"]})


def test_edit_title_is_gone(case, officer):
    # No PRD asks for it (spec 0029 #3.3, #10.1).
    response = client_for(officer).patch(
        url(case, "title"), {"complainant": "Prateek", "accused": "Deepak"}, format="json"
    )
    assert response.status_code == 404


def test_start_and_raise_again(case, officer, filer):
    flag = draft_field(case, officer, "CHQ-3[0]")[0]
    client = client_for(officer)
    client.post(url(case, "send-back"))
    client_for(filer).post(
        filer_url(case, "corrections", "flags", str(flag.pk), "explain"), {"note": "Right."}
    )
    client_for(filer).post(filer_url(case, "corrections", "submit"))
    enter_scrutiny_again(case, officer)
    response = client.post(url(case, "start"))
    assert (response.status_code, response.json()["started_by"]["name"]) == (200, "Biju B")
    assert not open_round(case).flags.exists()
    detail = client.get(url(case)).json()
    assert detail["flags"]["raised_last_round"][0]["raised_again_flag_id"] is None
    assert "carried" not in detail["flags"]

    raise_again = url(case, "flags", str(flag.pk), "raise-again")
    response = client.post(raise_again, {"note": "Still differs."}, format="json")
    assert response.status_code == 201
    (draft,) = response.json()["data"]
    assert (draft["status"], draft["carried_from"], draft["note"]) == (
        FlagStatus.DRAFT,
        str(flag.pk),
        "Still differs.",
    )
    detail = client.get(url(case)).json()
    assert detail["flags"]["raised_last_round"][0]["raised_again_flag_id"] == draft["id"]
    assert [item["id"] for item in detail["flags"]["draft"]] == [draft["id"]]
    response = client.post(raise_again, {}, format="json")
    assert (response.status_code, error_codes(response)) == (409, {"flag_id": ["E09009"]})

    response = client.post(url(case, "forward"), {}, format="json")
    assert (response.status_code, error_codes(response)) == (409, {None: ["E09006"]})
    client.delete(url(case, "flags", draft["id"]))
    response = client.post(url(case, "forward"), {}, format="json")
    assert response.status_code == 200
    flag.refresh_from_db()
    assert flag.status == FlagStatus.RESOLVED


def test_resolve_is_gone(case, officer):
    flag = draft_field(case, officer, "CHQ-3[0]")[0]
    response = client_for(officer).post(url(case, "flags", str(flag.pk), "resolve"))
    assert response.status_code == 404


def test_raise_again_refuses_a_flag_not_sent_back(case, officer):
    flag = draft_field(case, officer, "CHQ-3[0]")[0]
    response = client_for(officer).post(
        url(case, "flags", str(flag.pk), "raise-again"), {}, format="json"
    )
    assert (response.status_code, error_codes(response)) == (409, {None: ["E09021"]})


# Registration


def test_registration_list_detail_and_register(case, officer, registerer):
    client_for(officer).post(url(case, "forward"), {}, format="json")
    client = client_for(registerer)
    listed = client.get("/api/v1/registration/cases/").json()
    assert [row["case_id"] for row in listed["results"]] == [str(case.pk)]
    detail = client.get(registration_url(case))
    assert detail.status_code == 200
    assert detail.json()["allowed_actions"] == ["start", "register", "send_back"]
    response = client.post(registration_url(case, "register"), {}, format="json")
    assert (response.status_code, response.json()["case_status"]) == (200, CaseStatus.REGISTERED)


def test_register_changes_the_courtroom(case, officer, registerer, establishment):
    first = add_courtroom(establishment, "Courtroom 1")
    second = add_courtroom(establishment, "Courtroom 2")
    client_for(officer).post(url(case, "forward"), {"courtroom_id": str(first.pk)}, format="json")
    client = client_for(registerer)
    detail = client.get(registration_url(case)).json()
    assert detail["courtroom"]["id"] == str(first.pk)
    assert {room["name"] for room in detail["courtrooms"]} == {
        "Main courtroom",
        "Courtroom 1",
        "Courtroom 2",
    }
    for body in ({"courtroom_id": "not-a-uuid"}, {"courtroom_id": str(establishment.pk)}):
        response = client.post(registration_url(case, "register"), body, format="json")
        assert (response.status_code, list(error_codes(response))) == (400, ["courtroom_id"])
    response = client.post(
        registration_url(case, "register"), {"courtroom_id": str(second.pk)}, format="json"
    )
    assert (response.status_code, response.json()["round"]["courtroom_id"]) == (
        200,
        str(second.pk),
    )
    case.refresh_from_db()
    assert case.court_id == second.pk


def test_registration_detail_of_an_unforwarded_case(case, registerer):
    response = client_for(registerer).get(registration_url(case))
    assert response.status_code == 404


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ({"comment": " "}, {"comment": ["E09010"]}),
        ({"comment": "x", "flags": []}, {"flags": ["E09010"]}),
    ],
)
def test_registration_send_back_takes_one_comment(case, officer, registerer, body, expected):
    client_for(officer).post(url(case, "forward"), {}, format="json")
    response = client_for(registerer).post(registration_url(case, "send-back"), body, format="json")
    assert (response.status_code, error_codes(response)) == (400, expected)


# The filing side


def test_filer_corrects_and_resubmits(case, officer, filer):
    flag = draft_field(case, officer, "CHQ-3[0]")[0]
    client_for(officer).post(url(case, "send-back"))
    client = client_for(filer)
    view = client.get(filer_url(case, "corrections")).json()
    assert (view["open"], view["mode"], view["flags"][0]["id"]) == (True, "MARKED", str(flag.pk))

    response = client.post(filer_url(case, "corrections", "submit"))
    assert (response.status_code, error_codes(response)) == (409, {None: ["E09022"]})
    assert str(flag.pk) in response.json()["errors"][0]["message"]
    explain = filer_url(case, "corrections", "flags", str(flag.pk), "explain")
    response = client.post(explain, {"note": " "})
    assert error_codes(response) == {"note": ["E09011"]}
    response = client.post(explain, {"note": "The amount is right."})
    assert (response.status_code, response.json()["contested"]) == (201, True)
    response = client.post(filer_url(case, "corrections", "submit"))
    assert (response.status_code, response.json()["case_status"]) == (200, CaseStatus.PENDING_SIGN)
    response = client.post(filer_url(case, "corrections", "submit"))
    assert error_codes(response) == {None: ["E09001"]}


def test_filer_chooses_to_record_a_flagged_oath_again(case, officer, filer, monkeypatch):
    monkeypatch.setattr(ports, "oath_required", lambda case: True)
    monkeypatch.setattr(ports, "oaths", lambda case: [{"id": "oath-1", "complainant": "Prateek"}])
    oath = flags.draft(
        case.pk, officer, target_type=FlagTarget.OATH, target_ref="oath-1", note="Inaudible."
    )[0]
    amount = draft_field(case, officer, "CHQ-3[0]")[0]
    client_for(officer).post(url(case, "send-back"))
    client = client_for(filer)
    view = client.get(filer_url(case, "corrections")).json()
    answers = {item["id"]: item["answers"] for item in view["flags"]}
    assert answers == {
        str(oath.pk): [ResponseKind.WILL_RERECORD, ResponseKind.EXPLAINED],
        str(amount.pk): [ResponseKind.EXPLAINED],
    }

    response = client.post(filer_url(case, "corrections", "flags", str(amount.pk), "rerecord"))
    assert (response.status_code, error_codes(response)) == (400, {None: ["E09023"]})
    response = client.post(filer_url(case, "corrections", "flags", str(oath.pk), "rerecord"))
    assert (response.status_code, response.json()["kind"]) == (201, ResponseKind.WILL_RERECORD)
    assert response.json()["contested"] is False
    oath.refresh_from_db()
    assert oath.status == FlagStatus.RESPONDED


def test_filer_corrects_through_the_filing_endpoints(case, officer, filer, document, settings):
    """The whole round trip: send back, correct and re-upload in apps.cases, resubmit (#5)."""
    settings.STORAGES = {
        **settings.STORAGES,
        "files": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
    }
    cheque = CaseEvidence.objects.get(case=case, evidence_type=EvidenceType.CHEQUE)
    # A cheque's scan is a bounced cheque (spec 0020 §11.4).
    CaseDocument.objects.filter(pk=document.pk).update(document_type=DocumentType.BOUNCED_CHEQUE)
    CaseEvidence.objects.filter(pk=cheque.pk).update(case_document=document)
    field_flag = draft_field(case, officer, "CHQ-3[0]")[0]
    document_flag = flags.draft(
        case.pk,
        officer,
        target_type=FlagTarget.DOCUMENT,
        target_ref=str(document.pk),
        reason_code=DocumentIssue.PAGE_MISSING,
    )[0]
    client_for(officer).post(url(case, "send-back"))
    client = client_for(filer)
    evidence_url = f"/api/v1/cases/{case.pk}/case-evidence/{cheque.pk}/"

    response = client.patch(
        evidence_url,
        {"evidence_info": {**cheque.evidence_info, "cheque_number": "654321"}},
        format="json",
    )
    assert (response.status_code, error_codes(response)) == (
        409,
        {"evidence_info.cheque_number": ["E07029"]},
    )
    response = client.patch(
        evidence_url, {"evidence_info": {**cheque.evidence_info, "amount": 5025000}}, format="json"
    )
    assert response.status_code == 200
    upload = SimpleUploadedFile("affidavit.pdf", b"%PDF-1.4 fake", "application/pdf")
    response = client.post(
        f"/api/v1/cases/{case.pk}/case-documents/{document.pk}/replace/", {"file": upload}
    )
    assert response.status_code == 201
    new_document_id = response.json()["case_document_id"]

    field_flag.refresh_from_db()
    document_flag.refresh_from_db()
    assert (field_flag.status, document_flag.status) == (FlagStatus.RESPONDED,) * 2
    corrected, reuploaded = field_flag.responses.get(), document_flag.responses.get()
    assert (corrected.kind, corrected.value_after) == (ResponseKind.CORRECTED, 5025000)
    assert (reuploaded.kind, str(reuploaded.document_id)) == (
        ResponseKind.REUPLOADED,
        new_document_id,
    )
    cheque.refresh_from_db()
    assert str(cheque.case_document_id) == new_document_id

    response = client.post(filer_url(case, "corrections", "submit"))
    assert (response.status_code, response.json()["case_status"]) == (200, CaseStatus.PENDING_SIGN)
    response = client.patch(
        evidence_url, {"evidence_info": {**cheque.evidence_info, "amount": 1}}, format="json"
    )
    assert (response.status_code, error_codes(response)) == (409, {None: ["E07001"]})


def test_filer_returning_to_edit_while_re_signing_stays_in_correction(case, officer, filer):
    """Return to draft after a correction goes back to correction, not to draft (0011 §10.2)."""
    cheque = CaseEvidence.objects.get(case=case, evidence_type=EvidenceType.CHEQUE)
    flag = draft_field(case, officer, "CHQ-3[0]")[0]
    client_for(officer).post(url(case, "send-back"))
    client = client_for(filer)
    evidence_url = f"/api/v1/cases/{case.pk}/case-evidence/{cheque.pk}/"

    def change(**info):
        cheque.refresh_from_db()
        body = {"evidence_info": {**cheque.evidence_info, **info}}
        return client.patch(evidence_url, body, format="json")

    assert change(amount=5025000).status_code == 200
    response = client.post(filer_url(case, "corrections", "submit"))
    assert response.json()["case_status"] == CaseStatus.PENDING_SIGN

    response = client.post(filer_url(case, "return-to-draft"), {"reason": "Edit."}, format="json")

    assert (response.status_code, response.json()["status"]) == (200, CaseStatus.PENDING_CORRECTION)
    response = change(cheque_number="654321")
    assert error_codes(response) == {"evidence_info.cheque_number": ["E07029"]}
    assert change(amount=5030000).status_code == 200
    flag.refresh_from_db()
    assert flag.status == FlagStatus.RESPONDED
    response = client.post(filer_url(case, "corrections", "submit"))
    assert (response.status_code, response.json()["case_status"]) == (200, CaseStatus.PENDING_SIGN)


def test_filer_corrects_anything_after_a_registration_send_back(case, officer, registerer, filer):
    client_for(officer).post(url(case, "forward"), {}, format="json")
    client_for(registerer).post(
        registration_url(case, "send-back"), {"comment": "Re-check the prayer."}, format="json"
    )
    client = client_for(filer)
    response = client.post(filer_url(case, "corrections", "submit"))
    assert (response.status_code, error_codes(response)) == (409, {None: ["E09012"]})

    response = client.put(
        filer_url(case, "details", "adr_other_prayer"),
        {
            "adr_preference": "NO",
            "interim_relief": "Direct the accused to pay interim compensation.",
            "final_relief": "Pay ₹50,25,000.",
        },
        format="json",
    )
    assert response.status_code == 200
    response = client.post(filer_url(case, "corrections", "submit"))
    assert (response.status_code, response.json()["case_status"]) == (200, CaseStatus.PENDING_SIGN)


def test_filer_history_and_access(case, officer, filer):
    rounds_started = client_for(officer).post(url(case, "start"))
    assert rounds_started.status_code == 200
    response = client_for(filer).get(filer_url(case, "scrutiny-history"))
    texts = [entry["text"] for entry in response.json()["entries"]]
    assert "Scrutiny started" in texts
    stranger = client_for(make_user())
    for path in (filer_url(case, "corrections"), filer_url(case, "scrutiny-history")):
        assert stranger.get(path).status_code == 404


def test_court_readers_cannot_act_for_the_filer(case, officer):
    flag = draft_field(case, officer, "CHQ-3[0]")[0]
    client_for(officer).post(url(case, "send-back"))
    # The officer reads the case as its court staff (RLE-06), but is not its
    # filing side: told they may not (spec 0040 A-2), not that it is missing.
    client = client_for(officer)
    assert client.get(filer_url(case, "corrections")).status_code == 200
    explain = filer_url(case, "corrections", "flags", str(flag.pk), "explain")
    for response in (
        client.post(explain, {"note": "The amount is right."}),
        client.post(filer_url(case, "corrections", "flags", str(flag.pk), "rerecord")),
        client.post(filer_url(case, "corrections", "submit")),
    ):
        assert (response.status_code, error_codes(response)) == (403, {None: ["E07053"]})
    case.refresh_from_db()
    assert case.status == CaseStatus.PENDING_CORRECTION


def test_unreadable_if_match_is_stale(case, officer):
    draft_field(case, officer, "CHQ-3[0]")
    response = client_for(officer).post(url(case, "send-back"), HTTP_IF_MATCH="abc")
    assert (response.status_code, error_codes(response)) == (412, {None: ["E08005"]})


def test_court_history(case, officer):
    response = client_for(officer).get(url(case, "history"))
    assert response.status_code == 200
    assert response.json()["entries"][0]["kind"] == "FILED"


def test_registration_start_and_send_back(case, officer, registerer):
    client_for(officer).post(url(case, "forward"), {}, format="json")
    client = client_for(registerer)
    response = client.post(registration_url(case, "start"))
    assert (response.status_code, response.json()["started_by"]["name"]) == (200, "Magistrate")
    response = client.post(
        registration_url(case, "send-back"), {"comment": "Re-check the affidavit."}, format="json"
    )
    assert (response.status_code, response.json()["case_status"]) == (
        200,
        CaseStatus.PENDING_CORRECTION,
    )
