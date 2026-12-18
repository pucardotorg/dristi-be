"""Filing: signature, payment and submission (spec 0033 #6.6-#6.9, #17.3)."""

import datetime
import uuid
from unittest import mock

import pytest
from rest_framework.exceptions import NotFound

from apps.applications.models import Application
from apps.applications.services import signing
from apps.esign.models import ESignTransaction
from apps.hearings.models import CourtCalendarEntry
from apps.payments.models import Demand, Payment
from apps.users.models import Role

from .factories import (
    client_for,
    codes_of,
    errors_of,
    make_user,
    office,
    pay_demand,
    pdf_upload,
    set_config,
    success_esign,
)

pytestmark = pytest.mark.django_db

TODAY = datetime.date(2026, 11, 12)  # Thursday


def ready_to_sign(world, user=None, **body):
    """A complete Generic application sent for signature by ``user`` (A1 by default)."""
    user = user or world.a1
    body = {
        "application_type": "GENERIC",
        "raised_by": str(world.a1.pk),
        "litigant": str(world.complainant.pk),
        "details": "<p>Reasons.</p>",
        "data": {"title": "Adjournment"},
        **body,
    }
    app_id = (
        client_for(user)
        .post(f"/api/v1/cases/{world.case.pk}/applications/", body, format="json")
        .json()["id"]
    )
    response = client_for(user).post(f"/api/v1/applications/{app_id}/proceed-to-sign/")
    assert response.status_code == 200, response.json()
    return Application.objects.get(pk=app_id)


def confirm(user, application, transaction_id):
    return client_for(user).post(
        f"/api/v1/applications/{application.pk}/sign/confirm/",
        {"transaction_id": str(transaction_id)},
        format="json",
    )


def sign(world, application, user=None):
    user = user or world.a1
    esign = success_esign(application, user)
    response = confirm(user, application, esign.pk)
    assert response.status_code == 200, response.json()
    application.refresh_from_db()
    return application


