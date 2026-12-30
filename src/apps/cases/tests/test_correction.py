"""Writes to a case sent back for correction, and document replacement (spec 0024 #5.1, #5.2)."""

import uuid

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.cases import signals
from apps.cases.models import (
    Case,
    CaseContact,
    CaseDocument,
    CaseEvidence,
    CaseParticipant,
    CaseStatus,
    ContactType,
    ParticipantRole,
)
from apps.cases.services import correction
from apps.parties.tests.factories import make_address, make_person

from .conftest import CHEQUE_INFO, DEMAND_NOTICE_INFO, RETURN_MEMO_INFO, error_codes, item_url
from .test_rules import add_cheque, upload

pytestmark = pytest.mark.django_db

JURISDICTION = {
    "cheque_deposited_by_payee": False,
    "drawer_bank_police_station": "Ernakulam Central",
    "cause_of_action_date": "2024-03-01",
    "complaint_filing_date": "2024-03-05",
}


@pytest.fixture
def sent():
    """Collect the change signals sent during a test, as ``(name, kwargs)``."""
    found = []
    receivers = []
    for name, signal in (
        ("changed", signals.case_field_changed),
        ("replaced", signals.case_document_replaced),
    ):

        def receiver(sender, signal, name=name, **kwargs):
            found.append((name, kwargs))

        signal.connect(receiver, weak=False)
        receivers.append((signal, receiver))
    yield found
    for signal, receiver in receivers:
        signal.disconnect(receiver)


@pytest.fixture
def filing(client, draft, pdf):
    """A draft with a cheque linked to its scan, and jurisdiction filled in."""
    document_id = upload(client, draft, pdf()).json()["case_document_id"]
    evidence_id = add_cheque(client, draft, case_document_id=document_id).json()["case_evidence_id"]
    client.put(details_url(draft, "jurisdiction_limitation"), JURISDICTION, format="json")
    return {"case": draft, "document": document_id, "evidence": evidence_id}


def details_url(case_id, section):
    return reverse("case-details-section", args=[case_id, section])


def evidence_url(filing):
    return item_url("case-evidence-detail", filing["evidence"])


def replace_url(document_id):
    return item_url("case-document-replace", document_id)


def send_back(case_id, **scope):
    """Put the case in correction with ``scope``, as scrutiny's send back does."""
    Case.objects.filter(pk=case_id).update(status=CaseStatus.PENDING_CORRECTION)
    scope = {"mode": "MARKED", "fields": [], "sections": [], "documents": [], **scope}
    correction.open_for_correction(Case.objects.get(pk=case_id), scope, uuid.uuid4())


def scope_of(case_id):
    return correction.get_scope(Case.objects.get(pk=case_id))


def change_cheque(client, filing, **info):
    return client.patch(
        evidence_url(filing), {"evidence_info": {**CHEQUE_INFO, **info}}, format="json"
    )


class TestReplacingADocument:
    """A document is replaced by a new upload of the same type, keeping its evidence links."""

    def test_in_a_draft(self, client, filing, pdf, sent):
        response = client.post(replace_url(filing["document"]), {"file": pdf()})

        assert response.status_code == 201
        new_id = response.json()["case_document_id"]
        assert response.json()["document_type"] == "BOUNCED_CHEQUE"
        assert not CaseDocument.objects.get(pk=filing["document"]).is_active
        assert str(CaseEvidence.objects.get(pk=filing["evidence"]).case_document_id) == new_id
        assert sent == []

    def test_needs_a_file(self, client, filing):
        response = client.post(replace_url(filing["document"]), {})

        assert error_codes(response) == {"file": ["E00002"]}
        assert CaseDocument.objects.get(pk=filing["document"]).is_active

    def test_not_after_submission(self, client, filing, pdf):
        Case.objects.filter(pk=filing["case"]).update(status=CaseStatus.UNDER_SCRUTINY)

        response = client.post(replace_url(filing["document"]), {"file": pdf()})

        assert (response.status_code, error_codes(response)) == (409, {None: ["E07001"]})


