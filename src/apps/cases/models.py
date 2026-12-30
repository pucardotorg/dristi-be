"""Cases, participants, witnesses, POA mandates, representations, documents, evidence (spec 0020)."""

from html import unescape

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import EmailValidator, MaxValueValidator
from django.db import models
from django.db.models import F, Q
from django.utils import timezone
from django.utils.html import strip_tags

from apps.core.models import BaseActivatableModel, BaseAuditableModel, BaseModel
from apps.parties.models import MAX_AGE, contact_number_validator, phone_number_validator
from apps.users.models import ApprovalStatus

from . import errors as case_errors
from .services.case_types import (
    EVIDENCE_DOCUMENT_TYPES,
    EVIDENCE_SCAN_TYPES,
    PARTY_DOCUMENT_ROLES,
    CaseType,
    DocumentType,
    EvidenceType,
    evidence_errors,
    get_config,
    section_errors,
)


class CaseStatus(models.TextChoices):
    """E-filing lifecycle.

    Important: Illustrative until statuses come from the case workflow configuration
    (spec 0020 §8.3, spec 0011).
    """

    DRAFT_IN_PROGRESS = "DRAFT_IN_PROGRESS", "Draft in progress"
    PENDING_SIGN = "PENDING_SIGN", "Pending sign"
    PENDING_PAYMENT = "PENDING_PAYMENT", "Pending payment"
    UNDER_SCRUTINY = "UNDER_SCRUTINY", "Under scrutiny"
    # Sent back by scrutiny or registration; the filer corrects it (spec 0024 #5).
    PENDING_CORRECTION = "PENDING_CORRECTION", "Pending correction"
    # Forwarded by the Scrutiny officer to the Case registerer (spec 0024 #6).
    PENDING_REGISTRATION = "PENDING_REGISTRATION", "Pending registration"
    REGISTERED = "REGISTERED", "Registered"
    # Deleted by its creator before payment (efiling LIFE-14). Terminal: the
    # row is kept (its bill, history and files), but no one acts on it again.
    DELETED = "DELETED", "Deleted"


# Only cases in these statuses can be joined by case number (spec 0021 §2.1).
# An allow-list, because the lookup is open to every registered user: a status
# added later stays hidden until it is listed here.
JOINABLE_STATUSES = (CaseStatus.REGISTERED,)


class SigningOption(models.TextChoices):
    """How the filing is signed, chosen at submit-for-signing (efiling ``SIG-01/02``).

    Every party signs the same way (``SIG-04``): digitally (Aadhaar e-sign or
    DSC, through ``apps.esign``), or on a printed copy the filer uploads, each
    signer then confirming by phone OTP (``SIG-05``).
    """

    DIGITAL = "DIGITAL", "Digital signing"
    PHYSICAL = "PHYSICAL", "Upload a physically signed copy"


class SignConfirmSms(models.TextChoices):
    """How a paper-signing code goes out (issue #511; efiling SIG-05).

    ``LINK``: the code and the signatory's own link, to confirm on their device.
    ``CODE_ONLY``: the code alone, which the signatory reads out and the filer
    enters. Either way it is the same code, so either confirms through either
    endpoint.
    """

    LINK = "LINK", "Code and link"
    CODE_ONLY = "CODE_ONLY", "Code only"


class PhysicalSignReason(models.TextChoices):
    """Why digital signing did not work, asked before an upload (efiling ``SIG-10``)."""

    OTP_NOT_RECEIVED = "OTP_NOT_RECEIVED", "The OTP didn't arrive"
    DSC_NOT_WORKING = "DSC_NOT_WORKING", "The DSC isn't working"
    OTHER_PARTY_CANNOT_SIGN = "OTHER_PARTY_CANNOT_SIGN", "Another party can't sign digitally"
    SERVICE_NOT_RESPONDING = "SERVICE_NOT_RESPONDING", "The signing service isn't responding"
    OTHER = "OTHER", "Something else"


class Case(BaseModel, BaseAuditableModel):
    """One filing: only what every dispute type shares (spec 0020 §8).

    A case created from a draft session keeps the session id as its primary
    key, so the id the client already holds stays valid after the first save.
    """

    # Replaces BaseModel's nullable SET_NULL field: ownership is checked only
    # through created_by, so the filer must always be set and cannot be deleted
    # out from under the case (spec 0020 §8). Users are deactivated, not deleted.
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="cases_case_created_by",
    )
    case_type = models.CharField(max_length=32, choices=CaseType.choices)
    # all the "number" fields are not final yet, may differ in future
    filing_number = models.CharField(max_length=64, unique=True, null=True, blank=True)
    case_number = models.CharField(max_length=64, unique=True, null=True, blank=True)
    cnr_number = models.CharField(max_length=64, unique=True, null=True, blank=True)
    status = models.CharField(
        max_length=32, choices=CaseStatus.choices, default=CaseStatus.DRAFT_IN_PROGRESS
    )
    # The court is an Organization; drafts may not have one yet.
    court = models.ForeignKey(
        "organizations.Organization",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="cases",
    )
    # The court establishment the filed case went to (spec 0029 #10.3, RLE-06).
    # Set by scrutiny when the case enters its first round; empty on a draft.
    # Its court staff read the case until a courtroom is chosen. An id, as on
    # ``ScrutinyRound``: the establishment is the deployment's configured one.
    establishment_id = models.UUIDField(null=True, blank=True, db_index=True)
    filed_at = models.DateTimeField(null=True, blank=True)
    registered_at = models.DateTimeField(null=True, blank=True)
    # The sworn affidavit filed with the complaint: rich-text editor output,
    # stored as sent and sanitized wherever it is rendered.
    affidavit = models.TextField(null=True, blank=True)
    # Chosen at submit-for-signing, cleared when the case returns to draft or
    # to signing after a correction, so each round chooses again (SIG-07).
    signing_option = models.CharField(
        max_length=16, choices=SigningOption.choices, null=True, blank=True
    )

    class Meta(BaseModel.Meta):
        """Meta options."""

        indexes = [
            models.Index(fields=["status", "created_by"]),
            models.Index(fields=["case_type", "status"]),
        ]

    def __str__(self):
        return self.case_number or self.filing_number or f"{self.case_type} draft {self.id}"


class CaseNumberSeries(BaseModel):
    """The last number handed out in one case number series (``services.numbering``).

    One row per registration type and year. Registration locks the row, so two
    cases registered at once in the same series wait for each other instead of
    both taking the same number.
    """

    series = models.CharField(max_length=32)
    year = models.PositiveIntegerField()
    last_number = models.PositiveIntegerField(default=0)

    class Meta(BaseModel.Meta):
        """Meta options."""

        verbose_name_plural = "case number series"
        constraints = [
            models.UniqueConstraint(fields=["series", "year"], name="cases_number_series_unique")
        ]

    def __str__(self):
        return f"{self.series}/{self.year}: {self.last_number}"


class ParticipantRole(models.TextChoices):
    """The role a participant plays in a case (spec 0020 §4.2)."""

    COMPLAINANT = "COMPLAINANT", "Complainant"
    ACCUSED = "ACCUSED", "Accused"
    WITNESS = "WITNESS", "Witness"
    POA_HOLDER = "POA_HOLDER", "POA holder"


# The roles with a permanent address on the case, when an individual (PRD LIT-7, LIT-14).
PERMANENT_ADDRESS_ROLES = (ParticipantRole.COMPLAINANT, ParticipantRole.POA_HOLDER)

# Only these roles may be an institution; witnesses and POA holders are individuals.
INSTITUTION_ROLES = (ParticipantRole.COMPLAINANT, ParticipantRole.ACCUSED)

# The filing side signs the complaint; the accused and witnesses never do (spec 0021 §8).
SIGNING_ROLES = (ParticipantRole.COMPLAINANT, ParticipantRole.POA_HOLDER)

