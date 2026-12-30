"""The filing bill: drawn from each state's rules, raised as a demand, paid, filed.

Amounts are payment-logic.md v2.13's; the bill is efiling.md §19.
"""

import datetime
import uuid
from decimal import Decimal

import pytest
from django.db import transaction
from django.urls import reverse

from apps.api.errors import BusinessError
from apps.cases import signals
from apps.cases.models import (
    Case,
    CaseContact,
    CaseEvidence,
    CaseParticipant,
    CaseStatus,
    ComplaintSigningPackage,
    ContactType,
    FilingDemand,
    FilingDemandStatus,
    ParticipantRole,
    Representation,
    SigningPackageStatus,
    UpfrontProcessChoice,
)
from apps.cases.services import correction, fee_rules, fees, filing
from apps.core.models import BusinessRule
from apps.parties.models import Person
from apps.parties.tests.factories import ADDRESS_DEFAULTS, make_address, make_institution
from apps.payments.enums import ChargeType, DemandStatus
from apps.payments.models import Demand, DemandItem
from apps.payments.selectors import paid_total
from apps.payments.services import DemandService

from .conftest import error_codes, item_url
from .fees_factories import pay_demand, seed_fee_rules
from .test_filing import (
    JURISDICTION,
    make_complete_case,
    open_signing_package,
    sign,
    signed_document,
    submit,
)
from .test_participants import add_advocate, make_advocate

pytestmark = pytest.mark.django_db

SECOND_ADDRESS = {**ADDRESS_DEFAULTS, "line1": "22 Market Road", "pincode": "682002"}


def bill(client, case_id):
    response = client.get(reverse("case-fees", args=[case_id]))
    assert response.status_code == 200, response.json()
    return response.json()


def lines_by_charge(body):
    found = {}
    for line in body["lines"]:
        found.setdefault(line["charge_type"], []).append(line)
    return found


def upfront(client, case_id):
    response = client.get(reverse("case-upfront-processes", args=[case_id]))
    assert response.status_code == 200, response.json()
    return response.json()


def choose(client, case_id, *processes):
    return client.put(
        reverse("case-upfront-processes", args=[case_id]),
        {"processes": list(processes)},
        format="json",
    )


def accused_of(case_id):
    return CaseParticipant.objects.active().get(case_id=case_id, role=ParticipantRole.ACCUSED)


def complainant_of(case_id, ordinal=1):
    return CaseParticipant.objects.active().get(
        case_id=case_id, role=ParticipantRole.COMPLAINANT, ordinal=ordinal
    )


def represent(client, make_user, case_id, count=1, ordinal=1):
    """Give complainant ``ordinal`` ``count`` advocates; they are no longer in person."""
    complainant = complainant_of(case_id, ordinal)
    CaseParticipant.objects.filter(pk=complainant.pk).update(
        is_party_in_person=False, party_in_person_affidavit=None
    )
    for _ in range(count):
        advocate = make_advocate(make_user)
        response = add_advocate(client, case_id, advocate.pk, [str(complainant.pk)])
        assert response.status_code == 201, response.json()


def set_cheque_amount(case_id, amount):
    cheque = CaseEvidence.objects.get(case_id=case_id, evidence_type="CHEQUE")
    cheque.evidence_info = {**cheque.evidence_info, "amount": amount}
    cheque.save(update_fields=["evidence_info"])


# JURISDICTION's cause of action: a day within the month after it is in time.
CAUSE_OF_ACTION = datetime.date.fromisoformat(JURISDICTION["cause_of_action_date"])
IN_TIME = CAUSE_OF_ACTION + datetime.timedelta(days=5)
LATE = CAUSE_OF_ACTION + datetime.timedelta(days=60)


@pytest.fixture(autouse=True)
def today(monkeypatch):
    """Draw every bill on a day the fixture case is in time; ``make_late`` moves it."""
    clock = {"today": IN_TIME}
    monkeypatch.setattr(fees.timezone, "localdate", lambda *args, **kwargs: clock["today"])
    return clock


def complete(client, case_id, pdf):
    """A complete case filed in time: delay condonation does not apply (JUR-11)."""
    return make_complete_case(client, case_id, pdf)


def make_late(today):
    """Draw the bill more than a month after the cause of action (REF-04, JUR-11)."""
    today["today"] = LATE


def signed_case(client, user, draft, pdf):
    """A complete case its one signer has just signed: pending payment, bill raised."""
    complainant = complete(client, draft, pdf)
    Person.objects.filter(pk=complainant["person_id"]).update(user=user)
    assert submit(client, draft, "signing").status_code == 200
    open_signing_package(user, draft)
    response = sign(client, draft, complainant["case_participant_id"], signed_document(user, draft))
    assert response.status_code == 200, response.json()
    return complainant