class TestMarkedScope:
    """``MARKED`` opens the flagged fields, sections and documents, and nothing else."""

    def test_a_flagged_field_is_corrected_and_announced(self, client, filing, user, sent):
        send_back(filing["case"], fields=["CHQ-2[0]"])

        response = change_cheque(client, filing, amount=60000.0)

        assert response.status_code == 200
        assert sent == [
            (
                "changed",
                {
                    "case_id": uuid.UUID(filing["case"]),
                    "field_ref": "CHQ-2[0]",
                    "section": "CHQ",
                    "old": 50000.0,
                    "new": 60000.0,
                    "actor": user,
                    "records": (),
                },
            )
        ]
        assert scope_of(filing["case"])["changed"] is True

    def test_an_unflagged_field_is_refused(self, client, filing, sent):
        send_back(filing["case"], fields=["CHQ-2[0]"])

        response = change_cheque(client, filing, amount=60000.0, cheque_number="111111")

        assert response.status_code == 409
        assert error_codes(response) == {"evidence_info.cheque_number": ["E07029"]}
        assert CaseEvidence.objects.get(pk=filing["evidence"]).evidence_info == CHEQUE_INFO
        assert sent == []
        assert "changed" not in scope_of(filing["case"])

    def test_a_write_that_changes_nothing_passes_silently(self, client, filing, sent):
        send_back(filing["case"], fields=["CHQ-2[0]"])

        assert change_cheque(client, filing).status_code == 200
        assert sent == []

    def test_a_required_field_is_open(self, client, filing, sent):
        # The delay prayer, required once delay arises (REF-05, REF-06).
        send_back(filing["case"], required=["JUR-11", "JUR-12"])
        changed = {**JURISDICTION, "condonation_reason": "The notice was served late."}

        response = client.put(
            details_url(filing["case"], "jurisdiction_limitation"), changed, format="json"
        )

        assert response.status_code == 200
        assert [(kwargs["field_ref"], kwargs["section"]) for _, kwargs in sent] == [
            ("JUR-12", "JUR")
        ]

    def test_a_details_value_outside_the_scope_is_refused(self, client, filing):
        send_back(filing["case"], fields=["JUR-9"])
        changed = {
            **JURISDICTION,
            "other_complaints_pending": True,
            "other_complaints": [{"court": "JMFC Kochi", "case_number": "CC 12/2024"}],
        }

        response = client.put(
            details_url(filing["case"], "jurisdiction_limitation"), changed, format="json"
        )

        # Refused on a field it changed outside the scope; one is reported.
        assert response.status_code == 409
        codes = error_codes(response)
        assert set(codes) <= {"data.other_complaints_pending", "data.other_complaints"}
        assert codes and all(found == ["E07029"] for found in codes.values())

    def test_relinking_evidence_needs_its_section(self, client, filing):
        send_back(filing["case"], fields=["CHQ-2[0]"])

        response = client.patch(evidence_url(filing), {"case_document_id": None}, format="json")

        assert error_codes(response) == {"case_document_id": ["E07029"]}

    def test_adding_and_removing_need_the_section_open(self, client, filing, pdf):
        send_back(filing["case"], fields=["CHQ-2[0]"])
        case_id = filing["case"]
        document_url = item_url("case-document-detail", filing["document"])

        assert error_codes(add_cheque(client, case_id)) == {"evidence_type": ["E07029"]}
        assert error_codes(upload(client, case_id, pdf())) == {"document_type": ["E07029"]}
        assert error_codes(client.delete(evidence_url(filing))) == {None: ["E07029"]}
        assert error_codes(client.delete(document_url)) == {None: ["E07029"]}

    def test_an_open_section_takes_any_write_in_it(self, client, filing, sent):
        send_back(filing["case"], sections=["CHQ"])

        assert change_cheque(client, filing, cheque_number="111111").status_code == 200
        assert add_cheque(client, filing["case"]).status_code == 201
        assert [(kwargs["field_ref"], kwargs["section"]) for _, kwargs in sent] == [
            ("CHQ-3[0]", "CHQ"),
            # The new cheque's own values in key order, then the cheque as an item.
            ("CHQ-2[1]", "CHQ"),
            ("CHQ-7a[1]", "CHQ"),
            ("CHQ-7[1]", "CHQ"),
            ("CHQ-6[1]", "CHQ"),
            ("CHQ-1[1]", "CHQ"),
            ("CHQ-3[1]", "CHQ"),
            ("CHQ-5[1]", "CHQ"),
            (None, "CHQ"),
        ]

    def test_a_missing_record_flagged_by_its_values_can_be_added(self, client, filing, sent):
        send_back(filing["case"], fields=["CHQ-8[0]", "CHQ-9[0]"])
        evidence_list = reverse("case-evidence-list", args=[filing["case"]])

        response = client.post(
            evidence_list,
            {"evidence_type": "RETURN_MEMO", "evidence_info": RETURN_MEMO_INFO},
            format="json",
        )

        assert response.status_code == 201
        assert [kwargs["field_ref"] for _, kwargs in sent] == [
            "CHQ-8[0]",
            "CHQ-9[0]",
            "CHQ-10[0]",
            None,
        ]
        response = client.post(
            evidence_list,
            {"evidence_type": "LEGAL_DEMAND_NOTICE", "evidence_info": DEMAND_NOTICE_INFO},
            format="json",
        )
        assert error_codes(response) == {"evidence_type": ["E07029"]}

    def test_a_party_needs_its_section(self, client, filing, sent):
        participant = CaseParticipant.objects.create(
            case_id=filing["case"],
            person=make_person(),
            role=ParticipantRole.COMPLAINANT,
            ordinal=1,
            name_at_filing="Prateek",
        )
        CaseContact.objects.create(
            case_id=filing["case"],
            case_participant=participant,
            contact_type=ContactType.ADDRESS,
            address=make_address(),
            ordinal=1,
        )
        url = item_url("case-participant-detail", participant.pk)
        body = {"name_at_filing": "Prateek Agrawal"}

        send_back(filing["case"], sections=["ACC"])
        assert error_codes(client.patch(url, body, format="json")) == {None: ["E07029"]}

        send_back(filing["case"], sections=["LIT"])
        assert client.patch(url, body, format="json").status_code == 200
        assert [(kwargs["field_ref"], kwargs["section"]) for _, kwargs in sent] == [(None, "LIT")]

    def test_only_a_flagged_document_is_replaced(self, client, filing, pdf, user, sent):
        other = upload(client, filing["case"], pdf(), "AFFIDAVIT").json()["case_document_id"]
        send_back(filing["case"], documents=[filing["document"]])

        response = client.post(replace_url(other), {"file": pdf()})
        assert (response.status_code, error_codes(response)) == (409, {None: ["E07029"]})
        assert CaseDocument.objects.get(pk=other).is_active

        response = client.post(replace_url(filing["document"]), {"file": pdf()})
        assert response.status_code == 201
        assert sent == [
            (
                "replaced",
                {
                    "case_id": uuid.UUID(filing["case"]),
                    "old_document_id": uuid.UUID(filing["document"]),
                    "new_document_id": uuid.UUID(response.json()["case_document_id"]),
                    "actor": user,
                },
            )
        ]
        assert scope_of(filing["case"])["changed"] is True

    def test_a_replacement_may_be_replaced_again(self, client, filing, pdf, sent):
        send_back(filing["case"], documents=[filing["document"]])
        first = client.post(replace_url(filing["document"]), {"file": pdf()})
        first_id = first.json()["case_document_id"]
        assert first_id in scope_of(filing["case"])["documents"]

        second = client.post(replace_url(first_id), {"file": pdf()})
        assert second.status_code == 201
        assert [event["old_document_id"] for _kind, event in sent] == [
            uuid.UUID(filing["document"]),
            uuid.UUID(first_id),
        ]