# Only the filing side, and its advocates, may preview the filing. An accused or
# witness who claims the person record they were entered as must not (spec 0021 §9.6).
FILING_SIDE_ROLES = (ParticipantRole.COMPLAINANT, ParticipantRole.POA_HOLDER)

# A person holding one of these roles on a case cannot hold the other there.
OPPOSING_ROLES = {
    ParticipantRole.COMPLAINANT: ParticipantRole.ACCUSED,
    ParticipantRole.ACCUSED: ParticipantRole.COMPLAINANT,
}

# Notice to these roles is served through the police station (spec 0020 §7.2);
# every other party's addresses may leave it blank (PRD ACC-13, WIT-7).
POLICE_STATION_ROLES = (ParticipantRole.ACCUSED,)


def scan_type_message(scan_type):
    """Return the message for an evidence scan of the wrong type."""
    return f"Must be a {DocumentType(scan_type).label.lower()} document."


def _roles_message(roles):
    """Return the message for a participant not in ``roles``: "Must be a complainant."."""
    named = []
    for role in roles:
        label = ParticipantRole(role).label
        label = label[0].lower() + label[1:]  # "POA holder" keeps its capitals
        named.append(f"{'an' if label[0] in 'aeiou' else 'a'} {label}")
    return f"Must be {' or '.join(named)}."


# Messages shared by the model rules and the request checks that run before them.
# Each rule raises its message with the API code it is reported as (spec 0021
# §10), which the project error handler keeps.
INSTITUTION_ROLE_MESSAGE = "Only a complainant or an accused may be an institution."
DESIGNATION_NOT_ALLOWED_MESSAGE = "Only for a person acting for an institution."
INSTITUTION_DETAILS_NOT_ALLOWED_MESSAGE = "Only for an institution."
COMPLAINANT_ONLY_MESSAGE = "Only for a complainant."
POA_GIVEN_MESSAGE = "Only for an individual complainant."
INSTITUTION_CONTACTS_MESSAGE = (
    "Only for a person. Send an institution's own contacts under institution."
)
PERSON_ONLY_MESSAGE = "Only for a person."
PERMANENT_ADDRESS_MESSAGE = "Only for an individual complainant or a POA holder."
PERSON_OF_ANOTHER_USER_MESSAGE = (
    "This person has registered; only they, their advocate or a complainant filing the case "
    "can change their details."
)
INSTITUTION_NAMES_DIFFER_MESSAGE = (
    "For an institution with no person acting for it, this must equal name_at_filing."
)
PARTY_ROLE_MESSAGE = "Must be a complainant or an accused."
RESIDES_WITHIN_JURISDICTION_MESSAGE = (
    "Whether the party resides within the court's jurisdiction is recorded for an accused only."
)
CONTACT_UNKNOWN_MESSAGE = (
    "Declare contact details unknown only while no mobile number or email is given."
)
# Each accused person, and each accused institution, is declared on their own
# (PRD ACC-6/7, ACC-16/17).
PERSON_CONTACT_UNKNOWN_MESSAGE = (
    "Only an accused person's own contact details are declared here; an institution's "
    "are declared under institution."
)
INSTITUTION_CONTACT_UNKNOWN_MESSAGE = (
    "Only an accused institution's contact details can be declared unknown."
)
SAME_CASE_MESSAGE = "Must be a participant of the same case."
ACTIVE_PARTICIPANT_MESSAGE = "Must be an active participant."
PARTICIPANT_LINK_MESSAGE = "This document type does not belong to a participant."
EVIDENCE_LINK_MESSAGE = "This document type does not belong to an evidence item."
# The rest of the rules' messages. ``{…}`` parts vary per error.
ROLE_HELD_MESSAGE = "This {field} is already {article} {role} on this case."
BOTH_SIDES_MESSAGE = "{party} cannot be both a complainant and an accused on a case."
NOT_A_WITNESS_MESSAGE = "Must be a witness."
NOT_A_POA_HOLDER_MESSAGE = "Must be a POA holder."
WITNESS_TWICE_MESSAGE = "This person is already a witness for this side."
MANDATE_FOR_SELF_MESSAGE = "A person cannot hold a mandate for themselves."
PARTICIPANT_MANDATE_FOR_SELF_MESSAGE = "A participant cannot hold a mandate for themselves."
DUPLICATE_MANDATE_MESSAGE = "This holder already has an active mandate for this party."
DUPLICATE_REPRESENTATION_MESSAGE = "This advocate already represents this party."
ADVOCATE_NOT_APPROVED_MESSAGE = "Must be an approved advocate."
PARTY_IN_PERSON_MESSAGE = "A party appearing in person cannot be given an advocate."
PARTY_HAS_ADVOCATES_MESSAGE = "Remove this party's advocates first."
ADVOCATE_FOR_SELF_MESSAGE = "An advocate cannot represent themselves."
ADVOCATE_BOTH_SIDES_MESSAGE = "An advocate cannot represent both a complainant and an accused."
# Reached only through the admin: the API sets these itself.
PERSON_OR_INSTITUTION_MESSAGE = "Choose a person, an institution, or both."
ROLE_VALID_MESSAGE = "Choose a valid role."
DUPLICATE_ORDINAL_MESSAGE = (
    "Another active participant already has this role and number on this case."
)

# The order each is listed in, by the API and the preview.
PARTICIPANT_ORDERING = ("role", "ordinal")
POA_MANDATE_ORDERING = (
    "poa_participant__ordinal",
    "represented_participant__role",
    "represented_participant__ordinal",
)
REPRESENTATION_ORDERING = ("case_participant__role", "case_participant__ordinal", "from_date")
EVIDENCE_ORDERING = ("evidence_type", "ordinal")


def has_visible_text(html):
    """Return whether rich-text editor output shows any text once rendered.

    An editor emits markup even when empty (``<p><br></p>``, ``<p>&nbsp;</p>``),
    so a non-blank string is not enough.
    """
    return bool(html and unescape(strip_tags(html)).strip())


def _rule_error(error, message):
    """Return a ``ValidationError`` for a broken rule, carrying the API ``error``'s code."""
    return ValidationError(message, code=error.code)


def _raise_broken_rules(rules):
    """Raise a ``ValidationError`` listing every rule in ``rules`` that does not hold.

    ``rules`` are ``(field, rule holds, API error, message when it does not)``.
    Every broken rule is reported, not just the first one per field.
    """
    errors = {}
    for field, holds, error, message in rules:
        if not holds:
            errors.setdefault(field, []).append(_rule_error(error, message))
    if errors:
        raise ValidationError(errors)


class LitigantType(models.TextChoices):
    """What a complainant or an accused is (PRD ``LIT-2``, ``ACC-1``).

    Not stored: a party with an institution is an institution.
    """

    INDIVIDUAL = "INDIVIDUAL", "Individual"
    INSTITUTION = "INSTITUTION", "Institution"


