"""The collection desk in the Django admin (spec 0032 #10, #17.4; spec 0017 Access PY-4).

Counter staff work in ``CollectionAdmin``: open with ``is_staff`` and the court
actions, never with a Django model permission, and scoped to their courts.
"""

import pytest
from django.contrib.admin.sites import site
from django.test import Client, RequestFactory
from django.urls import reverse
from django.utils import timezone

from apps.cases.models import Case
from apps.organizations.tests.court_factories import assign, make_establishment, make_role
from apps.payments.court_actions import (
    ALL,
    CANCEL_COLLECTION,
    RECORD_COLLECTION,
    RECORD_LATE_COLLECTION,
    VIEW_COLLECTIONS,
)
from apps.payments.enums import AttestationOutcome, PaymentStatus
from apps.payments.models import CollectionPayment, Payment, PaymentAttestation
from apps.payments.selectors import IST
from apps.payments.services import PaymentService

from .helpers import item_ids

pytestmark = pytest.mark.django_db

CHANGELIST = reverse("admin:payments_collectionpayment_changelist")
PAYMENT_CHANGELIST = reverse("admin:payments_payment_changelist")


def change_url(payment):
    return reverse("admin:payments_collectionpayment_change", args=[payment.pk])


def record_url(payment, late=False):
    name = "record_late_collection" if late else "record_collection"
    return reverse(f"admin:payments_collectionpayment_{name}", args=[payment.pk])


@pytest.fixture
def staff(make_staff, grant):
    """Admin users (``is_staff``) holding the given court actions, view included."""

    def factory(*actions, name="Clerk", at=None):
        user = make_staff(name, is_staff=True)
        return grant(user, *dict.fromkeys((VIEW_COLLECTIONS, *actions)), at=at)

    return factory


def browser(user) -> Client:
    client = Client()
    client.force_login(user)
    return client


def place(payment, establishment):
    Case.objects.filter(pk=payment.demand.case_id).update(establishment_id=establishment.pk)


@pytest.fixture
def pending(raise_demand, user, attested_provider):
    demand = raise_demand()
    return PaymentService.create_payment(
        demand=demand,
        demand_item_ids=item_ids(demand),
        client_request_id="k",
        provider="counter",
        actor=user,
    ).payment


@pytest.fixture
def gateway_payment(raise_demand, user, attested_provider):
    demand = raise_demand(reference_id="gw")
    return PaymentService.create_payment(
        demand=demand, demand_item_ids=item_ids(demand), client_request_id="g", actor=user
    ).payment


def form_body(**overrides):
    body = {
        "amount": "37.50",
        "method": "CASH",
        "receipt_number": "CJM/1",
        "collected_at": timezone.localtime().strftime("%Y-%m-%d %H:%M:%S"),
        "remarks": "",
    }
    body.update(overrides)
    return body


def test_awaiting_collection_filter(pending, gateway_payment, staff):
    response = browser(staff()).get(CHANGELIST, {"awaiting_collection": "yes"})
    assert response.status_code == 200
    shown = list(response.context["cl"].result_list)
    assert shown == [pending]


def test_record_button_needs_the_action_and_an_open_request(pending, staff):
    without = browser(staff()).get(change_url(pending))
    assert without.status_code == 200
    assert "Record collection" not in without.content.decode()

    clerk = staff(RECORD_COLLECTION)
    page = browser(clerk).get(change_url(pending)).content.decode()
    assert "Record collection" in page and record_url(pending) in page


def test_gateway_payments_are_not_on_the_desk(gateway_payment, staff):
    clerk = staff(RECORD_COLLECTION, RECORD_LATE_COLLECTION)
    # A missing object: the change view redirects to the index with a message.
    assert browser(clerk).get(change_url(gateway_payment)).status_code == 302
    assert browser(clerk).get(record_url(gateway_payment)).status_code == 404
    assert gateway_payment not in browser(clerk).get(CHANGELIST).context["cl"].result_list


