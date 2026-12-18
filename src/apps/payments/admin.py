"""Payments admin (spec 0017 #9.5, #10, Access PY-4).

Everything is read-only: balances and statuses belong to the services, and
successful payments are frozen history. The only writes are operator actions,
each of which goes through ``PaymentService``.

Two audiences, two pages. ``PaymentAdmin``, ``DemandAdmin`` and
``PaymentAttestationAdmin`` are unscoped and show full payer data: they are
the system admin's, under Django permissions (spec 0040 #9), with the
reconciliation actions. ``CollectionAdmin`` is the collection desk (spec 0032
#10): open only to holders of ``payments.view_collections``, scoped to their
courts' attested requests, showing the payer's name and masked phone only. It
asks for no Django model permission, and never accepts one in place of the
court action.
"""

from django import forms
from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.db.models.constants import LOOKUP_SEP
from django.http import Http404, HttpResponseRedirect
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils import timezone
from simple_history.admin import SimpleHistoryAdmin

from apps.api.errors import BusinessError
from apps.cases.selectors import get_case_summaries

from . import access, selectors
from .court_actions import (
    CANCEL_COLLECTION,
    RECORD_COLLECTION,
    RECORD_LATE_COLLECTION,
    VIEW_COLLECTIONS,
)
from .enums import OPEN_PAYMENT_STATUSES, PaymentStatus
from .exceptions import PaymentNotConfirmable
from .models import (
    CollectionPayment,
    Demand,
    DemandItem,
    Payment,
    PaymentAttestation,
    PaymentDemandItem,
)
from .providers import registry
from .providers.base import ProviderError, ProviderNotConfigured
from .serializers import mask_phone
from .services import PaymentService

# Payment statuses a late collection may be recorded against (spec 0032 #8.5).
CLOSED_STATUSES = access.CLOSED_STATUSES


class ReadOnlyAdminMixin:
    """Show every concrete field read-only; no add, change or delete."""

    def get_readonly_fields(self, request, obj=None):
        """Every field."""

        return tuple(field.name for field in self.model._meta.fields)

    def has_add_permission(self, request, obj=None):
        """Rows are created only by the services."""

        return False

    def has_change_permission(self, request, obj=None):
        """Rows are never edited by hand (actions still run)."""

        return False

    def has_delete_permission(self, request, obj=None):
        """Money history is never deleted."""

        return False


class DemandItemInline(ReadOnlyAdminMixin, admin.TabularInline):
    """The line items of a demand."""

    model = DemandItem
    extra = 0
    fields = (
        "position",
        "charge_type",
        "reference_type",
        "reference_id",
        "description",
        "quantity",
        "unit_amount",
        "amount",
        "paid_amount",
        "due_amount",
        "status",
    )
    ordering = ("position",)


@admin.register(Demand)
class DemandAdmin(ReadOnlyAdminMixin, SimpleHistoryAdmin):
    """Demands and their items."""

    list_display = (
        "demand_number",
        "case_id",
        "reference_type",
        "reference_id",
        "status",
        "total_amount",
        "paid_amount",
        "due_amount",
        "created_at",
    )
    list_filter = ("status", "reference_type", "currency")
    search_fields = ("demand_number", "=id", "=case__id", "reference_id")
    date_hierarchy = "created_at"
    inlines = (DemandItemInline,)


class AwaitingCollectionFilter(admin.SimpleListFilter):
    """``PENDING`` payments of providers completed by attestation (spec 0032 #10)."""

    title = "collection"
    parameter_name = "awaiting_collection"

    def lookups(self, request, model_admin):
        return [("yes", "Awaiting collection")]

    def queryset(self, request, queryset):
        if self.value() == "yes":
            return queryset.filter(
                status=PaymentStatus.PENDING, provider__in=registry.attested_names()
            )
        return queryset