class CaseParticipant(BaseModel, BaseActivatableModel, BaseAuditableModel):
    """One person's or institution's involvement in one case, in one role (spec 0020 §4).

    The ``*_at_filing`` columns are the case's frozen copy of the party's
    details; the ``person`` row keeps current data and is never changed to
    correct a case record. ``ordinal`` numbers the active participants of one
    role within a case: complainant #1, accused #2. Removal is a soft delete
    (``is_active = False``, ``end_date`` set); a removed row keeps its ordinal.
    """

    case = models.ForeignKey(Case, on_delete=models.CASCADE, related_name="participants")
    # The individual party, or the person acting for an institution.
    person = models.ForeignKey(
        "parties.Person",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="case_participations",
    )
    institution = models.ForeignKey(
        "parties.Institution",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="case_participations",
    )
    role = models.CharField(max_length=32, choices=ParticipantRole.choices)
    ordinal = models.PositiveSmallIntegerField()
    # The person's name, or the institution's when there is no person. Every
    # role but a witness needs one; a witness may be named by designation alone.
    name_at_filing = models.CharField(max_length=256, null=True, blank=True)
    gender_at_filing = models.CharField(max_length=32, null=True, blank=True)
    age_at_filing = models.PositiveSmallIntegerField(
        null=True, blank=True, validators=[MaxValueValidator(MAX_AGE)]
    )
    designation_at_filing = models.CharField(max_length=128, null=True, blank=True)
    # Set only when there is an institution: its name as the filer entered it,
    # which may differ from a reused institution's stored one. It may be left
    # out while drafting; the completeness check asks for it.
    entity_name_at_filing = models.CharField(max_length=256, null=True, blank=True)
    # Mobile numbers, emails and addresses are ``CaseContact`` rows.
    additional_details = models.JSONField(default=dict, blank=True)
    start_date = models.DateTimeField(default=timezone.now)
    end_date = models.DateTimeField(null=True, blank=True)
    is_party_in_person = models.BooleanField(default=False)
    # The filer's answer to "Has this litigant transferred Power of Attorney to
    # somebody else?" (PRD LIT-10): an individual complainant only, ``None``
    # until answered. A yes needs a POA holder acting for them, the holder's ID
    # card and the POA document (``services.filing.validation_errors``).
    poa_given = models.BooleanField(null=True, blank=True)
    # The filer's answer to "Does the accused reside within the jurisdiction of
    # this court?" (BNSS s.225): yes by default for an accused, empty for every
    # other role. The court decides jurisdiction on the facts.
    resides_within_jurisdiction = models.BooleanField(null=True, blank=True)
    # A complainant's request to appear in person: rich-text editor output,
    # stored as sent and sanitized wherever it is rendered.
    party_in_person_affidavit = models.TextField(null=True, blank=True)
    # The filer's declaration that they do not know this accused person's own
    # phone number or email (PRD ACC-6/7, ACC-16/17), made instead of giving
    # one. An accused with a person only.
    contact_details_unknown_declared = models.BooleanField(default=False)
    # The same declaration for the accused institution itself: its own contacts
    # on this case. The case's answer for the institution, so every accused
    # participant of one institution on a case holds the same value, kept in
    # step by the party writes (``services.participants``), as
    # ``entity_name_at_filing`` is. An accused with an institution only.
    institution_contact_details_unknown_declared = models.BooleanField(default=False)
    has_signed = models.BooleanField(default=False)
    signature_document = models.ForeignKey(
        "files.File",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )

    class Meta(BaseModel.Meta):
        """Meta options."""

        constraints = [
            models.CheckConstraint(
                condition=Q(person__isnull=False) | Q(institution__isnull=False),
                name="cases_case_participant_person_or_institution",
                violation_error_message=PERSON_OR_INSTITUTION_MESSAGE,
            ),
            models.CheckConstraint(
                condition=Q(institution__isnull=True) | Q(role__in=INSTITUTION_ROLES),
                name="cases_case_participant_institution_role",
                violation_error_message=INSTITUTION_ROLE_MESSAGE,
                violation_error_code=case_errors.INSTITUTION_NOT_ALLOWED.code,
            ),
            models.CheckConstraint(
                condition=Q(poa_given__isnull=True)
                | Q(role=ParticipantRole.COMPLAINANT, institution__isnull=True),
                name="cases_case_participant_poa_given_individual_complainant",
                violation_error_message=POA_GIVEN_MESSAGE,
            ),
            models.CheckConstraint(
                condition=(
                    Q(role=ParticipantRole.ACCUSED, resides_within_jurisdiction__isnull=False)
                    | (
                        ~Q(role=ParticipantRole.ACCUSED)
                        & Q(resides_within_jurisdiction__isnull=True)
                    )
                ),
                name="cases_case_participant_jurisdiction_accused_only",
                violation_error_message=RESIDES_WITHIN_JURISDICTION_MESSAGE,
            ),
            models.CheckConstraint(
                # That no mobile number or email is given is checked against the
                # participant's contacts, in the party write and at validation.
                condition=Q(contact_details_unknown_declared=False)
                | Q(role=ParticipantRole.ACCUSED, person__isnull=False),
                name="cases_case_participant_contact_unknown_accused_person",
                violation_error_message=PERSON_CONTACT_UNKNOWN_MESSAGE,
            ),
            models.CheckConstraint(
                # Likewise against the institution's own contacts on the case.
                condition=Q(institution_contact_details_unknown_declared=False)
                | Q(role=ParticipantRole.ACCUSED, institution__isnull=False),
                name="cases_case_participant_contact_unknown_accused_institution",
                violation_error_message=INSTITUTION_CONTACT_UNKNOWN_MESSAGE,
            ),
            models.CheckConstraint(
                condition=Q(role__in=ParticipantRole.values),
                name="cases_case_participant_role_valid",
                violation_error_message=ROLE_VALID_MESSAGE,
            ),
            models.UniqueConstraint(
                fields=["case", "role", "ordinal"],
                condition=Q(is_active=True),
                name="cases_case_participant_unique_active_ordinal",
                violation_error_message=DUPLICATE_ORDINAL_MESSAGE,
            ),
        ]
        indexes = [models.Index(fields=["case", "role", "is_active"])]

    def __str__(self):
        label = self.name_at_filing or self.designation_at_filing
        return f"{self.role} #{self.ordinal} ({label}) for {self.case_id}"

    @property
    def litigant_type(self):
        """Return whether the party is an individual or an institution."""
        return LitigantType.INSTITUTION if self.institution_id else LitigantType.INDIVIDUAL

    def clean(self):
        """Apply the rules the database cannot express (spec 0020 §4.2, §7.2, §14.1).

        What a filing must have before it is filed (a name, an institution's
        name, an address, a complainant's authorised representative's designation) is
        not checked here: a
        draft may be saved without it, and the completeness check reports it
        (``services.filing.validation_errors``). Only an accused person may
        declare their own contact details unknown, and only for an accused
        institution may its be declared. An institution's name is recorded
        only when there is one, and only a
        complainant has a party-in-person affidavit. While
        active, a person or an institution cannot hold one role twice on a
        case, nor be both a complainant and an accused there, nor appear in
        person while an advocate actively represents them; a person cannot be
        a witness twice for one side.
        """
        super().clean()
        # Not a ``_raise_broken_rules`` list: the role-conflict and advocate
        # checks query the database, and run only when the cheaper rules allow.
        errors = {}
        if self.contact_details_unknown_declared and not (
            self.role == ParticipantRole.ACCUSED and self.person_id
        ):
            errors["contact_details_unknown_declared"] = _rule_error(
                case_errors.FIELD_NOT_APPLICABLE, PERSON_CONTACT_UNKNOWN_MESSAGE
            )
        if self.institution_contact_details_unknown_declared and not (
            self.role == ParticipantRole.ACCUSED and self.institution_id
        ):
            errors["institution_contact_details_unknown_declared"] = _rule_error(
                case_errors.FIELD_NOT_APPLICABLE, INSTITUTION_CONTACT_UNKNOWN_MESSAGE
            )
        if self.institution_id and self.role not in INSTITUTION_ROLES:
            errors["institution"] = _rule_error(
                case_errors.INSTITUTION_NOT_ALLOWED, INSTITUTION_ROLE_MESSAGE
            )
        if self.poa_given is not None and not (
            self.role == ParticipantRole.COMPLAINANT and not self.institution_id
        ):
            errors["poa_given"] = _rule_error(case_errors.FIELD_NOT_APPLICABLE, POA_GIVEN_MESSAGE)
        if self.party_in_person_affidavit and self.role != ParticipantRole.COMPLAINANT:
            errors["party_in_person_affidavit"] = _rule_error(
                case_errors.FIELD_NOT_APPLICABLE, COMPLAINANT_ONLY_MESSAGE
            )
        if not self.institution_id and self.entity_name_at_filing:
            errors["entity_name_at_filing"] = _rule_error(
                case_errors.FIELD_NOT_APPLICABLE, INSTITUTION_DETAILS_NOT_ALLOWED_MESSAGE
            )
        for field in ("person", "institution"):
            if field not in errors and (error := self._role_conflict(field)):
                errors[field] = error
        if (
            self.is_active
            and self.is_party_in_person
            and self.pk
            and self.representations.active().exists()
        ):
            errors["is_party_in_person"] = _rule_error(
                case_errors.PARTY_IN_PERSON, PARTY_HAS_ADVOCATES_MESSAGE
            )
        if errors:
            raise ValidationError(errors)

    def _role_conflict(self, field):
        """Return why the ``person`` or ``institution`` cannot take this role here, or ``None``.

        Only active participants count, so a party removed from a case can be
        added again. A person may be a witness more than once, since a witness
        recalled by the other side is a new participant, but not twice for one
        side. A new witness has no side yet; ``Witness.clean`` checks it then.
        An accused institution is one participant per person summoned for it
        (its representatives, of any designation), plus at most one for the
        institution with no person (spec 0020 §4.2).
        """
        party_id = getattr(self, f"{field}_id")
        if not (self.is_active and self.case_id and party_id):
            return None
        if self.role == ParticipantRole.WITNESS:
            side = Witness.objects.filter(pk=self.pk).values_list("side", flat=True).first()
            if field == "person" and side and _witness_on_side(self, side):
                return _rule_error(case_errors.WITNESS_ALREADY_ON_SIDE, WITNESS_TWICE_MESSAGE)
            return None
        others = (
            CaseParticipant.objects.active()
            .filter(case_id=self.case_id, **{f"{field}_id": party_id})
            .exclude(pk=self.pk)
        )
        held = set(others.values_list("role", flat=True))
        if (
            field == "institution"
            and self.role == ParticipantRole.ACCUSED
            and (
                self.person_id
                or not others.filter(role=ParticipantRole.ACCUSED, person__isnull=True).exists()
            )
        ):
            # Another representative of the same accused institution.
            held.discard(ParticipantRole.ACCUSED)
        if self.role in held and self.role != ParticipantRole.WITNESS:
            role = self.get_role_display().lower()
            article = "an" if role[0] in "aeiou" else "a"
            return _rule_error(
                case_errors.ROLE_ALREADY_HELD,
                ROLE_HELD_MESSAGE.format(field=field, article=article, role=role),
            )
        if OPPOSING_ROLES.get(self.role) in held:
            party = "An institution" if field == "institution" else "A person"
            return _rule_error(case_errors.BOTH_SIDES, BOTH_SIDES_MESSAGE.format(party=party))
        return None


