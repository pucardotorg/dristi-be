"""Case filing serializers (spec 0021)."""

from collections.abc import Mapping

from django.core.exceptions import ValidationError as DjangoValidationError
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers
from rest_framework.utils import html

from apps.address.models import EMPTY_ADDRESS_MESSAGE, Address
from apps.api import errors as api_errors
from apps.files import documents
from apps.organizations.models import Organization
from apps.parties.models import (
    MAX_AGE,
    Gender,
    Institution,
    Person,
    contact_number_validator,
    phone_number_validator,
)

from . import errors
from .models import (
    COMPLAINANT_ONLY_MESSAGE,
    CONTACT_UNKNOWN_MESSAGE,
    DESIGNATION_NOT_ALLOWED_MESSAGE,
    FILING_WITNESS_SIDES,
    INSTITUTION_CONTACT_UNKNOWN_MESSAGE,
    INSTITUTION_CONTACTS_MESSAGE,
    INSTITUTION_ROLES,
    PERMANENT_ADDRESS_MESSAGE,
    PERSON_CONTACT_UNKNOWN_MESSAGE,
    POA_GIVEN_MESSAGE,
    Case,
    CaseDocument,
    CaseEvidence,
    CaseParticipant,
    ComplaintSigningPackage,
    ContactType,
    LitigantType,
    ParticipantRole,
    PhysicalSignReason,
    PoaMandate,
    Representation,
    SignConfirmSms,
    SigningOption,
    UpfrontProcessType,
    Witness,
    WitnessSide,
)
from .services.case_types import CaseType, DocumentType, EvidenceType
from .services.contacts import contacts_of, first
from .services.signing import (
    PARTICIPANT,
    SLOT_KINDS,
    package_round,
    policy_of,
    recorded_signed,
    signer_ids,
)
from .services.signing_rules import BLOCKS, COVERAGES


class BlankAsNotGivenMixin:
    """Reads ``""`` for an optional field as not given, as DRF reads an empty form input.

    A form sends an input left empty as ``""``, and a filing is saved partly
    filled in (spec 0021 §6.4). A text field that takes blank text keeps it;
    any other field reads it as ``null`` when it takes one (so on PATCH it
    clears the field), else, when optional, as left out, instead of refusing
    it. A required field that takes no ``null`` still reports it. A choice is
    never stored blank: one a model allows blank (``gender``) is read as
    ``null`` too. Multipart bodies get the rest from DRF (``Field.get_value``).
    """

    def to_internal_value(self, data):
        """Rewrite each ``""`` a field cannot take before the fields read ``data``."""
        if isinstance(data, Mapping) and not html.is_html_input(data):
            blank = {
                name: field
                for name, field in self.fields.items()
                if data.get(name) == "" and not field.read_only and _blank_is_not_given(field)
            }
            if blank:
                data = {
                    key: None if key in blank else value
                    for key, value in data.items()
                    if key not in blank or blank[key].allow_null
                }
        return super().to_internal_value(data)


def _blank_is_not_given(field):
    """Return whether ``field`` reads ``""`` as not given (``BlankAsNotGivenMixin``)."""
    if isinstance(field, serializers.ChoiceField) and field.allow_null:
        return True
    if getattr(field, "allow_blank", False):
        return False
    return field.allow_null or not field.required


class RejectUnknownFieldsMixin:
    """Refuses fields the serializer does not declare, so they are not silently ignored.

    Checked before the serializer's own ``validate``; ``unknown_field_message``
    is the error each unknown field gets.
    """

    unknown_field_message = "This field is not accepted."

    def validate(self, attrs):
        """Refuse every field not declared on the serializer."""
        unknown = sorted(set(self.initial_data) - set(self.fields))
        if unknown:
            raise errors.FIELD_NOT_ACCEPTED.validation_error(
                {field: [self.unknown_field_message] for field in unknown}
            )
        return super().validate(attrs)


class PartialUpdateSerializer(
    BlankAsNotGivenMixin, RejectUnknownFieldsMixin, serializers.Serializer
):
    """Base body of a PATCH: any declared field, at least one, and nothing else.

    A field left out is kept. The views take JSON only, so a field left out is
    never read as an empty form value.
    """

    unknown_field_message = "This field cannot be changed."

    def validate(self, attrs):
        """Require at least one change."""
        attrs = super().validate(attrs)
        if not attrs:
            raise api_errors.REQUIRED.validation_error("Send at least one field to change.")
        return attrs


def _require_each_once(ids):
    """Refuse a list of participant ids that names a party more than once."""
    if len(set(ids)) != len(ids):
        raise errors.DUPLICATE_PARTICIPANT.validation_error()
    return ids


@extend_schema_field(OpenApiTypes.BINARY)
class UploadField(serializers.FileField):
    """A file upload.

    drf-spectacular documents a plain ``FileField`` as a URL string, so
    Swagger would show a text box; ``binary`` gives it a file picker.
    """


class DraftSessionSerializer(BlankAsNotGivenMixin, serializers.Serializer):
    """A draft session.

    The request takes ``case_type`` and, optionally, the ``court_id`` of the
    court (an Organization) to file in; the response adds the rest.
    """

    draft_session_id = serializers.UUIDField(read_only=True)
    case_type = serializers.ChoiceField(choices=CaseType.choices)
    court_id = serializers.UUIDField(required=False, allow_null=True)
    created_at = serializers.DateTimeField(read_only=True)

    def validate_court_id(self, court_id):
        """Accept only an existing, active organization."""
        if court_id is not None and not Organization.objects.active().filter(pk=court_id).exists():
            raise api_errors.DOES_NOT_EXIST.validation_error("No active court with this id.")
        return court_id