class TestSignature:
    def test_t39_clerk_sends_for_signature(self, world):
        application = ready_to_sign(world, user=world.c1)
        assert application.status == "PENDING_SIGNATURE"
        assert application.signing_file_id
        assert application.raised_by == world.a1

    @pytest.mark.parametrize("who", ["c1", "b1"])
    def test_t40_only_raised_by_signs(self, world, who):
        application = ready_to_sign(world)
        user = getattr(world, who)
        response = client_for(user).post(
            f"/api/v1/applications/{application.pk}/sign/",
            {"method": "AADHAAR_ESIGN"},
            format="json",
        )
        if who == "b1":
            # The other side cannot see a pending-signature application at all.
            assert response.status_code == 404
        else:
            assert codes_of(response) == ["E13013"]

    def test_t40_junior_with_their_own_representation_is_not_raised_by(self, world):
        from apps.cases.models import ParticipantRole

        from .factories import add_party, make_advocate, represent

        junior = make_advocate("Junior")
        second = add_party(world.case, ParticipantRole.COMPLAINANT, "Second", ordinal=2)
        represent(world.case, junior, second)
        application = ready_to_sign(world)
        # Another advocate of the same side is outside the drafting circle: not found.
        esign = success_esign(application, junior)
        assert codes_of(confirm(junior, application, esign.pk)) == ["E00105"]
        with pytest.raises(NotFound):
            signing.can_sign_application(
                user=junior,
                entity_type="APPLICATION",
                entity_id=str(application.pk),
                file_id=application.signing_file_id,
            )

    def test_clerk_never_signs_even_as_raised_by(self, world):
        application = ready_to_sign(world)
        Application.objects.filter(pk=application.pk).update(raised_by=world.c1)
        application.refresh_from_db()
        assert (
            signing.can_sign_application(
                user=world.c1, entity_type="APPLICATION", entity_id=str(application.pk)
            )
            is False
        )

    def test_t42_method_not_enabled(self, world):
        application = ready_to_sign(world)
        response = client_for(world.a1).post(
            f"/api/v1/applications/{application.pk}/sign/", {"method": "DSC"}, format="json"
        )
        assert errors_of(response) == [("E13014", "method")]

    def test_t43_back_to_draft_keeps_everything(self, world):
        application = ready_to_sign(world, user=world.c1)
        response = client_for(world.c1).post(
            f"/api/v1/applications/{application.pk}/back-to-draft/"
        )
        assert response.status_code == 200, response.json()
        application.refresh_from_db()
        assert application.status == "DRAFT"
        assert application.signing_file_id == ""
        assert application.data == {"title": "Adjournment"}

    def test_back_to_draft_only_from_pending_signature(self, world):
        application = ready_to_sign(world)
        client_for(world.a1).post(f"/api/v1/applications/{application.pk}/back-to-draft/")
        response = client_for(world.a1).post(
            f"/api/v1/applications/{application.pk}/back-to-draft/"
        )
        assert codes_of(response) == ["E13001"]
        assert response.status_code == 409

    def test_t44_esign_from_before_back_to_draft_is_refused(self, world):
        application = ready_to_sign(world)
        old = success_esign(application, world.a1)
        client_for(world.a1).post(f"/api/v1/applications/{application.pk}/back-to-draft/")
        client_for(world.a1).post(f"/api/v1/applications/{application.pk}/proceed-to-sign/")
        application.refresh_from_db()
        assert codes_of(confirm(world.a1, application, old.pk)) == ["E13015"]

    @pytest.mark.parametrize("problem", ["pending", "other_user"])
    def test_t45_pending_or_someone_elses_transaction(self, world, problem):
        application = ready_to_sign(world)
        esign = success_esign(application, world.a1)
        if problem == "pending":
            ESignTransaction.objects.filter(pk=esign.pk).update(status="PENDING")
        else:
            ESignTransaction.objects.filter(pk=esign.pk).update(signer=world.b1)
        assert codes_of(confirm(world.a1, application, esign.pk)) == ["E13015"]

    def test_unknown_transaction(self, world):
        application = ready_to_sign(world)
        response = confirm(world.a1, application, "00000000-0000-0000-0000-000000000000")
        assert codes_of(response) == ["E13015"]

    def test_t46_confirm_twice_is_idempotent(self, world):
        application = ready_to_sign(world)
        esign = success_esign(application, world.a1)
        assert confirm(world.a1, application, esign.pk).status_code == 200
        assert confirm(world.a1, application, esign.pk).status_code == 200
        assert application.transitions.filter(action="SIGN").count() == 1

    def test_t47_authorizer(self, world):
        application = ready_to_sign(world)
        kwargs = {"entity_type": "APPLICATION", "entity_id": str(application.pk)}
        current = application.signing_file_id
        assert signing.can_sign_application(user=world.a1, file_id=current, **kwargs) is True
        assert signing.can_sign_application(user=world.c1, file_id=current, **kwargs) is False
        assert signing.can_sign_application(user=world.a1, file_id="other", **kwargs) is False
        # Every file but the one awaiting signature is refused, including none.
        assert signing.can_sign_application(user=world.a1, file_id=None, **kwargs) is False
        # Unknown, or hidden from the caller: 404 (spec 0015 Access, 0040 A-1).
        for entity_id in ("x", str(uuid.uuid4())):
            with pytest.raises(NotFound):
                signing.can_sign_application(
                    user=world.a1, entity_type="APPLICATION", entity_id=entity_id, file_id=current
                )
        with pytest.raises(NotFound):
            signing.can_sign_application(user=world.stranger, file_id=current, **kwargs)

    def test_a_direct_initiation_reaches_no_further_than_the_sign_endpoint(self, world):
        """Spec 0015 Access, APPLICATION row: ``POST esign/_esign/`` runs the same authorizer."""
        application = ready_to_sign(world)

        def initiate(user, file_id=application.signing_file_id):
            body = {
                "module": "applications",
                "entity_type": "APPLICATION",
                "entity_id": str(application.pk),
                "file_id": file_id,
                "sign_placeholder": {"x": 10, "y": 10, "width": 100, "height": 40},
            }
            return client_for(user).post("/api/v1/esign/_esign/", body, format="json")

        # Not visible: a stranger, the other side's advocate before the application is filed.
        assert codes_of(initiate(world.stranger)) == ["E00105"]
        # Visible but not *Raised by*: the raiser's clerk never signs (ALC-28).
        assert codes_of(initiate(world.c1)) == ["E03005"]
        # The raiser, on any file but the copy to sign.
        assert codes_of(initiate(world.a1, "someone-elses.pdf")) == ["E03005"]
        # A relationship that ended takes the application out of sight at once (A-4).
        world.a1.advocate_profile.representations.update(is_active=False)
        assert codes_of(initiate(world.a1)) == ["E00105"]
        assert not ESignTransaction.objects.exists()

    def test_initiate_starts_esign_on_the_copy_to_sign(self, world):
        application = ready_to_sign(world)
        fake = mock.Mock()
        with (
            mock.patch.object(signing, "initiate_esign", return_value=fake) as started,
            mock.patch(
                "apps.applications.views.initiation_payload", return_value={"esign_url": "u"}
            ),
        ):
            response = client_for(world.a1).post(
                f"/api/v1/applications/{application.pk}/sign/",
                {"method": "AADHAAR_ESIGN"},
                format="json",
            )
        assert response.status_code == 201, response.json()
        kwargs = started.call_args.kwargs
        assert kwargs["user"] == world.a1
        assert kwargs["file_id"] == application.signing_file_id
        assert kwargs["entity_type"] == "APPLICATION"
        assert kwargs["entity_id"] == str(application.pk)

    def test_esign_errors_pass_through(self, world):
        from apps.esign.exceptions import ESignDisabled

        application = ready_to_sign(world)
        with mock.patch.object(signing, "initiate_esign", side_effect=ESignDisabled()):
            response = client_for(world.a1).post(
                f"/api/v1/applications/{application.pk}/sign/",
                {"method": "AADHAAR_ESIGN"},
                format="json",
            )
        assert response.status_code == 503

    def test_t144_signing_methods_on_the_detail(self, world):
        application = ready_to_sign(world)
        body = client_for(world.a1).get(f"/api/v1/applications/{application.pk}/").json()
        assert body["signing_methods"] == ["AADHAAR_ESIGN"]
        response = client_for(world.a1).post(
            f"/api/v1/applications/{application.pk}/sign/upload/",
            {"file": pdf_upload()},
            format="multipart",
        )
        assert errors_of(response) == [("E13014", "method")]

    def test_upload_signed_copy_where_enabled(self, world):
        set_config("signing", "methods", "AADHAAR_ESIGN,UPLOAD_SIGNED_COPY")
        application = ready_to_sign(world)
        response = client_for(world.c1).post(
            f"/api/v1/applications/{application.pk}/sign/upload/",
            {"file": pdf_upload()},
            format="multipart",
        )
        assert codes_of(response) == ["E13013"]
        response = client_for(world.a1).post(
            f"/api/v1/applications/{application.pk}/sign/upload/",
            {"file": pdf_upload()},
            format="multipart",
        )
        assert response.status_code == 200, response.json()
        row = application.transitions.get(action="SIGN")
        assert row.metadata == {"method": "UPLOAD_SIGNED_COPY"}


