"""Admin registration for accounts and profiles."""

from django import forms
from django.contrib import admin, messages
from django.contrib.auth.forms import BaseUserCreationForm
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.debug import sensitive_post_parameters

from apps.core.mixins import AuditUserAdminMixin
from apps.organizations.admin import (
    UserCourtroomInline,
    UserRoleInline,
    effective_court_access,
)

from .models import (
    AdvocateProfile,
    ClerkProfile,
    Employee,
    LitigantProfile,
    PowerOfAttorneyProfile,
    RegistrationStatus,
    User,
)

# The user pickers on the court assignment pages, as (model_name, field_name).
_COURT_ACCESS_PICKERS = {("courtroomassignment", "user"), ("roleassignment", "user")}


@admin.register(User)
class UserAdmin(AuditUserAdminMixin, admin.ModelAdmin):
    """Accounts, browsable by registration state."""

    list_display = (
        "mobile_number",
        "name",
        "role",
        "registration_status",
        "is_staff",
        "is_employee",
        "created_at",
    )
    list_filter = ("registration_status", "role", "is_staff", "is_employee", "is_active")
    search_fields = ("mobile_number", "name", "email")
    ordering = ("-created_at",)

    # Server-set values, including the acceptance evidence: editable evidence is
    # not evidence.
    readonly_fields = (
        "id",
        "password",
        "last_login",
        "created_at",
        "updated_at",
        "terms_accepted_at",
        "terms_version_accepted",
        "is_employee",
        "court_access",
    )
    # Court roles and courtroom lists (spec 0029 #9.1), managed on their own
    # admin pages so every change goes through the services.
    inlines = (UserCourtroomInline, UserRoleInline)

    fieldsets = (
        (None, {"fields": ("id", "mobile_number", "name", "email", "role")}),
        ("Registration", {"fields": ("registration_status",)}),
        ("Terms", {"fields": ("terms_accepted_at", "terms_version_accepted")}),
        # Groups and per-object permissions are deliberately not editable here.
        ("Access", {"fields": ("is_active", "is_staff", "is_superuser", "is_employee")}),
        ("Court access", {"fields": ("court_access",)}),
        ("Dates", {"fields": ("last_login", "created_at", "updated_at")}),
        ("Credentials", {"fields": ("password",)}),
    )

    actions = ("convert_to_employee",)

    @admin.display(description="Effective court actions")
    def court_access(self, obj):
        """The person's effective actions per court (read-only)."""
        return effective_court_access(obj)

    def get_search_results(self, request, queryset, search_term):
        """The court assignment pages' user pickers offer active employees only (spec 0040 #6)."""
        queryset, may_have_duplicates = super().get_search_results(request, queryset, search_term)
        asking = (request.GET.get("model_name"), request.GET.get("field_name"))
        if asking in _COURT_ACCESS_PICKERS:
            queryset = queryset.filter(is_employee=True, is_active=True)
        return queryset, may_have_duplicates

    @admin.action(description="Convert to employee account", permissions=["change"])
    def convert_to_employee(self, request, queryset):
        """Mark existing staff accounts as employees' (spec 0040 #8); citizens are refused."""
        citizens = queryset.filter(role__isnull=False).count()
        converted = queryset.filter(role__isnull=True, is_employee=False).update(
            is_employee=True,
            registration_status=RegistrationStatus.COMPLETE,
            updated_by=request.user,
            updated_at=timezone.now(),
        )
        if converted:
            self.message_user(
                request, f"{converted} account(s) converted to employee accounts.", messages.SUCCESS
            )
        if citizens:
            self.message_user(
                request,
                f"{citizens} citizen account(s) skipped: an account with a citizen role "
                "cannot be an employee's.",
                messages.WARNING,
            )


def _unclaimed_email(email, current=None):
    """Return ``email`` (None when blank), refusing one another account holds, ignoring case."""
    email = email or None
    taken = User.objects.filter(email__iexact=email)
    if current is not None:
        taken = taken.exclude(pk=current.pk)
    if email and taken.exists():
        raise forms.ValidationError("Another account already uses this email address.")
    return email


class EmployeeCreationForm(BaseUserCreationForm):
    """Mobile number, name, optional email and a password the policy accepts (spec 0040 #3)."""

    class Meta:
        model = Employee
        fields = ("mobile_number", "name", "email")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["name"].required = True

    def clean_email(self):
        """The email column compares raw strings; refuse another case of a taken one."""
        return _unclaimed_email(self.cleaned_data.get("email"))


