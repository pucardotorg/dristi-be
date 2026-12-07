"""Accounts and per-role profiles (spec 0005)."""

from django.conf import settings
from django.contrib.auth.models import AbstractBaseUser, PermissionsMixin
from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import models

from apps.core.models import BaseModel

from .services.managers import UserManager

# The client sends E.164 (`+919876543210`). The backend does not rewrite what it
# receives; it refuses anything that is not already in that form, so `unique=True`
# is comparing like with like.
#
# Only Indian numbers are in scope, so the pattern is narrower than E.164: the
# `+91` country code followed by a 10-digit subscriber number. India allocates
# mobile numbers in the 6-9 leading-digit range, which excludes landline and
# service codes that E.164 alone would have accepted.
mobile_number_validator = RegexValidator(
    regex=r"^\+91[6-9]\d{9}$",
    message="Enter an Indian mobile number, e.g. +919876543210.",
)


class Role(models.TextChoices):
    """The four user types registration can produce."""

    LITIGANT = "LITIGANT", "Litigant"
    POWER_OF_ATTORNEY = "POWER_OF_ATTORNEY", "Power of attorney"
    ADVOCATE = "ADVOCATE", "Advocate"
    CLERK = "CLERK", "Advocate clerk"


class RegistrationStatus(models.TextChoices):
    """Whether the wizard finished. A named state, never inferred from nulls."""

    PENDING_PROFILE = "PENDING_PROFILE", "Pending profile"
    COMPLETE = "COMPLETE", "Complete"


class AdvocateType(models.TextChoices):
    """The practice area an advocate works in."""

    CIVIL = "CIVIL", "Civil"
    CRIMINAL = "CRIMINAL", "Criminal"


class ApprovalStatus(models.TextChoices):
    """Where a professional's claim stands with the approver.

    Registration stores the claim unverified, so a new profile starts PENDING.
    The outcome is decided through a 0010 request, which is what moves it.
    """

    PENDING = "PENDING", "Pending"
    ACCEPTED = "ACCEPTED", "Accepted"
    REJECTED = "REJECTED", "Rejected"


class User(AbstractBaseUser, PermissionsMixin, BaseModel):
    """An account, identified by mobile number."""

    mobile_number = models.CharField(
        max_length=16,
        unique=True,
        validators=[mobile_number_validator],
    )
    name = models.CharField(max_length=256, blank=True)
    email = models.EmailField(null=True, blank=True, unique=True)
    role = models.CharField(max_length=32, null=True, blank=True, choices=Role.choices)

    registration_status = models.CharField(
        max_length=20,
        choices=RegistrationStatus.choices,
        default=RegistrationStatus.PENDING_PROFILE,
        db_index=True,
    )
    # Two fields, not a boolean: acceptance must be evidenced after the fact,
    # including which version was agreed to (section 6).
    terms_accepted_at = models.DateTimeField(null=True, blank=True)
    terms_version_accepted = models.PositiveIntegerField(null=True, blank=True)

    # "Disabled", not "unfinished" — an incomplete account must still be able to
    # authenticate so the registration can be resumed (section 2.3).
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    # A court employee's account (spec 0040): created in admin by
    # `create_employee`, never from a request or an editable field. Not
    # `is_staff`, which opens Django admin.
    is_employee = models.BooleanField(default=False, editable=False)

    objects = UserManager()

    USERNAME_FIELD = "mobile_number"
    REQUIRED_FIELDS = ["name"]

    class Meta:
        """Meta options."""

        ordering = ("-created_at",)
        # `choices` is enforced in Python only and emits no SQL, so the two
        # states the whole spec rests on are pinned at the database instead.
        constraints = [
            models.CheckConstraint(
                condition=models.Q(registration_status__in=RegistrationStatus.values),
                name="users_user_registration_status_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(role__isnull=True) | models.Q(role__in=Role.values),
                name="users_user_role_valid",
            ),
            # An employee is never a citizen user type and never in the wizard.
            models.CheckConstraint(
                condition=models.Q(is_employee=False)
                | models.Q(role__isnull=True, registration_status=RegistrationStatus.COMPLETE),
                name="users_user_employee_is_not_citizen",
            ),
        ]

    def __str__(self):
        """Return the login identifier."""
        return self.mobile_number

    def clean(self):
        """Refuse a citizen role or an unfinished registration on an employee's account.

        The database constraint says the same, but a form without
        ``is_employee`` skips it and the save would fail with an IntegrityError.
        """
        super().clean()
        if not self.is_employee:
            return
        if self.role:
            raise ValidationError({"role": "An employee's account cannot have a citizen role."})
        if self.registration_status != RegistrationStatus.COMPLETE:
            raise ValidationError(
                {"registration_status": "An employee's account is always complete."}
            )

    @property
    def is_registration_complete(self) -> bool:
        """Whether the wizard finished."""
        return self.registration_status == RegistrationStatus.COMPLETE

    @property
    def profile(self):
        """The profile row for this account's role, or None if there is none yet."""
        profile_model = PROFILE_MODELS.get(self.role)
        if profile_model is None:
            return None
        return profile_model.objects.filter(user=self).first()

    @property
    def has_current_terms(self) -> bool:
        """Whether the accepted terms are still the ones in force.

        Deliberately separate from `is_registration_complete`: the two have
        different remedies, so they are never collapsed into one check.
        """
        return (self.terms_version_accepted or 0) >= settings.CURRENT_TERMS_VERSION