class CollectionForm(forms.Form):
    """Record a collection: the common fields plus every method's detail fields.

    Detail fields are built from ``attestation_methods()``, so a new method
    needs no admin change. Business rules come from the service and provider.
    """

    amount = forms.DecimalField(max_digits=18, decimal_places=2, min_value=0.01)
    method = forms.ChoiceField()
    receipt_number = forms.CharField(max_length=64)
    collected_at = forms.DateTimeField(
        help_text="When the money was handed over, in IST. Defaults to now.", required=False
    )
    remarks = forms.CharField(widget=forms.Textarea(attrs={"rows": 2}), required=False)

    def __init__(self, *args, methods=(), **kwargs):
        super().__init__(*args, **kwargs)
        self.methods = list(methods)
        self.fields["method"].choices = [(m.code, m.label) for m in self.methods]
        self.detail_fields = {}
        for method in self.methods:
            for spec in method.fields:
                name = self.detail_name(method.code, spec.key)
                widget = forms.DateInput(attrs={"type": "date"}) if spec.kind == "date" else None
                self.fields[name] = forms.CharField(
                    label=f"{method.label}: {spec.label}",
                    max_length=spec.max_length,
                    required=False,  # required only for the chosen method, checked by the provider
                    widget=widget,
                )
                self.detail_fields[name] = (method.code, spec.key)

    @staticmethod
    def detail_name(method_code: str, key: str) -> str:
        return f"detail__{method_code}__{key}"

    def details(self) -> dict:
        """The detail values of the chosen method, keyed as the provider expects."""

        chosen = self.cleaned_data["method"]
        return {
            key: self.cleaned_data[name]
            for name, (code, key) in self.detail_fields.items()
            if code == chosen and self.cleaned_data.get(name)
        }

    def field_for(self, error_field: str | None) -> str | None:
        """The form field a service error's ``field`` belongs to, if any."""

        if not error_field:
            return None
        if error_field.startswith("details."):
            name = self.detail_name(self.cleaned_data.get("method", ""), error_field[8:])
            return name if name in self.fields else None
        return error_field if error_field in self.fields else None


class CancelCollectionForm(forms.Form):
    """The reason for cancelling an attested request on the payer's behalf."""

    reason = forms.CharField(max_length=255)


class PaymentDemandItemInline(ReadOnlyAdminMixin, admin.TabularInline):
    """The demand items a payment pays."""

    model = PaymentDemandItem
    extra = 0
    fields = ("demand_item", "amount")


@admin.register(Payment)
class PaymentAdmin(ReadOnlyAdminMixin, SimpleHistoryAdmin):
    """Payments, with the operator actions for flagged and unconfirmed ones.

    The system admin's page (spec 0040 #9): unscoped, with the full payer
    snapshot. Counter staff use ``CollectionAdmin``; recording and cancelling
    a collection are court acts and are not offered here (spec 0017 Access PY-4).
    """

    list_display = (
        "payment_number",
        "demand",
        "batch_id",
        "amount",
        "status",
        "provider",
        "provider_reference",
        "needs_reconciliation",
        "created_at",
    )
    list_filter = ("status", "provider", "needs_reconciliation", "payment_mode")
    search_fields = (
        "payment_number",
        "=id",
        "=batch_id",
        "provider_payment_id",
        "provider_reference",
        "demand__demand_number",
    )
    date_hierarchy = "created_at"
    list_select_related = ("demand",)
    inlines = (PaymentDemandItemInline,)
    actions = ("recheck_with_provider", "clear_reconciliation", "confirm_without_provider")

    def get_search_results(self, request, queryset, search_term):
        """Also find an attested request by a reference typed in any form (spec 0032 #10)."""

        return _search_references(super(), request, queryset, search_term)

    # Each operator action has its own permission (``Payment.Meta.permissions``).
    # ``permissions=["change"]`` cannot be used: change is always refused here.
    def has_recheck_status_permission(self, request):
        return request.user.has_perm("payments.recheck_payment_status")

    def has_resolve_reconciliation_permission(self, request):
        return request.user.has_perm("payments.resolve_payment_reconciliation")

    def has_confirm_manually_permission(self, request):
        return request.user.has_perm("payments.confirm_payment_manually")

    @admin.action(
        description="Re-check status with the payment's provider",
        permissions=["recheck_status"],
    )
    def recheck_with_provider(self, request, queryset):
        """Fetch and apply the provider's current verdict."""

        for payment in queryset.exclude(provider="").exclude(provider_payment_id=""):
            try:
                PaymentService.refresh_from_provider(payment)
            except (ProviderError, ProviderNotConfigured) as exc:
                self.message_user(
                    request, f"{payment.payment_number}: {exc}", level=messages.WARNING
                )
        self.message_user(request, "Re-checked the selected payments with their providers.")

    @admin.action(
        description="Mark reconciliation as resolved (credits nothing)",
        permissions=["resolve_reconciliation"],
    )
    def clear_reconciliation(self, request, queryset):
        """Clear the flag once an operator has dealt with the money outside the system."""

        for payment in queryset.filter(needs_reconciliation=True):
            PaymentService.clear_reconciliation(payment, actor=request.user, note="admin action")
        self.message_user(request, "Cleared the reconciliation flag on the selected payments.")

    @admin.action(
        description="Confirm payment collected outside a provider",
        permissions=["confirm_manually"],
    )
    def confirm_without_provider(self, request, queryset):
        """Credit an INITIATED payment no provider was engaged for (spec 0017 #9.3)."""

        for payment in queryset.filter(status=PaymentStatus.INITIATED, provider=""):
            try:
                PaymentService.confirm_payment(payment, actor=request.user)
            except PaymentNotConfirmable as exc:
                self.message_user(
                    request, f"{payment.payment_number}: {exc}", level=messages.WARNING
                )
        self.message_user(request, "Confirmed the selected provider-less payments.")


