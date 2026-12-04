"""Tests for the cases admin."""

import pytest
from django.contrib.admin.sites import site
from django.test import RequestFactory

from apps.cases.models import (
    Case,
    CaseParticipant,
    CaseType,
    ChequeBounceCase,
    ParticipantRole,
    Witness,
    WitnessSide,
)
from apps.parties.models import Person

pytestmark = pytest.mark.django_db


class TestChequeBounceCaseAdmin:
    def readonly_fields(self, obj):
        request = RequestFactory().get("/")
        return site._registry[ChequeBounceCase].get_readonly_fields(request, obj)

    def test_case_is_editable_when_adding(self):
        assert "case" not in self.readonly_fields(None)

    def test_case_is_read_only_once_saved(self, user):
        case = Case.objects.create(case_type=CaseType.CHEQUE_BOUNCE, created_by=user)
        details = ChequeBounceCase.objects.create(case=case, created_by=user)

        assert "case" in self.readonly_fields(details)


class TestWitnessAdmin:
    def readonly_fields(self, obj):
        request = RequestFactory().get("/")
        return site._registry[Witness].get_readonly_fields(request, obj)

    def test_case_participant_is_editable_when_adding(self):
        assert "case_participant" not in self.readonly_fields(None)

    def test_case_participant_is_read_only_once_saved(self, user):
        """It is the primary key: changing it would overwrite another witness's row."""
        case = Case.objects.create(case_type=CaseType.CHEQUE_BOUNCE, created_by=user)
        participant = CaseParticipant.objects.create(
            case=case,
            person=Person.objects.create(name="Meena Rao"),
            role=ParticipantRole.WITNESS,
            ordinal=1,
            name_at_filing="Meena Rao",
        )
        witness = Witness.objects.create(case_participant=participant, side=WitnessSide.COMPLAINANT)

        assert "case_participant" in self.readonly_fields(witness)


class TestFilingDemandAdmin:
    def test_a_filing_bill_cannot_be_deleted(self, user):
        """What was paid on a bill nets later bills (LIFE-12); deleting it would bill again."""
        from apps.cases.models import FilingDemand

        request = RequestFactory().get("/")
        request.user = user
        model_admin = site._registry[FilingDemand]

        assert model_admin.has_delete_permission(request) is False
        assert model_admin.has_delete_permission(request, FilingDemand()) is False
        assert "delete_selected" not in model_admin.get_actions(request)


class TestUpfrontProcessChoiceAdmin:
    """A choice saved in the admin is checked as the filing API checks it (efiling §19.2)."""

    @pytest.fixture
    def accused(self, client, draft, pdf):
        from .test_fees import accused_of, complete

        complete(client, draft, pdf)
        return accused_of(draft)

    def form(self, accused, **changes):
        from apps.cases.admin import UpfrontProcessChoiceForm
        from apps.cases.services.fees import accused_addresses

        data = {
            "case": accused.case_id,
            "case_participant": accused.pk,
            "process_type": "SUMMONS",
            "rounds": 2,
            "address_ids": f'["{accused_addresses(accused)[0].pk}"]',
            **changes,
        }
        return UpfrontProcessChoiceForm(data=data)

    def test_a_choice_the_api_would_take_is_saved(self, accused):
        form = self.form(accused)

        assert form.is_valid(), form.errors

    def test_rounds_outside_the_state_range_are_refused(self, accused):
        form = self.form(accused, rounds=99)

        assert not form.is_valid()
        assert "rounds" in form.errors

    def test_an_address_of_someone_else_is_refused(self, accused):
        form = self.form(accused, address_ids='["00000000-0000-0000-0000-000000000000"]')

        assert not form.is_valid()
        assert "address_ids" in form.errors

    def test_rounds_need_an_address(self, accused):
        form = self.form(accused, address_ids="[]")

        assert not form.is_valid()
        assert "address_ids" in form.errors

    def test_a_process_type_the_state_does_not_offer_is_refused(self, accused):
        form = self.form(accused, process_type="PROCLAMATION")

        assert not form.is_valid()
        assert "process_type" in form.errors

    def test_the_participant_must_be_an_accused_of_the_case(self, accused):
        complainant = CaseParticipant.objects.get(
            case_id=accused.case_id, role=ParticipantRole.COMPLAINANT
        )

        form = self.form(accused, case_participant=complainant.pk)

        assert not form.is_valid()
        assert "case_participant" in form.errors