class LitigantProfile(BaseModel):
    """A litigant's profile. No claim to approve, so no approval status."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="litigant_profile",
    )
    name = models.CharField(max_length=256, blank=True)

    def __str__(self):
        """Return a readable label."""
        return self.name or f"Litigant profile for {self.user_id}"


class PowerOfAttorneyProfile(BaseModel):
    """A power of attorney holder's profile.

    Like a litigant's: no claim to approve, so no approval status.
    """

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="power_of_attorney_profile",
    )
    name = models.CharField(max_length=256, blank=True)

    def __str__(self):
        """Return a readable label."""
        return self.name or f"Power of attorney profile for {self.user_id}"


class AdvocateProfile(BaseModel):
    """An advocate's profile.

    `bar_registration_id` is the user's own claim and is stored unverified.
    `approval_status` records where that claim stands; it is moved by a 0010
    request, never by registration.
    """

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="advocate_profile",
    )
    name = models.CharField(max_length=256, blank=True)
    bar_registration_id = models.CharField(max_length=64, unique=True)
    # Nullable rather than defaulted: nothing sets this yet, and a default
    # would have every profile assert a practice area nobody supplied.
    advocate_type = models.CharField(
        max_length=16,
        choices=AdvocateType.choices,
        null=True,
        blank=True,
        db_index=True,
    )
    approval_status = models.CharField(
        max_length=16,
        choices=ApprovalStatus.choices,
        default=ApprovalStatus.PENDING,
        db_index=True,
    )

    class Meta(BaseModel.Meta):
        """Meta options."""

        constraints = [
            models.CheckConstraint(
                condition=models.Q(approval_status__in=ApprovalStatus.values),
                name="users_advocateprofile_approval_status_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(advocate_type__isnull=True)
                | models.Q(advocate_type__in=AdvocateType.values),
                name="users_advocateprofile_advocate_type_valid",
            ),
        ]

    def __str__(self):
        """Return a readable label."""
        return self.bar_registration_id


class ClerkProfile(BaseModel):
    """An advocate clerk's profile. `clerk_registration_number` is unverified."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="clerk_profile",
    )
    name = models.CharField(max_length=256, blank=True)
    clerk_registration_number = models.CharField(max_length=64, unique=True)
    approval_status = models.CharField(
        max_length=16,
        choices=ApprovalStatus.choices,
        default=ApprovalStatus.PENDING,
        db_index=True,
    )

    class Meta(BaseModel.Meta):
        """Meta options."""

        constraints = [
            models.CheckConstraint(
                condition=models.Q(approval_status__in=ApprovalStatus.values),
                name="users_clerkprofile_approval_status_valid",
            ),
        ]

    def __str__(self):
        """Return a readable label."""
        return self.clerk_registration_number


class Employee(User):
    """A court employee's account: the same table, listed apart in admin (spec 0040 #3)."""

    class Meta:
        """Meta options."""

        proxy = True
        verbose_name = "employee"
        verbose_name_plural = "employees"


# The profile table each role registers into. A role absent from here has none.
PROFILE_MODELS = {
    Role.LITIGANT: LitigantProfile,
    Role.POWER_OF_ATTORNEY: PowerOfAttorneyProfile,
    Role.ADVOCATE: AdvocateProfile,
    Role.CLERK: ClerkProfile,
}