class EmployeeChangeForm(forms.ModelForm):
    """An employee's details; the password is not shown or changed here."""

    class Meta:
        model = Employee
        fields = ("mobile_number", "name", "email", "is_active")

    def clean_email(self):
        """Refuse another case of an email another account holds."""
        return _unclaimed_email(self.cleaned_data.get("email"), self.instance)


@admin.register(Employee)
class EmployeeAdmin(AuditUserAdminMixin, admin.ModelAdmin):
    """Court employees' accounts (spec 0040 #3).

    Courtrooms and roles are assigned on their own admin pages and listed here
    read-only.
    """

    add_form = EmployeeCreationForm
    form = EmployeeChangeForm
    list_display = ("mobile_number", "name", "email", "is_active", "created_at")
    list_filter = ("is_active",)
    search_fields = ("mobile_number", "name", "email")
    ordering = ("-created_at",)
    readonly_fields = (
        "id",
        "is_employee",
        "last_login",
        "created_at",
        "updated_at",
        "court_access",
    )
    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": ("mobile_number", "name", "email", "password1", "password2"),
            },
        ),
    )
    fieldsets = (
        (None, {"fields": ("id", "mobile_number", "name", "email")}),
        ("Access", {"fields": ("is_active", "is_employee")}),
        ("Court access", {"fields": ("court_access",)}),
        ("Dates", {"fields": ("last_login", "created_at", "updated_at")}),
    )

    court_access = UserAdmin.court_access

    def get_queryset(self, request):
        """Employees only."""
        return super().get_queryset(request).filter(is_employee=True)

    def get_fieldsets(self, request, obj=None):
        """The creation fields on the add page."""
        return self.add_fieldsets if obj is None else super().get_fieldsets(request, obj)

    def get_form(self, request, obj=None, **kwargs):
        """The creation form, with the password, on the add page."""
        if obj is None:
            kwargs["form"] = self.add_form
            kwargs["fields"] = None
        return super().get_form(request, obj, **kwargs)

    def get_inlines(self, request, obj):
        """The courtroom and role lists, once the account exists."""
        return (UserCourtroomInline, UserRoleInline) if obj is not None else ()

    @method_decorator(sensitive_post_parameters("password1", "password2"))
    def add_view(self, request, form_url="", extra_context=None):
        """Keep the password out of error reports."""
        return super().add_view(request, form_url, extra_context)

    def save_model(self, request, obj, form, change):
        """Create through ``create_employee``; later edits save as usual."""
        if change:
            super().save_model(request, obj, form, change)
            return
        data = form.cleaned_data
        saved = Employee.objects.create_employee(
            data["mobile_number"],
            data["password1"],
            name=data["name"],
            email=data.get("email"),
            created_by=request.user,
            updated_by=request.user,
        )
        # Point the admin's object at the saved row, for the log and the redirect.
        obj.pk = saved.pk
        obj.refresh_from_db()
        obj._state.adding = False
        self.message_user(
            request,
            "Employee created. Give them a courtroom and roles on the Courtroom "
            "assignments and Role assignments pages.",
        )


@admin.register(LitigantProfile)
class LitigantProfileAdmin(AuditUserAdminMixin, admin.ModelAdmin):
    """Litigant profiles."""

    list_display = ("name", "user", "created_at")
    search_fields = ("name", "user__mobile_number", "user__name")
    list_select_related = ("user",)


@admin.register(PowerOfAttorneyProfile)
class PowerOfAttorneyProfileAdmin(AuditUserAdminMixin, admin.ModelAdmin):
    """Power of attorney holder profiles."""

    list_display = ("name", "user", "created_at")
    search_fields = ("name", "user__mobile_number", "user__name")
    list_select_related = ("user",)


@admin.register(AdvocateProfile)
class AdvocateProfileAdmin(AuditUserAdminMixin, admin.ModelAdmin):
    """Advocate profiles. The registration id is an unverified claim."""

    list_display = (
        "bar_registration_id",
        "name",
        "user",
        "advocate_type",
        "approval_status",
        "created_at",
    )
    list_filter = ("approval_status", "advocate_type")
    search_fields = ("bar_registration_id", "name", "user__mobile_number", "user__name")
    list_select_related = ("user",)


@admin.register(ClerkProfile)
class ClerkProfileAdmin(AuditUserAdminMixin, admin.ModelAdmin):
    """Clerk profiles. The registration number is an unverified claim."""

    list_display = ("clerk_registration_number", "name", "user", "approval_status", "created_at")
    list_filter = ("approval_status",)
    search_fields = ("clerk_registration_number", "name", "user__mobile_number", "user__name")
    list_select_related = ("user",)