class WitnessSide(models.TextChoices):
    """Whose witness: the side that calls them (spec 0020 §4.5)."""

    COMPLAINANT = "COMPLAINANT", "Complainant's witness"
    ACCUSED = "ACCUSED", "Accused's witness"


# Every witness added at filing is the complainant's (efiling PRD §13).
FILING_WITNESS_SIDES = [(WitnessSide.COMPLAINANT.value, WitnessSide.COMPLAINANT.label)]


class Witness(BaseModel, BaseAuditableModel):
    """What only a witness has, one row per witness participant (spec 0020 §4.5).

    The participant's id is the primary key, which enforces the 1:1
    relationship; the participant row holds the witness's case, ordinal,
    snapshot and address. ``side`` records whether the complainant or the
    accused calls them. A witness recalled by the other side is a new
    participant with its own row.
    """

    # Replaces BaseModel's own UUID key.
    id = None
    case_participant = models.OneToOneField(
        CaseParticipant, primary_key=True, on_delete=models.CASCADE, related_name="witness"
    )
    side = models.CharField(max_length=16, choices=WitnessSide.choices)
    # Optional: empty when the filer has not said what the witness will prove.
    what_will_witness_prove = models.TextField(blank=True, default="")
    additional_details = models.JSONField(default=dict, blank=True)

    class Meta(BaseModel.Meta):
        """Meta options."""

        verbose_name_plural = "witnesses"
        constraints = [
            models.CheckConstraint(
                condition=Q(side__in=WitnessSide.values),
                name="cases_witness_side_valid",
                violation_error_message="Choose a valid side.",
            ),
        ]

    def __str__(self):
        return f"{self.get_side_display()} {self.case_participant_id}"

    def clean_fields(self, exclude=None):
        """Trim the statement, so a whitespace-only one is stored empty."""
        if self.what_will_witness_prove:
            self.what_will_witness_prove = self.what_will_witness_prove.strip()
        super().clean_fields(exclude=exclude)

    def clean(self):
        """Apply the rules the database cannot express (spec 0020 §4.5.2).

        The participant must be a witness. While active, a person cannot be a
        witness twice for the same side of a case.
        """
        super().clean()
        if not self.case_participant_id:
            return
        _raise_broken_rules(
            [
                (
                    "case_participant",
                    self.case_participant.role == ParticipantRole.WITNESS,
                    case_errors.WRONG_ROLE,
                    NOT_A_WITNESS_MESSAGE,
                ),
                (
                    "side",
                    not self._witness_twice(),
                    case_errors.WITNESS_ALREADY_ON_SIDE,
                    WITNESS_TWICE_MESSAGE,
                ),
            ]
        )

    def _witness_twice(self):
        """Return whether the person is already an active witness for this side of the case."""
        witness = self.case_participant
        if not (witness.is_active and witness.person_id and self.side):
            return False
        return _witness_on_side(witness, self.side)


def _witness_on_side(participant, side):
    """Return whether ``participant``'s person is another active witness for ``side`` of its case.

    Checked from both rows a duplicate could come from: the witness row (its
    side) and the participant row (its person, or being made active again).
    """
    return (
        Witness.objects.filter(
            side=side,
            case_participant__case_id=participant.case_id,
            case_participant__person_id=participant.person_id,
            case_participant__is_active=True,
        )
        .exclude(pk=participant.pk)
        .exists()
    )


class PoaMandate(BaseModel, BaseActivatableModel, BaseAuditableModel):
    """The authority one participant holds to act for another (spec 0020 §5).

    One row per holder and represented party: a holder acting for two of three
    complainants has two rows. ``case`` repeats the participants' case so
    "every mandate on this case" needs no join. Revoking is a soft delete
    (``is_active = False``, ``revoked_at`` set): who had authority when is part
    of the case record.
    """

    case = models.ForeignKey(Case, on_delete=models.CASCADE, related_name="poa_mandates")
    poa_participant = models.ForeignKey(
        CaseParticipant, on_delete=models.CASCADE, related_name="poa_mandates_held"
    )
    represented_participant = models.ForeignKey(
        CaseParticipant, on_delete=models.CASCADE, related_name="poa_mandates_granted"
    )
    granted_at = models.DateTimeField(default=timezone.now)
    revoked_at = models.DateTimeField(null=True, blank=True)

    class Meta(BaseModel.Meta):
        """Meta options."""

        verbose_name = "POA mandate"
        constraints = [
            models.CheckConstraint(
                condition=~Q(poa_participant=F("represented_participant")),
                name="cases_poa_mandate_not_self",
                violation_error_message=PARTICIPANT_MANDATE_FOR_SELF_MESSAGE,
                violation_error_code=case_errors.SELF_REPRESENTATION.code,
            ),
            models.UniqueConstraint(
                fields=["poa_participant", "represented_participant"],
                condition=Q(is_active=True),
                name="cases_poa_mandate_unique_active",
                violation_error_message=DUPLICATE_MANDATE_MESSAGE,
                violation_error_code=case_errors.ALREADY_ACTING.code,
            ),
        ]
        indexes = [models.Index(fields=["case", "is_active"])]

    def __str__(self):
        return f"POA {self.poa_participant_id} for {self.represented_participant_id}"

    def clean(self):
        """Apply the rules the database cannot express (spec 0020 §5.2, §14.1).

        The holder must be a POA holder and the represented party a complainant
        or an accused, both on this mandate's case, and not the same person.
        Whether the represented party is still active matters only while the
        mandate is, so a revoked mandate can still be edited. Every broken rule
        is reported, not just the first one per field.
        """
        super().clean()
        if not (self.case_id and self.poa_participant_id and self.represented_participant_id):
            return
        holder, represented = self.poa_participant, self.represented_participant
        _raise_broken_rules(
            [
                (
                    "poa_participant",
                    holder.role == ParticipantRole.POA_HOLDER,
                    case_errors.WRONG_ROLE,
                    NOT_A_POA_HOLDER_MESSAGE,
                ),
                (
                    "poa_participant",
                    holder.case_id == self.case_id,
                    case_errors.PARTICIPANT_NOT_ON_CASE,
                    SAME_CASE_MESSAGE,
                ),
                (
                    "represented_participant",
                    represented.role in INSTITUTION_ROLES,
                    case_errors.WRONG_ROLE,
                    PARTY_ROLE_MESSAGE,
                ),
                (
                    "represented_participant",
                    represented.case_id == self.case_id,
                    case_errors.PARTICIPANT_NOT_ON_CASE,
                    SAME_CASE_MESSAGE,
                ),
                (
                    "represented_participant",
                    not self.is_active or represented.is_active,
                    case_errors.PARTICIPANT_NOT_ON_CASE,
                    ACTIVE_PARTICIPANT_MESSAGE,
                ),
                (
                    "represented_participant",
                    not holder.person_id or holder.person_id != represented.person_id,
                    case_errors.SELF_REPRESENTATION,
                    MANDATE_FOR_SELF_MESSAGE,
                ),
            ]
        )