def _search_references(base, request, queryset, search_term):
    """``base.get_search_results``, plus an attested reference typed in any form (spec 0032 #10).

    ``base`` is the admin's ``super()``. The reference is matched within
    ``queryset``, so the list filters already applied (and a scoped
    ``get_queryset``) still hold.
    """

    filtered = queryset
    queryset, may_have_duplicates = base.get_search_results(request, queryset, search_term)
    term = (search_term or "").strip()
    if not term:
        return queryset, may_have_duplicates
    references = []
    for name in registry.attested_names():
        try:
            references.append((name, registry.get(name).normalise_reference(term)))
        except (ProviderError, ProviderNotConfigured):
            continue
    for name, reference in references:
        queryset |= filtered.filter(provider=name, provider_payment_id=reference)
    return queryset, may_have_duplicates or bool(references)


# ---------------------------------------------------------------------------
# The collection desk (spec 0032 #10, spec 0017 Access PY-4)
# ---------------------------------------------------------------------------
class CollectionItemInline(admin.TabularInline):
    """The items a request pays: charge, description and amount, as the lookup shows."""

    model = PaymentDemandItem
    extra = 0
    can_delete = False
    fields = ("charge_type", "description", "amount")
    readonly_fields = fields

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("demand_item")

    @admin.display(description="charge")
    def charge_type(self, row):
        return row.demand_item.get_charge_type_display()

    @admin.display(description="description")
    def description(self, row):
        return row.demand_item.description

    def has_view_permission(self, request, obj=None):
        """Whoever may open the request sees its items; no Django permission is involved."""

        return access.holds_collection_desk(request.user)

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


# The fields the collection desk may filter on: those of its ``list_filter``.
_COLLECTION_FILTER_FIELDS = frozenset({"status", "provider"})