class TestKeralaBill:
    """payment-logic.md §3.1: Kerala, upfront process payment on."""

    def test_a_party_in_person_pays_no_advocate_heads(self, client, draft, pdf):
        complete(client, draft, pdf)

        body = bill(client, draft)

        # PMT-02: no advocate, so only the complaint fee and the default rounds:
        # one summons and one warrant, no notice while no delay (PAY-11).
        assert sorted(lines_by_charge(body)) == ["COMPLAINT_FEE", "PROCESS_COURT_FEE"]
        (complaint,) = lines_by_charge(body)["COMPLAINT_FEE"]
        assert complaint["amount"] == "250.00"  # cheque of 50,000: the first slab
        summons, warrant = lines_by_charge(body)["PROCESS_COURT_FEE"]
        assert summons["description"].startswith("Summons — Accused #1")
        assert warrant["description"].startswith("Warrant — Accused #1")
        assert summons["quantity_breakdown"] == {"addresses": 1, "rounds": 1}
        assert (summons["unit_amount"], summons["amount"]) == ("2.00", "2.00")
        assert body["total_amount"] == body["amount_due"] == "254.00"
        assert (body["already_paid"], body["demand"], body["problems"]) == ("0.00", None, [])

    def test_advocate_heads_and_caps_per_complainant(self, client, make_user, draft, pdf):
        complete(client, draft, pdf)
        represent(client, make_user, draft, count=4)

        found = lines_by_charge(bill(client, draft))

        assert found["COURT_FEE"][0]["amount"] == "12.50"
        assert found["LEGAL_BENEFIT_FEE"][0]["amount"] == "12.50"
        assert found["ADVOCATE_CLERK_WELFARE_FUND"][0]["amount"] == "20.00"
        # 4 advocates, capped at 3 per complainant: 300 and 75.
        (welfare,) = found["ADVOCATE_WELFARE_FUND"]
        assert (welfare["quantity_breakdown"], welfare["amount"]) == ({"advocates": 3}, "300.00")
        assert welfare["account_head"] == "8031-00-102-94-07-00-00-N-V"
        assert found["STIPEND_STAMP"][0]["amount"] == "75.00"

    @pytest.mark.parametrize(
        ("amount", "fee"),
        [
            (50000, "250.00"),
            (50000.01, "500.00"),
            (200000, "500.00"),
            (500000, "750.00"),
            (1000000, "1000.00"),
            (2000000, "2000.00"),
            (5000000, "5000.00"),
            (5000000.01, "10000.00"),
        ],
    )
    def test_complaint_fee_slab_on_the_cheque_total(self, client, draft, pdf, amount, fee):
        complete(client, draft, pdf)
        set_cheque_amount(draft, amount)

        (line,) = lines_by_charge(bill(client, draft))["COMPLAINT_FEE"]

        assert line["amount"] == fee

    def test_delay_condonation_adds_its_fee_and_a_notice_round(self, client, draft, pdf, today):
        complete(client, draft, pdf)
        make_late(today)

        found = lines_by_charge(bill(client, draft))

        assert found["DELAY_CONDONATION_FEE"][0]["amount"] == "20.00"
        # PAY-11: Kerala's notice defaults to 1 round once DCA applies.
        assert [line["description"].split(" — ")[0] for line in found["PROCESS_COURT_FEE"]] == [
            "Summons",
            "Warrant",
            "Notice",
        ]


class TestUpfrontProcesses:
    def test_defaults_go_to_every_address(self, client, draft, pdf):
        complete(client, draft, pdf)
        accused = accused_of(draft)

        body = upfront(client, draft)

        assert body["offered"] is True
        assert [o["process_type"] for o in body["process_types"]] == [
            "SUMMONS",
            "WARRANT",
            "NOTICE",
        ]
        (row,) = body["accused"]
        assert row["case_participant_id"] == str(accused.pk)
        summons = row["processes"][0]
        assert (summons["rounds"], summons["is_default"]) == (1, True)
        assert summons["address_ids"] == [row["addresses"][0]["address_id"]]

    def test_rounds_and_addresses_are_charged_per_accused(self, client, draft, pdf):
        complete(client, draft, pdf)
        accused = accused_of(draft)
        response = client.patch(
            item_url("case-participant-detail", accused.pk),
            {"addresses": [ADDRESS_DEFAULTS, SECOND_ADDRESS]},
            format="json",
        )
        assert response.status_code == 200, response.json()
        addresses = upfront(client, draft)["accused"][0]["addresses"]

        response = choose(
            client,
            draft,
            {
                "case_participant_id": str(accused.pk),
                "process_type": "SUMMONS",
                "rounds": 3,
                "address_ids": [a["address_id"] for a in addresses],
            },
            {"case_participant_id": str(accused.pk), "process_type": "WARRANT", "rounds": 0},
        )

        assert response.status_code == 200, response.json()
        (summons,) = lines_by_charge(bill(client, draft))["PROCESS_COURT_FEE"]
        # PAY-13: rate x addresses x rounds.
        assert summons["quantity_breakdown"] == {"addresses": 2, "rounds": 3}
        assert (summons["quantity"], summons["amount"]) == ("6.00", "12.00")

    @pytest.mark.parametrize(
        ("change", "field"),
        [
            ({"rounds": 0}, "rounds"),  # Kerala's summons is 1-4 (PAY-10)
            ({"rounds": 5}, "rounds"),
            ({"process_type": "PROCLAMATION"}, "process_type"),  # not offered (PMT-08)
            ({"address_ids": []}, "address_ids"),  # PAY-12
            ({"address_ids": ["00000000-0000-0000-0000-000000000000"]}, "address_ids"),
        ],
    )
    def test_a_choice_that_cannot_be_billed_is_refused(self, client, draft, pdf, change, field):
        complete(client, draft, pdf)
        accused = accused_of(draft)
        address = upfront(client, draft)["accused"][0]["addresses"][0]["address_id"]
        choice = {
            "case_participant_id": str(accused.pk),
            "process_type": "SUMMONS",
            "rounds": 1,
            "address_ids": [address],
            **change,
        }

        response = choose(client, draft, choice)

        assert error_codes(response) == {f"processes[0].{field}": ["E07042"]}
        assert not UpfrontProcessChoice.objects.exists()

    def test_only_an_accused_takes_processes(self, client, draft, pdf):
        complete(client, draft, pdf)

        response = choose(
            client,
            draft,
            {
                "case_participant_id": str(complainant_of(draft).pk),
                "process_type": "SUMMONS",
                "rounds": 1,
            },
        )

        assert error_codes(response) == {"processes[0].case_participant_id": ["E07042"]}

    def test_a_submitted_case_cannot_change_them(self, client, draft, pdf):
        complete(client, draft, pdf)
        submit(client, draft, "signing")

        response = choose(
            client,
            draft,
            {
                "case_participant_id": str(accused_of(draft).pk),
                "process_type": "WARRANT",
                "rounds": 0,
            },
        )

        assert error_codes(response) == {None: ["E07001"]}

    def test_another_users_case_is_not_found(self, client, client_for, other_user, draft, pdf):
        complete(client, draft, pdf)

        assert client_for(other_user).get(reverse("case-fees", args=[draft])).status_code == 404
        response = client_for(other_user).get(reverse("case-upfront-processes", args=[draft]))
        assert response.status_code == 404

    def test_a_removed_address_blocks_signing_until_chosen_again(self, client, draft, pdf):
        complete(client, draft, pdf)
        accused = accused_of(draft)
        UpfrontProcessChoice.objects.create(
            case_id=draft,
            case_participant=accused,
            process_type="SUMMONS",
            rounds=1,
            address_ids=["00000000-0000-0000-0000-000000000000"],
        )

        response = submit(client, draft, "signing")

        field = f"upfront_processes.{accused.pk}.SUMMONS"
        assert error_codes(response) == {field: ["E07005"]}
        assert bill(client, draft)["problems"][0]["field"] == field