class TestPayment:
    def test_t48_fee_due_raises_a_demand(self, world):
        set_config("applications", "fee.generic", "50")
        application = sign(world, ready_to_sign(world))
        assert application.status == "PENDING_PAYMENT"
        demand = Demand.objects.get(pk=application.demand_id)
        assert str(demand.total_amount) == "50.00"
        assert demand.reference_type == "APPLICATION"
        assert demand.items.get().charge_type == "APPLICATION_FEE"
        row = application.transitions.get(action="SIGN")
        assert row.metadata["method"] == "AADHAAR_ESIGN"
        assert row.metadata["esign_transaction_id"]
        body = client_for(world.a1).get(f"/api/v1/applications/{application.pk}/").json()
        assert body["fee"] == "50.00"

    def test_t49_no_fee_submits_at_once(self, world):
        application = sign(world, ready_to_sign(world))
        assert application.status == "PENDING_REVIEW"
        assert application.demand_id is None
        assert application.application_number == f"{world.case.filing_number}-AP1"

    def test_t50_litigant_pays_and_redelivery_does_nothing(self, world):
        set_config("applications", "fee.generic", "50")
        application = sign(world, ready_to_sign(world))
        payment = pay_demand(application.demand_id, world.l1)
        from apps.payments.tasks import notify_payment_completed

        notify_payment_completed.fn(str(payment.pk))
        application.refresh_from_db()
        assert application.status == "PENDING_REVIEW"
        assert application.application_number == f"{world.case.filing_number}-AP1"
        assert application.transitions.filter(action="SUBMIT").count() == 1
        assert application.transitions.filter(action="PAY").count() == 1

    def test_t51_pending_payment_does_not_submit(self, world):
        set_config("applications", "fee.generic", "50")
        application = sign(world, ready_to_sign(world))
        from apps.payments.signals import payment_completed

        demand = Demand.objects.get(pk=application.demand_id)
        payment_completed.send(
            sender=Payment, payment=mock.Mock(pk="p"), demand=demand, items=[], demand_paid=False
        )
        application.refresh_from_db()
        assert application.status == "PENDING_PAYMENT"

    def test_another_modules_demand_is_ignored(self, world):
        from apps.payments.signals import payment_completed

        payment_completed.send(
            sender=Payment,
            payment=mock.Mock(pk="p"),
            demand=mock.Mock(pk="00000000-0000-0000-0000-000000000000"),
            items=[],
            demand_paid=True,
        )

    def test_t52_fee_change_after_signing_does_not_change_the_demand(self, world):
        set_config("applications", "fee.generic", "50")
        application = sign(world, ready_to_sign(world))
        set_config("applications", "fee.generic", "75")
        assert str(Demand.objects.get(pk=application.demand_id).total_amount) == "50.00"

    def test_one_fee_for_every_type_and_a_per_type_override(self, world):
        set_config("applications", "fee", "20")
        application = sign(world, ready_to_sign(world))
        assert str(Demand.objects.get(pk=application.demand_id).total_amount) == "20.00"
        set_config("applications", "fee.generic", "7")
        application = sign(world, ready_to_sign(world))
        assert str(Demand.objects.get(pk=application.demand_id).total_amount) == "7.00"

    def test_a_state_set_overrides_the_shared_one(self, world):
        set_config("tenant", "state_code", "GJ")
        set_config("applications", "fee", "20")
        set_config("applications.gj", "fee", "3")
        application = sign(world, ready_to_sign(world))
        assert str(Demand.objects.get(pk=application.demand_id).total_amount) == "3.00"

    def test_t53_three_paid_each_get_their_own_number(self, world):
        set_config("applications", "fee.generic", "10")
        applications = [sign(world, ready_to_sign(world)) for _ in range(3)]
        for application in applications:
            pay_demand(application.demand_id, world.a1)
        numbers = {Application.objects.get(pk=a.pk).application_number for a in applications}
        assert len(numbers) == 3

    def test_t130_delete_cancels_an_unpaid_demand_and_refuses_one_in_flight(self, world):
        set_config("applications", "fee.generic", "50")
        application = sign(world, ready_to_sign(world))
        from apps.payments.services.payments import PaymentService

        demand = Demand.objects.get(pk=application.demand_id)
        PaymentService.create_payment(
            demand=demand,
            demand_item_ids=list(demand.items.values_list("pk", flat=True)),
            client_request_id="in-flight",
            actor=world.a1,
        )
        url = f"/api/v1/applications/{application.pk}/"
        response = client_for(world.a1).delete(url)
        assert response.status_code == 409
        assert codes_of(response) == ["E13030"]
        Payment.objects.update(status="FAILED")
        assert client_for(world.a1).delete(url).status_code == 204
        demand.refresh_from_db()
        assert demand.status == "CANCELLED"
        assert not Application.objects.filter(pk=application.pk).exists()