def add_notice(client, case_id, info=None, **changes):
    """Add a demand notice (delivered 2024-02-05 unless ``info`` says otherwise); return its URL."""
    response = client.post(
        reverse("case-evidence-list", args=[case_id]),
        {
            "evidence_type": "LEGAL_DEMAND_NOTICE",
            "evidence_info": {**(info or DEMAND_NOTICE_INFO), **changes},
        },
        format="json",
    )
    assert response.status_code == 201
    return item_url("case-evidence-detail", response.json()["case_evidence_id"])


def returned_notice_info():
    """The demand notice, returned undelivered on 2024-02-06."""
    info = {
        **DEMAND_NOTICE_INFO,
        "is_delivered": False,
        "return_date": "2024-02-06",
        "non_delivery_reason": "REFUSED",
    }
    del info["delivery_date"]
    return info


def cause_of_action(case_id):
    return Case.objects.get(pk=case_id).cheque_bounce.jurisdiction_limitation.get(
        "cause_of_action_date"
    )


class TestDemandNoticeService:
    """How a notice was served is corrected together: delivered or returned, its date and why."""

    def test_a_flagged_return_date_is_corrected(self, client, filing, sent):
        notice = add_notice(client, filing["case"], returned_notice_info())
        send_back(filing["case"], fields=["LDN-7[0]"])

        response = client.patch(
            notice,
            {"evidence_info": {**returned_notice_info(), "return_date": "2024-02-08"}},
            format="json",
        )

        assert response.status_code == 200
        assert [kwargs["field_ref"] for _, kwargs in sent] == ["LDN-7[0]", "JUR-9"]

    def test_a_flagged_delivery_date_opens_switching_to_returned(self, client, filing, sent):
        notice = add_notice(client, filing["case"])
        send_back(filing["case"], fields=["LDN-6[0]", "JUR-9"])

        response = client.patch(notice, {"evidence_info": returned_notice_info()}, format="json")

        assert response.status_code == 200
        assert {kwargs["field_ref"] for _, kwargs in sent} == {
            "LDN-5[0]",
            "LDN-6[0]",
            "LDN-7[0]",
            "LDN-8[0]",
            "JUR-9",
        }

    def test_a_delivery_date_still_sent_is_cleared_and_announced(self, client, filing, sent):
        notice = add_notice(client, filing["case"])
        send_back(filing["case"], fields=["LDN-5[0]"])
        delivered_on = DEMAND_NOTICE_INFO["delivery_date"]

        response = client.patch(
            notice,
            {"evidence_info": {**returned_notice_info(), "delivery_date": delivered_on}},
            format="json",
        )

        assert response.status_code == 200, response.json()
        assert response.json()["evidence_info"] == returned_notice_info()
        announced = {kwargs["field_ref"]: (kwargs["old"], kwargs["new"]) for _, kwargs in sent}
        assert announced["LDN-6[0]"] == (delivered_on, None)

    @pytest.mark.parametrize("sends_stale", [True, False])
    def test_a_stale_value_stored_before_is_no_change(self, client, filing, sent, sends_stale):
        """A return date left on a delivered notice goes with any save, though it is not open."""
        notice = add_notice(client, filing["case"])
        stale = {"return_date": "2024-02-08", "non_delivery_reason": "REFUSED"}
        stored = CaseEvidence.objects.get(
            case_id=filing["case"], evidence_type="LEGAL_DEMAND_NOTICE"
        )
        stored.evidence_info = {**DEMAND_NOTICE_INFO, **stale}
        stored.save()
        send_back(filing["case"], fields=["LDN-4[0]"])
        info = {**DEMAND_NOTICE_INFO, "tracking_number": "RR000000000IN"}

        response = client.patch(
            notice, {"evidence_info": {**info, **(stale if sends_stale else {})}}, format="json"
        )

        assert response.status_code == 200, response.json()
        assert response.json()["evidence_info"] == info
        assert [kwargs["field_ref"] for _, kwargs in sent] == ["LDN-4[0]"]

    def test_the_group_opens_nothing_else(self, client, filing):
        notice = add_notice(client, filing["case"])
        second = add_notice(client, filing["case"])
        send_back(filing["case"], fields=["LDN-6[0]"])

        # Another value of the flagged notice.
        response = client.patch(
            notice,
            {"evidence_info": {**DEMAND_NOTICE_INFO, "tracking_number": "RR000000000IN"}},
            format="json",
        )
        assert error_codes(response) == {"evidence_info.tracking_number": ["E07029"]}
        # The same values of another notice.
        response = client.patch(second, {"evidence_info": returned_notice_info()}, format="json")
        assert response.status_code == 409
        codes = error_codes(response)
        assert codes and all(found == ["E07029"] for found in codes.values())