@admin.register(CollectionPayment)
class CollectionAdmin(admin.ModelAdmin):
    """The collection desk in the admin: record and cancel attested requests (spec 0032 #10).

    Open to a holder of ``payments.view_collections`` at some establishment,
    superusers included, and to nobody else: it never asks for a Django
    permission (spec 0017 Access PY-4). It lists only the requests whose every
    payment is at the holder's courts, and anything else is a missing object.
    Fields are listed explicitly: the payer's name and masked phone, never the
    rest of the snapshot. A plain ``ModelAdmin`` with no history page.
    """

    list_display = (
        "payment_number",
        "demand_number",
        "batch_id",
        "amount",
        "status",
        "provider",
        "reference",
        "valid_until",
        "case_number",
        "payer_name",
    )
    list_filter = (AwaitingCollectionFilter, "status", "provider")
    search_fields = ("payment_number", "=batch_id", "demand__demand_number")
    list_select_related = ("demand",)
    fields = (
        "payment_number",
        "demand_number",
        "batch_id",
        "amount",
        "currency",
        "status",
        "provider",
        "reference",
        "valid_until",
        "case_number",
        "payer_name",
        "payer_phone",
        "receipt_number",
        "collection_method",
        "collected_at",
        "recorded_by",
    )
    # The audit fields are read-only like everything else, and never shown:
    # ``fields`` above is what the page renders (``updated_by`` would name staff).
    readonly_fields = (*fields, "created_by", "updated_by")
    inlines = (CollectionItemInline,)
    actions = ("cancel_collection_request",)
    change_form_template = "admin/payments/collectionpayment/change_form.html"

    # -- who may open it: the court action, never a Django permission ---------
    def has_module_permission(self, request):
        return access.holds_collection_desk(request.user)

    def has_view_permission(self, request, obj=None):
        return access.holds_collection_desk(request.user)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def has_cancel_collection_permission(self, request):
        """Offered to a holder of the cancel action somewhere; each request is checked again."""

        return access.holds_collection_desk(request.user, VIEW_COLLECTIONS, CANCEL_COLLECTION)

    def get_queryset(self, request):
        """The payments of the requests the REST list shows this user (spec 0017 Access PY-4)."""

        visible = selectors.visible_collection_payments(request.user).values("pk")
        return CollectionPayment.objects.filter(pk__in=visible).select_related("demand")

    def get_search_results(self, request, queryset, search_term):
        return _search_references(super(), request, queryset, search_term)

    def lookup_allowed(self, lookup, value, request=None):
        """Only the desk's own filters.

        Django allows any lookup on a local field, so ``?payer__phone__startswith=``
        would let the desk test the hidden payer data one prefix at a time.
        """

        field = lookup.split(LOOKUP_SEP, 1)[0]
        if (
            field not in _COLLECTION_FILTER_FIELDS
            and lookup != AwaitingCollectionFilter.parameter_name
        ):
            return False
        return super().lookup_allowed(lookup, value, request)

    def history_view(self, request, object_id, extra_context=None):
        """No history page: it would show changes beyond what the desk may see."""

        raise Http404

    def get_changelist_instance(self, request):
        """Load the page's case display numbers in two queries, not two per row."""

        changelist = super().get_changelist_instance(request)
        summaries = get_case_summaries({row.demand.case_id for row in changelist.result_list})
        for row in changelist.result_list:
            row._case_summary = summaries.get(row.demand.case_id)
        return changelist

    # -- fields ----------------------------------------------------------------
    @admin.display(description="demand")
    def demand_number(self, payment):
        return payment.demand.demand_number

    @admin.display(description="reference")
    def reference(self, payment):
        return payment.provider_payment_id

    @admin.display(description="valid until")
    def valid_until(self, payment):
        return selectors.valid_until_of(payment)

    @admin.display(description="case")
    def case_number(self, payment):
        if not hasattr(payment, "_case_summary"):
            payment._case_summary = get_case_summaries([payment.demand.case_id]).get(
                payment.demand.case_id
            )
        summary = payment._case_summary
        return summary.display_number if summary else ""

    @admin.display(description="payer")
    def payer_name(self, payment):
        return str(payment.payer.get("name") or "")

    @admin.display(description="payer phone")
    def payer_phone(self, payment):
        return mask_phone(payment.payer.get("phone"))

    @admin.display(description="receipt number")
    def receipt_number(self, payment):
        attestation = _attestation_of(payment)
        return attestation.receipt_number if attestation else ""

    @admin.display(description="method")
    def collection_method(self, payment):
        attestation = _attestation_of(payment)
        return attestation.method if attestation else ""

    @admin.display(description="collected at")
    def collected_at(self, payment):
        attestation = _attestation_of(payment)
        return attestation.collected_at if attestation else None

    @admin.display(description="recorded by")
    def recorded_by(self, payment):
        attestation = _attestation_of(payment)
        if attestation is None or attestation.created_by is None:
            return ""
        return attestation.created_by.name or str(attestation.created_by.pk)

    # -- record a collection -----------------------------------------------
    def get_urls(self):
        prefix = f"{self.model._meta.app_label}_{self.model._meta.model_name}"
        custom = [
            path(
                "<uuid:object_id>/record-collection/",
                self.admin_site.admin_view(self.record_collection_view),
                name=f"{prefix}_record_collection",
            ),
            path(
                "<uuid:object_id>/record-late-collection/",
                self.admin_site.admin_view(self.record_late_collection_view),
                name=f"{prefix}_record_late_collection",
            ),
        ]
        return custom + super().get_urls()

    @staticmethod
    def _record_actions(late: bool) -> tuple:
        if late:
            return (VIEW_COLLECTIONS, RECORD_COLLECTION, RECORD_LATE_COLLECTION)
        return (VIEW_COLLECTIONS, RECORD_COLLECTION)

    def _may_record(self, request, payments, *, late: bool) -> bool:
        return all(
            access.can_collect(request.user, action, payments)
            for action in self._record_actions(late)
        )

    def collection_buttons(self, request, payment) -> list[tuple[str, str]]:
        """``(label, url)`` of the collection forms this user may open for ``payment``.

        A button is shown only with the court actions at the request's court.
        Hiding it is not the control: the form and the service check again.
        """

        if payment is None or not registry.is_attested(payment.provider):
            return []
        payments = _request_of(payment).payments
        prefix = f"admin:{self.model._meta.app_label}_{self.model._meta.model_name}"
        if payment.status in OPEN_PAYMENT_STATUSES and self._may_record(
            request, payments, late=False
        ):
            return [
                ("Record collection", reverse(f"{prefix}_record_collection", args=[payment.pk]))
            ]
        if payment.status in CLOSED_STATUSES and self._may_record(request, payments, late=True):
            return [
                (
                    "Record late collection",
                    reverse(f"{prefix}_record_late_collection", args=[payment.pk]),
                )
            ]
        return []

    def change_view(self, request, object_id, form_url="", extra_context=None):
        extra_context = dict(extra_context or {})
        payment = self.get_object(request, object_id)
        extra_context["collection_buttons"] = self.collection_buttons(request, payment)
        return super().change_view(request, object_id, form_url, extra_context)

    def record_collection_view(self, request, object_id):
        return self._collection_view(request, object_id, late=False)

    def record_late_collection_view(self, request, object_id):
        return self._collection_view(request, object_id, late=True)

    def _collection_view(self, request, object_id, *, late: bool):
        """Show the whole request and record its collection through ``PaymentService``.

        Times are entered and shown in IST, the court's time, whatever
        ``TIME_ZONE`` the server runs in.
        """

        with timezone.override(selectors.IST):
            response = self._collection_view_in_court_time(request, object_id, late=late)
            # A TemplateResponse renders lazily; render here so the pre-filled
            # time is shown in IST too, not in the server's time zone.
            if isinstance(response, TemplateResponse):
                response.render()
            return response

    def _collection_view_in_court_time(self, request, object_id, *, late: bool):
        if not self.has_view_permission(request):
            raise PermissionDenied
        payment = self.get_object(request, str(object_id))
        if payment is None or not registry.is_attested(payment.provider):
            raise Http404("No attested payment request matches the given id.")
        request_obj = _request_of(payment)
        if not self._may_record(request, request_obj.payments, late=late):
            raise PermissionDenied
        allowed = CLOSED_STATUSES if late else OPEN_PAYMENT_STATUSES
        change_url = reverse(
            f"admin:{self.model._meta.app_label}_{self.model._meta.model_name}_change",
            args=[payment.pk],
        )
        if payment.status not in allowed:
            self.message_user(
                request, "This payment request cannot be recorded now.", level=messages.ERROR
            )
            return HttpResponseRedirect(change_url)

        provider = registry.get(payment.provider)
        form = CollectionForm(
            request.POST or None,
            methods=provider.attestation_methods(),
            initial={"amount": request_obj.amount, "collected_at": timezone.now()},
        )
        if request.method == "POST" and form.is_valid():
            try:
                PaymentService.record_collection(
                    provider=payment.provider,
                    provider_payment_id=payment.provider_payment_id,
                    amount=form.cleaned_data["amount"],
                    method=form.cleaned_data["method"],
                    receipt_number=form.cleaned_data["receipt_number"],
                    collected_at=form.cleaned_data["collected_at"],
                    details=form.details(),
                    remarks=form.cleaned_data["remarks"],
                    late=late,
                    actor=request.user,
                )
            except BusinessError as exc:
                field, message = _business_error(exc)
                form.add_error(form.field_for(field), message)
            else:
                self.message_user(request, "The collection was recorded.")
                return HttpResponseRedirect(change_url)

        first = request_obj.first
        lines = [
            {
                "payment_number": row.payment_number,
                "demand_number": row.demand.demand_number,
                "case": getattr(request_obj.cases.get(row.demand.case_id), "display_number", ""),
                "description": line.demand_item.description,
                "amount": line.amount,
            }
            for row in request_obj.payments
            for line in row.items.all()
        ]
        context = {
            **self.admin_site.each_context(request),
            "opts": self.model._meta,
            "title": "Record late collection" if late else "Record collection",
            "original": payment,
            "request_obj": request_obj,
            "lines": lines,
            "payer_name": first.payer.get("name") or "",
            "payer_phone": mask_phone(first.payer.get("phone")),
            "form": form,
            "late": late,
            "change_url": change_url,
        }
        return TemplateResponse(
            request, "admin/payments/collectionpayment/record_collection.html", context
        )

    # -- cancel on the payer's behalf -----------------------------------------
    @admin.action(
        description="Cancel collection request (enter a reason)",
        permissions=["cancel_collection"],
    )
    def cancel_collection_request(self, request, queryset):
        """Cancel open attested requests on the payer's behalf (spec 0032 #4.5).

        Only requests in the scoped queryset can be selected; the service checks
        each against ``payments.cancel_collection`` at its court, and a refusal
        is reported per row.
        """

        selected = queryset.filter(
            provider__in=registry.attested_names(), status__in=OPEN_PAYMENT_STATUSES
        )
        form = CancelCollectionForm(request.POST if "apply" in request.POST else None)
        if form.is_bound and form.is_valid():
            seen = set()
            cancelled = 0
            for payment in selected:
                key = (payment.provider, payment.provider_payment_id)
                if key in seen:  # the other payments of a batch
                    continue
                seen.add(key)
                try:
                    PaymentService.cancel_collection(
                        provider=payment.provider,
                        provider_payment_id=payment.provider_payment_id,
                        reason=form.cleaned_data["reason"],
                        actor=request.user,
                    )
                except BusinessError as exc:
                    self.message_user(
                        request,
                        f"{payment.payment_number}: {_business_error(exc)[1]}",
                        level=messages.WARNING,
                    )
                else:
                    cancelled += 1
            self.message_user(request, f"Cancelled {cancelled} collection request(s).")
            return None
        context = {
            **self.admin_site.each_context(request),
            "opts": self.model._meta,
            "title": "Cancel collection requests",
            "payments": selected,
            "form": form,
            "action": "cancel_collection_request",
            "selected": request.POST.getlist(admin.helpers.ACTION_CHECKBOX_NAME),
            "select_across": request.POST.get("select_across", "0"),
        }
        return TemplateResponse(
            request, "admin/payments/collectionpayment/cancel_collection.html", context
        )