class TestSubmission:
    def test_t54_review_due_next_working_day(self, world):
        friday = datetime.date(2026, 11, 13)
        set_config("hearings", "business_date_override", friday.isoformat())
        CourtCalendarEntry.objects.create(
            court=world.court,
            date=friday + datetime.timedelta(days=1),
            entry_type="PRESIDING_OFFICER_LEAVE",
            reason="Leave",
        )
        CourtCalendarEntry.objects.create(
            court=world.court,
            date=friday + datetime.timedelta(days=3),
            entry_type="HOLIDAY",
            reason="Holiday",
        )
        application = sign(world, ready_to_sign(world))
        # Saturday: a working day though the court does not sit.
        assert application.review_due_date == friday + datetime.timedelta(days=1)

    def test_t54_holiday_saturday_moves_to_tuesday(self, world):
        friday = datetime.date(2026, 11, 13)
        set_config("hearings", "business_date_override", friday.isoformat())
        for days in (1, 3):
            CourtCalendarEntry.objects.create(
                court=world.court,
                date=friday + datetime.timedelta(days=days),
                entry_type="HOLIDAY",
                reason="Holiday",
            )
        application = sign(world, ready_to_sign(world))
        assert application.review_due_date == friday + datetime.timedelta(days=4)

    def test_t55_submitted_is_visible_to_the_other_side_and_the_court(self, world):
        application = sign(world, ready_to_sign(world))
        for user in (world.b1, world.reader, world.l1):
            response = client_for(user).get(f"/api/v1/applications/{application.pk}/")
            assert response.status_code == 200, user.name

    def test_t56_unsubmitted_hidden_from_court_and_other_side(self, world):
        set_config("applications", "fee.generic", "50")
        application = sign(world, ready_to_sign(world))
        for user in (world.b1, world.reader):
            response = client_for(user).get(f"/api/v1/applications/{application.pk}/")
            assert response.status_code == 404
            assert codes_of(response) == ["E00105"]
        # The litigant may see it, to pay (ALC-29).
        assert (
            client_for(world.l1).get(f"/api/v1/applications/{application.pk}/").status_code == 200
        )

    def test_submitted_notifies_the_filers_side_only(
        self, world, django_capture_on_commit_callbacks
    ):
        with mock.patch("apps.applications.services.notifications.enqueue_sms") as sms:
            application = ready_to_sign(world)
            with django_capture_on_commit_callbacks(execute=True):
                sign(world, application)
        keys = [call.args[0] for call in sms.call_args_list]
        assert "APPLICATION_SUBMITTED" in keys
        phones = {
            call.args[1]["phone_number"]
            for call in sms.call_args_list
            if call.args[0] == "APPLICATION_SUBMITTED"
        }
        assert world.b1.mobile_number not in phones
        assert world.a1.mobile_number in phones

    def test_no_number_format_is_refused_before_signing(self, world):
        from apps.core.models import Configuration

        Configuration.objects.filter(config_key="submission_number_format").delete()
        app_id = (
            client_for(world.a1)
            .post(
                f"/api/v1/cases/{world.case.pk}/applications/",
                {
                    "application_type": "GENERIC",
                    "raised_by": str(world.a1.pk),
                    "litigant": str(world.complainant.pk),
                    "details": "<p>x</p>",
                    "data": {"title": "T"},
                },
                format="json",
            )
            .json()["id"]
        )
        response = client_for(world.a1).post(f"/api/v1/applications/{app_id}/proceed-to-sign/")
        assert response.status_code == 503
        assert codes_of(response) == ["E13028"]
        assert Application.objects.get(pk=app_id).status == "DRAFT"

    def test_no_number_format_is_refused_at_sign_before_any_fee(self, world):
        from apps.core.models import Configuration

        set_config("applications", "fee.generic", "50")
        application = ready_to_sign(world)
        Configuration.objects.filter(config_key="submission_number_format").delete()
        response = client_for(world.a1).post(
            f"/api/v1/applications/{application.pk}/sign/",
            {"method": "AADHAAR_ESIGN"},
            format="json",
        )
        assert codes_of(response) == ["E13028"]
        assert not Demand.objects.exists()

    def test_paid_application_stuck_by_a_failed_submission_is_recovered(self, world):
        from django.contrib.auth import get_user_model
        from django.test import Client
        from django.urls import reverse

        from apps.core.models import Configuration

        set_config("applications", "fee.generic", "50")
        application = sign(world, ready_to_sign(world))
        Configuration.objects.filter(config_key="submission_number_format").delete()
        with pytest.raises(Exception):  # noqa: B017 - the payment actor gives up on E13028
            pay_demand(application.demand_id, world.l1)
        application.refresh_from_db()
        assert application.status == "PENDING_PAYMENT"
        assert Demand.objects.get(pk=application.demand_id).status == "PAID"

        set_config("applications", "submission_number_format", "{filing_number}-AP{n}")
        admin = get_user_model().objects.create_superuser(
            mobile_number="+919999900009", password="x", name="Admin"
        )
        client = Client()
        client.force_login(admin)
        client.post(
            reverse("admin:applications_application_changelist"),
            {"action": "submit_paid_applications", "_selected_action": [str(application.pk)]},
        )
        application.refresh_from_db()
        assert application.status == "PENDING_REVIEW"
        assert application.application_number

    def test_clerk_of_another_advocate_sees_nothing(self, world):
        other_clerk = make_user(name="Other clerk", role=Role.CLERK)
        office(other_clerk, world.b1)
        application = ready_to_sign(world)
        response = client_for(other_clerk).get(f"/api/v1/applications/{application.pk}/")
        assert response.status_code == 404