class TestOtherStates:
    """One deployment per state: each seeds only its own rules."""

    def test_gujarat(self, client, make_user, draft, pdf):
        seed_fee_rules("gujarat")
        complete(client, draft, pdf)
        represent(client, make_user, draft, count=2)

        body = bill(client, draft)

        found = lines_by_charge(body)
        assert sorted(found) == [
            "ADVOCATE_WELFARE_FUND",
            "AFFIDAVIT_FEE",
            "COURT_FEE",
            "VAKALATNAMA_FEE",
        ]
        assert found["COURT_FEE"][0]["amount"] == "3.00"
        assert found["ADVOCATE_WELFARE_FUND"][0]["amount"] == "20.00"  # whatever the count
        assert found["VAKALATNAMA_FEE"][0]["amount"] == "4.00"  # 2 per advocate
        # The sworn affidavit: no party in person left, none uploaded.
        assert found["AFFIDAVIT_FEE"][0]["quantity_breakdown"] == {"affidavits": 1}
        # PMT-14: no upfront process payment, so no process lines and no step.
        body = upfront(client, draft)
        assert (body["offered"], body["process_types"], body["accused"]) == (False, [], [])
        response = choose(
            client,
            draft,
            {
                "case_participant_id": str(accused_of(draft).pk),
                "process_type": "SUMMONS",
                "rounds": 1,
            },
        )
        assert error_codes(response) == {None: ["E07041"]}

    def test_punjab_haryana(self, client, make_user, draft, pdf, today):
        seed_fee_rules("punjab_haryana")
        complete(client, draft, pdf)
        represent(client, make_user, draft, count=3)
        make_late(today)

        found = lines_by_charge(bill(client, draft))

        assert found["COURT_FEE"][0]["account_head"] == "0030-01-101-99-51"
        assert found["ADVOCATE_WELFARE_FUND"][0]["amount"] == "50.00"
        assert found["VAKALATNAMA_FEE"][0]["amount"] == "6.00"
        assert found["DELAY_CONDONATION_FEE"][0]["amount"] == "20.00"
        # PMT-09: Talwana, flat, whatever the accused and addresses.
        assert found["TALWANA_FEE"][0]["amount"] == "50.00"
        assert "PROCESS_COURT_FEE" not in found