def test_late_button_only_for_closed_requests(pending, staff):
    late_clerk = staff(RECORD_COLLECTION, RECORD_LATE_COLLECTION)
    assert (
        "Record late collection"
        not in browser(late_clerk).get(change_url(pending)).content.decode()
    )
    PaymentService.fail_payment(pending, failure_code="EXPIRED")
    page = browser(late_clerk).get(change_url(pending)).content.decode()
    assert "Record late collection" in page
    plain = staff(RECORD_COLLECTION, name="Plain")
    assert "Record late collection" not in browser(plain).get(change_url(pending)).content.decode()


def test_form_shows_the_request_and_method_fields(pending, staff):
    response = browser(staff(RECORD_COLLECTION)).get(record_url(pending))
    assert response.status_code == 200
    page = response.content.decode()
    assert pending.provider_payment_id in page
    assert pending.payment_number in page
    assert "******" in page  # masked phone
    assert "Demand draft: DD number" in page


def test_valid_form_credits(pending, staff):
    clerk = staff(RECORD_COLLECTION)
    response = browser(clerk).post(record_url(pending), form_body())
    assert response.status_code == 302
    pending.refresh_from_db()
    assert pending.status == PaymentStatus.SUCCESS
    attestation = PaymentAttestation.objects.get()
    assert attestation.created_by == clerk
    assert attestation.outcome == AttestationOutcome.CREDITED


def test_collected_at_is_entered_in_ist(pending, staff):
    """The form reads 11:42 as 11:42 IST (06:12 UTC), whatever TIME_ZONE is."""

    clerk = staff(RECORD_COLLECTION)
    now_ist = timezone.localtime(timezone.now(), timezone=IST).replace(second=0, microsecond=0)
    browser(clerk).post(
        record_url(pending), form_body(collected_at=now_ist.strftime("%Y-%m-%d %H:%M:%S"))
    )
    assert PaymentAttestation.objects.get().collected_at == now_ist


def test_default_collected_at_is_shown_in_ist(pending, staff, settings):
    """The pre-filled time must round-trip: shown in IST, read back as IST."""

    settings.TIME_ZONE = "UTC"
    response = browser(staff(RECORD_COLLECTION)).get(record_url(pending))
    shown = response.content.decode()
    now_ist = timezone.localtime(timezone.now(), timezone=IST)
    assert now_ist.strftime("%Y-%m-%d %H:") in shown


def test_detail_fields_of_the_chosen_method_are_sent(pending, staff, attested_provider):
    clerk = staff(RECORD_COLLECTION)
    browser(clerk).post(
        record_url(pending), form_body(method="DD", **{"detail__DD__number": "123456"})
    )
    assert attested_provider.attest_calls[0].details == {"number": "123456"}


def test_business_error_is_shown_on_the_field(pending, staff):
    clerk = staff(RECORD_COLLECTION)
    response = browser(clerk).post(record_url(pending), form_body(amount="1.00"))
    assert response.status_code == 200
    assert response.context["form"].errors["amount"]
    assert not PaymentAttestation.objects.exists()
    pending.refresh_from_db()
    assert pending.status == PaymentStatus.PENDING


def test_non_field_error_is_shown_on_the_form(pending, staff):
    payer = staff(RECORD_COLLECTION, name="Payer")
    Payment.objects.filter(pk=pending.pk).update(created_by=payer)
    response = browser(payer).post(record_url(pending), form_body())
    assert response.status_code == 200
    assert response.context["form"].non_field_errors()
    assert not PaymentAttestation.objects.exists()


def test_form_needs_the_action(pending, staff):
    assert browser(staff()).get(record_url(pending)).status_code == 403
    clerk = staff(RECORD_COLLECTION)
    assert browser(clerk).get(record_url(pending, late=True)).status_code == 403


def test_closed_request_redirects_from_the_normal_form(pending, staff):
    PaymentService.cancel_payment(pending)
    response = browser(staff(RECORD_COLLECTION)).get(record_url(pending))
    assert response.status_code == 302


