"""Who may see and pay a demand (spec 0017 #13, #18 "Case access").

Access follows ``Demand.case``: the filer, active complainants, accused and POA
holders, and advocates with an active representation on the case. Until the
case is registered, only its filing side (``JOIN-08a``). Everyone else,
witnesses included, gets 404.
"""

from datetime import timedelta

import pytest
from django.contrib.auth.models import AnonymousUser
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.api import errors as api_errors
from apps.cases.models import (
    Case,
    CaseContact,
    CaseStatus,
    ContactType,
    ParticipantRole,
    PoaMandate,
    Representation,
)
from apps.parties.models import Person
from apps.payments import access, errors
from apps.users.models import AdvocateProfile, ApprovalStatus

from .helpers import assert_error, item, item_ids

pytestmark = pytest.mark.django_db


def client_for(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def detail_url(demand):
    return reverse("payments-demand-detail", kwargs={"demand_id": demand.pk})


def pay_url(demand):
    return reverse("payments-demand-payments", kwargs={"demand_id": demand.pk})


def pay_body(demand, key="k"):
    return {"client_request_id": key, "demand_item_ids": [str(i) for i in item_ids(demand)]}


def sees(user, demand) -> bool:
    return access.visible_demands(user).filter(pk=demand.pk).exists()


def register(case_id):
    """Mark the case registered, from when the accused side reaches it."""
    Case.objects.filter(pk=case_id).update(status=CaseStatus.REGISTERED)


def advocate_of_accused(make_user, involve, case_id):
    advocate = make_user("Accused's advocate")
    profile = AdvocateProfile.objects.create(
        user=advocate,
        bar_registration_id=f"KER/{advocate.pk.hex[:8]}",
        approval_status=ApprovalStatus.ACCEPTED,
    )
    client = involve(make_user("Accused"), case_id, ParticipantRole.ACCUSED)
    Representation.objects.create(case_id=case_id, advocate=profile, case_participant=client)
    return advocate


@pytest.fixture
def advocate_on(make_user, involve):
    """An approved advocate representing a complainant on the given case."""

    def factory(case_id, **representation):
        advocate = make_user("Advocate")
        profile = AdvocateProfile.objects.create(
            user=advocate,
            bar_registration_id=f"KER/{advocate.pk.hex[:8]}",
            approval_status=ApprovalStatus.ACCEPTED,
        )
        client = involve(make_user("Client"), case_id)
        Representation.objects.create(
            case_id=case_id, advocate=profile, case_participant=client, **representation
        )
        return advocate

    return factory


class TestWhoIsInvolved:
    def test_the_filer(self, raise_demand, user):
        assert sees(user, raise_demand())

    @pytest.mark.parametrize(
        "role",
        [ParticipantRole.COMPLAINANT, ParticipantRole.ACCUSED, ParticipantRole.POA_HOLDER],
    )
    def test_parties_and_poa_holders(self, raise_demand, make_user, involve, role):
        demand = raise_demand()
        register(demand.case_id)
        party = make_user("Party")
        involve(party, demand.case_id, role)
        assert sees(party, demand)

    @pytest.mark.parametrize("role", [ParticipantRole.COMPLAINANT, ParticipantRole.POA_HOLDER])
    def test_a_party_without_an_account_by_the_mobile_entered_for_them(
        self, raise_demand, make_user, involve, role
    ):
        """Before registration too: they are on the filing side (efiling §18)."""
        demand = raise_demand()
        party = make_user("Party")
        participant = involve(party, demand.case_id, role)
        Person.objects.filter(pk=participant.person_id).update(user=None)
        CaseContact.objects.create(
            case_id=demand.case_id,
            case_participant=participant,
            contact_type=ContactType.MOBILE_NUMBER,
            value=party.mobile_number,
            ordinal=1,
        )
        if role == ParticipantRole.POA_HOLDER:
            # A holder is on the filing side only while acting for a complainant (0040 #3).
            complainant = involve(make_user("Complainant"), demand.case_id)
            PoaMandate.objects.create(
                case_id=demand.case_id,
                poa_participant=participant,
                represented_participant=complainant,
            )
        assert sees(party, demand)

    def test_an_accused_without_an_account_is_not_matched_by_mobile(
        self, raise_demand, make_user, involve
    ):
        demand = raise_demand()
        register(demand.case_id)
        party = make_user("Accused")
        participant = involve(party, demand.case_id, ParticipantRole.ACCUSED)
        Person.objects.filter(pk=participant.person_id).update(user=None)
        CaseContact.objects.create(
            case_id=demand.case_id,
            case_participant=participant,
            contact_type=ContactType.MOBILE_NUMBER,
            value=party.mobile_number,
            ordinal=1,
        )
        assert not sees(party, demand)

    def test_an_advocate_on_the_case(self, raise_demand, advocate_on):
        demand = raise_demand()
        assert sees(advocate_on(demand.case_id), demand)

    @pytest.mark.parametrize(
        "case_status",
        [
            CaseStatus.DRAFT_IN_PROGRESS,
            CaseStatus.PENDING_PAYMENT,
            CaseStatus.UNDER_SCRUTINY,
            CaseStatus.PENDING_CORRECTION,
            CaseStatus.PENDING_REGISTRATION,
        ],
    )
    def test_the_accused_side_is_not_involved_until_registration(
        self, raise_demand, make_user, involve, case_status
    ):
        demand = raise_demand()
        Case.objects.filter(pk=demand.case_id).update(status=case_status)
        accused = make_user("Accused")
        involve(accused, demand.case_id, ParticipantRole.ACCUSED)
        advocate = advocate_of_accused(make_user, involve, demand.case_id)
        complainant = make_user("Complainant")
        involve(complainant, demand.case_id)

        assert not sees(accused, demand)
        assert not sees(advocate, demand)
        assert sees(complainant, demand)

    def test_an_advocate_of_the_accused_once_registered(self, raise_demand, make_user, involve):
        demand = raise_demand()
        register(demand.case_id)
        assert sees(advocate_of_accused(make_user, involve, demand.case_id), demand)

    def test_witnesses_are_not_involved(self, raise_demand, make_user, involve):
        demand = raise_demand()
        witness = make_user("Witness")
        involve(witness, demand.case_id, ParticipantRole.WITNESS)
        assert not sees(witness, demand)

    def test_user_id_alone_grants_nothing(self, raise_demand, make_user):
        """``Demand.user_id`` is informational; access follows the case."""
        party = make_user("Directed party")
        assert not sees(party, raise_demand(user_id=party.pk))

    def test_anonymous_sees_nothing(self, raise_demand):
        raise_demand()
        assert not access.visible_demands(AnonymousUser()).exists()


class TestLeavingTheCase:
    def test_a_removed_participant_loses_access(self, raise_demand, make_user, involve):
        demand = raise_demand()
        party = make_user("Party")
        participant = involve(party, demand.case_id)
        participant.is_active = False
        participant.end_date = timezone.now()
        participant.save()
        assert not sees(party, demand)

    def test_an_ended_participation_loses_access(self, raise_demand, make_user, involve):
        demand = raise_demand()
        party = make_user("Party")
        participant = involve(party, demand.case_id)
        participant.end_date = timezone.now() - timedelta(minutes=1)
        participant.save()
        assert not sees(party, demand)

    def test_an_ended_representation_loses_access(self, raise_demand, advocate_on):
        demand = raise_demand()
        advocate = advocate_on(demand.case_id, to_date=timezone.now() - timedelta(days=1))
        assert not sees(advocate, demand)

    def test_payments_they_made_go_with_it(self, raise_demand, make_user, involve):
        demand = raise_demand()
        party = make_user("Party")
        participant = involve(party, demand.case_id)
        payment_id = (
            client_for(party).post(pay_url(demand), pay_body(demand), format="json").json()["id"]
        )
        participant.is_active = False
        participant.save()
        response = client_for(party).get(
            reverse("payments-payment-detail", kwargs={"payment_id": payment_id})
        )
        assert_error(response, api_errors.NOT_FOUND)


class TestOverTheApi:
    def test_anyone_involved_can_see_and_pay(self, raise_demand, user, make_user, involve):
        demand = raise_demand()
        register(demand.case_id)
        accused = make_user("Accused")
        involve(accused, demand.case_id, ParticipantRole.ACCUSED)

        assert client_for(accused).get(detail_url(demand)).status_code == 200
        response = client_for(accused).post(pay_url(demand), pay_body(demand), format="json")
        assert response.status_code == 201
        # The filer sees the accused's payment too.
        payment_id = response.json()["id"]
        detail = client_for(user).get(
            reverse("payments-payment-detail", kwargs={"payment_id": payment_id})
        )
        assert detail.status_code == 200

    def test_two_participants_pay_different_items(self, raise_demand, user, make_user, involve):
        """Spec 0017 #13/#18: several involved users may pay items of one demand."""
        from apps.payments.models import Demand
        from apps.payments.services import PaymentService

        demand = raise_demand()
        register(demand.case_id)
        accused = make_user("Accused")
        involve(accused, demand.case_id, ParticipantRole.ACCUSED)
        first, *rest = (str(i) for i in item_ids(demand))

        for who, ids, key in ((user, [first], "filer"), (accused, rest, "accused")):
            body = {"client_request_id": key, "demand_item_ids": ids}
            response = client_for(who).post(pay_url(demand), body, format="json")
            assert response.status_code == 201, response.content
            PaymentService.refresh_from_provider(
                demand.payments.get(pk=response.json()["id"])
            )  # the mock provider reports success

        demand = Demand.objects.get(pk=demand.pk)
        assert demand.status == "PAID"
        assert {p.created_by for p in demand.payments.all()} == {user, accused}

    def test_an_accused_gets_404_on_a_case_not_yet_registered(
        self, raise_demand, make_user, involve
    ):
        demand = raise_demand()
        accused = make_user("Accused")
        involve(accused, demand.case_id, ParticipantRole.ACCUSED)

        assert_error(client_for(accused).get(detail_url(demand)), api_errors.NOT_FOUND)
        response = client_for(accused).post(pay_url(demand), pay_body(demand), format="json")
        assert_error(response, api_errors.NOT_FOUND)

    def test_outsider_gets_404_everywhere(self, raise_demand, other_user):
        demand = raise_demand()
        payment_id = (
            client_for(demand.created_by)
            .post(pay_url(demand), pay_body(demand), format="json")
            .json()["id"]
        )
        outsider = client_for(other_user)

        assert outsider.get(reverse("payments-demand-list")).json()["count"] == 0
        for response in (
            outsider.get(detail_url(demand)),
            outsider.post(pay_url(demand), pay_body(demand, key="x"), format="json"),
            outsider.get(pay_url(demand)),
            outsider.post(reverse("payments-demand-cancel", kwargs={"demand_id": demand.pk}), {}),
            outsider.get(reverse("payments-payment-detail", kwargs={"payment_id": payment_id})),
            outsider.post(
                reverse("payments-payment-cancel", kwargs={"payment_id": payment_id}), {}
            ),
        ):
            assert_error(response, api_errors.NOT_FOUND)

    def test_batch_with_a_demand_on_a_foreign_case_is_rejected(
        self, raise_demand, user, other_user, make_case
    ):
        mine = raise_demand([item()])
        theirs = raise_demand([item()], actor=other_user, case=make_case(created_by=other_user))
        body = {
            "client_request_id": "b",
            "selections": [
                {"demand_id": str(d.pk), "demand_item_ids": [str(i) for i in item_ids(d)]}
                for d in (mine, theirs)
            ],
        }
        response = client_for(user).post(reverse("payments-batch-list"), body, format="json")
        assert_error(response, api_errors.NOT_FOUND)

    def test_batch_across_the_callers_cases_is_allowed(self, raise_demand, user, make_case):
        """A bulk filer pays for demands on several cases at once."""
        demands = [raise_demand([item()], case=make_case()) for _ in range(2)]
        body = {
            "client_request_id": "b",
            "selections": [
                {"demand_id": str(d.pk), "demand_item_ids": [str(i) for i in item_ids(d)]}
                for d in demands
            ],
        }
        response = client_for(user).post(reverse("payments-batch-list"), body, format="json")
        assert response.status_code == 201
        # The batch's payments carry the payer's allowed actions (PY-7).
        for payment in response.json()["payments"]:
            assert "confirm" in payment["allowed_actions"]
            assert "updated_by" not in payment


class TestDeletedCase:
    """A deleted case is nobody's: its demands are 404, as the case is (spec 0017 Access PY-5)."""

    def test_the_filer_loses_the_demands_of_a_deleted_draft(self, raise_demand, user):
        demand = raise_demand()
        Case.objects.filter(pk=demand.case_id).update(status=CaseStatus.DELETED)

        assert not sees(user, demand)
        assert_error(client_for(user).get(detail_url(demand)), api_errors.NOT_FOUND)
        assert client_for(user).get(reverse("payments-demand-list")).json()["count"] == 0


class TestTheRecorderStaysHidden:
    """The party side never sees who recorded a collection (spec 0017 Access PY-6)."""

    def test_no_updated_by_after_a_recorded_collection(
        self, raise_demand, user, clerk, attested_provider
    ):
        from apps.payments.services import PaymentService

        demand = raise_demand()
        payment = PaymentService.create_payment(
            demand=demand,
            demand_item_ids=item_ids(demand),
            client_request_id="k",
            provider="counter",
            actor=user,
        ).payment
        PaymentService.record_collection(
            provider="counter",
            provider_payment_id=payment.provider_payment_id,
            amount=payment.amount,
            method="CASH",
            receipt_number="R-1",
            collected_at=timezone.now(),
            actor=clerk,
        )
        payment.refresh_from_db()
        assert payment.updated_by == clerk  # stored, for the admin and the audit

        payer = client_for(user)
        payment_url = reverse("payments-payment-detail", kwargs={"payment_id": payment.pk})
        for body in (
            payer.get(detail_url(demand)).json(),
            payer.get(reverse("payments-demand-list")).json()["results"][0],
            payer.get(payment_url).json(),
            payer.get(pay_url(demand)).json()["results"][0],
        ):
            assert "updated_by" not in body
            assert body["created_by"]["id"] == str(user.pk)
            assert str(clerk.pk) not in str(body)


class TestAllowedActions:
    """``allowed_actions`` on demands and payments (spec 0017 Access PY-7, 0040 A-8)."""

    def demand_actions(self, who, demand):
        return client_for(who).get(detail_url(demand)).json()["allowed_actions"]

    def payment_body(self, who, payment_id):
        url = reverse("payments-payment-detail", kwargs={"payment_id": payment_id})
        return client_for(who).get(url).json()

    def test_a_fresh_demand(self, raise_demand, user, make_user, involve):
        demand = raise_demand()
        party = make_user("Complainant")
        involve(party, demand.case_id)

        assert self.demand_actions(user, demand) == ["pay", "cancel"]  # the raiser
        assert self.demand_actions(party, demand) == ["pay"]

    def test_a_demand_with_every_item_in_flight(self, raise_demand, user, fake_provider):
        demand = raise_demand()
        response = client_for(user).post(pay_url(demand), pay_body(demand), format="json")
        assert response.status_code == 201

        # Nothing left to pay, and a payment in flight blocks the cancel (E06021).
        assert self.demand_actions(user, demand) == []

    def test_a_demand_with_one_item_left(self, raise_demand, user, fake_provider):
        demand = raise_demand()
        body = {"client_request_id": "k", "demand_item_ids": [str(item_ids(demand, 0)[0])]}
        assert client_for(user).post(pay_url(demand), body, format="json").status_code == 201

        assert self.demand_actions(user, demand) == ["pay"]

    def test_a_cancelled_demand(self, raise_demand, user):
        from apps.payments.services import DemandService

        demand = raise_demand()
        DemandService.cancel_demand(demand, reason="withdrawn", actor=user)

        assert self.demand_actions(user, demand) == []

    def test_an_open_payment_is_followed_up_by_its_creator_only(
        self, raise_demand, user, make_user, involve, fake_provider
    ):
        demand = raise_demand()
        party = make_user("Complainant")
        involve(party, demand.case_id)
        payment_id = (
            client_for(user).post(pay_url(demand), pay_body(demand), format="json").json()["id"]
        )

        assert self.payment_body(user, payment_id)["allowed_actions"] == [
            "confirm",
            "cancel",
            "show_action",
        ]
        assert self.payment_body(party, payment_id)["allowed_actions"] == []
        # The payment list and the batch use the same serializer.
        listed = client_for(user).get(pay_url(demand)).json()["results"][0]
        assert listed["allowed_actions"] == ["confirm", "cancel", "show_action"]

    def test_an_initiated_payment_has_no_instructions_to_show(
        self, raise_demand, user, no_provider
    ):
        demand = raise_demand()
        response = client_for(user).post(pay_url(demand), pay_body(demand), format="json")
        assert response.json()["status"] == "INITIATED"
        assert response.json()["allowed_actions"] == ["confirm", "cancel"]

    def test_a_terminal_payment(self, raise_demand, user, no_provider):
        demand = raise_demand()
        payment_id = (
            client_for(user).post(pay_url(demand), pay_body(demand), format="json").json()["id"]
        )
        cancel = reverse("payments-payment-cancel", kwargs={"payment_id": payment_id})
        response = client_for(user).post(cancel, {"reason": "changed my mind"}, format="json")
        assert response.status_code == 200
        assert response.json()["allowed_actions"] == []
        assert self.payment_body(user, payment_id)["allowed_actions"] == []


class TestPartySideMatrix:
    """The party-side rows of the Access table (spec 0017 Access, PY-9).

    Read, pay, follow up and cancel, by profile: ✓ passes, ✗ is ``404 E00105``.
    """

    @pytest.fixture
    def scene(self, raise_demand, user, make_user, involve, advocate_on, fake_provider):
        demand = raise_demand()
        payment_id = (
            client_for(user).post(pay_url(demand), pay_body(demand), format="json").json()["id"]
        )
        accused = make_user("Accused")
        involve(accused, demand.case_id, ParticipantRole.ACCUSED)
        return {
            "demand": demand,
            "payment_id": payment_id,
            "filer": user,
            "complainant_advocate": advocate_on(demand.case_id),
            "accused": accused,
            "accused_advocate": advocate_of_accused(make_user, involve, demand.case_id),
        }

    def reads(self, who, scene):
        client = client_for(who)
        payment = reverse("payments-payment-detail", kwargs={"payment_id": scene["payment_id"]})
        return [
            client.get(detail_url(scene["demand"])),
            client.get(pay_url(scene["demand"])),
            client.get(payment),
        ]

    def test_the_filing_side_reads_before_registration(self, scene):
        for who in ("filer", "complainant_advocate"):
            assert all(r.status_code == 200 for r in self.reads(scene[who], scene)), who

    def test_the_accused_side_reads_once_registered(self, scene):
        for who in ("accused", "accused_advocate"):
            for response in self.reads(scene[who], scene):
                assert_error(response, api_errors.NOT_FOUND)
        register(scene["demand"].case_id)
        for who in ("accused", "accused_advocate"):
            assert all(r.status_code == 200 for r in self.reads(scene[who], scene)), who

    def test_a_non_creator_reads_but_does_not_follow_up(self, scene):
        """Own rows: anyone else on the case gets 403 E06017 (spec 0017 Access)."""
        client = client_for(scene["complainant_advocate"])
        kwargs = {"payment_id": scene["payment_id"]}
        for name, body in (
            ("payments-payment-cancel", {"reason": "x"}),
            ("payments-payment-confirm", {}),
        ):
            assert_error(
                client.post(reverse(name, kwargs=kwargs), body, format="json"),
                errors.NOT_PAYMENT_CREATOR,
            )
        assert_error(
            client.get(reverse("payments-payment-action", kwargs=kwargs)),
            errors.NOT_PAYMENT_CREATOR,
        )

    def test_court_staff_get_404_whatever_they_hold(self, scene, make_staff, grant):
        """Court staff are not involved in a case (Access, "Court column on the party side")."""
        from apps.organizations.tests.court_factories import make_establishment
        from apps.payments.court_actions import ALL
        from apps.scrutiny import court_actions as scrutiny_actions

        court = make_establishment("CASE_EST")
        Case.objects.filter(pk=scene["demand"].case_id).update(
            establishment_id=court.pk, status=CaseStatus.REGISTERED
        )
        staff = grant(make_staff("Registrar"), *ALL, *scrutiny_actions.ALL, at=court)
        for response in self.reads(staff, scene):
            assert_error(response, api_errors.NOT_FOUND)
        response = client_for(staff).post(
            pay_url(scene["demand"]), pay_body(scene["demand"], key="s"), format="json"
        )
        assert_error(response, api_errors.NOT_FOUND)
        assert client_for(staff).get(reverse("payments-demand-list")).json()["count"] == 0