def _request_of(payment) -> selectors.CollectionRequest:
    """The whole request ``payment`` belongs to, memoised on it for the page."""

    if not hasattr(payment, "_collection_request"):
        payment._collection_request = selectors.collection_request(
            payment.provider, payment.provider_payment_id
        )
    return payment._collection_request


def _attestation_of(payment) -> PaymentAttestation | None:
    """The recorded collection of ``payment``'s request, memoised on it for the page."""

    if not hasattr(payment, "_attestation"):
        payment._attestation = (
            PaymentAttestation.objects.select_related("created_by")
            .filter(provider=payment.provider, provider_payment_id=payment.provider_payment_id)
            .first()
            if payment.provider_payment_id
            else None
        )
    return payment._attestation


def _business_error(exc: BusinessError) -> tuple[str | None, str]:
    """``(field, message)`` of a ``BusinessError``'s detail."""

    detail = exc.detail
    if isinstance(detail, dict):
        field, messages_ = next(iter(detail.items()))
        message = messages_[0] if isinstance(messages_, list) else messages_
        return str(field), str(message)
    return None, str(detail)


@admin.register(PaymentAttestation)
class PaymentAttestationAdmin(ReadOnlyAdminMixin, SimpleHistoryAdmin):
    """Recorded collections: permanent, read-only (spec 0032 #10)."""

    list_display = (
        "receipt_number",
        "provider",
        "provider_payment_id",
        "amount",
        "method",
        "collected_at",
        "outcome",
        "created_by",
        "created_at",
    )
    list_filter = ("provider", "method", "outcome", "created_by")
    search_fields = ("receipt_number", "provider_payment_id")
    date_hierarchy = "collected_at"
    list_select_related = ("created_by",)
