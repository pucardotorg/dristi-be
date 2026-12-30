"""Cases admin configuration."""

from django import forms
from django.contrib import admin
from simple_history.admin import SimpleHistoryAdmin

from apps.api.errors import BusinessError
from apps.core.mixins import AuditUserAdminMixin

from .models import (
    Case,
    CaseContact,
    CaseDocument,
    CaseEvidence,
    CaseNumberSeries,
    CaseParticipant,
    ChequeBounceCase,
    FilingDemand,
    PoaMandate,
    Representation,
    UpfrontProcessChoice,
    Witness,
)


@admin.register(Case)
class CaseAdmin(AuditUserAdminMixin, SimpleHistoryAdmin):
    """Admin configuration for cases."""

    list_display = ("id", "case_type", "status", "filing_number", "case_number", "created_at")
    list_filter = ("case_type", "status")
    search_fields = ("id", "filing_number", "case_number", "cnr_number")
    raw_id_fields = ("court",)
    readonly_fields = ("id", "created_at", "updated_at")


@admin.register(CaseNumberSeries)
class CaseNumberSeriesAdmin(AuditUserAdminMixin, admin.ModelAdmin):
    """Read-only view of the case number counters; registration moves them."""

    list_display = ("series", "year", "last_number", "updated_at")
    list_filter = ("series", "year")
    readonly_fields = ("id", "series", "year", "last_number", "created_at", "updated_at")

    def has_add_permission(self, request):
        """Series rows are created by registration only."""
        return False


@admin.register(CaseParticipant)
class CaseParticipantAdmin(AuditUserAdminMixin, SimpleHistoryAdmin):
    """Admin configuration for case participants."""

    list_display = ("case", "role", "ordinal", "name_at_filing", "is_active", "created_at")
    list_filter = ("role", "is_active", "is_party_in_person", "has_signed")
    search_fields = ("case__id", "case__filing_number", "name_at_filing")
    raw_id_fields = ("case", "person", "institution")
    readonly_fields = ("id", "created_at", "updated_at")


@admin.register(CaseContact)
class CaseContactAdmin(AuditUserAdminMixin, SimpleHistoryAdmin):
    """Admin configuration for the mobile numbers, emails and addresses of a case's parties."""

    list_display = ("case", "contact_type", "ordinal", "value", "is_active", "created_at")
    list_filter = ("contact_type", "is_active")
    search_fields = ("case__id", "case__filing_number", "value")
    raw_id_fields = ("case", "case_participant", "institution", "address")
    readonly_fields = ("id", "created_at", "updated_at")


@admin.register(Witness)
class WitnessAdmin(AuditUserAdminMixin, SimpleHistoryAdmin):
    """Admin configuration for witnesses."""

    list_display = ("case_participant", "side", "created_at")
    list_filter = ("side",)
    search_fields = (
        "case_participant__case__id",
        "case_participant__case__filing_number",
        "case_participant__name_at_filing",
    )
    raw_id_fields = ("case_participant",)
    readonly_fields = ("created_at", "updated_at")

    def get_readonly_fields(self, request, obj=None):
        """Lock ``case_participant`` once the row exists.

        It is the primary key, so changing it would make Django overwrite the
        witness row of the participant chosen instead of this one.
        """
        fields = super().get_readonly_fields(request, obj)
        return (*fields, "case_participant") if obj is not None else fields


@admin.register(PoaMandate)
class PoaMandateAdmin(AuditUserAdminMixin, SimpleHistoryAdmin):
    """Admin configuration for POA mandates."""

    list_display = (
        "case",
        "poa_participant",
        "represented_participant",
        "is_active",
        "granted_at",
        "revoked_at",
    )
    list_filter = ("is_active",)
    search_fields = (
        "case__id",
        "case__filing_number",
        "poa_participant__name_at_filing",
        "represented_participant__name_at_filing",
    )
    raw_id_fields = ("case", "poa_participant", "represented_participant")
    readonly_fields = ("id", "created_at", "updated_at")


@admin.register(Representation)
class RepresentationAdmin(AuditUserAdminMixin, SimpleHistoryAdmin):
    """Admin configuration for advocate representations."""

    list_display = (
        "case",
        "advocate",
        "case_participant",
        "is_active",
        "from_date",
        "to_date",
        "has_signed",
    )
    list_filter = ("is_active", "has_signed")
    search_fields = (
        "case__id",
        "case__filing_number",
        "advocate__name",
        "advocate__bar_registration_id",
        "case_participant__name_at_filing",
    )
    raw_id_fields = ("case", "advocate", "case_participant")
    readonly_fields = ("id", "created_at", "updated_at")