class Representation(BaseModel, BaseActivatableModel, BaseAuditableModel):
    """An advocate acting for one party in one case (spec 0020 §6).

    One row per advocate and client: an advocate for three complainants has
    three rows, so "who does this advocate represent" is a plain filter.
    ``case`` repeats the client's case so "every advocate on this case" needs
    no join. ``to_date`` records when the representation ended; ``is_active =
    False`` alone marks an administrative removal.
    """

    case = models.ForeignKey(Case, on_delete=models.CASCADE, related_name="representations")
    # PROTECT: removing an advocate must not erase who represented whom.
    advocate = models.ForeignKey(
        "users.AdvocateProfile", on_delete=models.PROTECT, related_name="representations"
    )
    case_participant = models.ForeignKey(
        CaseParticipant, on_delete=models.CASCADE, related_name="representations"
    )
    from_date = models.DateTimeField(default=timezone.now)
    to_date = models.DateTimeField(null=True, blank=True)
    # The advocate's signature on the filing this round (spec 0044 #7.1), as a
    # participant's is on ``CaseParticipant``: the signed copy their e-sign
    # produced, or the uploaded paper copy they confirmed. Cleared whenever the
    # round's signatures are (LIFE-13).
    has_signed = models.BooleanField(default=False)
    signature_document = models.ForeignKey(
        "files.File",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )

    class Meta(BaseModel.Meta):
        """Meta options."""

        constraints = [
            models.UniqueConstraint(
                fields=["advocate", "case_participant"],
                condition=Q(is_active=True),
                name="cases_representation_unique_active",
                violation_error_message=DUPLICATE_REPRESENTATION_MESSAGE,
                violation_error_code=case_errors.ALREADY_ACTING.code,
            ),
        ]
        indexes = [
            models.Index(fields=["case", "is_active"]),
            models.Index(fields=["advocate", "is_active"]),
            models.Index(fields=["case_participant", "is_active"]),
        ]

    def __str__(self):
        return f"Advocate {self.advocate_id} for {self.case_participant_id}"

    def clean(self):
        """Apply the rules the database cannot express (spec 0020 §6.2, §14.1).

        The advocate must be approved and the client a complainant or an
        accused on this representation's case, and not the advocate themselves.
        Whether the client is still active, not appearing in person, and not on
        the other side from another client of the advocate matters only while
        the representation is, so an ended one can still be edited.
        Every broken rule is reported, not just the first one per field.
        """
        super().clean()
        if not (self.case_id and self.advocate_id and self.case_participant_id):
            return
        advocate, client = self.advocate, self.case_participant
        client_user_id = client.person.user_id if client.person_id else None
        _raise_broken_rules(
            [
                (
                    "advocate",
                    advocate.approval_status == ApprovalStatus.ACCEPTED,
                    case_errors.ADVOCATE_NOT_APPROVED,
                    ADVOCATE_NOT_APPROVED_MESSAGE,
                ),
                (
                    "case_participant",
                    client.role in INSTITUTION_ROLES,
                    case_errors.WRONG_ROLE,
                    PARTY_ROLE_MESSAGE,
                ),
                (
                    "case_participant",
                    client.case_id == self.case_id,
                    case_errors.PARTICIPANT_NOT_ON_CASE,
                    SAME_CASE_MESSAGE,
                ),
                (
                    "case_participant",
                    not self.is_active or client.is_active,
                    case_errors.PARTICIPANT_NOT_ON_CASE,
                    ACTIVE_PARTICIPANT_MESSAGE,
                ),
                (
                    "case_participant",
                    not self.is_active or not client.is_party_in_person,
                    case_errors.PARTY_IN_PERSON,
                    PARTY_IN_PERSON_MESSAGE,
                ),
                (
                    "case_participant",
                    not client_user_id or client_user_id != advocate.user_id,
                    case_errors.SELF_REPRESENTATION,
                    ADVOCATE_FOR_SELF_MESSAGE,
                ),
                (
                    "case_participant",
                    not self.is_active or not self._acts_for_other_side(client),
                    case_errors.BOTH_SIDES,
                    ADVOCATE_BOTH_SIDES_MESSAGE,
                ),
            ]
        )

    def _acts_for_other_side(self, client):
        """Return whether the advocate actively represents a party opposing ``client`` here."""
        opposing_role = OPPOSING_ROLES.get(client.role)
        return (
            opposing_role is not None
            and Representation.objects.active()
            .filter(
                case_id=self.case_id,
                advocate_id=self.advocate_id,
                case_participant__role=opposing_role,
            )
            .exclude(pk=self.pk)
            .exists()
        )


class ContactType(models.TextChoices):
    """What a ``CaseContact`` row holds."""

    MOBILE_NUMBER = "MOBILE_NUMBER", "Mobile number"
    EMAIL = "EMAIL", "Email"
    ADDRESS = "ADDRESS", "Address"
    # An individual complainant's or POA holder's permanent address, on this
    # case, only when it is not their first address (PRD LIT-8, LIT-15).
    PERMANENT_ADDRESS = "PERMANENT_ADDRESS", "Permanent address"


# Where each contact type keeps its value.
VALUE_CONTACT_TYPES = (ContactType.MOBILE_NUMBER, ContactType.EMAIL)
ADDRESS_CONTACT_TYPES = (ContactType.ADDRESS, ContactType.PERMANENT_ADDRESS)

CONTACT_OWNER_MESSAGE = "Choose a case participant, an institution, or both."
CONTACT_SHAPE_MESSAGE = "An address contact has an address and no value; any other has a value."
CONTACT_SAME_CASE_MESSAGE = "Must belong to the same case."
CONTACT_INSTITUTION_MESSAGE = "Must be the institution of the participant, or of one on the case."
DUPLICATE_CONTACT_MESSAGE = "This contact is already given."
PERMANENT_ADDRESS_OWNER_MESSAGE = (
    "Only an individual complainant or POA holder has a permanent address."
)
# The active contacts of a participant, and of an institution itself.
_CONTACT_OF_PARTICIPANT = Q(is_active=True, case_participant__isnull=False)
_CONTACT_OF_INSTITUTION = Q(is_active=True, case_participant__isnull=True)