def test_late_form_flags(pending, staff):
    PaymentService.fail_payment(pending, failure_code="EXPIRED")
    clerk = staff(RECORD_COLLECTION, RECORD_LATE_COLLECTION)
    response = browser(clerk).post(record_url(pending, late=True), form_body())
    assert response.status_code == 302
    assert PaymentAttestation.objects.get().outcome == AttestationOutcome.FLAGGED
    pending.refresh_from_db()
    assert pending.status == PaymentStatus.FAILED and pending.needs_reconciliation


def test_cancel_action_requires_the_action_and_a_reason(pending, gateway_payment, staff):
    def actions(user):
        request = RequestFactory().get(CHANGELIST)
        request.user = user
        return set(site._registry[CollectionPayment].get_actions(request))

    assert "cancel_collection_request" not in actions(staff())
    canceller = staff(CANCEL_COLLECTION)
    assert "cancel_collection_request" in actions(canceller)

    client = browser(canceller)
    selected = [str(pending.pk), str(gateway_payment.pk)]
    intermediate = client.post(
        CHANGELIST, {"action": "cancel_collection_request", "_selected_action": selected}
    )
    assert intermediate.status_code == 200
    assert pending.provider_payment_id in intermediate.content.decode()

    no_reason = client.post(
        CHANGELIST,
        {"action": "cancel_collection_request", "_selected_action": selected, "apply": "1"},
    )
    assert no_reason.status_code == 200
    pending.refresh_from_db()
    assert pending.status == PaymentStatus.PENDING

    done = client.post(
        CHANGELIST,
        {
            "action": "cancel_collection_request",
            "_selected_action": selected,
            "apply": "1",
            "reason": "Payer asked",
        },
    )
    assert done.status_code == 302
    pending.refresh_from_db()
    gateway_payment.refresh_from_db()
    assert pending.status == PaymentStatus.CANCELLED
    assert pending.failure_message == "Payer asked"
    assert gateway_payment.status == PaymentStatus.PENDING  # not on the desk: untouched


def test_admin_search_normalises_a_reference(pending, staff):
    response = browser(staff()).get(CHANGELIST, {"q": pending.provider_payment_id.lower()})
    assert list(response.context["cl"].result_list) == [pending]


def test_attestation_admin_is_read_only(pending, clerk, make_user):
    PaymentService.record_collection(
        provider="counter",
        provider_payment_id=pending.provider_payment_id,
        amount=pending.amount,
        method="CASH",
        receipt_number="R-1",
        collected_at=timezone.now(),
        actor=clerk,
    )
    model_admin = site._registry[PaymentAttestation]
    superuser = make_user("Root", is_staff=True, is_superuser=True)
    request = RequestFactory().get("/")
    request.user = superuser
    assert not model_admin.has_add_permission(request)
    assert not model_admin.has_change_permission(request)
    assert not model_admin.has_delete_permission(request)
    response = browser(superuser).get(reverse("admin:payments_paymentattestation_changelist"))
    assert response.status_code == 200
    assert "R-1" in response.content.decode()


def test_reference_search_keeps_the_active_filter(pending, staff):
    """A cancelled request found by reference must not appear under "Awaiting collection"."""

    PaymentService.cancel_payment(pending)
    response = browser(staff()).get(
        CHANGELIST, {"awaiting_collection": "yes", "q": pending.provider_payment_id.lower()}
    )
    assert list(response.context["cl"].result_list) == []


def test_cancel_counts_only_successful_cancellations(pending, staff, raise_demand, user):
    other_demand = raise_demand(reference_id="second")
    other = PaymentService.create_payment(
        demand=other_demand,
        demand_item_ids=item_ids(other_demand),
        client_request_id="k2",
        provider="counter",
        actor=user,
    ).payment
    client = browser(staff(CANCEL_COLLECTION))
    selected = [str(pending.pk), str(other.pk)]

    from unittest import mock

    from apps.api.errors import BusinessError
    from apps.payments import errors

    original = PaymentService.cancel_collection

    def one_lost_the_race(**kwargs):
        if kwargs["provider_payment_id"] == other.provider_payment_id:
            raise BusinessError(errors.PAYMENT_NOT_CANCELLABLE)
        return original(**kwargs)

    with mock.patch.object(PaymentService, "cancel_collection", side_effect=one_lost_the_race):
        response = client.post(
            CHANGELIST,
            {
                "action": "cancel_collection_request",
                "_selected_action": selected,
                "apply": "1",
                "reason": "Payer asked",
            },
            follow=True,
        )
    shown = [str(m) for m in response.context["messages"]]
    assert "Cancelled 1 collection request(s)." in shown
    assert any(other.payment_number in m for m in shown)