class CaseSerializer(serializers.ModelSerializer):
    """Case metadata, for listings and the join-by-number lookup."""

    case_id = serializers.UUIDField(source="id", read_only=True)

    class Meta:
        """Meta options."""

        model = Case
        fields = [
            "case_id",
            "case_type",
            "filing_number",
            "case_number",
            "cnr_number",
            "status",
            "signing_option",
            "court_id",
            "filed_at",
            "registered_at",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class CaseListItemSerializer(CaseSerializer):
    """A case in GET /cases: its metadata, plus what the Drafts list shows.

    Reads the annotations ``services.with_list_fields`` adds.
    ``party_title`` is "first complainant vs first accused", by their party
    names on the case (an institution's name when there is one), and ``null``
    until both have been added.
    ``cause_of_action_date`` is ``null`` until the details section holding it
    is saved.

    The rest is the caller's view of the case, from ``rows`` in the context
    (``services.listing.list_rows``, see ``ListRow``): ``my_role``,
    ``filing_side``, ``signatures_done``, ``signatures_total``,
    ``my_signature_owed`` and ``amount_due``.
    """

    party_title = serializers.SerializerMethodField()
    cause_of_action_date = serializers.DateField(read_only=True, allow_null=True)
    my_role = serializers.SerializerMethodField()
    filing_side = serializers.SerializerMethodField()
    signatures_done = serializers.SerializerMethodField()
    signatures_total = serializers.SerializerMethodField()
    my_signature_owed = serializers.SerializerMethodField()
    amount_due = serializers.SerializerMethodField()

    class Meta(CaseSerializer.Meta):
        """Meta options."""

        fields = [
            *CaseSerializer.Meta.fields,
            "party_title",
            "cause_of_action_date",
            "my_role",
            "filing_side",
            "signatures_done",
            "signatures_total",
            "my_signature_owed",
            "amount_due",
        ]
        read_only_fields = fields

    def get_party_title(self, case) -> str | None:
        """First complainant vs first accused; null while either side has no one."""
        if case.first_complainant_name and case.first_accused_name:
            return f"{case.first_complainant_name} vs {case.first_accused_name}"
        return None

    def _row(self, case):
        return self.context.get("rows", {}).get(case.pk)

    @extend_schema_field(
        serializers.ChoiceField(
            choices=["FILER", "ADVOCATE", "POA_HOLDER", "COMPLAINANT"], allow_null=True
        )
    )
    def get_my_role(self, case):
        """The caller's part on the case: the first of filer, advocate, PoA holder, complainant."""
        row = self._row(case)
        return row.my_role if row else None

    def get_filing_side(self, case) -> bool:
        """Whether the caller may change the filing and move it on; false when they only read it."""
        row = self._row(case)
        return bool(row and row.filing_side)

    def get_signatures_done(self, case) -> int | None:
        """Signatures made so far this round; null while the case is a draft."""
        row = self._row(case)
        return row.signatures_done if row else None

    def get_signatures_total(self, case) -> int | None:
        """Signatures the round needs; null while the case is a draft."""
        row = self._row(case)
        return row.signatures_total if row else None

    def get_my_signature_owed(self, case) -> bool:
        """Whether the case is waiting for the caller's own signature."""
        row = self._row(case)
        return bool(row and row.my_signature_owed)

    @extend_schema_field(serializers.DecimalField(max_digits=18, decimal_places=2, allow_null=True))
    def get_amount_due(self, case):
        """Still to pay on the filing bill while pending payment; null otherwise."""
        row = self._row(case)
        if row is None or row.amount_due is None:
            return None
        return f"{row.amount_due:.2f}"


class CaseDocumentUploadSerializer(serializers.Serializer):
    """Multipart body of POST /cases/{id}/case-documents.

    ``document_type`` must be a known type here; whether the case's type
    accepts it is checked by the service.
    """

    file = UploadField()
    document_type = serializers.ChoiceField(choices=DocumentType.choices)
    # Whose document it is, or which evidence item it supports; checked against
    # the document type when saving.
    case_participant_id = serializers.UUIDField(required=False)
    case_evidence_id = serializers.UUIDField(required=False)
    # Kept in the document's additional_details. allow_null, so a multipart
    # form that leaves it out sends nothing rather than False.
    is_digital = serializers.BooleanField(required=False, allow_null=True)
    # Blank means none, as on PATCH.
    display_name = serializers.CharField(max_length=255, required=False, allow_blank=True)

    def validate_file(self, upload):
        """Accept a real PDF, JPEG, PNG, WebP or HEIC file within the size limit.

        Uses the project's shared check: the declared type and the file name
        are hints, the content's leading bytes decide, so a renamed or
        mislabelled file is refused. WebP and HEIC are what phone cameras
        save, so case documents take them; other uploads do not.
        """
        error = documents.document_error(upload, documents.CASE_DOCUMENT_FORMATS)
        if error:
            raise serializers.ValidationError(error)
        return upload


class CaseDocumentUpdateSerializer(PartialUpdateSerializer):
    """Body of PATCH /cases/{case_id}/case-documents/{id} (spec 0021 §3.3).

    The file and the document type cannot change. ``null`` removes a link or a
    detail.
    """

    case_participant_id = serializers.UUIDField(required=False, allow_null=True)
    case_evidence_id = serializers.UUIDField(required=False, allow_null=True)
    is_digital = serializers.BooleanField(required=False, allow_null=True)
    display_name = serializers.CharField(
        max_length=255, required=False, allow_null=True, allow_blank=True
    )


class CaseDocumentReplaceSerializer(serializers.Serializer):
    """Multipart body of POST /cases/{case_id}/case-documents/{id}/replace; the new file keeps the old one's type."""

    file = UploadField()

    validate_file = CaseDocumentUploadSerializer.validate_file


class CaseDocumentSerializer(serializers.ModelSerializer):
    """A case document with its file's metadata and links."""

    case_document_id = serializers.UUIDField(source="id", read_only=True)
    file_name = serializers.CharField(source="document.file_name", read_only=True)
    file_size = serializers.IntegerField(source="document.file_size", read_only=True)
    is_digital = serializers.SerializerMethodField()
    display_name = serializers.SerializerMethodField()

    @extend_schema_field(serializers.BooleanField(allow_null=True))
    def get_is_digital(self, document):
        """Return whether the uploader said the file was born digital, or ``None``."""
        return document.additional_details.get("is_digital")

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_display_name(self, document):
        """Return the name the uploader gave the document, or ``None``."""
        return document.additional_details.get("display_name")

    class Meta:
        """Meta options."""

        model = CaseDocument
        fields = [
            "case_id",
            "case_document_id",
            "document_id",
            "document_type",
            "case_participant_id",
            "case_evidence_id",
            "file_name",
            "file_size",
            "is_digital",
            "display_name",
            "created_at",
        ]
        read_only_fields = fields


class EvidenceCreateSerializer(BlankAsNotGivenMixin, serializers.Serializer):
    """Body of POST /cases/{id}/evidence.

    ``evidence_info`` is checked against the case type's schema by the service.
    """

    evidence_type = serializers.ChoiceField(choices=EvidenceType.choices)
    case_document_id = serializers.UUIDField(required=False, allow_null=True)
    evidence_info = serializers.DictField()


class EvidenceUpdateSerializer(PartialUpdateSerializer):
    """Body of PATCH /cases/{case_id}/case-evidence/{id}: either field, or both.

    ``case_document_id`` links an uploaded document to the evidence, or unlinks
    it when ``null``; leaving it out keeps the current link. The evidence type
    cannot change.
    """

    evidence_info = serializers.DictField(required=False)
    case_document_id = serializers.UUIDField(required=False, allow_null=True)


class CaseEvidenceSerializer(serializers.ModelSerializer):
    """A piece of evidence."""

    case_evidence_id = serializers.UUIDField(source="id", read_only=True)

    class Meta:
        """Meta options."""

        model = CaseEvidence
        fields = [
            "case_evidence_id",
            "case_id",
            "case_document_id",
            "evidence_type",
            "ordinal",
            "evidence_info",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class CodeLabelSerializer(serializers.Serializer):
    """A code with its display label."""

    code = serializers.CharField()
    label = serializers.CharField()


class SectionDescriptionSerializer(serializers.Serializer):
    """A details section and the JSON Schema its data is validated against."""

    code = serializers.CharField()
    schema = serializers.DictField()


class EvidenceTypeDescriptionSerializer(CodeLabelSerializer):
    """An evidence type and the JSON Schema its ``evidence_info`` is validated against."""

    schema = serializers.DictField()


class CaseTypeDescriptionSerializer(serializers.Serializer):
    """What one case type accepts, for clients to build their forms from."""

    case_type = serializers.CharField()
    label = serializers.CharField()
    sections = SectionDescriptionSerializer(many=True)
    document_types = CodeLabelSerializer(many=True)
    # Codes that must each be uploaded before the case can be submitted.
    required_document_types = serializers.ListField(child=serializers.CharField())
    # Codes that must each have at least one active evidence item.
    required_evidence_types = serializers.ListField(child=serializers.CharField())
    evidence_types = EvidenceTypeDescriptionSerializer(many=True)


class CaseAffidavitSerializer(serializers.Serializer):
    """Body and response of PUT /cases/{id}/affidavit: the case's affidavit.

    Rich-text editor output, stored as sent; it replaces what was stored.
    It may be empty while the case is being drafted: the completeness check
    asks for an affidavit with text in it.
    """

    case_id = serializers.UUIDField(read_only=True)
    affidavit = serializers.CharField(allow_blank=True, allow_null=True)


class CaseAffidavitReadSerializer(serializers.Serializer):
    """Response of GET /cases/{id}/affidavit: ``null`` until it is first saved."""

    case_id = serializers.UUIDField()
    affidavit = serializers.CharField(allow_null=True)


class DetailsSectionSerializer(serializers.Serializer):
    """Response of GET and PUT /cases/{id}/details/{section}: the section as saved."""

    case_id = serializers.UUIDField()
    section = serializers.CharField()
    data = serializers.DictField()


# Parties (spec 0021 §4)


class AddressInputSerializer(serializers.Serializer):
    """An address in a party write.

    Only the shape is checked here; the address service normalizes the values
    and applies the address rules (pincode format and so on) when saving.
    Every field may be left out or blank while the case is drafted, but not
    all of them: the completeness check asks for the rest, and for a police
    station on an accused's or a witness's address.
    """

    line1 = serializers.CharField(max_length=255, required=False, allow_blank=True)
    city = serializers.CharField(max_length=100, required=False, allow_blank=True)
    pincode = serializers.CharField(max_length=16, required=False, allow_blank=True)
    district = serializers.CharField(max_length=100, required=False, allow_blank=True)
    state = serializers.CharField(max_length=100, required=False, allow_blank=True)
    police_station = serializers.CharField(max_length=255, required=False, allow_blank=True)

    def validate(self, attrs):
        """Refuse an address with nothing in it."""
        if not any(attrs.values()):
            raise api_errors.REQUIRED.validation_error(EMPTY_ADDRESS_MESSAGE)
        return attrs


class PersonInputSerializer(BlankAsNotGivenMixin, serializers.ModelSerializer):
    """A person named in a party write. The model's rules apply again when saving.

    Their mobile numbers and emails are the party's ``mobile_numbers`` and
    ``email_addresses``; a new person row keeps the first of each.
    """

    class Meta:
        """Meta options."""

        model = Person
        fields = [
            "name",
            "date_of_birth",
            "age",
            "gender",
            "relation",
            "relative_name",
            "disability_status",
        ]


class ContactListsSerializer(BlankAsNotGivenMixin, serializers.Serializer):
    """Mobile numbers, emails and addresses, each a list in order; the first is the primary.

    Stored as ``CaseContact`` rows (spec 0020 §4.6). A list left out is not
    changed; on PATCH, a list sent replaces the whole list. A person's mobile
    number is in E.164 form; an institution's may be a landline
    (``mobile_number_validator``). Nothing may be given twice in one list. A
    blank number or email is an input left empty, not given (spec 0021 §6.4):
    it is left out of the list, and errors keep the positions as sent.
    """

    mobile_number_validator = phone_number_validator

    mobile_numbers = serializers.ListField(
        child=serializers.CharField(max_length=20, allow_blank=True), required=False
    )
    email_addresses = serializers.ListField(
        child=serializers.EmailField(max_length=256, allow_blank=True), required=False
    )
    addresses = serializers.ListField(child=AddressInputSerializer(), required=False)

    def validate_mobile_numbers(self, values):
        """Check each number's form, and that none is repeated; leave out blanks."""
        problems = {}
        for index, value in enumerate(values):
            if not value:
                continue
            try:
                self.mobile_number_validator(value)
            except DjangoValidationError as exc:
                problems[index] = exc.messages
        if problems:
            raise serializers.ValidationError(problems)
        return _require_unique(values)

    def validate_email_addresses(self, values):
        """Refuse an email given twice, in any case; leave out blanks."""
        return _require_unique(values, key=str.lower)


def _require_unique(values, key=None):
    """Return ``values`` without blanks; refuse the same value twice, at each repeat's position."""
    seen = set()
    problems = {}
    for index, value in enumerate(values):
        if not value:
            continue
        compared = key(value) if key else value
        if compared in seen:
            problems[index] = [errors.coded(errors.DUPLICATE_CONTACT)]
        seen.add(compared)
    if problems:
        raise serializers.ValidationError(problems)
    return [value for value in values if value]


class InstitutionContactsSerializer(ContactListsSerializer):
    """An institution's own contacts on one case, changed without re-linking it.

    Its mobile numbers may be landlines. ``contact_details_unknown_declared``
    is the filer's declaration that they know no mobile number or email of an
    accused institution (PRD ACC-6/7).
    """

    mobile_number_validator = contact_number_validator

    contact_details_unknown_declared = serializers.BooleanField(required=False)


class InstitutionInputSerializer(ContactListsSerializer, serializers.ModelSerializer):
    """An institution named in a party write, with its contacts for this case.

    PAN and CIN are not checked for uniqueness: an existing institution with
    either is reused rather than refused (spec 0020 §3.4). Their format is
    checked by the model, after spaces are removed and letters uppercased.
    The declaration cannot come with either (``parties.models.pan_cin_errors``).
    All three may be left out while drafting: the completeness check asks a
    complainant institution for one of them. Its mobile numbers may be
    landlines. ``contact_details_unknown_declared`` is not on the institution
    row: it is the case's declaration that the filer knows no mobile number or
    email of an accused institution (PRD ACC-6/7).
    """

    mobile_number_validator = contact_number_validator

    pan = serializers.CharField(required=False, allow_null=True, allow_blank=True)
    cin = serializers.CharField(required=False, allow_null=True, allow_blank=True)
    contact_details_unknown_declared = serializers.BooleanField(required=False)

    class Meta:
        """Meta options."""

        model = Institution
        fields = [
            "entity_type",
            "entity_name",
            "pan",
            "cin",
            "pan_cin_skip_declared",
            "mobile_numbers",
            "email_addresses",
            "addresses",
            "contact_details_unknown_declared",
        ]


CONTACT_LIST_FIELDS = ("mobile_numbers", "email_addresses", "addresses")
REPRESENTATIVE_MESSAGE = "Send the person summoned for the institution."


def _has_mobile_or_email(lists):
    """Return whether the contact lists sent hold a mobile number or an email."""
    return bool(lists.get("mobile_numbers") or lists.get("email_addresses"))


class PartySerializer(ContactListsSerializer):
    """Base body of a party write.

    The individual is ``person`` (someone the filer names) or ``"self": true``
    (the filer). ``self`` is returned as ``is_self``. ``mobile_numbers``,
    ``email_addresses`` and ``addresses`` are the individual's. Every detail
    may be left out while the case is drafted; the completeness check reports
    what is missing (a name, an address).
    """

    person = PersonInputSerializer(required=False)
    additional_details = serializers.DictField(default=dict)

    def get_fields(self):
        """Add ``self``, which cannot be declared as a class attribute."""
        fields = super().get_fields()
        fields["self"] = serializers.BooleanField(default=False)
        return fields

    def validate(self, attrs):
        """Return ``self`` as ``is_self``."""
        attrs = super().validate(attrs)
        attrs["is_self"] = attrs.pop("self")
        return attrs


class ParticipantCreateSerializer(PartySerializer):
    """Body of POST /cases/{id}/complainants and /accused (spec 0021 §4.1, §4.2).

    Either individual may be left out when ``institution`` is given. Addresses
    may be left out while drafting: the completeness check asks for an
    individual's own, or an institution's own (the person acting for it needs
    theirs too). ``institution_id`` adds another representative to an
    institution already accused on the case, which keeps its details and
    contacts; it needs the ``person``. The role being added is passed in the
    context as ``role``.
    """

    institution = InstitutionInputSerializer(required=False)
    # Accused only: an institution already accused on this case.
    institution_id = serializers.UUIDField(required=False)
    designation = serializers.CharField(max_length=128, required=False, allow_null=True)
    # An individual complainant's, when it differs from their first address.
    permanent_address = AddressInputSerializer(required=False)
    is_party_in_person = serializers.BooleanField(default=False)
    # An individual complainant's answer to "has a power of attorney been
    # given?" (PRD LIT-10); ``null`` or left out is not answered.
    poa_given = serializers.BooleanField(required=False, allow_null=True)
    # Accused only; yes when left out.
    resides_within_jurisdiction = serializers.BooleanField(required=False)
    # An accused person only: the filer does not know their own phone number or
    # email. An institution's is declared inside ``institution``.
    contact_details_unknown_declared = serializers.BooleanField(required=False)
    # Complainants only; rich-text editor output.
    party_in_person_affidavit = serializers.CharField(
        required=False, allow_null=True, allow_blank=True
    )

    def validate(self, attrs):
        """Check the fields that only make sense together, for the role being added."""
        attrs = super().validate(attrs)
        role = self.context["role"]
        has_individual = attrs["is_self"] or "person" in attrs
        joins = "institution_id" in attrs
        has_institution = "institution" in attrs or joins
        problems = {}
        if attrs["is_self"] and "person" in attrs:
            problems["self"] = [errors.coded(errors.PERSON_AND_SELF)]
        elif attrs["is_self"] and role == ParticipantRole.ACCUSED:
            problems["self"] = [errors.coded(errors.SELF_AS_ACCUSED)]
        elif joins and not has_individual:
            problems["person"] = [errors.coded(api_errors.REQUIRED, REPRESENTATIVE_MESSAGE)]
        elif not has_individual and not has_institution:
            problems["person"] = [
                errors.coded(api_errors.REQUIRED, "Send person, self or institution.")
            ]
        if "institution" in attrs and role not in INSTITUTION_ROLES:
            problems["institution"] = [errors.coded(errors.INSTITUTION_NOT_ALLOWED)]
        if joins and role != ParticipantRole.ACCUSED:
            problems["institution_id"] = [
                errors.coded(errors.FIELD_NOT_APPLICABLE, "Only for an accused.")
            ]
        elif joins and "institution" in attrs:
            problems["institution_id"] = [
                errors.coded(api_errors.INVALID, "Send institution or institution_id, not both.")
            ]
        if attrs.get("designation") and not (has_individual and has_institution):
            problems["designation"] = [
                errors.coded(errors.FIELD_NOT_APPLICABLE, DESIGNATION_NOT_ALLOWED_MESSAGE)
            ]
        if "permanent_address" in attrs and (
            role != ParticipantRole.COMPLAINANT or has_institution or not has_individual
        ):
            problems["permanent_address"] = [
                errors.coded(errors.FIELD_NOT_APPLICABLE, PERMANENT_ADDRESS_MESSAGE)
            ]
        if attrs.get("poa_given") is not None and (
            role != ParticipantRole.COMPLAINANT or has_institution
        ):
            problems["poa_given"] = [errors.coded(errors.FIELD_NOT_APPLICABLE, POA_GIVEN_MESSAGE)]
        for field in ("resides_within_jurisdiction", "contact_details_unknown_declared"):
            if field in attrs and role != ParticipantRole.ACCUSED:
                problems[field] = [
                    errors.coded(errors.FIELD_NOT_APPLICABLE, "Only for an accused.")
                ]
        institution = attrs.get("institution")
        if institution is not None and not has_individual:
            for field in CONTACT_LIST_FIELDS:
                if attrs.get(field):
                    problems[field] = [
                        errors.coded(errors.FIELD_NOT_APPLICABLE, INSTITUTION_CONTACTS_MESSAGE)
                    ]
        # The person's own declaration, against their own contacts; an
        # institution's is declared under ``institution``, against its own.
        if "contact_details_unknown_declared" not in problems and attrs.get(
            "contact_details_unknown_declared"
        ):
            if not has_individual:
                problems["contact_details_unknown_declared"] = [
                    errors.coded(errors.FIELD_NOT_APPLICABLE, PERSON_CONTACT_UNKNOWN_MESSAGE)
                ]
            elif _has_mobile_or_email(attrs):
                problems["contact_details_unknown_declared"] = [
                    errors.coded(api_errors.INVALID, CONTACT_UNKNOWN_MESSAGE)
                ]
        if (
            institution is not None
            and "institution" not in problems
            and "contact_details_unknown_declared" in institution
        ):
            if role != ParticipantRole.ACCUSED:
                problems["institution"] = {
                    "contact_details_unknown_declared": [
                        errors.coded(
                            errors.FIELD_NOT_APPLICABLE, INSTITUTION_CONTACT_UNKNOWN_MESSAGE
                        )
                    ]
                }
            elif institution["contact_details_unknown_declared"] and _has_mobile_or_email(
                institution
            ):
                problems["institution"] = {
                    "contact_details_unknown_declared": [
                        errors.coded(api_errors.INVALID, CONTACT_UNKNOWN_MESSAGE)
                    ]
                }
        if attrs.get("party_in_person_affidavit") and role != ParticipantRole.COMPLAINANT:
            problems["party_in_person_affidavit"] = [
                errors.coded(errors.FIELD_NOT_APPLICABLE, COMPLAINANT_ONLY_MESSAGE)
            ]
        if problems:
            raise serializers.ValidationError(problems)
        return attrs


class ParticipantSwitchSerializer(RejectUnknownFieldsMixin, ParticipantCreateSerializer):
    """Body of PATCH /cases/{case_id}/case-participants/{id} that changes the party's type.

    The party as it would be added anew, with the ``litigant_type`` it becomes
    (spec 0021 §4.1). An institution comes with the person acting for it, who
    cannot be added later. The two party-in-person fields,
    ``resides_within_jurisdiction`` and ``additional_details`` are kept when
    left out.
    """

    litigant_type = serializers.ChoiceField(choices=LitigantType.choices)
    is_party_in_person = serializers.BooleanField(required=False)
    additional_details = serializers.DictField(required=False)

    def validate(self, attrs):
        """Require the new type's party, and refuse an institution for an individual.

        Checked first, so that what is missing is reported rather than the
        fields that do not fit without it.
        """
        sent = [field for field in ("institution", "institution_id") if field in attrs]
        problems = {}
        if attrs["litigant_type"] == LitigantType.INDIVIDUAL:
            for field in sent:
                problems[field] = [
                    errors.coded(errors.FIELD_NOT_APPLICABLE, "Not for an individual.")
                ]
        else:
            if not sent:
                problems["institution"] = [errors.coded(api_errors.REQUIRED)]
            if not (attrs["self"] or "person" in attrs):
                problems["person"] = [
                    errors.coded(api_errors.REQUIRED, "Send the person acting for the institution.")
                ]
        if problems:
            raise serializers.ValidationError(problems)
        return super().validate(attrs)


class IndividualPartySerializer(RejectUnknownFieldsMixin, PartySerializer):
    """Base body for a party who is always an individual, never an institution.

    Fields it does not declare are refused, so an ``institution`` sent anyway
    is not silently ignored.
    """

    def validate(self, attrs):
        """Require exactly one of ``person`` and ``self``."""
        attrs = super().validate(attrs)
        problems = {}
        if attrs["is_self"] and "person" in attrs:
            problems["self"] = [errors.coded(errors.PERSON_AND_SELF)]
        elif not attrs["is_self"] and "person" not in attrs:
            problems["person"] = [errors.coded(api_errors.REQUIRED, "Send person or self.")]
        if problems:
            raise serializers.ValidationError(problems)
        return attrs


class WitnessCreateSerializer(IndividualPartySerializer):
    """Body of POST /cases/{id}/witnesses (spec 0021 §4.3).

    ``side`` may be left out: every witness added at filing is the
    complainant's, and the accused's side is refused.
    ``designation`` is the witness's job title, kept on the participant. A
    name or designation, and an address, are asked for by the completeness
    check, not here; the police station is optional. ``additional_details`` is stored on
    the witness row.
    """

    side = serializers.ChoiceField(choices=FILING_WITNESS_SIDES, default=WitnessSide.COMPLAINANT)
    what_will_witness_prove = serializers.CharField(required=False, allow_blank=True)
    designation = serializers.CharField(max_length=128, required=False, allow_null=True)


class PoaHolderCreateSerializer(IndividualPartySerializer):
    """Body of POST /cases/{id}/poa-holders (spec 0021 §4.5).

    The address may be left out while drafting. One mandate is created per
    represented party; whether each is an active complainant or accused of the
    case is checked when saving.
    """

    represented_participant_ids = serializers.ListField(
        child=serializers.UUIDField(), allow_empty=False
    )
    # The holder's, when it differs from their first address.
    permanent_address = AddressInputSerializer(required=False)

    def validate_represented_participant_ids(self, value):
        """Require each represented party once."""
        return _require_each_once(value)


class PoaHolderCreatedSerializer(serializers.Serializer):
    """Response of POST /cases/{id}/poa-holders: the holder and their new mandates."""

    case_participant_id = serializers.UUIDField()
    poa_mandate_ids = serializers.ListField(child=serializers.UUIDField())
    person_id = serializers.UUIDField()
    role = serializers.CharField()


class PoaMandateSerializer(serializers.ModelSerializer):
    """A POA mandate, with the holder's name as recorded on the case."""

    poa_mandate_id = serializers.UUIDField(source="id", read_only=True)
    poa_holder_name = serializers.CharField(source="poa_participant.name_at_filing", read_only=True)

    class Meta:
        """Meta options."""

        model = PoaMandate
        fields = [
            "poa_mandate_id",
            "case_id",
            "poa_participant_id",
            "poa_holder_name",
            "represented_participant_id",
            "is_active",
            "granted_at",
            "revoked_at",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class AdvocateCreateSerializer(serializers.Serializer):
    """Body of POST /cases/{id}/advocates (spec 0021 §4.4).

    One representation is created per client; whether the advocate is
    approved and each client an active complainant or accused of the case is
    checked when saving.
    """

    advocate_id = serializers.UUIDField()
    client_participant_ids = serializers.ListField(child=serializers.UUIDField(), allow_empty=False)

    def validate_client_participant_ids(self, value):
        """Require each client once."""
        return _require_each_once(value)


class AdvocateCreatedSerializer(serializers.Serializer):
    """Response of POST /cases/{id}/advocates: the new representations."""

    representation_ids = serializers.ListField(child=serializers.UUIDField())
    advocate_id = serializers.UUIDField()


class RepresentationSerializer(serializers.ModelSerializer):
    """A representation, with the advocate's name and bar registration number."""

    representation_id = serializers.UUIDField(source="id", read_only=True)
    advocate_name = serializers.CharField(source="advocate.name", read_only=True)
    bar_registration_id = serializers.CharField(
        source="advocate.bar_registration_id", read_only=True
    )
    client_participant_id = serializers.UUIDField(source="case_participant_id", read_only=True)

    class Meta:
        """Meta options."""

        model = Representation
        fields = [
            "representation_id",
            "case_id",
            "advocate_id",
            "advocate_name",
            "bar_registration_id",
            "client_participant_id",
            "has_signed",
            "is_active",
            "from_date",
            "to_date",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class ParticipantUpdateSerializer(ContactListsSerializer, PartialUpdateSerializer):
    """Body of PATCH /cases/{case_id}/case-participants/{id} (spec 0021 §4.1).

    Changes the case's copy of the party's details; the institution row is
    never changed, and the person only by ``disability_status``. The role and
    person cannot change. A contact list sent replaces the person's whole list. ``institution_contacts`` replaces
    the institution's own lists in this case and nothing else; ``institution``
    re-links an institution participant to the one its PAN or CIN names, and
    may carry the lists too (spec 0021 §4.1). ``litigant_type`` other than the
    party's own is another body, ``ParticipantSwitchSerializer``.
    """

    litigant_type = serializers.ChoiceField(choices=LitigantType.choices, required=False)
    # ``null`` clears it; only a witness with a designation may have no name.
    name_at_filing = serializers.CharField(max_length=256, required=False, allow_null=True)
    gender_at_filing = serializers.ChoiceField(
        choices=Gender.choices, required=False, allow_null=True
    )
    age_at_filing = serializers.IntegerField(
        min_value=0, max_value=MAX_AGE, required=False, allow_null=True
    )
    designation_at_filing = serializers.CharField(max_length=128, required=False, allow_null=True)
    # People only; set on the person. ``null`` means not answered.
    disability_status = serializers.BooleanField(required=False, allow_null=True)
    # Institutions only. For an institution with no person acting for it,
    # ``name_at_filing`` and ``entity_name_at_filing`` are kept the same.
    entity_name_at_filing = serializers.CharField(max_length=256, required=False, allow_null=True)
    # Individual complainants and POA holders only. The case's own, a
    # PERMANENT_ADDRESS contact; the person is not changed. ``null`` makes it
    # the participant's first address again.
    permanent_address = AddressInputSerializer(required=False, allow_null=True)
    is_party_in_person = serializers.BooleanField(required=False)
    # Individual complainants only; ``null`` clears the answer.
    poa_given = serializers.BooleanField(required=False, allow_null=True)
    resides_within_jurisdiction = serializers.BooleanField(required=False)
    contact_details_unknown_declared = serializers.BooleanField(required=False)
    # Complainants only; ``null`` clears it.
    party_in_person_affidavit = serializers.CharField(
        required=False, allow_null=True, allow_blank=True
    )
    additional_details = serializers.DictField(required=False)
    # Institution participants only. ``institution`` re-links the participant;
    # ``institution_contacts`` changes only the institution's contacts here.
    institution = InstitutionInputSerializer(required=False)
    institution_contacts = InstitutionContactsSerializer(required=False)
    # Witnesses only (spec 0021 §4.3); they change the witness row.
    side = serializers.ChoiceField(choices=FILING_WITNESS_SIDES, required=False)
    what_will_witness_prove = serializers.CharField(required=False, allow_blank=True)

    def validate(self, attrs):
        """Leave out the type, which is the party's own here and so no change."""
        attrs.pop("litigant_type", None)
        return super().validate(attrs)


class WitnessSerializer(serializers.ModelSerializer):
    """What only a witness has (spec 0020 §4.5)."""

    class Meta:
        """Meta options."""

        model = Witness
        fields = ["side", "what_will_witness_prove", "additional_details"]
        read_only_fields = fields


class AddressSerializer(serializers.ModelSerializer):
    """An address, as recorded for a participant on the case."""

    address_id = serializers.UUIDField(source="id", read_only=True)

    class Meta:
        """Meta options."""

        model = Address
        fields = ["address_id", "line1", "city", "district", "state", "pincode", "police_station"]
        read_only_fields = fields


class ContactListsOutSerializer(serializers.Serializer):
    """An owner's contacts in one case, each list in order: the first is the primary."""

    mobile_numbers = serializers.ListField(child=serializers.CharField())
    email_addresses = serializers.ListField(child=serializers.CharField())
    addresses = AddressSerializer(many=True)


def contact_lists(rows):
    """Return the three contact lists of ``rows`` (one owner's active contacts)."""
    rows = sorted(rows, key=lambda row: row.ordinal)
    return {
        "mobile_numbers": [r.value for r in rows if r.contact_type == ContactType.MOBILE_NUMBER],
        "email_addresses": [r.value for r in rows if r.contact_type == ContactType.EMAIL],
        "addresses": [
            AddressSerializer(r.address).data for r in rows if r.contact_type == ContactType.ADDRESS
        ],
    }


class ParticipantInstitutionSerializer(ContactListsOutSerializer, serializers.ModelSerializer):
    """The institution a participant is, as its row stores it, with its contacts in this case.

    PAN, CIN and the skip declaration are shown for a complainant only; an
    accused's form does not ask for them. ``contact_details_unknown_declared``,
    the case's declaration that no mobile number or email of the institution
    is known, is shown for an accused only.
    """

    contact_details_unknown_declared = serializers.BooleanField(allow_null=True, read_only=True)

    class Meta:
        """Meta options."""

        model = Institution
        fields = [
            "entity_name",
            "entity_type",
            "pan",
            "cin",
            "pan_cin_skip_declared",
            "mobile_numbers",
            "email_addresses",
            "addresses",
            "contact_details_unknown_declared",
        ]
        read_only_fields = fields


class CaseParticipantSerializer(serializers.ModelSerializer):
    """A case participant: the case's copy of a party's details.

    The person is shown by id only. ``mobile_numbers``, ``email_addresses``
    and ``addresses`` are the person's on this case (empty for an institution
    alone). ``institution`` is the institution's row (``null`` for an
    individual), which a reused institution shares with other filings (spec
    0020 §3.4), with its own contacts on this case. ``witness`` is null for
    every role but a witness.
    """

    case_participant_id = serializers.UUIDField(source="id", read_only=True)
    mobile_numbers = serializers.SerializerMethodField()
    email_addresses = serializers.SerializerMethodField()
    addresses = serializers.SerializerMethodField()
    institution = serializers.SerializerMethodField()
    # The person's answer; null when not answered, or for an institution alone.
    disability_status = serializers.BooleanField(
        source="person.disability_status", read_only=True, allow_null=True
    )
    witness = WitnessSerializer(read_only=True, allow_null=True)

    class Meta:
        """Meta options."""

        model = CaseParticipant
        fields = [
            "case_participant_id",
            "case_id",
            "person_id",
            "institution_id",
            "role",
            "ordinal",
            "name_at_filing",
            "gender_at_filing",
            "age_at_filing",
            "designation_at_filing",
            "entity_name_at_filing",
            "mobile_numbers",
            "email_addresses",
            "addresses",
            "institution",
            "disability_status",
            "is_party_in_person",
            "poa_given",
            "resides_within_jurisdiction",
            "contact_details_unknown_declared",
            "party_in_person_affidavit",
            "additional_details",
            "witness",
            "has_signed",
            "signature_document_id",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields

    # Preview, validation and signing (spec 0021 §6–8)

    def _own(self, participant):
        return contact_lists(contacts_of(participant)[0])

    @extend_schema_field(serializers.ListField(child=serializers.CharField()))
    def get_mobile_numbers(self, participant):
        """Return the person's mobile numbers on this case, primary first."""
        return self._own(participant)["mobile_numbers"]

    @extend_schema_field(serializers.ListField(child=serializers.CharField()))
    def get_email_addresses(self, participant):
        """Return the person's emails on this case, primary first."""
        return self._own(participant)["email_addresses"]

    @extend_schema_field(AddressSerializer(many=True))
    def get_addresses(self, participant):
        """Return the person's addresses on this case, written out, primary first."""
        return self._own(participant)["addresses"]

    @extend_schema_field(ParticipantInstitutionSerializer(allow_null=True))
    def get_institution(self, participant):
        """Return the institution's row and its contacts here.

        PAN and CIN for a complainant only; the declaration that its contacts
        are unknown for an accused only.
        """
        if participant.institution is None:
            return None
        institution = participant.institution
        data = {
            "entity_name": institution.entity_name,
            "entity_type": institution.entity_type,
            "pan": institution.pan,
            "cin": institution.cin,
            "pan_cin_skip_declared": institution.pan_cin_skip_declared,
            **contact_lists(contacts_of(participant)[1]),
            "contact_details_unknown_declared": (
                participant.institution_contact_details_unknown_declared
            ),
        }
        if participant.role != ParticipantRole.COMPLAINANT:
            data.update(pan=None, cin=None, pan_cin_skip_declared=None)
        if participant.role != ParticipantRole.ACCUSED:
            data["contact_details_unknown_declared"] = None
        return data


class PreviewParticipantSerializer(CaseParticipantSerializer):
    """A participant with their permanent address on the case too.

    ``permanent_address`` (an individual complainant or POA holder) is shown
    only when it differs from their first address: ``null`` means the same as
    the residential address, or none.
    """

    permanent_address = serializers.SerializerMethodField()

    class Meta(CaseParticipantSerializer.Meta):
        """Meta options."""

        fields = [*CaseParticipantSerializer.Meta.fields, "permanent_address"]
        read_only_fields = fields

    @extend_schema_field(AddressSerializer(allow_null=True))
    def get_permanent_address(self, participant):
        """Return their permanent address, stored only when it differs from their first address."""
        row = first(contacts_of(participant)[0], ContactType.PERMANENT_ADDRESS)
        return AddressSerializer(row.address).data if row else None


class CasePreviewSerializer(CaseSerializer):
    """GET /cases/{id}: the whole filing, from the case's own frozen copies.

    Reads the ``active_*`` lists and ``detail_sections`` that
    ``services.filing`` loads onto the case.
    """

    participants = PreviewParticipantSerializer(
        source="active_participants", many=True, read_only=True
    )
    representations = RepresentationSerializer(
        source="active_representations", many=True, read_only=True
    )
    poa_mandates = PoaMandateSerializer(source="active_poa_mandates", many=True, read_only=True)
    evidence = CaseEvidenceSerializer(source="active_evidence", many=True, read_only=True)
    documents = CaseDocumentSerializer(source="active_documents", many=True, read_only=True)
    # One key per section of the case's type; see GET /case-types/{case_type}.
    details = serializers.DictField(source="detail_sections", read_only=True)

    class Meta(CaseSerializer.Meta):
        """Meta options."""

        fields = [
            *CaseSerializer.Meta.fields,
            "affidavit",
            "participants",
            "representations",
            "poa_mandates",
            "evidence",
            "documents",
            "details",
        ]
        read_only_fields = fields


class ValidationErrorItemSerializer(serializers.Serializer):
    """One reason a case is not ready: the part of the filing, and why."""

    field = serializers.CharField()
    message = serializers.CharField()


class CaseValidationSerializer(serializers.Serializer):
    """Response of POST /cases/{id}/validate."""

    is_valid = serializers.BooleanField()
    errors = ValidationErrorItemSerializer(many=True)


class SignatureSerializer(serializers.Serializer):
    """Body of POST /cases/{id}/participants/{id}/sign.

    ``signature_document_id`` is the signed file a completed e-sign
    transaction stored (spec 0015).
    """

    signature_document_id = serializers.UUIDField()


class SignedSerializer(serializers.ModelSerializer):
    """Response of POST /cases/{id}/participants/{id}/sign.

    ``signed_at`` is the e-sign transaction's ``completed_at``, which
    ``services.filing.record_signature`` sets on the participant.
    """

    case_participant_id = serializers.UUIDField(source="id", read_only=True)
    signed_at = serializers.DateTimeField(read_only=True)

    class Meta:
        """Meta options."""

        model = CaseParticipant
        fields = ["case_participant_id", "has_signed", "signed_at", "signature_document_id"]
        read_only_fields = fields


class AdvocateSignedSerializer(serializers.ModelSerializer):
    """Response of POST /cases/{id}/representations/{id}/sign (spec 0044 #7.3).

    ``signatory_id`` is the advocate's slot, ``covers`` the complainants their
    signature covers; ``signed_at`` is the e-sign transaction's ``completed_at``.
    """

    representation_id = serializers.UUIDField(source="id", read_only=True)
    signatory_id = serializers.UUIDField(read_only=True)
    covers = serializers.ListField(child=serializers.UUIDField(), read_only=True)
    signed_at = serializers.DateTimeField(read_only=True)

    class Meta:
        """Meta options."""

        model = Representation
        fields = [
            "representation_id",
            "advocate_id",
            "signatory_id",
            "covers",
            "has_signed",
            "signed_at",
            "signature_document_id",
        ]
        read_only_fields = fields


class SignatorySerializer(serializers.Serializer):
    """One required signer, as the complaint's signature block names them (spec 0044 #8.1)."""

    # The slot: a participant's id, or an advocate slot's key. Placeholders and
    # the paper resend name a signatory by it.
    signatory_id = serializers.UUIDField(source="key")
    kind = serializers.ChoiceField(choices=SLOT_KINDS)
    # Set for a complainant or PoA holder; null for an advocate.
    case_participant_id = serializers.UUIDField(allow_null=True)
    # An advocate slot: the advocate, the representations a signature is
    # recorded on (``POST representations/{id}/sign/``), and the complainants
    # it signs for. Null / empty for a participant.
    advocate_id = serializers.UUIDField(allow_null=True)
    representation_ids = serializers.ListField(child=serializers.UUIDField())
    covers = serializers.ListField(child=serializers.UUIDField())
    name = serializers.CharField()
    label = serializers.CharField()
    has_signed = serializers.BooleanField()
    # Whether this signature is still required. False once signed, and for an
    # advocate whose complainants another advocate has covered (spec 0041 D11).
    needed = serializers.BooleanField()
    # Whether the requesting user signs as this signatory: the rule that lets
    # them start the e-sign with this signatory's placeholder. Several rows
    # may be true, or none.
    is_me = serializers.BooleanField()
    # Signing on paper: whether this signatory has confirmed the uploaded copy
    # with their code. Null for a digital case. A row not confirmed is the one
    # the filer can resend the SMS to (``physical-sign/resend``).
    confirmed = serializers.BooleanField(allow_null=True)


class SignaturePlaceholderSerializer(serializers.Serializer):
    """Where one signer's signature goes: pass it to ``POST /esign/_esign/`` as is."""

    signatory_id = serializers.UUIDField()
    kind = serializers.ChoiceField(choices=SLOT_KINDS)
    # Null for an advocate's box.
    case_participant_id = serializers.UUIDField(allow_null=True)
    page = serializers.IntegerField()
    x = serializers.FloatField()
    y = serializers.FloatField()
    width = serializers.FloatField()
    height = serializers.FloatField()
    signer_name = serializers.CharField()
    reason = serializers.CharField()


class PhysicalUploadSerializer(serializers.ModelSerializer):
    """A physically signed copy: why digital signing was not used, when, who confirmed."""

    reason = serializers.CharField(source="physical_reason", read_only=True)
    reason_note = serializers.CharField(source="physical_reason_note", read_only=True)
    uploaded_by_id = serializers.UUIDField(source="physical_uploaded_by_id", read_only=True)
    uploaded_at = serializers.DateTimeField(source="physical_uploaded_at", read_only=True)
    confirmed_participant_ids = serializers.ListField(
        source="physical_confirmed", child=serializers.UUIDField(), read_only=True
    )

    class Meta:
        """Meta options."""

        model = ComplaintSigningPackage
        fields = [
            "reason",
            "reason_note",
            "uploaded_by_id",
            "uploaded_at",
            "confirmed_participant_ids",
        ]
        read_only_fields = fields


class SigningPolicySerializer(serializers.Serializer):
    """The state's advocate signing policy for one round (spec 0044 #4.2)."""

    advocate_signs = serializers.BooleanField()
    coverage = serializers.ChoiceField(choices=COVERAGES)
    block = serializers.ChoiceField(choices=BLOCKS)


class ComplaintSigningPackageSerializer(serializers.ModelSerializer):
    """The complaint PDF every signer of this round signs, and where each signs.

    ``signing_file_id`` is the complaint with every uploaded document appended;
    it never changes in a round. ``current_file_id`` is the file the next signer
    passes to ``POST /esign/_esign/``: it starts as ``signing_file_id`` and
    becomes each signer's signed copy, so every signature is on one file.
    """

    complaint_file_id = serializers.UUIDField(read_only=True)
    signing_file_id = serializers.UUIDField(read_only=True)
    current_file_id = serializers.UUIDField(read_only=True)
    signing_option = serializers.CharField(source="case.signing_option", read_only=True)
    physical_upload = serializers.SerializerMethodField()
    signing_policy = serializers.SerializerMethodField()
    signatories = serializers.SerializerMethodField()
    signature_placeholders = serializers.SerializerMethodField()

    class Meta:
        """Meta options."""

        model = ComplaintSigningPackage
        fields = [
            "case_id",
            "signing_round",
            "status",
            "complaint_file_id",
            "signing_file_id",
            "current_file_id",
            "page_count",
            "affidavit_page",
            "signing_option",
            "physical_upload",
            "signing_policy",
            "signatories",
            "signature_placeholders",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields

    def _round(self, package):
        """The round's slots and state, read once per package."""
        if getattr(self, "_round_of", (None,))[0] != package.pk:
            slots, _, state = package_round(package)
            self._round_of = (package.pk, slots, state)
        return self._round_of[1:]

    @extend_schema_field(SignatorySerializer(many=True))
    def get_signatories(self, package):
        """Each signer, in signature-block order, whether they have signed, and whether it is the caller.

        ``is_me`` is worked out for the requesting user on every request, never
        stored with the package, which answers differently for each user.
        """
        slots, state = self._round(package)
        recorded = recorded_signed(package, slots)
        request = self.context.get("request")
        mine = signer_ids(package.case_id, request.user, slots) if request else set()
        physical = package.case.signing_option == SigningOption.PHYSICAL
        confirmed = set(package.physical_confirmed)
        rows = [
            {
                "key": slot.key,
                "kind": slot.kind,
                "case_participant_id": slot.key if slot.kind == PARTICIPANT else None,
                "advocate_id": slot.advocate_id,
                "representation_ids": list(slot.representation_ids),
                "covers": list(slot.covers),
                "name": slot.name,
                "label": slot.label,
                "has_signed": slot.key in recorded,
                "needed": slot.key in state.needed,
                "is_me": str(slot.key) in mine,
                "confirmed": str(slot.key) in confirmed if physical else None,
            }
            for slot in slots
        ]
        return SignatorySerializer(rows, many=True).data

    @extend_schema_field(SigningPolicySerializer)
    def get_signing_policy(self, package):
        """The state's advocate signing policy, frozen for this round (spec 0044 #4.4)."""
        return SigningPolicySerializer(policy_of(package).as_dict()).data

    @extend_schema_field(PhysicalUploadSerializer(allow_null=True))
    def get_physical_upload(self, package):
        """The physically signed copy and who has confirmed it; ``null`` until uploaded."""
        if not package.physical_uploaded_at:
            return None
        return PhysicalUploadSerializer(package).data

    @extend_schema_field(SignaturePlaceholderSerializer(many=True))
    def get_signature_placeholders(self, package):
        """One box per signer, on the page the signature block printed it."""
        rows = [
            {
                "signatory_id": row["key"],
                "kind": row.get("kind", PARTICIPANT),
                "case_participant_id": row["key"]
                if row.get("kind", PARTICIPANT) == PARTICIPANT
                else None,
                **package.placeholders[row["key"]],
                "signer_name": row["name"],
                "reason": row["label"],
            }
            for row in package.signatories
            if row["key"] in package.placeholders
        ]
        return SignaturePlaceholderSerializer(rows, many=True).data


class ReturnToDraftSerializer(serializers.Serializer):
    """Body of POST /cases/{id}/return-to-draft: why the filing is reopened."""

    reason = serializers.CharField(max_length=500)


# Filing fees (efiling §19, payment-logic.md)


class FeeLineSerializer(serializers.Serializer):
    """One line of the filing bill, as rate x factors (efiling ``PAY-13``).

    Amounts are strings, never JSON numbers (spec 0017 #16).
    """

    charge_type = serializers.CharField()
    description = serializers.CharField()
    quantity = serializers.DecimalField(max_digits=10, decimal_places=2, coerce_to_string=True)
    unit_amount = serializers.DecimalField(max_digits=18, decimal_places=2, coerce_to_string=True)
    amount = serializers.DecimalField(max_digits=18, decimal_places=2, coerce_to_string=True)
    quantity_breakdown = serializers.SerializerMethodField()
    account_head = serializers.CharField()

    @extend_schema_field({"type": "object", "additionalProperties": {"type": "integer"}})
    def get_quantity_breakdown(self, line) -> dict:
        """Return the factors behind the quantity, such as addresses and rounds."""
        return line["metadata"].get("quantity_breakdown", {})


class UpfrontProcessOptionSerializer(serializers.Serializer):
    """A process type the state offers for upfront payment, and its rounds (``PAY-10``)."""

    process_type = serializers.CharField()
    label = serializers.CharField()
    min_rounds = serializers.IntegerField()
    max_rounds = serializers.IntegerField()
    default_rounds = serializers.IntegerField()


class UpfrontProcessSerializer(serializers.Serializer):
    """The rounds of one process paid upfront for one accused (efiling §19.2).

    ``is_default`` is true until the filer chooses: the state's default rounds,
    at every address of the accused.
    """

    case_participant_id = serializers.UUIDField(source="participant.pk")
    accused_ordinal = serializers.IntegerField(source="participant.ordinal")
    process_type = serializers.CharField(source="option.process_type")
    rounds = serializers.IntegerField()
    address_ids = serializers.SerializerMethodField()
    is_default = serializers.BooleanField()

    @extend_schema_field(serializers.ListField(child=serializers.UUIDField()))
    def get_address_ids(self, entry) -> list:
        """Return the ids of the addresses the process goes to."""
        return [str(address.pk) for address in entry["addresses"]]


class UpfrontAddressSerializer(serializers.Serializer):
    """An address of an accused a process can go to."""

    address_id = serializers.UUIDField(source="pk")
    line1 = serializers.CharField()
    city = serializers.CharField()
    district = serializers.CharField()
    state = serializers.CharField()
    pincode = serializers.CharField()
    police_station = serializers.CharField()


class UpfrontAccusedSerializer(serializers.Serializer):
    """An accused, the addresses a process to them can go to, and their choices."""

    case_participant_id = serializers.UUIDField(source="participant.pk")
    ordinal = serializers.IntegerField(source="participant.ordinal")
    name = serializers.CharField(allow_null=True)
    addresses = UpfrontAddressSerializer(many=True)
    processes = UpfrontProcessSerializer(many=True)


class UpfrontProcessesSerializer(serializers.Serializer):
    """Response of GET and PUT /cases/{id}/upfront-processes."""

    case_id = serializers.UUIDField()
    offered = serializers.BooleanField()
    process_types = UpfrontProcessOptionSerializer(many=True)
    accused = UpfrontAccusedSerializer(many=True)


class UpfrontProcessInputSerializer(serializers.Serializer):
    """One choice in PUT /cases/{id}/upfront-processes."""

    case_participant_id = serializers.UUIDField()
    process_type = serializers.ChoiceField(choices=UpfrontProcessType.choices)
    rounds = serializers.IntegerField(min_value=0, max_value=32767)
    address_ids = serializers.ListField(child=serializers.UUIDField(), required=False, default=list)


class UpfrontProcessesInputSerializer(serializers.Serializer):
    """Body of PUT /cases/{id}/upfront-processes: the choices to set.

    An accused and process type left out keeps what it has.
    """

    processes = UpfrontProcessInputSerializer(many=True, allow_empty=False)


class FilingDemandSerializer(serializers.Serializer):
    """The filing bill raised with ``apps.payments``, paid at ``/payments/demands/{demand_id}``."""

    demand_id = serializers.UUIDField()
    demand_number = serializers.CharField()
    status = serializers.CharField()
    total_amount = serializers.DecimalField(max_digits=18, decimal_places=2, coerce_to_string=True)
    paid_amount = serializers.DecimalField(max_digits=18, decimal_places=2, coerce_to_string=True)
    due_amount = serializers.DecimalField(max_digits=18, decimal_places=2, coerce_to_string=True)


class ProblemSerializer(serializers.Serializer):
    """Something that keeps a line off the bill, on the part of the filing it concerns."""

    field = serializers.CharField()
    message = serializers.CharField()


class CaseFeesSerializer(serializers.Serializer):
    """Response of GET /cases/{id}/fees: the bill as it stands, and the demand raised for it.

    ``lines`` is the whole bill and ``amount_due`` what is left once earlier
    payments are netted off (``LIFE-12``), both worked out from the rules now.
    ``demand`` is the open bill as raised, once the case is pending payment
    (null otherwise); its ``due_amount`` is what is payable, and can differ
    from ``amount_due`` when a fee rule changed after the bill was raised.
    """

    case_id = serializers.UUIDField()
    case_status = serializers.CharField()
    currency = serializers.CharField()
    lines = FeeLineSerializer(many=True)
    total_amount = serializers.DecimalField(max_digits=18, decimal_places=2, coerce_to_string=True)
    already_paid = serializers.DecimalField(max_digits=18, decimal_places=2, coerce_to_string=True)
    amount_due = serializers.DecimalField(max_digits=18, decimal_places=2, coerce_to_string=True)
    problems = ProblemSerializer(many=True)
    demand = FilingDemandSerializer(allow_null=True)


class SubmitForSigningSerializer(serializers.Serializer):
    """Body of POST /cases/{id}/submit-for-signing: how every party will sign (SIG-04)."""

    signing_option = serializers.ChoiceField(
        choices=SigningOption.choices, required=False, default=SigningOption.DIGITAL
    )


class PhysicalUploadRequestSerializer(serializers.Serializer):
    """Multipart body of POST /cases/{id}/complaint-pdf/physical-upload."""

    file = UploadField()
    reason = serializers.ChoiceField(choices=PhysicalSignReason.choices)
    reason_note = serializers.CharField(
        max_length=500, required=False, allow_blank=True, default=""
    )
    send_codes = serializers.BooleanField(
        required=False,
        default=True,
        help_text=(
            "Text every signatory a code now (default). `false`: text nobody; the filer "
            "sends each code with `physical-sign/resend` when that signer is ready."
        ),
    )
    advocate_signatory_ids = serializers.ListField(
        child=serializers.UUIDField(),
        required=False,
        default=list,
        help_text=(
            "With paper-signing confirmation off: the `signatory_id` of each advocate row "
            "who signed the copy (repeat the field for several). Only they are recorded as "
            "signed, and they must meet the state's rule (`E07056`). Not read while "
            "confirmation is on: each advocate then confirms with their own code."
        ),
    )

    def validate_file(self, upload):
        """Accept a real PDF within the size limit: the signed copy of the complaint PDF."""
        error = documents.document_error(
            upload, {"application/pdf": documents.ACCEPTED_FORMATS["application/pdf"]}
        )
        if error:
            raise serializers.ValidationError(error)
        return upload

    def validate(self, attrs):
        """``Something else`` needs a note saying what (SIG-10)."""
        if attrs["reason"] == PhysicalSignReason.OTHER and not attrs.get("reason_note", "").strip():
            raise api_errors.REQUIRED.validation_error({"reason_note": ["Say why."]})
        return attrs


class PhysicalSignCodeSerializer(serializers.Serializer):
    """Body of POST /cases/{id}/physical-sign/send-otp: which signatory gets a new code."""

    token = serializers.CharField(
        max_length=200,
        help_text="The `token` from the signatory's SMS link; it names the signatory.",
    )


class PhysicalSignResendSerializer(serializers.Serializer):
    """Body of POST /cases/{id}/physical-sign/resend: which signatory the filing side resends to.

    The ``signatory_id`` of a row of the signing package's ``signatories`` (an
    advocate's too, spec 0044 #9), or, as before, a participant row's
    ``case_participant_id``: exactly one of them.
    """

    signatory_id = serializers.UUIDField(required=False)
    case_participant_id = serializers.UUIDField(required=False)
    sms = serializers.ChoiceField(
        choices=SignConfirmSms.choices,
        required=False,
        default=SignConfirmSms.LINK,
        help_text=(
            "`LINK` (default): the code and the signatory's own link. `CODE_ONLY`: the code "
            "alone, for the signatory to read out and the filer to enter (`filer-confirm`)."
        ),
    )

    def validate(self, attrs):
        """Name the signatory once, by either field."""
        given = [name for name in ("signatory_id", "case_participant_id") if name in attrs]
        if not given:
            raise api_errors.REQUIRED.validation_error(
                {"case_participant_id": [api_errors.REQUIRED.message]}
            )
        if len(given) > 1:
            raise api_errors.INVALID.validation_error(
                {"signatory_id": ["Send signatory_id or case_participant_id, not both."]}
            )
        # Errors about the signatory go on the field the client sent.
        attrs["field"] = given[0]
        attrs["signatory_id"] = attrs[given[0]]
        return attrs


class PhysicalSignConfirmSerializer(PhysicalSignCodeSerializer):
    """Body of POST /cases/{id}/physical-sign/confirm: a signatory's code."""

    otp = serializers.CharField(max_length=12)


class PhysicalSignResendResponseSerializer(serializers.Serializer):
    """Response of POST /cases/{id}/physical-sign/resend."""

    detail = serializers.CharField()
    expires_at = serializers.DateTimeField(help_text="When the code sent stops working.")


class PhysicalSignFilerConfirmResponseSerializer(serializers.Serializer):
    """Response of POST /cases/{id}/physical-sign/filer-confirm: what the backend recorded."""

    case = CaseSerializer()
    signing_package = ComplaintSigningPackageSerializer()


class PhysicalSignFilerConfirmSerializer(PhysicalSignResendSerializer):
    """Body of POST /cases/{id}/physical-sign/filer-confirm: the code a signatory read out.

    The signatory as for ``resend`` (``signatory_id`` or ``case_participant_id``).
    """

    sms = None
    otp = serializers.CharField(max_length=12)