class CaseContact(BaseModel, BaseActivatableModel, BaseAuditableModel):
    """One mobile number, email or address of a party, for one case (spec 0020 §4.6).

    Whose it is:

    - ``case_participant`` only: an individual party's.
    - ``case_participant`` and ``institution``: the person acting for that
      institution (its representative).
    - ``institution`` only: the institution's own, in this case. Institutions
      are shared between filings; these rows are not, so each case keeps its
      own.

    ``ordinal`` orders each owner's contacts of one type; 1 is the primary.
    A changed list replaces the active rows, which stay as history. A
    ``PERMANENT_ADDRESS`` row is a participant's only one of its type, and is
    there only while the permanent address differs from their first address.
    """

    case = models.ForeignKey(Case, on_delete=models.CASCADE, related_name="contacts")
    case_participant = models.ForeignKey(
        CaseParticipant,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="contacts",
    )
    institution = models.ForeignKey(
        "parties.Institution",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="case_contacts",
    )
    contact_type = models.CharField(max_length=32, choices=ContactType.choices)
    # A mobile number or an email; NULL for an address. 256 fits any email.
    value = models.CharField(max_length=256, null=True, blank=True)
    # PROTECT: an address a case uses cannot be deleted from under it.
    address = models.ForeignKey(
        "address.Address",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )
    ordinal = models.PositiveSmallIntegerField()

    class Meta(BaseModel.Meta):
        """Meta options."""

        constraints = [
            models.CheckConstraint(
                condition=Q(case_participant__isnull=False) | Q(institution__isnull=False),
                name="cases_case_contact_owner",
                violation_error_message=CONTACT_OWNER_MESSAGE,
            ),
            models.CheckConstraint(
                condition=Q(
                    contact_type__in=ADDRESS_CONTACT_TYPES,
                    address__isnull=False,
                    value__isnull=True,
                )
                | Q(
                    contact_type__in=VALUE_CONTACT_TYPES,
                    address__isnull=True,
                    value__isnull=False,
                ),
                name="cases_case_contact_shape",
                violation_error_message=CONTACT_SHAPE_MESSAGE,
            ),
            # Each owner's active contacts: no value or address twice, and one
            # row per position. Separate by owner, since NULLs never clash.
            models.UniqueConstraint(
                fields=["case_participant", "contact_type", "value"],
                condition=_CONTACT_OF_PARTICIPANT & Q(value__isnull=False),
                name="cases_case_contact_unique_participant_value",
                violation_error_message=DUPLICATE_CONTACT_MESSAGE,
            ),
            models.UniqueConstraint(
                fields=["case_participant", "contact_type", "address"],
                condition=_CONTACT_OF_PARTICIPANT & Q(address__isnull=False),
                name="cases_case_contact_unique_participant_address",
                violation_error_message=DUPLICATE_CONTACT_MESSAGE,
            ),
            models.UniqueConstraint(
                fields=["case", "institution", "contact_type", "value"],
                condition=_CONTACT_OF_INSTITUTION & Q(value__isnull=False),
                name="cases_case_contact_unique_institution_value",
                violation_error_message=DUPLICATE_CONTACT_MESSAGE,
            ),
            models.UniqueConstraint(
                fields=["case", "institution", "contact_type", "address"],
                condition=_CONTACT_OF_INSTITUTION & Q(address__isnull=False),
                name="cases_case_contact_unique_institution_address",
                violation_error_message=DUPLICATE_CONTACT_MESSAGE,
            ),
            models.UniqueConstraint(
                fields=["case_participant", "contact_type", "ordinal"],
                condition=_CONTACT_OF_PARTICIPANT,
                name="cases_case_contact_unique_participant_ordinal",
            ),
            models.UniqueConstraint(
                fields=["case", "institution", "contact_type", "ordinal"],
                condition=_CONTACT_OF_INSTITUTION,
                name="cases_case_contact_unique_institution_ordinal",
            ),
        ]
        indexes = [models.Index(fields=["case", "is_active"])]

    def __str__(self):
        return f"{self.contact_type} #{self.ordinal} for {self.case_id}"

    @property
    def party(self):
        """Return the participant these contacts belong to, or ``None``.

        For an institution's own contact, the case's active participant that
        is that institution.
        """
        if self.case_participant_id:
            return self.case_participant
        return (
            CaseParticipant.objects.active()
            .filter(case_id=self.case_id, institution_id=self.institution_id)
            .first()
        )

    def clean_fields(self, exclude=None):
        """Store a value without surrounding whitespace."""
        if isinstance(self.value, str):
            self.value = self.value.strip() or None
        super().clean_fields(exclude=exclude)

    def clean(self):
        """Apply the rules the database cannot express.

        The owner is on the same case, and an institution is the participant's
        own or one on the case. A person's mobile number is in E.164 form; an
        institution's may be a landline. An accused's address needs a police
        station only to be filed: the completeness check asks for it.
        """
        super().clean()
        errors = {}
        party = self.party if self.case_id else None
        if self.case_participant_id and self.case_participant.case_id != self.case_id:
            errors["case_participant"] = CONTACT_SAME_CASE_MESSAGE
        if self.institution_id and (party is None or party.institution_id != self.institution_id):
            errors["institution"] = CONTACT_INSTITUTION_MESSAGE
        if self.contact_type == ContactType.PERMANENT_ADDRESS and (
            not self.case_participant_id
            or self.institution_id
            or self.case_participant.institution_id
            or self.case_participant.role not in PERMANENT_ADDRESS_ROLES
        ):
            errors["contact_type"] = PERMANENT_ADDRESS_OWNER_MESSAGE
        if self.value and self.contact_type == ContactType.MOBILE_NUMBER:
            validator = (
                phone_number_validator if self.case_participant_id else contact_number_validator
            )
            try:
                validator(self.value)
            except ValidationError as exc:
                errors["value"] = exc.messages
        elif self.value and self.contact_type == ContactType.EMAIL:
            try:
                EmailValidator()(self.value)
            except ValidationError as exc:
                errors["value"] = exc.messages
        if errors:
            raise ValidationError(errors)