def test_cancel_select_across_cancels_every_open_request(pending, staff, raise_demand, user):
    other_demand = raise_demand(reference_id="second")
    other = PaymentService.create_payment(
        demand=other_demand,
        demand_item_ids=item_ids(other_demand),
        client_request_id="k2",
        provider="counter",
        actor=user,
    ).payment
    client = browser(staff(CANCEL_COLLECTION))
    # "Select all" with only one row ticked on the page.
    page = client.post(
        CHANGELIST,
        {
            "action": "cancel_collection_request",
            "_selected_action": [str(pending.pk)],
            "select_across": "1",
        },
    )
    assert 'name="select_across" value="1"' in page.content.decode()
    client.post(
        CHANGELIST,
        {
            "action": "cancel_collection_request",
            "_selected_action": [str(pending.pk)],
            "select_across": "1",
            "apply": "1",
            "reason": "Closing the counter",
        },
    )
    pending.refresh_from_db()
    other.refresh_from_db()
    assert pending.status == other.status == PaymentStatus.CANCELLED


# ---------------------------------------------------------------------------
# Scope and who may open the page (spec 0017 Access PY-4, PY-9)
# ---------------------------------------------------------------------------
@pytest.fixture
def other_court():
    return make_establishment("OTHER_EST", name="Other establishment")


@pytest.fixture
def make_request(raise_demand, make_case, user, attested_provider):
    counter = iter(range(100))

    def factory():
        n = next(counter)
        demand = raise_demand(reference_id=f"r{n}", case=make_case())
        return PaymentService.create_payment(
            demand=demand,
            demand_item_ids=item_ids(demand),
            client_request_id=f"r{n}",
            provider="counter",
            actor=user,
        ).payment

    return factory


def test_another_courts_request_is_a_missing_object(
    make_request, staff, establishment, other_court
):
    here, there = make_request(), make_request()
    place(here, establishment)
    place(there, other_court)
    client = browser(staff(*ALL))

    assert list(client.get(CHANGELIST).context["cl"].result_list) == [here]
    search = client.get(CHANGELIST, {"q": there.provider_payment_id})
    assert list(search.context["cl"].result_list) == []
    assert client.get(change_url(there)).status_code == 302  # "doesn't exist" redirect
    assert client.get(record_url(there)).status_code == 404


def test_a_batch_across_two_courts_is_hidden_and_cannot_be_cancelled(
    raise_demand, make_case, user, staff, establishment, other_court, attested_provider
):
    demands = [raise_demand(reference_id=f"b{n}", case=make_case()) for n in range(2)]
    batch = PaymentService.create_batch(
        selections=[{"demand": d, "demand_item_ids": item_ids(d)} for d in demands],
        client_request_id="batch",
        provider="counter",
        actor=user,
    )
    first, second = Payment.objects.filter(batch_id=batch.batch_id).order_by("payment_number")
    place(first, establishment)
    place(second, other_court)
    client = browser(staff(*ALL))

    assert list(client.get(CHANGELIST).context["cl"].result_list) == []
    client.post(
        CHANGELIST,
        {
            "action": "cancel_collection_request",
            "_selected_action": [str(first.pk)],
            "apply": "1",
            "reason": "x",
        },
    )
    first.refresh_from_db()
    assert first.status == PaymentStatus.PENDING