@pytest.mark.usefixtures("case_routing")
class TestPayment:
    def test_signing_raises_the_bill_and_payment_files_the_case(self, client, user, draft, pdf):
        signed_case(client, user, draft, pdf)
        case = Case.objects.get(pk=draft)
        filing_demand = FilingDemand.objects.get(case=case)
        demand = Demand.objects.get(pk=filing_demand.demand_id)

        assert case.status == CaseStatus.PENDING_PAYMENT
        assert (demand.reference_type, demand.reference_id) == ("CASE_FILING", str(case.pk))
        assert demand.total_amount == Decimal("254.00")
        # Raised with no actor: nobody can cancel it over REST (spec 0017 #13).
        assert demand.created_by_id is None
        assert demand.user_id == user.pk

        pay_demand(demand.pk, user)

        case.refresh_from_db()
        filing_demand.refresh_from_db()
        assert case.status == CaseStatus.UNDER_SCRUTINY
        assert case.filed_at
        assert filing_demand.status == FilingDemandStatus.PAID

    def test_the_demand_is_payable_through_the_payments_api(self, client, user, draft, pdf):
        signed_case(client, user, draft, pdf)
        demand_id = bill(client, draft)["demand"]["demand_id"]

        response = client.get(f"/api/v1/payments/demands/{demand_id}/")

        assert response.status_code == 200, response.json()
        assert response.json()["due_amount"] == "254.00"
        # And the filer can start paying it there.
        items = [item["id"] for item in response.json()["items"]]
        started = client.post(
            f"/api/v1/payments/demands/{demand_id}/payments/",
            {"client_request_id": "filing-fee", "demand_item_ids": items, "provider": "mock"},
            format="json",
        )
        assert started.status_code == 201, started.json()

    def test_a_part_payment_does_not_file_the_case(self, client, user, draft, pdf):
        signed_case(client, user, draft, pdf)
        demand = Demand.objects.get(pk=FilingDemand.objects.get(case_id=draft).demand_id)
        item = demand.items.order_by("position").first()
        from apps.payments.services import PaymentService
        from apps.payments.tasks import notify_payment_completed

        payment = PaymentService.create_payment(
            demand=demand, demand_item_ids=[item.pk], client_request_id="part", actor=user
        ).payment
        PaymentService.confirm_payment(payment)
        notify_payment_completed(str(payment.pk))

        assert Case.objects.get(pk=draft).status == CaseStatus.PENDING_PAYMENT
        assert submit(client, draft, "scrutiny").status_code == 409

    def test_the_receiver_is_idempotent(self, client, user, draft, pdf):
        signed_case(client, user, draft, pdf)
        demand_id = FilingDemand.objects.get(case_id=draft).demand_id
        pay_demand(demand_id, user)

        assert fees.on_payment_completed(demand_id, True) is False
        assert Case.objects.get(pk=draft).status == CaseStatus.UNDER_SCRUTINY

    def test_a_demand_the_case_did_not_raise_is_ignored(self, client, user, draft, pdf):
        signed_case(client, user, draft, pdf)
        other = DemandService.raise_demand(
            case=draft,
            reference_type="CASE_FILING",
            reference_id=str(draft),
            items=[{"charge_type": "COURT_FEE", "description": "x", "unit_amount": "1"}],
        )
        pay_demand(other.pk, user)

        assert Case.objects.get(pk=draft).status == CaseStatus.PENDING_PAYMENT

    def test_scrutiny_follows_a_lost_payment_notice(self, client, user, draft, pdf):
        signed_case(client, user, draft, pdf)
        demand = Demand.objects.get(pk=FilingDemand.objects.get(case_id=draft).demand_id)
        from apps.payments.services import PaymentService

        payment = PaymentService.create_payment(
            demand=demand,
            demand_item_ids=list(demand.items.values_list("pk", flat=True)),
            client_request_id="lost",
            actor=user,
        ).payment
        PaymentService.confirm_payment(payment)  # the notice never runs

        response = submit(client, draft, "scrutiny")

        assert response.status_code == 200, response.json()
        assert response.json()["status"] == "UNDER_SCRUTINY"
        assert FilingDemand.objects.get(case_id=draft).status == FilingDemandStatus.PAID

    def test_nothing_due_skips_payment(self, client, user, draft, pdf):
        rule = BusinessRule.objects.get(code="FILING_FEES")
        rule.rule_expression = rule.rule_expression.replace(
            '"value": "filter(flatten(', '"value": "filter(0 > 1 ? flatten(', 1
        ).replace(']), #.unit_amount > 0)"', ']) : [], #.unit_amount > 0)"', 1)
        rule.save()

        signed_case(client, user, draft, pdf)

        case = Case.objects.get(pk=draft)
        assert case.status == CaseStatus.UNDER_SCRUTINY
        assert not FilingDemand.objects.filter(case=case).exists()

    def test_unreadable_rules_keep_the_signature_and_wait(self, client, user, draft, pdf):
        complainant = complete(client, draft, pdf)
        Person.objects.filter(pk=complainant["person_id"]).update(user=user)
        submit(client, draft, "signing")
        open_signing_package(user, draft)
        BusinessRule.objects.filter(code="FILING_FEES").update(is_active=False)

        response = sign(
            client, draft, complainant["case_participant_id"], signed_document(user, draft)
        )

        assert response.status_code == 200
        assert Case.objects.get(pk=draft).status == CaseStatus.PENDING_PAYMENT
        assert not FilingDemand.objects.exists()
        retry = submit(client, draft, "payment")
        assert error_codes(retry) == {None: ["E07040"]}
        BusinessRule.objects.filter(code="FILING_FEES").update(is_active=True)
        assert submit(client, draft, "payment").status_code == 200
        assert FilingDemand.objects.filter(case_id=draft, status="OPEN").exists()

    def test_payment_can_be_asked_for_by_a_complainant(
        self, client, client_for, make_user, user, draft, pdf
    ):
        # Signed while the rules were unreadable: pending payment, no bill yet.
        complainant = complete(client, draft, pdf)
        Person.objects.filter(pk=complainant["person_id"]).update(user=user)
        submit(client, draft, "signing")
        open_signing_package(user, draft)
        BusinessRule.objects.filter(code="FILING_FEES").update(is_active=False)
        sign(client, draft, complainant["case_participant_id"], signed_document(user, draft))
        assert Case.objects.get(pk=draft).status == CaseStatus.PENDING_PAYMENT
        assert not FilingDemand.objects.filter(case_id=draft).exists()
        BusinessRule.objects.filter(code="FILING_FEES").update(is_active=True)
        other = make_user()
        Person.objects.filter(pk=complainant["person_id"]).update(user=other)

        response = submit(client_for(other), draft, "payment")

        assert response.status_code == 200, response.json()
        assert FilingDemand.objects.filter(case_id=draft, status="OPEN").count() == 1
        assert Demand.objects.filter(reference_id=str(draft)).count() == 1

    def test_a_cancelled_bill_is_raised_again(self, client, user, draft, pdf):
        signed_case(client, user, draft, pdf)
        filing_demand = FilingDemand.objects.get(case_id=draft)
        DemandService.cancel_demand(Demand.objects.get(pk=filing_demand.demand_id))

        assert submit(client, draft, "scrutiny").status_code == 409
        assert submit(client, draft, "payment").status_code == 200

        filing_demand.refresh_from_db()
        assert filing_demand.status == FilingDemandStatus.CANCELLED
        assert FilingDemand.objects.filter(case_id=draft, status="OPEN").count() == 1

    @pytest.mark.parametrize("path", ["notice", "filer"])
    def test_the_filing_date_is_when_the_payment_settled(self, client, user, draft, pdf, path):
        """Settled before midnight, noticed after: filed on the day it was paid."""
        from apps.payments.models import Payment
        from apps.payments.services import PaymentService
        from apps.payments.tasks import notify_payment_completed

        signed_case(client, user, draft, pdf)
        demand = Demand.objects.get(pk=FilingDemand.objects.get(case_id=draft).demand_id)
        payment = PaymentService.create_payment(
            demand=demand,
            demand_item_ids=list(demand.items.values_list("pk", flat=True)),
            client_request_id="settled",
            provider="mock",
            actor=user,
        ).payment
        PaymentService.confirm_payment(payment)
        settled = datetime.datetime(2026, 12, 3, 23, 59, tzinfo=datetime.UTC)
        Payment.objects.filter(pk=payment.pk).update(completed_at=settled)

        if path == "notice":
            notify_payment_completed(str(payment.pk))
        else:
            assert submit(client, draft, "scrutiny").status_code == 200

        case = Case.objects.get(pk=draft)
        assert (case.status, case.filed_at) == (CaseStatus.UNDER_SCRUTINY, settled)

    def test_signing_again_once_filed_says_already_signed(self, client, user, draft, pdf):
        """A replayed signature after payment filed the case is E07007, not a bad transition."""
        complainant = signed_case(client, user, draft, pdf)
        pay_demand(FilingDemand.objects.get(case_id=draft).demand_id, user)
        assert Case.objects.get(pk=draft).status == CaseStatus.UNDER_SCRUTINY

        response = sign(
            client, draft, complainant["case_participant_id"], signed_document(user, draft)
        )

        assert response.status_code == 409
        assert error_codes(response) == {None: ["E07007"]}

    def test_the_bill_after_payment_shows_it_paid(self, client, user, draft, pdf):
        signed_case(client, user, draft, pdf)
        before = bill(client, draft)

        pay_demand(before["demand"]["demand_id"], user)

        after = bill(client, draft)
        assert (after["amount_due"], after["already_paid"]) == ("0.00", before["total_amount"])
        assert after["demand"] is None