class CaseDocument(BaseModel, BaseActivatableModel, BaseAuditableModel):
    """A stored file filed as part of a case (spec 0020 §9).

    Removing a document from the case sets ``is_active = False``; the file
    itself is never deleted through here.

    A document may say whose it is (``case_participant``: an identity proof,
    vakalatnama or POA document) or which evidence item it supports
    (``case_evidence``: a demand notice's proof of dispatch). Both are
    optional; ``PARTY_DOCUMENT_ROLES`` and ``EVIDENCE_DOCUMENT_TYPES`` say which
    types may be linked to what. An evidence item's own scan is linked from the
    evidence (``CaseEvidence.case_document``).
    """

    case = models.ForeignKey(Case, on_delete=models.CASCADE, related_name="documents")
    document = models.ForeignKey(
        "files.File", on_delete=models.PROTECT, related_name="case_documents"
    )
    document_type = models.CharField(max_length=64, choices=DocumentType.choices)
    # SET_NULL: participants and evidence are removed by soft delete; a hard
    # delete (the whole case, or the admin) only drops the link.
    case_participant = models.ForeignKey(
        CaseParticipant,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="documents",
    )
    case_evidence = models.ForeignKey(
        "CaseEvidence",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="documents",
    )
    additional_details = models.JSONField(default=dict, blank=True)

    class Meta(BaseModel.Meta):
        """Meta options."""

        constraints = [
            models.UniqueConstraint(
                fields=["case", "document"], name="cases_case_document_unique_file"
            ),
        ]
        indexes = [models.Index(fields=["case", "document_type", "is_active"])]

    def __str__(self):
        return f"{self.document_type} for {self.case_id}"

    def clean_fields(self, exclude=None):
        """Leave the links to ``clean``, which reports an unknown id with the API's code."""
        super().clean_fields(exclude={*(exclude or ()), *DOCUMENT_LINK_FIELDS})

    def clean(self):
        """Apply the API's rules: an accepted type, links that fit it, details as an object.

        The case's type must accept the document type. A linked participant
        must be on the same case, in a role the document type belongs to; a
        linked evidence item must be on the same case and of a type the
        document supports. While the document is active, both must be too.
        ``additional_details`` is read by key, so it must be a JSON object.
        """
        super().clean()
        if not isinstance(self.additional_details, dict):
            raise ValidationError({"additional_details": "Must be a JSON object."})
        if not (self.case_id and self.document_type):
            return
        allowed = get_config(self.case.case_type).document_types
        if self.document_type not in allowed:
            raise ValidationError(
                {"document_type": f"Not accepted for {self.case.case_type} cases."}
            )
        errors = link_type_errors(
            self.document_type, [f for f in DOCUMENT_LINK_FIELDS if getattr(self, f"{f}_id")]
        )
        if "case_participant" not in errors and self.case_participant_id:
            if problem := self._participant_link_error():
                errors["case_participant"] = problem
        if "case_evidence" not in errors and self.case_evidence_id:
            if problem := self._evidence_link_error():
                errors["case_evidence"] = problem
        if errors:
            raise ValidationError(errors)

    def _participant_link_error(self):
        """Return why ``case_participant`` cannot own this document, or ``None``."""
        participant = CaseParticipant.objects.filter(pk=self.case_participant_id).first()
        if participant is None or participant.case_id != self.case_id:
            return _rule_error(case_errors.PARTICIPANT_NOT_ON_CASE, SAME_CASE_MESSAGE)
        if self.is_active and not participant.is_active:
            return _rule_error(case_errors.PARTICIPANT_NOT_ON_CASE, ACTIVE_PARTICIPANT_MESSAGE)
        roles = PARTY_DOCUMENT_ROLES[self.document_type]
        if participant.role not in roles:
            return _rule_error(case_errors.WRONG_ROLE, _roles_message(roles))
        return None

    def _evidence_link_error(self):
        """Return why ``case_evidence`` cannot be supported by this document, or ``None``."""
        evidence = CaseEvidence.objects.filter(pk=self.case_evidence_id).first()
        if (
            evidence is None
            or evidence.case_id != self.case_id
            or (self.is_active and not evidence.is_active)
        ):
            return _rule_error(
                case_errors.EVIDENCE_NOT_ON_CASE, case_errors.EVIDENCE_NOT_ON_CASE.message
            )
        evidence_types = EVIDENCE_DOCUMENT_TYPES[self.document_type]
        if evidence.evidence_type not in evidence_types:
            labels = " or ".join(EvidenceType(t).label.lower() for t in evidence_types)
            return _rule_error(case_errors.DOCUMENT_TYPE_MISMATCH, f"Must be a {labels}.")
        return None


# A case document's links, by model field name.
DOCUMENT_LINK_FIELDS = ("case_participant", "case_evidence")


def link_type_errors(document_type, links):
    """Return ``{link: error}`` for each of ``links`` that ``document_type`` can never have.

    ``links`` are the link fields that are set. Needs no database, so an
    upload with an impossible link is refused before its file is stored.
    """
    errors = {}
    if "case_participant" in links and document_type not in PARTY_DOCUMENT_ROLES:
        errors["case_participant"] = _rule_error(
            case_errors.DOCUMENT_LINK_NOT_ALLOWED, PARTICIPANT_LINK_MESSAGE
        )
    if "case_evidence" in links and document_type not in EVIDENCE_DOCUMENT_TYPES:
        errors["case_evidence"] = _rule_error(
            case_errors.DOCUMENT_LINK_NOT_ALLOWED, EVIDENCE_LINK_MESSAGE
        )
    return errors


class SigningPackageStatus(models.TextChoices):
    """Lifecycle of the complaint PDF being signed in one signing round."""

    OPEN = "OPEN", "Open"
    COMPLETE = "COMPLETE", "Complete"
    SUPERSEDED = "SUPERSEDED", "Superseded"


class ComplaintSigningPackage(BaseModel):
    """The complaint PDF every signer of one signing round signs.

    Rendered once when the round starts, then never re-rendered: every signer
    signs the same bytes (signing-methods ``SGM-07``). ``signing_file`` is the
    complaint with every uploaded document appended (efiling ``DOC-07``,
    ``SGM-03``); ``current_file`` starts there and becomes each signer's signed
    copy, so all signatures end up on one file. ``placeholders`` are the
    signature boxes the complaint drew, by ``case_participant_id``. A return
    to draft supersedes the package; the next ``submit-for-signing`` starts a
    new round with a new one.
    """

    case = models.ForeignKey(Case, on_delete=models.CASCADE, related_name="signing_packages")
    signing_round = models.PositiveIntegerField()
    status = models.CharField(
        max_length=16, choices=SigningPackageStatus.choices, default=SigningPackageStatus.OPEN
    )
    complaint_file = models.ForeignKey(
        "files.File", on_delete=models.SET_NULL, null=True, related_name="+"
    )
    signing_file = models.ForeignKey(
        "files.File", on_delete=models.SET_NULL, null=True, related_name="+"
    )
    current_file = models.ForeignKey(
        "files.File", on_delete=models.SET_NULL, null=True, related_name="+"
    )
    page_count = models.PositiveIntegerField(default=0)
    affidavit_page = models.PositiveIntegerField(default=0)
    signatories = models.JSONField(default=list, blank=True)
    # The state's advocate signing policy when the round began (spec 0044
    # #4.4), frozen with the slots: ``{advocate_signs, coverage, block}``.
    # Empty for a package built before advocates signed.
    signing_policy = models.JSONField(default=dict, blank=True)
    placeholders = models.JSONField(default=dict, blank=True)
    document_ids = models.JSONField(default=list, blank=True)
    # A physically signed copy (``SigningOption.PHYSICAL``): the scan the filer
    # uploaded becomes ``current_file``; why digital signing was not used and
    # when it was uploaded are shown at scrutiny (efiling SIG-10, SCR-15).
    physical_reason = models.CharField(
        max_length=32, choices=PhysicalSignReason.choices, blank=True, default=""
    )
    physical_reason_note = models.CharField(max_length=500, blank=True, default="")
    physical_uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    physical_uploaded_at = models.DateTimeField(null=True, blank=True)
    # The signatories (``case_participant_id``) who confirmed the upload by
    # phone OTP. Reset on every new upload: each confirms the copy they signed.
    physical_confirmed = models.JSONField(default=list, blank=True)

    class Meta(BaseModel.Meta):
        """Meta options."""

        constraints = [
            models.UniqueConstraint(
                fields=["case", "signing_round"], name="cases_signing_package_unique_round"
            ),
            models.UniqueConstraint(
                fields=["case"],
                condition=Q(status=SigningPackageStatus.OPEN),
                name="cases_signing_package_single_open",
            ),
        ]

    def __str__(self):
        return f"Signing round {self.signing_round} of {self.case_id} ({self.status})"


class ChequeBounceCase(BaseModel, BaseAuditableModel):
    """Cheque bounce details, one row per case (spec 0020 §10).

    The case id is the primary key, which enforces the 1:1 relationship.
    Each JSON column holds one section of the filing form; the editable ones
    are listed in ``case_types.CASE_TYPES``.
    """

    # Replaces BaseModel's own UUID key.
    id = None
    case = models.OneToOneField(
        Case,
        primary_key=True,
        on_delete=models.CASCADE,
        related_name="cheque_bounce",
        db_column="id",
    )
    jurisdiction_limitation = models.JSONField(default=dict, blank=True)
    adr_other_prayer = models.JSONField(default=dict, blank=True)
    additional_details = models.JSONField(default=dict, blank=True)

    def __str__(self):
        return f"Cheque bounce details for {self.case_id}"

    def clean(self):
        """Check each section is well-formed, as the API does.

        A section may be partly filled in, or left empty (``{}``) as the row is
        created with the case; the completeness check reports what is missing.
        """
        super().clean()
        if not self.case_id:
            return
        config = get_config(self.case.case_type)
        errors = {
            section: [str(problem) for problem in problems]
            for section in config.sections
            if getattr(self, section)
            and (
                problems := section_errors(config, section, getattr(self, section), complete=False)
            )
        }
        if errors:
            raise ValidationError(errors)