class TestNoticeValues:
    """Each value of a notice the officer can flag is one the filer can then correct."""

    @pytest.mark.parametrize(
        ("ref", "changes", "answered"),
        [
            ("LDN-1[0]", {"nature_of_debt": "GOODS_SUPPLIED"}, {"LDN-1[0]"}),
            # "Other liability" needs what it is (LDN-1a), opened with it.
            (
                "LDN-1[0]",
                {"nature_of_debt": "OTHER_LIABILITY", "nature_of_debt_other": "Rent arrears"},
                {"LDN-1[0]", "LDN-1a[0]"},
            ),
            ("LDN-3[0]", {"mode_of_service": "SPEED_POST"}, {"LDN-3[0]"}),
            ("LDN-4[0]", {"tracking_number": "RR000000000IN"}, {"LDN-4[0]"}),
            ("LDN-9[0]", {"accused_replied": True}, {"LDN-9[0]"}),
            # Part payment needs how much (LDN-11), opened with it.
            (
                "LDN-10[0]",
                {"payment_status": "PART_PAYMENT", "part_payment_amount": 1000},
                {"LDN-10[0]", "LDN-11[0]"},
            ),
        ],
    )
    def test_a_flagged_value_is_corrected(self, client, filing, sent, ref, changes, answered):
        notice = add_notice(client, filing["case"])
        send_back(filing["case"], fields=[ref])

        response = client.patch(
            notice, {"evidence_info": {**DEMAND_NOTICE_INFO, **changes}}, format="json"
        )

        assert response.status_code == 200, response.json()
        assert {kwargs["field_ref"] for _, kwargs in sent} == answered

    def test_another_value_stays_closed(self, client, filing):
        notice = add_notice(client, filing["case"])
        send_back(filing["case"], fields=["LDN-4[0]"])

        response = client.patch(
            notice,
            {"evidence_info": {**DEMAND_NOTICE_INFO, "mode_of_service": "SPEED_POST"}},
            format="json",
        )

        assert error_codes(response) == {"evidence_info.mode_of_service": ["E07029"]}