def test_back_to_draft_releases_the_superseded_copy(world, django_capture_on_commit_callbacks):
    from apps.files.models import File

    application = ready_to_sign(world)
    old_file = application.signing_file_id
    with django_capture_on_commit_callbacks(execute=True):
        client_for(world.a1).post(f"/api/v1/applications/{application.pk}/back-to-draft/")
    assert not File.objects.filter(pk=old_file).exists()


def test_back_to_draft_keeps_a_copy_an_esign_is_working_on(
    world, django_capture_on_commit_callbacks
):
    from apps.files.models import File

    application = ready_to_sign(world)
    esign = success_esign(application, world.a1)
    ESignTransaction.objects.filter(pk=esign.pk).update(status="PENDING")
    with django_capture_on_commit_callbacks(execute=True):
        client_for(world.a1).post(f"/api/v1/applications/{application.pk}/back-to-draft/")
    assert File.objects.filter(pk=application.signing_file_id).exists()


def test_signature_placeholder_is_kept_returned_and_used(world):
    application = ready_to_sign(world)
    assert set(application.signature_placeholder) == {"page", "x", "y", "width", "height"}
    body = client_for(world.a1).get(f"/api/v1/applications/{application.pk}/").json()
    assert body["signature_placeholder"] == application.signature_placeholder
    assert client_for(world.b1).get(f"/api/v1/applications/{application.pk}/").status_code == 404
    with (
        mock.patch.object(signing, "initiate_esign") as started,
        mock.patch("apps.applications.views.initiation_payload", return_value={}),
    ):
        client_for(world.a1).post(
            f"/api/v1/applications/{application.pk}/sign/",
            {"method": "AADHAAR_ESIGN"},
            format="json",
        )
        own_name = {**application.signature_placeholder, "signer_name": world.a1.name}
        assert started.call_args.kwargs["sign_placeholder"] == own_name
        # The visible signer is the account's, never the request's (spec 0015 ES-10).
        started.reset_mock()
        spoofed = client_for(world.a1).post(
            f"/api/v1/applications/{application.pk}/sign/",
            {
                "method": "AADHAAR_ESIGN",
                "sign_placeholder": {
                    **application.signature_placeholder,
                    "signer_name": "Judicial Magistrate",
                },
            },
            format="json",
        )
        assert spoofed.status_code == 201
        started.assert_called_once()
        assert started.call_args.kwargs["sign_placeholder"] == own_name
    client_for(world.a1).post(f"/api/v1/applications/{application.pk}/back-to-draft/")
    application.refresh_from_db()
    assert application.signature_placeholder == {}