class CaseEvidence(BaseModel, BaseActivatableModel, BaseAuditableModel):
    """A piece of evidence with type-specific details (spec 0020 §11).

    ``ordinal`` numbers the active evidence of one type within a case:
    cheque #1, cheque #2.
    """

    case = models.ForeignKey(Case, on_delete=models.CASCADE, related_name="evidence")
    case_document = models.ForeignKey(
        CaseDocument,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="evidence",
    )
    evidence_type = models.CharField(max_length=64, choices=EvidenceType.choices)
    ordinal = models.PositiveSmallIntegerField()
    evidence_info = models.JSONField(default=dict, blank=True)
    additional_details = models.JSONField(default=dict, blank=True)

    class Meta(BaseModel.Meta):
        """Meta options."""

        constraints = [
            models.UniqueConstraint(
                fields=["case", "evidence_type", "ordinal"],
                condition=Q(is_active=True),
                name="cases_case_evidence_unique_active_ordinal",
            ),
            # Each item has a scan of its own: two active items never share one.
            models.UniqueConstraint(
                fields=["case_document"],
                condition=Q(is_active=True, case_document__isnull=False),
                name="cases_case_evidence_unique_active_scan",
                violation_error_message=case_errors.SCAN_ALREADY_LINKED.message,
                violation_error_code=case_errors.SCAN_ALREADY_LINKED.code,
            ),
        ]
        indexes = [models.Index(fields=["case", "evidence_type", "is_active"])]

    def __str__(self):
        return f"{self.evidence_type} #{self.ordinal} for {self.case_id}"

    def clean_fields(self, exclude=None):
        """Leave ``case_document`` to ``clean``, which reports an unknown id with the API's code."""
        super().clean_fields(exclude={*(exclude or ()), "case_document"})

    def clean(self):
        """Apply the API's rules; the API saves evidence through this too.

        The case's type must accept the evidence type, ``evidence_info`` must
        match its schema, and a linked document must be an active document of
        the same case, of the type this evidence's scan is (a cheque's must be
        a bounced cheque), and not the scan of another active item.
        """
        super().clean()
        if not self.case_id:
            return
        errors = {}
        config = get_config(self.case.case_type)
        if self.evidence_type not in config.evidence_schemas:
            errors["evidence_type"] = f"Not accepted for {self.case.case_type} cases."
        elif problems := evidence_errors(
            config, self.evidence_type, self.evidence_info, complete=False
        ):
            errors["evidence_info"] = [str(problem) for problem in problems]
        if self.case_document_id and (problem := self._document_link_error()):
            errors["case_document"] = problem
        if errors:
            raise ValidationError(errors)

    def _document_link_error(self):
        """Return why ``case_document`` cannot be this evidence's scan, or ``None``."""
        document = CaseDocument.objects.filter(pk=self.case_document_id).first()
        if document is None or document.case_id != self.case_id or not document.is_active:
            return _rule_error(
                case_errors.DOCUMENT_NOT_ON_CASE, case_errors.DOCUMENT_NOT_ON_CASE.message
            )
        scan_type = EVIDENCE_SCAN_TYPES.get(self.evidence_type)
        if scan_type and document.document_type != scan_type:
            return _rule_error(case_errors.DOCUMENT_TYPE_MISMATCH, scan_type_message(scan_type))
        if (
            self.is_active
            and CaseEvidence.objects.active()
            .filter(case_document_id=self.case_document_id)
            .exclude(pk=self.pk)
            .exists()
        ):
            return _rule_error(
                case_errors.SCAN_ALREADY_LINKED, case_errors.SCAN_ALREADY_LINKED.message
            )
        return None


class UpfrontProcessType(models.TextChoices):
    """The process types a filer may pay for at filing (payment-logic.md §2, §3).

    Which of them a state offers, and their rounds, come from its fee rule;
    a state that offers none has no upfront process payment step (``PMT-06``).
    """

    SUMMONS = "SUMMONS", "Summons"
    WARRANT = "WARRANT", "Warrant"
    NOTICE = "NOTICE", "Notice"
    PROCLAMATION = "PROCLAMATION", "Proclamation"
    ATTACHMENT = "ATTACHMENT", "Attachment"
    CUSTOM = "CUSTOM", "Custom process"


class UpfrontProcessChoice(BaseModel, BaseAuditableModel):
    """How many rounds of one process the filer prepays for one accused (efiling §19.2).

    Chosen per accused, independently (``PAY-10``), at the addresses selected
    for it (``PAY-12``); every address is one the accused has on the case. A
    process type with no row is billed at the state's default when the bill is
    drawn (``PAY-11``), so a default that depends on the case, such as Kerala's
    notice on delay condonation, follows the case until the filer chooses.
    Saved only while the case is a draft or in correction, like the rest of
    the filing.
    """

    case = models.ForeignKey(Case, on_delete=models.CASCADE, related_name="upfront_processes")
    case_participant = models.ForeignKey(
        CaseParticipant, on_delete=models.CASCADE, related_name="upfront_processes"
    )
    process_type = models.CharField(max_length=32, choices=UpfrontProcessType.choices)
    rounds = models.PositiveSmallIntegerField()
    # Ids of the accused's ``Address`` rows the process goes to, in order.
    address_ids = models.JSONField(default=list, blank=True)

    class Meta(BaseModel.Meta):
        """Meta options."""

        constraints = [
            models.UniqueConstraint(
                fields=["case_participant", "process_type"],
                name="cases_upfront_process_unique_type",
            ),
        ]

    def __str__(self):
        return f"{self.process_type} x{self.rounds} for {self.case_participant_id}"


class FilingDemandStatus(models.TextChoices):
    """Where one filing bill stands, as the case sees it."""

    # Raised and not yet fully paid; the case waits in PENDING_PAYMENT.
    OPEN = "OPEN", "Open"
    # Fully paid; the case has moved on to scrutiny.
    PAID = "PAID", "Paid"
    # Cancelled unpaid: the draft was deleted, or the bill was raised again.
    CANCELLED = "CANCELLED", "Cancelled"


class FilingDemand(BaseModel, BaseAuditableModel):
    """One filing bill the case raised with ``apps.payments`` (efiling §19, ``LIFE-12``).

    The first is raised when the last signer signs; each later one after a
    correction, for the increase only. ``demand_id`` is how the case knows a
    paid demand is its own (spec 0017 #14): a plain id, as payments owns the
    demand. ``lines`` is the bill as it was drawn, kept for the record.
    """

    case = models.ForeignKey(Case, on_delete=models.CASCADE, related_name="filing_demands")
    demand_id = models.UUIDField(unique=True)
    signing_round = models.PositiveIntegerField()
    total_amount = models.DecimalField(max_digits=18, decimal_places=2)
    status = models.CharField(
        max_length=16, choices=FilingDemandStatus.choices, default=FilingDemandStatus.OPEN
    )
    lines = models.JSONField(default=list, blank=True)

    class Meta(BaseModel.Meta):
        """Meta options."""

        constraints = [
            # One bill open at a time: the case waits on it alone.
            models.UniqueConstraint(
                fields=["case"],
                condition=Q(status=FilingDemandStatus.OPEN),
                name="cases_filing_demand_single_open",
            ),
        ]

    def __str__(self):
        return f"Filing demand {self.demand_id} for {self.case_id} ({self.status})"