class TestJurisdictionValues:
    """Each jurisdiction value the officer can flag is one the filer can then correct."""

    def put(self, client, filing, **changes):
        return client.put(
            details_url(filing["case"], "jurisdiction_limitation"),
            {**JURISDICTION, **changes},
            format="json",
        )

    def test_a_flagged_police_station_is_corrected(self, client, filing, sent):
        send_back(filing["case"], fields=["JUR-6a"])

        response = self.put(client, filing, drawer_bank_police_station="Kochi South")

        assert response.status_code == 200, response.json()
        assert [kwargs["field_ref"] for _, kwargs in sent] == ["JUR-6a"]

    def test_a_flagged_basis_opens_switching_to_the_payee_branch(self, client, filing, sent):
        send_back(filing["case"], fields=["JUR-1"])
        payee_branch = {
            "cheque_deposited_by_payee": True,
            "payee_ifsc_code": "SBIN0001234",
            "payee_bank_name": "State Bank of India",
            "payee_bank_branch": "Kochi",
            "payee_bank_police_station": "Kochi South",
        }
        data = {k: v for k, v in JURISDICTION.items() if k != "drawer_bank_police_station"}

        response = client.put(
            details_url(filing["case"], "jurisdiction_limitation"),
            {**data, **payee_branch},
            format="json",
        )

        assert response.status_code == 200, response.json()
        assert {kwargs["field_ref"] for _, kwargs in sent} == {
            "JUR-1",
            "JUR-2",
            "JUR-3",
            "JUR-4",
            "JUR-5",
            "JUR-6a",
        }

    def test_a_flagged_case_number_opens_the_pending_complaints(self, client, filing, sent):
        send_back(filing["case"], fields=["JUR-8"])

        response = self.put(
            client,
            filing,
            other_complaints_pending=True,
            other_complaints=[{"court": "JMFC Kochi", "case_number": "CC/12/2024"}],
        )

        assert response.status_code == 200, response.json()
        assert {kwargs["field_ref"] for _, kwargs in sent} == {"JUR-6b", "JUR-7", "JUR-8"}

    @pytest.mark.parametrize(
        ("flagged", "changed", "announced"),
        [
            (
                "JUR-8",
                {"case_number": "CC/4/2025"},
                ("JUR-8", ["CC/12/2024", "CC/3/2025"], ["CC/12/2024", "CC/4/2025"]),
            ),
            (
                "JUR-7",
                {"court": "JMFC Aluva"},
                ("JUR-7", ["JMFC Kochi", "JMFC Ernakulam"], ["JMFC Kochi", "JMFC Aluva"]),
            ),
        ],
    )
    def test_a_pending_complaint_value_answers_its_own_flag(
        self, client, filing, sent, flagged, changed, announced
    ):
        complaints = [
            {"court": "JMFC Kochi", "case_number": "CC/12/2024"},
            {"court": "JMFC Ernakulam", "case_number": "CC/3/2025"},
        ]
        self.put(client, filing, other_complaints_pending=True, other_complaints=complaints)
        send_back(filing["case"], fields=[flagged])

        complaints[1] = {**complaints[1], **changed}
        response = self.put(
            client, filing, other_complaints_pending=True, other_complaints=complaints
        )

        # The other value of each complaint is unchanged, so not announced.
        assert response.status_code == 200, response.json()
        assert [(kwargs["field_ref"], kwargs["old"], kwargs["new"]) for _, kwargs in sent] == [
            announced
        ]

    @pytest.mark.parametrize("sends_list", [True, False])
    def test_answering_no_clears_the_pending_complaints(self, client, filing, sent, sends_list):
        complaints = [{"court": "JMFC Kochi", "case_number": "CC/12/2024"}]
        self.put(client, filing, other_complaints_pending=True, other_complaints=complaints)
        send_back(filing["case"], fields=["JUR-8"])

        response = self.put(
            client,
            filing,
            other_complaints_pending=False,
            **({"other_complaints": complaints} if sends_list else {}),
        )

        assert response.status_code == 200, response.json()
        assert "other_complaints" not in response.json()["data"]
        assert {kwargs["field_ref"]: kwargs["new"] for _, kwargs in sent} == {
            "JUR-6b": False,
            "JUR-7": [],
            "JUR-8": [],
        }

    def test_a_stale_section_value_stored_before_is_no_change(self, client, filing, sent):
        row = Case.objects.get(pk=filing["case"]).cheque_bounce
        row.jurisdiction_limitation = {**row.jurisdiction_limitation, "payee_bank_branch": "Kochi"}
        row.save()
        send_back(filing["case"], fields=["JUR-6a"])

        response = self.put(client, filing, drawer_bank_police_station="Kochi South")

        assert response.status_code == 200, response.json()
        assert "payee_bank_branch" not in response.json()["data"]
        assert [kwargs["field_ref"] for _, kwargs in sent] == ["JUR-6a"]

    def test_another_value_stays_closed(self, client, filing):
        send_back(filing["case"], fields=["JUR-8"])

        response = self.put(client, filing, drawer_bank_police_station="Kochi South")

        assert error_codes(response) == {"data.drawer_bank_police_station": ["E07029"]}