def test_never_shows_the_payers_email_address_or_phone(pending, staff):
    Payment.objects.filter(pk=pending.pk).update(
        payer={
            "name": "Asha Menon",
            "email": "asha@example.com",
            "phone": "+919876543210",
            "address": "12 Temple Road",
        }
    )
    client = browser(staff(*ALL))
    for path in (CHANGELIST, change_url(pending), record_url(pending)):
        page = client.get(path).content.decode()
        assert "Asha Menon" in page, path
        assert "asha@example.com" not in page and "Temple Road" not in page, path
        assert "9876543210" not in page, path


@pytest.mark.parametrize(
    "lookup",
    [
        "payer__phone__startswith",
        "payer__email__startswith",
        "payer__address__icontains",
        "created_by",
        "updated_by",
        "id",
    ],
)
def test_hidden_fields_cannot_be_filtered_on(pending, staff, lookup):
    Payment.objects.filter(pk=pending.pk).update(payer={"name": "Asha", "phone": "+919876543210"})
    client = browser(staff())  # view only
    assert client.get(CHANGELIST, {lookup: "x"}).status_code == 400


def test_the_desks_own_filters_are_allowed(pending, staff):
    client = browser(staff())
    for params in (
        {"awaiting_collection": "yes"},
        {"status__exact": PaymentStatus.PENDING},
        {"provider": "counter"},
        {"q": "x"},
    ):
        assert client.get(CHANGELIST, params).status_code == 200, params


def test_has_no_history_page(pending, staff):
    client = browser(staff(*ALL))
    history = reverse("admin:payments_collectionpayment_history", args=[pending.pk])
    assert client.get(history).status_code == 404
    assert history not in client.get(change_url(pending)).content.decode()


def test_staff_without_the_action_do_not_see_the_page(pending, make_staff):
    from django.contrib.auth.models import Permission

    plain = make_staff("Staff", is_staff=True)
    plain.user_permissions.add(*Permission.objects.filter(content_type__app_label="payments"))
    root = make_staff("Root", is_superuser=True)
    model_admin = site._registry[CollectionPayment]
    for user in (plain, root):
        request = RequestFactory().get(CHANGELIST)
        request.user = user
        assert not model_admin.has_module_permission(request)
        assert browser(user).get(CHANGELIST).status_code == 403
        assert browser(user).get(record_url(pending)).status_code == 403


def test_a_holder_without_is_staff_cannot_reach_the_admin(pending, make_staff, grant):
    holder = grant(make_staff("Counter"), *ALL)
    assert browser(holder).get(CHANGELIST).status_code == 302  # to the admin login


def test_payment_admin_carries_no_collection_controls(pending, make_user):
    root = make_user("Root", is_staff=True, is_superuser=True)
    request = RequestFactory().get(PAYMENT_CHANGELIST)
    request.user = root
    assert "cancel_collection_request" not in site._registry[Payment].get_actions(request)
    page = browser(root).get(reverse("admin:payments_payment_change", args=[pending.pk]))
    assert "Record collection" not in page.content.decode()
    assert not hasattr(site._registry[Payment], "record_collection_view")


def test_cancel_reports_a_request_the_holder_may_see_but_not_cancel(
    make_request, staff, establishment, other_court
):
    """View at both courts, cancel only at one: the other is a per-row warning."""
    here, there = make_request(), make_request()
    place(here, establishment)
    place(there, other_court)
    holder = staff(CANCEL_COLLECTION)
    assign(holder, other_court, make_role("VIEW_THERE", [VIEW_COLLECTIONS]))
    response = browser(type(holder).objects.get(pk=holder.pk)).post(
        CHANGELIST,
        {
            "action": "cancel_collection_request",
            "_selected_action": [str(here.pk), str(there.pk)],
            "apply": "1",
            "reason": "Payer asked",
        },
        follow=True,
    )
    shown = [str(m) for m in response.context["messages"]]
    assert "Cancelled 1 collection request(s)." in shown
    assert any(there.payment_number in m for m in shown)
    here.refresh_from_db()
    there.refresh_from_db()
    assert here.status == PaymentStatus.CANCELLED
    assert there.status == PaymentStatus.PENDING