class TestCancelOpenBill:
    """The delete-draft step (efiling LIFE-14) cancels the open bill first."""

    def test_the_open_bill_is_cancelled(self, client, user, draft, pdf):
        signed_case(client, user, draft, pdf)
        filing_demand = FilingDemand.objects.get(case_id=draft)

        with transaction.atomic():
            cancelled = fees.cancel_open_bill(Case.objects.select_for_update().get(pk=draft), user)

        assert cancelled.pk == filing_demand.pk
        filing_demand.refresh_from_db()
        assert filing_demand.status == FilingDemandStatus.CANCELLED
        assert Demand.objects.get(pk=filing_demand.demand_id).status == DemandStatus.CANCELLED

    def test_nothing_to_cancel_is_no_error(self, client, draft, pdf):
        complete(client, draft, pdf)

        assert fees.cancel_open_bill(Case.objects.get(pk=draft)) is None

    def test_a_bill_paid_in_part_is_not_cancelled(self, client, user, draft, pdf):
        from apps.payments.services import PaymentService

        signed_case(client, user, draft, pdf)
        filing_demand = FilingDemand.objects.get(case_id=draft)
        demand = Demand.objects.get(pk=filing_demand.demand_id)
        payment = PaymentService.create_payment(
            demand=demand,
            demand_item_ids=[demand.items.order_by("position").first().pk],
            client_request_id="part",
            provider="mock",
            actor=user,
        ).payment
        PaymentService.confirm_payment(payment)

        with pytest.raises(BusinessError) as excinfo:
            fees.cancel_open_bill(Case.objects.get(pk=draft), user)

        assert excinfo.value.error.code == "E06021"
        filing_demand.refresh_from_db()
        assert filing_demand.status == FilingDemandStatus.OPEN