@admin.register(CaseDocument)
class CaseDocumentAdmin(AuditUserAdminMixin, SimpleHistoryAdmin):
    """Admin configuration for case documents."""

    list_display = ("case", "document_type", "case_participant", "case_evidence", "is_active")
    list_filter = ("document_type", "is_active")
    # The links are nullable, so the admin's own select_related leaves them out.
    list_select_related = ("case", "case_participant", "case_evidence")
    raw_id_fields = ("case", "document", "case_participant", "case_evidence")
    readonly_fields = ("id", "created_at", "updated_at")


@admin.register(ChequeBounceCase)
class ChequeBounceCaseAdmin(AuditUserAdminMixin, SimpleHistoryAdmin):
    """Admin configuration for cheque bounce details."""

    list_display = ("case", "updated_at")
    raw_id_fields = ("case",)
    readonly_fields = ("created_at", "updated_at")

    def get_readonly_fields(self, request, obj=None):
        """Lock ``case`` once the row exists.

        ``case`` is the primary key, so changing it would make Django insert a
        second row for the new case and leave the old one in place.
        """
        fields = super().get_readonly_fields(request, obj)
        return (*fields, "case") if obj is not None else fields


@admin.register(CaseEvidence)
class CaseEvidenceAdmin(AuditUserAdminMixin, SimpleHistoryAdmin):
    """Admin configuration for case evidence."""

    list_display = ("case", "evidence_type", "ordinal", "is_active", "created_at")
    list_filter = ("evidence_type", "is_active")
    raw_id_fields = ("case", "case_document")
    readonly_fields = ("id", "created_at", "updated_at")


class UpfrontProcessChoiceForm(forms.ModelForm):
    """Checks a choice as the filing API does (``fees.save_upfront_processes``).

    So a row saved here can always be billed: the case's own accused, a
    process type the state offers, rounds in its range, and the accused's own
    addresses.
    """

    class Meta:
        """Form options."""

        model = UpfrontProcessChoice
        fields = "__all__"

    def clean(self):
        """Refuse a choice the case's bill could not take."""
        from .models import ParticipantRole
        from .services import fee_rules, fees

        data = super().clean()
        case, participant = data.get("case"), data.get("case_participant")
        if case is None or participant is None or self.errors:
            return data
        if (
            participant.case_id != case.pk
            or participant.role != ParticipantRole.ACCUSED
            or not participant.is_active
        ):
            self.add_error("case_participant", "Must be an active accused of this case.")
            return data
        try:
            options = fee_rules.upfront_options(
                case.case_type, fees.delay_condonation_applies(case)
            )
        except BusinessError as exc:
            raise forms.ValidationError(exc.error.message) from exc
        if not options.offered:
            raise forms.ValidationError(
                "This state does not offer upfront process payment.", code="E07041"
            )
        address_ids = list(dict.fromkeys(str(i) for i in data.get("address_ids") or []))
        problem = fees.upfront_choice_problem(
            options.get(data.get("process_type")),
            participant,
            data.get("rounds") or 0,
            address_ids,
        )
        if problem:
            field, message = problem
            self.add_error(field, message)
        else:
            data["address_ids"] = address_ids
        return data


@admin.register(UpfrontProcessChoice)
class UpfrontProcessChoiceAdmin(AuditUserAdminMixin, SimpleHistoryAdmin):
    """The filer's upfront process rounds per accused (efiling §19.2)."""

    form = UpfrontProcessChoiceForm

    list_display = ("case", "case_participant", "process_type", "rounds", "updated_at")
    list_filter = ("process_type",)
    raw_id_fields = ("case", "case_participant")
    readonly_fields = ("id", "created_at", "updated_at")


@admin.register(FilingDemand)
class FilingDemandAdmin(AuditUserAdminMixin, SimpleHistoryAdmin):
    """Read-only record of the filing bills a case raised; payments owns the money."""

    list_display = ("case", "demand_id", "signing_round", "total_amount", "status", "created_at")
    list_filter = ("status",)
    search_fields = ("case__id", "case__filing_number", "demand_id")
    raw_id_fields = ("case",)
    readonly_fields = (
        "id",
        "case",
        "demand_id",
        "signing_round",
        "total_amount",
        "status",
        "lines",
        "created_at",
        "updated_at",
    )

    def has_add_permission(self, request):
        """Bills are raised by the filing flow only."""
        return False

    def has_delete_permission(self, request, obj=None):
        """Never deleted: what was paid on a bill nets later bills (``LIFE-12``)."""
        return False
