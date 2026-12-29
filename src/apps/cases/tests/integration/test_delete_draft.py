"""Deleting a filing up to payment, and its bill with it (efiling LIFE-14, spec 0021 §8.1).

``DELETE /cases/{id}/``: only the creator, only before the case is paid for and
filed. A case pending payment has its open ``CASE_FILING`` demand cancelled, so
it can no longer be paid, and its ``FilingDemand`` is marked cancelled.
"""

import pytest
from django.urls import reverse

from apps.cases.models import Case, CaseStatus, FilingDemand, FilingDemandStatus
from apps.esign.constants import ESignStatus
from apps.esign.models import ESignTransaction
from apps.parties.models import Person
from apps.payments.enums import DemandStatus
from apps.payments.models import Demand
from apps.payments.services import PaymentService

from ..conftest import error_codes
from ..fees_factories import pay_demand
from ..test_fees import signed_case
from ..test_filing import make_complete_case, submit

pytestmark = pytest.mark.django_db


def delete(client, case_id):
    return client.delete(reverse("case-detail", args=[case_id]))


def test_a_case_pending_payment_is_deleted_and_its_bill_cancelled(client, user, draft, pdf):
    signed_case(client, user, draft, pdf)
    filing_demand = FilingDemand.objects.get(case_id=draft)
    demand = Demand.objects.get(pk=filing_demand.demand_id)
    assert (Case.objects.get(pk=draft).status, demand.status) == (
        CaseStatus.PENDING_PAYMENT,
        DemandStatus.RAISED,
    )

    response = delete(client, draft)

    assert response.status_code == 204
    assert Case.objects.get(pk=draft).status == CaseStatus.DELETED
    demand.refresh_from_db()
    assert demand.status == DemandStatus.CANCELLED
    filing_demand.refresh_from_db()
    assert filing_demand.status == FilingDemandStatus.CANCELLED
    # Gone for everyone: not found, not listed, and its bill no longer payable.
    assert client.get(reverse("case-detail", args=[draft])).status_code == 404
    assert client.get(reverse("case-list")).json()["results"] == []
    assert client.get(reverse("case-fees", args=[draft])).status_code == 404
    paying = client.post(
        f"/api/v1/payments/demands/{demand.pk}/payments/",
        {
            "client_request_id": "after-delete",
            "demand_item_ids": list(map(str, demand.items.values_list("pk", flat=True))),
            "provider": "mock",
        },
        format="json",
    )
    assert paying.status_code >= 400


@pytest.mark.parametrize("step", [None, "signing"], ids=["draft", "pending signature"])
def test_a_draft_or_a_case_pending_signature_is_deleted(client, draft, pdf, step):
    make_complete_case(client, draft, pdf)
    if step:
        assert submit(client, draft, step).status_code == 200

    assert delete(client, draft).status_code == 204

    assert Case.objects.get(pk=draft).status == CaseStatus.DELETED
    assert not FilingDemand.objects.filter(case_id=draft).exists()


def test_only_the_creator_deletes(client, client_for, make_user, user, draft, pdf):
    complainant = signed_case(client, user, draft, pdf)
    other = make_user()
    # On the filing side as a complainant, but not the creator.
    Person.objects.filter(pk=complainant["person_id"]).update(user=other)

    response = delete(client_for(other), draft)

    assert (response.status_code, error_codes(response)) == (403, {None: ["E07049"]})
    assert Case.objects.get(pk=draft).status == CaseStatus.PENDING_PAYMENT
    assert FilingDemand.objects.get(case_id=draft).status == FilingDemandStatus.OPEN


def test_someone_off_the_case_is_told_it_does_not_exist(client_for, other_user, draft, pdf, client):
    make_complete_case(client, draft, pdf)

    assert delete(client_for(other_user), draft).status_code == 404
    assert Case.objects.get(pk=draft).status == CaseStatus.DRAFT_IN_PROGRESS


@pytest.mark.usefixtures("case_routing")
def test_a_paid_case_is_not_deleted(client, user, draft, pdf):
    signed_case(client, user, draft, pdf)
    pay_demand(FilingDemand.objects.get(case_id=draft).demand_id, user)
    assert Case.objects.get(pk=draft).status == CaseStatus.UNDER_SCRUTINY

    response = delete(client, draft)

    assert (response.status_code, error_codes(response)) == (409, {None: ["E07004"]})
    assert Case.objects.get(pk=draft).status == CaseStatus.UNDER_SCRUTINY


def test_a_bill_paid_in_part_keeps_the_case(client, user, draft, pdf):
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

    response = delete(client, draft)

    assert (response.status_code, error_codes(response)) == (409, {None: ["E06021"]})
    assert Case.objects.get(pk=draft).status == CaseStatus.PENDING_PAYMENT
    filing_demand.refresh_from_db()
    assert filing_demand.status == FilingDemandStatus.OPEN


def test_a_case_back_in_signing_after_correction_is_not_deleted(client, draft, pdf):
    """It was paid for and filed before: correction cycles cannot delete (LIFE-14)."""
    make_complete_case(client, draft, pdf)
    submit(client, draft, "signing")
    Case.objects.filter(pk=draft).update(filed_at="2026-12-01T10:00:00Z")

    response = delete(client, draft)

    assert error_codes(response) == {None: ["E07004"]}
    assert Case.objects.get(pk=draft).status == CaseStatus.PENDING_SIGN


def _attempt(user, draft, status):
    """An e-sign attempt of the case's filing, in ``status``."""
    return ESignTransaction.objects.create(
        module="cases",
        entity_type="CASE_FILING",
        entity_id=str(draft),
        signer=user,
        provider="mock",
        source_file_id="00000000-0000-0000-0000-000000000000",
        placeholder_file_id="placeholder" if status == ESignStatus.SIGNING.value else "",
        status=status,
        expires_at=Case.objects.get(pk=draft).updated_at,
    )


def test_a_pending_e_sign_is_abandoned(client, user, draft, pdf):
    """A signer left the ESP window: the filing can still be deleted, as return-to-draft."""
    make_complete_case(client, draft, pdf)
    submit(client, draft, "signing")
    attempt = _attempt(user, draft, ESignStatus.PENDING.value)

    response = delete(client, draft)

    assert response.status_code == 204
    assert Case.objects.get(pk=draft).status == CaseStatus.DELETED
    attempt.refresh_from_db()
    assert (attempt.status, attempt.failure_code) == (
        ESignStatus.FAILURE.value,
        "ESIGN_ABANDONED",
    )


def test_not_while_a_signature_is_being_written(client, user, draft, pdf):
    make_complete_case(client, draft, pdf)
    submit(client, draft, "signing")
    writing = _attempt(user, draft, ESignStatus.SIGNING.value)
    pending = _attempt(user, draft, ESignStatus.PENDING.value)

    response = delete(client, draft)

    assert error_codes(response) == {None: ["E07039"]}
    assert Case.objects.get(pk=draft).status == CaseStatus.PENDING_SIGN
    # The step rolled back: nothing was abandoned either.
    writing.refresh_from_db()
    pending.refresh_from_db()
    assert (writing.status, pending.status) == (
        ESignStatus.SIGNING.value,
        ESignStatus.PENDING.value,
    )


def test_the_deletion_is_kept_in_the_case_history(client, draft, pdf):
    make_complete_case(client, draft, pdf)

    delete(client, draft)

    latest = Case.objects.get(pk=draft).history.first()
    assert latest.status == CaseStatus.DELETED