@pytest.mark.usefixtures("case_routing")
class TestResubmission:
    """LIFE-12: recalculated; an increase is collected, otherwise payment is skipped."""

    def correct(self, case_id):
        case = Case.objects.get(pk=case_id)
        case.status = CaseStatus.PENDING_CORRECTION
        case.save()
        return case

    def resign(self, client, user, case_id, complainant):
        case = Case.objects.get(pk=case_id)
        filing.return_to_signing(case)
        open_signing_package(user, case_id)
        response = sign(
            client, case_id, complainant["case_participant_id"], signed_document(user, case_id)
        )
        assert response.status_code == 200, response.json()

    def test_only_the_increase_is_collected(self, client, user, draft, pdf):
        complainant = signed_case(client, user, draft, pdf)
        pay_demand(FilingDemand.objects.get(case_id=draft).demand_id, user)
        self.correct(draft)
        set_cheque_amount(draft, 150000)  # complaint fee 250 -> 500

        assert bill(client, draft)["amount_due"] == "250.00"
        self.resign(client, user, draft, complainant)

        second = FilingDemand.objects.get(case_id=draft, status=FilingDemandStatus.OPEN)
        demand = Demand.objects.get(pk=second.demand_id)
        assert demand.total_amount == Decimal("250.00")
        (item,) = demand.items.all()
        assert (item.charge_type, item.metadata["already_paid"]) == ("COMPLAINT_FEE", "250.00")
        pay_demand(demand.pk, user)
        assert Case.objects.get(pk=draft).status == CaseStatus.UNDER_SCRUTINY

    def test_no_increase_skips_payment(self, client, user, draft, pdf):
        complainant = signed_case(client, user, draft, pdf)
        pay_demand(FilingDemand.objects.get(case_id=draft).demand_id, user)
        self.correct(draft)

        self.resign(client, user, draft, complainant)

        case = Case.objects.get(pk=draft)
        assert case.status == CaseStatus.UNDER_SCRUTINY
        assert FilingDemand.objects.filter(case=case).count() == 1

    def raise_and_pay(self, case_id, user):
        """Raise the bill as the last signature does, and pay it; the case is filed."""
        with transaction.atomic():
            case = Case.objects.select_for_update().get(pk=case_id)
            case.status = CaseStatus.PENDING_PAYMENT
            case.save()
            fees.raise_filing_demand(case, user)
        pay_demand(FilingDemand.objects.get(case_id=case_id).demand_id, user)
        assert Case.objects.get(pk=case_id).status == CaseStatus.UNDER_SCRUTINY

    def end_representations(self, case_id, count):
        for representation in Representation.objects.filter(
            case_id=case_id, case_participant=complainant_of(case_id)
        )[:count]:
            Representation.objects.filter(pk=representation.pk).update(is_active=False)

    def test_an_account_that_rose_is_billed_though_another_fell(
        self, client, make_user, user, draft, pdf
    ):
        complete(client, draft, pdf)
        represent(client, make_user, draft, count=2)
        self.raise_and_pay(draft, user)
        self.correct(draft)
        # One advocate leaves: welfare fund 200 -> 100, stipend 50 -> 25 (-125),
        # both paid into one account.
        self.end_representations(draft, 1)
        set_cheque_amount(draft, 60000)  # complaint fee 250 -> 500 (+250)

        body = bill(client, draft)

        # The total rose by 125, but the complaint fee's account gets its full 250.
        assert (body["already_paid"], body["total_amount"]) == ("549.00", "674.00")
        assert body["amount_due"] == "250.00"
        due = fees.draw_bill(Case.objects.get(pk=draft))["due_items"]
        assert [(i["charge_type"], i["amount"]) for i in due] == [
            ("COMPLAINT_FEE", Decimal("250.00"))
        ]

    def test_a_total_no_higher_than_paid_still_bills_an_account_that_rose(
        self, client, make_user, user, draft, pdf
    ):
        complete(client, draft, pdf)
        represent(client, make_user, draft, count=3)
        self.raise_and_pay(draft, user)
        self.correct(draft)
        # Two advocates leave (-250) as the complaint fee rises a slab (+250).
        self.end_representations(draft, 2)
        set_cheque_amount(draft, 60000)

        body = bill(client, draft)

        assert body["total_amount"] == body["already_paid"] == "674.00"
        assert body["amount_due"] == "250.00"

    def choose_rounds(self, case_id, **rounds):
        """Set the accused's rounds per process type, at every address they have."""
        accused = accused_of(case_id)
        addresses = [str(a.pk) for a in fees.accused_addresses(fees._accused(accused.case)[0])]
        for process_type, (count, at) in rounds.items():
            UpfrontProcessChoice.objects.update_or_create(
                case_participant=accused,
                process_type=process_type,
                defaults={"case": accused.case, "rounds": count, "address_ids": addresses[:at]},
            )

    def file_with_four_rounds_at_two_addresses(self, client, user, draft, pdf):
        """Sign and pay a case whose process fee is 32: summons and warrant, 4 rounds x 2."""
        complainant = complete(client, draft, pdf)
        accused = accused_of(draft)
        response = client.patch(
            item_url("case-participant-detail", accused.pk),
            {"addresses": [ADDRESS_DEFAULTS, SECOND_ADDRESS]},
            format="json",
        )
        assert response.status_code == 200, response.json()
        self.choose_rounds(draft, SUMMONS=(4, 2), WARRANT=(4, 2))
        Person.objects.filter(pk=complainant["person_id"]).update(user=user)
        assert submit(client, draft, "signing").status_code == 200
        open_signing_package(user, draft)
        signed = sign(
            client, draft, complainant["case_participant_id"], signed_document(user, draft)
        )
        assert signed.status_code == 200, signed.json()
        demand_id = FilingDemand.objects.get(case_id=draft).demand_id
        assert Demand.objects.get(pk=demand_id).total_amount == Decimal("282.00")
        pay_demand(demand_id, user)
        return complainant

    def test_process_fee_paid_is_not_set_against_another_account(
        self, client, user, draft, pdf, today
    ):
        complainant = self.file_with_four_rounds_at_two_addresses(client, user, draft, pdf)
        self.correct(draft)
        # Process fee 32 -> 2, while delay condonation now attaches its 20 fee.
        self.choose_rounds(draft, SUMMONS=(1, 1), WARRANT=(0, 0), NOTICE=(0, 0))
        make_late(today)

        self.resign(client, user, draft, complainant)

        # 282 paid, 272 now, yet the delay condonation fee's account is owed 20.
        second = FilingDemand.objects.get(case_id=draft, status=FilingDemandStatus.OPEN)
        demand = Demand.objects.get(pk=second.demand_id)
        assert demand.total_amount == Decimal("20.00")
        (item,) = demand.items.all()
        assert item.charge_type == "DELAY_CONDONATION_FEE"
        assert "already_paid" not in item.metadata
        pay_demand(demand.pk, user)
        assert Case.objects.get(pk=draft).status == CaseStatus.UNDER_SCRUTINY

    def test_paid_upfront_rounds_are_the_cases_process_pool(self, client, user, draft, pdf):
        """PMT-04, FEE-04: what is paid upfront is the pool the processes module draws on."""
        self.file_with_four_rounds_at_two_addresses(client, user, draft, pdf)

        # Summons and warrant, each 2 x 2 addresses x 4 rounds.
        pool = paid_total(case=draft, charge_types=[ChargeType.PROCESS_COURT_FEE])
        assert pool == Decimal("32.00")
        items = DemandItem.objects.filter(
            demand__case_id=draft, charge_type=ChargeType.PROCESS_COURT_FEE
        )
        accused = str(accused_of(draft).pk)
        assert sorted(
            (i.metadata["process_type"], i.metadata["case_participant_id"], i.quantity)
            for i in items
        ) == [("SUMMONS", accused, Decimal("8")), ("WARRANT", accused, Decimal("8"))]

    def test_an_address_removed_in_correction_raises_no_new_bill(self, client, user, draft, pdf):
        """PAY-12, LIFE-12: fewer addresses lower the bill; no bill is raised, the pool keeps it."""
        complainant = self.file_with_four_rounds_at_two_addresses(client, user, draft, pdf)
        case = self.correct(draft)
        correction.open_for_correction(case, {"mode": correction.ALL}, uuid.uuid4())
        accused = accused_of(draft)
        response = client.patch(
            item_url("case-participant-detail", accused.pk),
            {"addresses": [ADDRESS_DEFAULTS]},
            format="json",
        )
        assert response.status_code == 200, response.json()

        body = bill(client, draft)
        # The chosen address that is gone no longer counts: 2 x 1 address x 4 rounds each.
        found = lines_by_charge(body)["PROCESS_COURT_FEE"]
        assert [line["quantity_breakdown"] for line in found] == [
            {"addresses": 1, "rounds": 4},
            {"addresses": 1, "rounds": 4},
        ]
        assert (body["already_paid"], body["amount_due"]) == ("282.00", "0.00")

        self.resign(client, user, draft, complainant)
        assert Case.objects.get(pk=draft).status == CaseStatus.UNDER_SCRUTINY
        assert FilingDemand.objects.filter(case_id=draft).count() == 1
        assert paid_total(case=draft, charge_types=[ChargeType.PROCESS_COURT_FEE]) == Decimal(
            "32.00"
        )