class TestCauseOfAction:
    """The cause of action (JUR-9) follows the notice's service; the filer never writes it."""

    def test_follows_a_corrected_delivery_date_though_not_open(self, client, filing, sent):
        notice = add_notice(client, filing["case"])
        send_back(filing["case"], fields=["LDN-6[0]"])

        response = client.patch(
            notice,
            {"evidence_info": {**DEMAND_NOTICE_INFO, "delivery_date": "2024-02-10"}},
            format="json",
        )

        assert response.status_code == 200
        assert cause_of_action(filing["case"]) == "2024-02-26"
        # Announced on its own field, so a flag on it is answered.
        assert [
            (kwargs["field_ref"], kwargs["section"], kwargs["old"], kwargs["new"])
            for _, kwargs in sent
        ] == [
            ("LDN-6[0]", "LDN", "2024-02-05", "2024-02-10"),
            ("JUR-9", None, "2024-02-21", "2024-02-26"),
        ]

    def test_a_stale_value_is_fixed_by_saving_the_section(self, client, filing, sent):
        add_notice(client, filing["case"])
        # Stored before the server kept it.
        detail = Case.objects.get(pk=filing["case"]).cheque_bounce
        detail.jurisdiction_limitation = {**JURISDICTION, "cause_of_action_date": "2024-03-01"}
        detail.save()
        send_back(filing["case"], fields=["CHQ-2[0]"])

        response = client.put(
            details_url(filing["case"], "jurisdiction_limitation"), JURISDICTION, format="json"
        )

        # Not the filer's change, so not refused although JUR is not open.
        assert response.status_code == 200
        assert cause_of_action(filing["case"]) == "2024-02-21"
        assert [(kwargs["field_ref"], kwargs["section"]) for _, kwargs in sent] == [("JUR-9", None)]

    def test_a_delivery_date_moving_it_past_the_filing_date_is_refused(self, client, filing):
        notice = add_notice(client, filing["case"])
        send_back(filing["case"], fields=["LDN-6[0]"])

        # Served 2024-02-25: the cause of action would be 2024-03-12, after
        # the filing on 2024-03-05, which the filer cannot correct here.
        response = client.patch(
            notice,
            {"evidence_info": {**DEMAND_NOTICE_INFO, "delivery_date": "2024-02-25"}},
            format="json",
        )

        assert (response.status_code, error_codes(response)) == (
            409,
            {"evidence_info": ["E07051"]},
        )
        assert "cause_of_action_date would be 2024-03-12" in response.json()["errors"][0]["message"]
        # Nothing is saved: the write's transaction, and what scrutiny recorded in it, rolls back.
        assert cause_of_action(filing["case"]) == "2024-02-21"
        notice_info = CaseEvidence.objects.get(evidence_type="LEGAL_DEMAND_NOTICE").evidence_info
        assert notice_info["delivery_date"] == "2024-02-05"
        assert not scope_of(filing["case"]).get("changed")

    def test_a_filing_made_late_opens_the_delay_prayer(self, client, filing, sent):
        notice = add_notice(client, filing["case"])
        send_back(filing["case"], fields=["LDN-2[0]", "LDN-6[0]"])
        assert "required" not in scope_of(filing["case"])

        # Served 2024-01-15: the cause of action is 2024-01-31, so the filing
        # on 2024-03-05 is past the month and needs the delay prayer.
        earlier = {
            **DEMAND_NOTICE_INFO,
            "dispatch_date": "2024-01-10",
            "delivery_date": "2024-01-15",
        }
        response = client.patch(notice, {"evidence_info": earlier}, format="json")

        assert response.status_code == 200, response.json()
        assert scope_of(filing["case"])["required"] == ["JUR-11", "JUR-12"]
        sent.clear()
        response = client.put(
            details_url(filing["case"], "jurisdiction_limitation"),
            {**JURISDICTION, "condonation_reason": "The complainant was hospitalised."},
            format="json",
        )
        assert response.status_code == 200, response.json()
        assert [kwargs["field_ref"] for _, kwargs in sent] == ["JUR-12"]