def _line(charge_type, amount, account_head=""):
    amount = Decimal(amount)
    return {
        "charge_type": charge_type,
        "description": charge_type.title(),
        "quantity": Decimal(2),
        "unit_amount": amount / 2,
        "amount": amount,
        "account_head": account_head,
        "metadata": {"quantity_breakdown": {"rounds": 2}},
    }


WELFARE_ACCOUNT = "8031-00-102-94-07-00-00-N-V"


class TestNetting:
    """``_net``: only the increase going to each account is collected (LIFE-12)."""

    def due(self, items, paid):
        return [(line["charge_type"], line["amount"]) for line in fees._net(items, paid)]

    def test_nothing_paid_bills_every_line_as_drawn(self):
        items = [_line("COURT_FEE", "10"), _line("COMPLAINT_FEE", "250")]

        assert fees._net(items, {}) == items

    def test_a_line_paid_in_part_is_billed_for_the_rest(self):
        items = [_line("COMPLAINT_FEE", "500")]

        (line,) = fees._net(items, {"COMPLAINT_FEE": Decimal("250")})

        assert (line["charge_type"], line["amount"]) == ("COMPLAINT_FEE", Decimal("250"))
        assert line["metadata"] == {"already_paid": "250"}
        assert (line["quantity"], line["unit_amount"]) == (Decimal(1), Decimal("250"))
        assert line["description"] == "Complaint_Fee (balance)"

    def test_an_account_that_fell_is_not_set_against_one_that_rose(self):
        items = [
            _line("ADVOCATE_WELFARE_FUND", "100", WELFARE_ACCOUNT),
            _line("COMPLAINT_FEE", "500"),
        ]
        paid = {WELFARE_ACCOUNT: Decimal("200"), "COMPLAINT_FEE": Decimal("250")}

        assert self.due(items, paid) == [("COMPLAINT_FEE", Decimal("250"))]

    def test_an_equal_total_still_collects_what_an_account_gained(self):
        """Paid 100 welfare + 150 court fee; now 150 + 100: the total is the same,
        yet the welfare fund is owed 50 more, and the court fee's 50 is not moved to it.
        """
        items = [_line("ADVOCATE_WELFARE_FUND", "150"), _line("COURT_FEE", "100")]
        paid = {"ADVOCATE_WELFARE_FUND": Decimal("100"), "COURT_FEE": Decimal("150")}

        assert self.due(items, paid) == [("ADVOCATE_WELFARE_FUND", Decimal("50"))]

    def test_no_account_getting_more_bills_nothing(self):
        items = [
            _line("ADVOCATE_WELFARE_FUND", "100", WELFARE_ACCOUNT),
            _line("COMPLAINT_FEE", "250"),
        ]
        paid = {WELFARE_ACCOUNT: Decimal("300"), "COMPLAINT_FEE": Decimal("250")}

        assert fees._net(items, paid) == []

    def test_a_head_no_longer_billed_is_not_credited_elsewhere(self):
        items = [_line("COMPLAINT_FEE", "500")]
        paid = {"STIPEND_STAMP": Decimal("75"), "COMPLAINT_FEE": Decimal("250")}

        assert self.due(items, paid) == [("COMPLAINT_FEE", Decimal("250"))]

    def test_heads_sharing_an_account_are_netted_together(self):
        items = [
            _line("ADVOCATE_WELFARE_FUND", "100", WELFARE_ACCOUNT),
            _line("STIPEND_STAMP", "150", WELFARE_ACCOUNT),
        ]

        # 250 was paid into the account and 250 goes to it now.
        assert fees._net(items, {WELFARE_ACCOUNT: Decimal("250")}) == []
        assert self.due(items, {WELFARE_ACCOUNT: Decimal("200")}) == [
            ("STIPEND_STAMP", Decimal("50"))
        ]

    def test_process_court_fee_paid_works_as_a_pool(self):
        items = [_line("PROCESS_COURT_FEE", "6"), _line("PROCESS_COURT_FEE", "8")]

        assert self.due(items, {"PROCESS_COURT_FEE": Decimal("10")}) == [
            ("PROCESS_COURT_FEE", Decimal("4"))
        ]

    def test_what_is_billed_is_each_accounts_increase(self):
        items = [
            _line("COURT_FEE", "12.50"),
            _line("ADVOCATE_WELFARE_FUND", "100", WELFARE_ACCOUNT),
            _line("COMPLAINT_FEE", "1000"),
            _line("PROCESS_COURT_FEE", "6"),
            _line("PROCESS_COURT_FEE", "8"),
        ]
        paid = {
            "COURT_FEE": Decimal("12.50"),
            WELFARE_ACCOUNT: Decimal("300"),
            "COMPLAINT_FEE": Decimal("500"),
            "PROCESS_COURT_FEE": Decimal("10"),
        }

        # Complaint fee +500 and process fee +4; the welfare account's 200 fall is kept.
        assert sum(line["amount"] for line in fees._net(items, paid)) == Decimal("504")