class TestOtherStates:
    def test_all_opens_everything(self, client, filing):
        send_back(filing["case"], mode="ALL")

        assert change_cheque(client, filing, cheque_number="111111").status_code == 200
        assert add_cheque(client, filing["case"]).status_code == 201
        assert scope_of(filing["case"])["changed"] is True

    def test_correction_without_a_scope_takes_no_writes(self, client, filing):
        Case.objects.filter(pk=filing["case"]).update(status=CaseStatus.PENDING_CORRECTION)

        response = change_cheque(client, filing, amount=60000.0)

        assert (response.status_code, error_codes(response)) == (
            409,
            {"evidence_info.amount": ["E07029"]},
        )

    def test_a_case_back_in_signing_is_read_only_again(self, client, filing):
        send_back(filing["case"], mode="ALL")
        # Corrected and resubmitted: filed before, so an edit does not reopen it as a draft.
        Case.objects.filter(pk=filing["case"]).update(
            status=CaseStatus.PENDING_SIGN, filed_at=timezone.now()
        )

        response = change_cheque(client, filing, amount=60000.0)

        assert (response.status_code, error_codes(response)) == (409, {None: ["E07001"]})

    def test_a_filed_case_is_never_edited_as_a_draft(self, client, filing):
        Case.objects.filter(pk=filing["case"]).update(filed_at=timezone.now())

        response = change_cheque(client, filing, amount=60000.0)

        assert (response.status_code, error_codes(response)) == (409, {None: ["E07001"]})