class TestFeeRuleContract:
    def test_every_state_rule_keeps_the_contract(self):
        for state in ("kerala", "gujarat", "punjab_haryana"):
            seed_fee_rules(state)
            for code, schema_in, schema_out in (
                (
                    fee_rules.UPFRONT_RULE,
                    fee_rules.UPFRONT_INPUT_SCHEMA,
                    fee_rules.UPFRONT_OUTPUT_SCHEMA,
                ),
                (fee_rules.FEES_RULE, fee_rules.FEES_INPUT_SCHEMA, fee_rules.FEES_OUTPUT_SCHEMA),
            ):
                rule = BusinessRule.objects.get(code=code)
                assert (rule.rule_input_schema, rule.rule_output_schema) == (
                    schema_in,
                    schema_out,
                ), (state, code)

    def test_a_result_breaking_the_contract_is_refused(self, monkeypatch):
        monkeypatch.setattr(
            fee_rules.BusinessRuleService,
            "evaluate",
            lambda code, facts: {"result": {"lines": [{"charge_type": "COURT_FEE"}]}},
        )

        with pytest.raises(BusinessError) as excinfo:
            fee_rules.fee_lines(
                {
                    "case_type": "CHEQUE_BOUNCE",
                    "advocate_count": 0,
                    "complainants": [],
                    "cheque_total": 0,
                    "delay_condonation": False,
                    "affidavit_count": 0,
                    "processes": [],
                }
            )

        assert excinfo.value.error.code == "E07040"

    def test_a_process_type_listed_twice_is_refused(self, monkeypatch):
        """Two rows for one process would bill it twice, at different rounds."""
        row = {"process_type": "SUMMONS", "min_rounds": 1, "max_rounds": 4}
        monkeypatch.setattr(
            fee_rules.BusinessRuleService,
            "evaluate",
            lambda code, facts: {
                "result": {
                    "offered": True,
                    "process_types": [
                        {**row, "default_rounds": 1},
                        {**row, "default_rounds": 2},
                    ],
                }
            },
        )

        with pytest.raises(BusinessError) as excinfo:
            fee_rules.upfront_options("CHEQUE_BOUNCE", False)

        assert excinfo.value.error.code == "E07040"

    def test_an_unknown_charge_type_is_refused(self, client, draft, pdf, monkeypatch):
        complete(client, draft, pdf)
        monkeypatch.setattr(
            fee_rules,
            "fee_lines",
            lambda facts: [{"charge_type": "MADE_UP", "description": "x", "unit_amount": 1}],
        )

        response = client.get(reverse("case-fees", args=[draft]))

        assert error_codes(response) == {None: ["E07040"]}


def test_a_signing_package_is_completed_before_payment(client, user, draft, pdf):
    signed_case(client, user, draft, pdf)

    package = ComplaintSigningPackage.objects.get(case_id=draft)
    assert package.status == SigningPackageStatus.COMPLETE
    assert FilingDemand.objects.get(case_id=draft).signing_round == package.signing_round
    assert Demand.objects.get().status == DemandStatus.RAISED


class TestChoosingProcessesInCorrection:
    """A flag on an accused opens their process choices, as their addresses may change (§7)."""

    @pytest.fixture
    def answers(self):
        """Collect what each correction write tells scrutiny."""
        found = []

        def receiver(sender, **kwargs):
            found.append((kwargs["field_ref"], tuple(kwargs["records"])))

        signals.case_field_changed.connect(receiver, weak=False)
        yield found
        signals.case_field_changed.disconnect(receiver)

    def send_back(self, case_id, **scope):
        Case.objects.filter(pk=case_id).update(status=CaseStatus.PENDING_CORRECTION)
        scope = {"mode": "MARKED", "fields": [], "sections": [], "documents": [], **scope}
        correction.open_for_correction(Case.objects.get(pk=case_id), scope, uuid.uuid4())

    def summons(self, participant, address_id):
        return {
            "case_participant_id": str(participant.pk),
            "process_type": "SUMMONS",
            "rounds": 1,
            "address_ids": [address_id],
        }

    def address_ids(self, client, case_id):
        """Return each accused's address ids, in order."""
        return [
            [address["address_id"] for address in row["addresses"]]
            for row in upfront(client, case_id)["accused"]
        ]

    def test_a_new_address_can_be_chosen_after_the_old_one_is_replaced(
        self, client, draft, pdf, answers
    ):
        complete(client, draft, pdf)
        accused = accused_of(draft)
        [[old]] = self.address_ids(client, draft)
        assert choose(client, draft, self.summons(accused, old)).status_code == 200
        self.send_back(draft, fields=["ACC-2[0]"], records=["ACC[0]"])
        response = client.patch(
            item_url("case-participant-detail", accused.pk),
            {"addresses": [SECOND_ADDRESS]},
            format="json",
        )
        assert response.status_code == 200, response.json()
        case = Case.objects.get(pk=draft)
        assert fees.selection_problems(fees.upfront_selection(case))
        answers.clear()
        [[new]] = self.address_ids(client, draft)

        response = choose(client, draft, self.summons(accused, new))

        assert response.status_code == 200, response.json()
        assert not fees.selection_problems(fees.upfront_selection(case))
        # It says nothing about the flagged value, so must not answer its flag.
        assert answers
        assert all(records == () for _ref, records in answers)

    @pytest.mark.parametrize(
        "scope",
        [
            {"fields": ["LIT-4[0]"], "records": ["LIT[0]"]},
            {"fields": ["ACC-2[1]"], "records": ["ACC[1]"]},
            {"fields": ["CHQ-2[0]"]},
        ],
    )
    def test_a_flag_elsewhere_does_not_open_them(self, client, draft, pdf, scope):
        complete(client, draft, pdf)
        [[address]] = self.address_ids(client, draft)
        self.send_back(draft, **scope)

        response = choose(client, draft, self.summons(accused_of(draft), address))

        assert response.status_code == 409
        assert not UpfrontProcessChoice.objects.filter(case_id=draft).exists()

    def test_representatives_of_one_institution_open_together(self, client, draft, pdf):
        complete(client, draft, pdf)
        first = accused_of(draft)
        institution = make_institution()
        CaseParticipant.objects.filter(pk=first.pk).update(institution=institution)
        second = CaseParticipant.objects.create(
            case_id=draft,
            person=Person.objects.create(name="Second director"),
            institution=institution,
            role=ParticipantRole.ACCUSED,
            ordinal=2,
            name_at_filing="Second director",
            resides_within_jurisdiction=True,
        )
        address = make_address()
        CaseContact.objects.create(
            case_id=draft,
            institution=institution,
            contact_type=ContactType.ADDRESS,
            address=address,
            ordinal=1,
        )
        self.send_back(draft, fields=["ACC-2[0]"], records=["ACC[0]"])

        response = choose(client, draft, self.summons(second, str(address.pk)))

        assert response.status_code == 200, response.json()
