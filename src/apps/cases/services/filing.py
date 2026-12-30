"""Preview, completeness check, status transitions and signing (spec 0021 §6–8).

The lifecycle moves forward one step at a time, each step checking its own
precondition:

    DRAFT_IN_PROGRESS --submit-for-signing--> PENDING_SIGN      (filing is complete)
    PENDING_SIGN      --last signature------> PENDING_PAYMENT   (every signer has signed;
                                                                 the bill is raised)
    PENDING_PAYMENT   --bill paid-----------> UNDER_SCRUTINY    (filed_at is set)

The last signature moves the case on by itself (efiling §4); so does payment,
which ``apps.payments`` announces (``services.fees``). ``submit-for-payment``
and ``submit-for-scrutiny`` remain for a client to ask again, and refuse a
case whose signatures or payment are not complete. Nothing due skips payment.

    PENDING_CORRECTION --return-to-signing--> PENDING_SIGN      (complete; signatures cleared)
    PENDING_SIGN       --return-to-draft----> PENDING_CORRECTION (filed before; scope kept)

Scrutiny calls ``return_to_signing`` when the filer submits a correction, so
the corrected case is signed again from scratch.

The transitions live here rather than in the workflow service (spec 0021 §7,
option a). Only a draft is edited: in ``PENDING_SIGN`` the filer calls
``return_to_draft`` first (``LIFE-13``, efiling §4, §18), and from
``PENDING_PAYMENT`` on every write in ``services`` and ``participants`` is
refused, except a correction in scope while the case is ``PENDING_CORRECTION``.
"""

import logging
import re

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import Prefetch
from django.utils import timezone
from rest_framework.exceptions import NotFound, ValidationError

from apps.api.errors import BusinessError
from apps.esign.constants import EntityType, ESignStatus
from apps.esign.models import ESignTransaction
from apps.esign.services.initiation import abandon_pending
from apps.files import services as files
from apps.parties.models import PAN_CIN_REQUIRED_MESSAGE
from apps.pdf.services.documents import delete_documents
from apps.users.models import Role
from apps.workflows.enums import ClosedReason

from .. import errors
from ..access import require_case_editor, require_case_viewer
from ..models import (
    EVIDENCE_ORDERING,
    PARTICIPANT_ORDERING,
    POA_MANDATE_ORDERING,
    POLICE_STATION_ROLES,
    REPRESENTATION_ORDERING,
    SIGNING_ROLES,
    Case,
    CaseDocument,
    CaseEvidence,
    CaseParticipant,
    CaseStatus,
    ComplaintSigningPackage,
    ContactType,
    ParticipantRole,
    PoaMandate,
    Representation,
    SigningOption,
    SigningPackageStatus,
    has_visible_text,
    scan_type_message,
)
from ..serializers import CasePreviewSerializer
from . import correction, fees, sign_tasks, signing_rules
from .case_types import (
    EVIDENCE_SCAN_TYPES,
    DocumentType,
    EvidenceType,
    evidence_errors,
    get_config,
    section_errors,
)
from .contacts import contacts_of, first, load_contacts
from .services import (
    PREVIEW_TTL_SECONDS,
    clear_preview_cache,
    get_detail_sections,
    get_preview_cache_key,
    lock_case,
    touch,
)
from .signing import (
    ADVOCATE,
    PARTICIPANT,
    clients_without_signing_advocate,
    get_signer_case,
    is_signer,
    package_round,
    participant_slots,
)

logger = logging.getLogger(__name__)

# Preview (spec 0021 §6.1, §6.2)


def get_preview(case_id, user):
    """Return the whole filing as one object, from the cache when it is there.

    Every write clears the entry (``services.touch``), so a cached preview is
    never stale. Access is checked before the cache is read.
    """
    return preview_data(require_case_viewer(case_id, user))


def get_viewable_document(case_id, case_document_id, user):
    """Return an active document of a case ``user`` may read, or raise ``NotFound``.

    Reading follows the case (``access.require_case_viewer``), as the document
    list does: its filing side, its registered parties and its court staff. A
    removed document, or one filed on another case, is not found.
    """
    case = require_case_viewer(case_id, user)
    document = (
        CaseDocument.objects.active()
        .select_related("document")
        .filter(pk=case_document_id, case=case)
        .first()
    )
    if document is None:
        raise NotFound("Case document not found.")
    return document


def open_document(case_id, case_document_id, user):
    """Return ``(stream, metadata)`` for a viewable case document's stored file.

    The caller owns the stream. Access is decided before ``apps.files`` is
    asked for anything, as that module has no access model of its own. A file
    that is gone is not found; one over ``FILE_MAX_READ_BYTES`` raises
    ``DOCUMENT_TOO_LARGE``.
    """
    document = get_viewable_document(case_id, case_document_id, user)
    try:
        metadata = files.get_file(document.document_id)
        stream = files.get_file_content(document.document_id)
    except (files.FileNotFound, FileNotFoundError):
        # The row is gone, or the row is there but the stored object is not.
        raise NotFound("The stored file no longer exists.") from None
    except DjangoValidationError:
        raise BusinessError(errors.DOCUMENT_TOO_LARGE) from None
    return stream, metadata


def preview_data(case):
    """Return ``case``'s assembled filing from the cache, assembling it on a miss.

    Checks no access: callers resolve ``case`` through an access rule first.
    """
    key = get_preview_cache_key(case.pk)
    data = cache.get(key)
    if data is None:
        data = _assemble(case.pk)
        cache.set(key, data, PREVIEW_TTL_SECONDS)
    return data


def _assemble(case_id):
    return dict(CasePreviewSerializer(_load_preview(case_id)).data)


def _load_preview(case_id):
    """Load the case with every active row the preview shows, in a fixed number of queries."""
    case = Case.objects.prefetch_related(
        Prefetch(
            "participants",
            queryset=CaseParticipant.objects.active()
            .select_related("witness", "institution", "person")
            .order_by(*PARTICIPANT_ORDERING),
            to_attr="active_participants",
        ),
        Prefetch(
            "representations",
            queryset=Representation.objects.active()
            .select_related("advocate")
            .order_by(*REPRESENTATION_ORDERING),
            to_attr="active_representations",
        ),
        Prefetch(
            "poa_mandates",
            queryset=PoaMandate.objects.active()
            .select_related("poa_participant")
            .order_by(*POA_MANDATE_ORDERING),
            to_attr="active_poa_mandates",
        ),
        Prefetch(
            "evidence",
            queryset=CaseEvidence.objects.active().order_by(*EVIDENCE_ORDERING),
            to_attr="active_evidence",
        ),
        Prefetch(
            "documents",
            queryset=CaseDocument.objects.active()
            .select_related("document")
            .order_by("document_type", "created_at"),
            to_attr="active_documents",
        ),
    ).get(pk=case_id)
    load_contacts(case.active_participants)
    case.detail_sections = get_detail_sections(case)
    return case


# Completeness check (spec 0021 §6.3)

# The parties who give their own mobile number and age to file: an individual
# complainant or an institution's authorised representative (PRD LIT-3, LIT-5,
# LIT-22, LIT-24), and a POA holder (LIT-11, LIT-13).
MOBILE_AND_AGE_ROLES = (ParticipantRole.COMPLAINANT, ParticipantRole.POA_HOLDER)
# The roles whose mobile numbers an individual complainant's may not share
# (PRD LIT-3), and whose own may not be an advocate's on the case.
DISTINCT_NUMBER_ROLES = (
    ParticipantRole.COMPLAINANT,
    ParticipantRole.ACCUSED,
    ParticipantRole.POA_HOLDER,
    ParticipantRole.WITNESS,
)
# The PRD's wording (LIT-3).
ADVOCATE_NUMBER_MESSAGE = "Please do not enter the advocate's number here."
# How a signatory is named mid-sentence (``_signer_number_errors``).
SIGNER_NOUNS = {
    ParticipantRole.COMPLAINANT: "complainant",
    ParticipantRole.POA_HOLDER: "POA holder",
}


def validate_case(case_id, user):
    """Return ``(is_valid, errors)`` for ``user``'s case."""
    problems = validation_errors(require_case_editor(case_id, user, editable=False))
    return not problems, problems


def _error_item(field, message):
    """Return one reason a case is not ready, as the API reports it."""
    return {"field": field, "message": message}


def _raise_not_ready(error, items):
    """Raise ``error`` as a 400 with one error per item, each on its part of the filing."""
    detail = {}
    for item in items:
        detail.setdefault(item["field"], []).append(item["message"])
    raise error.validation_error(detail)


def _number_key(value):
    """Return the form a phone number is compared in: its digits, without India's prefix.

    A person's number is stored in E.164 form (``+919876543210``); an
    institution's may be written as dialled locally, grouped or not
    (``98765 43210``, ``(080) 2233-4455``). So only the digits are compared,
    without the +91 country code or the leading 0 of a domestic number.
    """
    digits = re.sub(r"\D", "", value)
    if len(digits) == 12 and digits.startswith("91"):
        return digits[2:]
    if len(digits) == 11 and digits.startswith("0"):
        return digits[1:]
    return digits


def _mobile_keys(contacts):
    """Return the compared form of every mobile number in ``contacts``."""
    return {
        _number_key(row.value)
        for row in contacts
        if row.contact_type == ContactType.MOBILE_NUMBER and row.value
    }


def _reachable(contacts):
    """Return whether ``contacts`` hold a mobile number or an email."""
    return any(
        row.contact_type in (ContactType.MOBILE_NUMBER, ContactType.EMAIL) for row in contacts
    )


def _unreachable_message(whose):
    """Return the end of the message for an accused with no mobile number, email or declaration."""
    return f"has no mobile number or email, and {whose} contact details are not declared unknown."


def _advocate_numbers(case):
    """Return ``{compared number: user ids}`` of the advocates actively on ``case``."""
    advocates = {}
    for number, user_id in (
        Representation.objects.active()
        .filter(case=case)
        .values_list("advocate__user__mobile_number", "advocate__user_id")
    ):
        if number:
            advocates.setdefault(_number_key(number), set()).add(user_id)
    return advocates


def _no_signing_advocate(case):
    """Complainants with an advocate, none of whom can sign, where the state needs one.

    A round under a policy that has advocates sign could never complete for
    them (spec 0044 #5.1): their advocates were all un-approved or deactivated
    after being added. The state's rule is read only when there are such
    complainants; when it cannot be read, nothing is reported here and
    ``submit-for-signing`` refuses with ``E07052`` itself.
    """
    stranded = clients_without_signing_advocate(case)
    if stranded:
        try:
            if not signing_rules.advocate_policy(case).advocate_signs:
                stranded = set()
        except BusinessError:
            stranded = set()
    return stranded


def _shared_number_errors(case, participants):
    """Return ``(field, message)`` for each participant whose number is not theirs alone.

    PRD LIT-3: an individual complainant's may not be another complainant's,
    accused's or witness's (their own, or their institution's on this case), nor
    that of a POA holder acting for them; a POA holder acting only for a
    co-complainant may share it. No individual complainant's, accused's (or accused
    institution's), POA holder's or witness's may be an advocate's on the case,
    whichever side the advocate is for. The same person in another role (a
    complainant who is also a co-complainant's POA holder) shares it rightly,
    and so does an advocate who is the participant. ``participants`` are the
    case's active ones, in ``PARTICIPANT_ORDERING``, with their contacts loaded.
    """
    # Whose numbers they are: (participant, label, person id or None, numbers).
    # An institution's are listed once, named after its first participant.
    holders = []
    institutions = set()
    for participant in participants:
        if participant.role not in DISTINCT_NUMBER_ROLES:
            continue
        own, of_institution = contacts_of(participant)
        label = f"{participant.get_role_display()} #{participant.ordinal}"
        holders.append((participant, label, participant.person_id, _mobile_keys(own)))
        if participant.institution_id and participant.institution_id not in institutions:
            institutions.add(participant.institution_id)
            holders.append(
                (participant, f"{label}'s institution", None, _mobile_keys(of_institution))
            )
    # Each complainant's own POA holders: {represented participant id: holder ids}.
    poa_holders_of = {}
    for represented_id, holder_id in (
        PoaMandate.objects.active()
        .filter(case=case)
        .values_list("represented_participant_id", "poa_participant_id")
    ):
        poa_holders_of.setdefault(represented_id, set()).add(holder_id)
    advocates = _advocate_numbers(case)

    def is_advocates(numbers, user_id=None):
        return any(advocates.get(number, set()) - {user_id} for number in numbers)

    problems = []
    accused_institutions = set()
    for participant in participants:
        if participant.role not in DISTINCT_NUMBER_ROLES:
            continue
        individual_complainant = (
            participant.role == ParticipantRole.COMPLAINANT
            and participant.person_id
            and not participant.institution_id
        )
        # A complainant institution's numbers, and its representative's, are not compared.
        if participant.role == ParticipantRole.COMPLAINANT and not individual_complainant:
            continue
        field = f"participants.{participant.id}"
        label = f"{participant.get_role_display()} #{participant.ordinal}"
        own, of_institution = contacts_of(participant)
        mine = _mobile_keys(own)
        if individual_complainant:
            for other, other_label, person_id, theirs in holders:
                if other.pk == participant.pk or person_id == participant.person_id:
                    continue
                if other.role == ParticipantRole.POA_HOLDER and other.pk not in (
                    poa_holders_of.get(participant.pk, set())
                ):
                    continue
                if mine & theirs:
                    problems.append((field, f"{label}'s mobile number is also {other_label}'s."))
        user_id = participant.person.user_id if participant.person_id else None
        if is_advocates(mine, user_id):
            problems.append((field, f"{label}: {ADVOCATE_NUMBER_MESSAGE}"))
        # An accused institution's, once, on its first participant.
        if (
            participant.role == ParticipantRole.ACCUSED
            and participant.institution_id
            and participant.institution_id not in accused_institutions
        ):
            accused_institutions.add(participant.institution_id)
            if is_advocates(_mobile_keys(of_institution)):
                problems.append((field, f"{label}'s institution: {ADVOCATE_NUMBER_MESSAGE}"))
    return problems


def _signer_number_errors(case, participants):
    """Return ``(field, message)`` for each signatory whose number cannot sign for them.

    Spec 0015 ES-12 (``ROLE-08``, efiling §18): a party with no account signs
    from the account of the number entered for them, so no own mobile number of
    an active complainant (an institution's authorised representative
    included) or POA holder may be the filer's account number, unless the
    participant's person is the filer's (added with ``"self": true``), nor the
    number of an active clerk's account. The e-sign authorizer and
    ``record_signature`` refuse both again at signing (``signing.signer_q``),
    because a number or a role can change after this check.
    """
    filer = case.created_by
    filer_id = filer.pk if filer else None
    filer_number = _number_key(filer.mobile_number) if filer and filer.mobile_number else None
    signatories = []
    for participant in participants:
        if participant.role not in SIGNING_ROLES:
            continue
        own, _ = contacts_of(participant)
        if numbers := _mobile_keys(own):
            signatories.append((participant, numbers))
    candidates = {
        form
        for _, numbers in signatories
        for number in numbers
        for form in (number, f"+91{number}", f"91{number}", f"0{number}")
    }
    clerk_numbers = {
        _number_key(number)
        for number in get_user_model()
        .objects.filter(role=Role.CLERK, is_active=True, mobile_number__in=candidates)
        .values_list("mobile_number", flat=True)
    }
    problems = []
    for participant, numbers in signatories:
        field = f"participants.{participant.id}"
        label = f"{participant.get_role_display()} #{participant.ordinal}"
        role = SIGNER_NOUNS[participant.role]
        is_filer = participant.person_id is not None and participant.person.user_id == filer_id
        if filer_number is not None and filer_number in numbers and not is_filer:
            problems.append(
                (
                    field,
                    f"{label}'s mobile number is the filer's. Enter the {role}'s own "
                    f"number, or add the filer as this {role}.",
                )
            )
        if numbers & clerk_numbers:
            problems.append(
                (field, f"{label}'s mobile number cannot be used to sign for this party.")
            )
    return problems


def _must_answer_poa_given(case, complainant):
    """Return whether a holder of ``complainant`` needs a yes to ``poa_given`` (PRD LIT-10).

    The question is only an individual's, and asked only where the filer may
    change the answer: in a draft, or in a correction that opens it. A case
    filed before this check is thus not stuck when something else was flagged,
    nor when its complaint is prepared for signing (``PENDING_SIGN``).
    """
    if complainant.institution_id:
        return False
    if case.status == CaseStatus.PENDING_CORRECTION:
        return correction.field_open(
            case, ParticipantRole.COMPLAINANT, "poa_given", complainant.ordinal - 1
        )
    return case.status == CaseStatus.DRAFT_IN_PROGRESS


def validation_errors(case):
    """Return every reason ``case`` is not yet complete, as ``{field, message}`` items."""
    problems = []

    def error(field, message):
        problems.append(_error_item(field, message))

    config = get_config(case.case_type)
    participants = CaseParticipant.objects.active().filter(case=case)
    complainants = list(participants.filter(role=ParticipantRole.COMPLAINANT).order_by("ordinal"))
    if not complainants:
        error("participants.complainants", "At least one active complainant is required.")
    if not participants.filter(role=ParticipantRole.ACCUSED).exists():
        error("participants.accused", "At least one active accused is required.")

    ordered = load_contacts(
        participants.select_related("institution", "person").order_by(*PARTICIPANT_ORDERING)
    )
    # Each accused institution, once for everyone summoned for it: its first
    # participant, whether it can be reached, and whether it names a person.
    # Each accused person is reached on their own (PRD ACC-6/7, ACC-16/17).
    accused_institutions = {}
    unreachable_people = set()
    for participant in ordered:
        field = f"participants.{participant.id}"
        label = f"{participant.get_role_display()} #{participant.ordinal}"
        # An institution with no person acting for it is named by the
        # institution's name, so a missing one is reported once, as that.
        if participant.institution_id and not participant.entity_name_at_filing:
            error(field, f"{label}'s institution has no name.")
        if participant.role != ParticipantRole.WITNESS:
            if not participant.name_at_filing and participant.person_id:
                error(field, f"{label} has no name.")
        elif not (participant.name_at_filing or participant.designation_at_filing):
            error(field, f"{label} has no name or designation.")
        own, of_institution = contacts_of(participant)
        served = of_institution if participant.institution_id else own
        if not first(served, ContactType.ADDRESS):
            error(field, f"{label} has no address.")
        # A complainant institution's authorised representative, or a person
        # responsible for an accused one, is reached at their own address too.
        acts_for_institution = participant.person_id and participant.institution_id
        if acts_for_institution and not first(own, ContactType.ADDRESS):
            error(field, f"{label} acts for an institution but has no address of their own.")
        if participant.role in MOBILE_AND_AGE_ROLES:
            # Only a complainant may be an institution (``INSTITUTION_ROLES``).
            if participant.institution_id and not participant.person_id:
                error(field, f"{label}'s institution has no authorised representative.")
            # The individual's own: an institution's number is not its representative's.
            elif not first(own, ContactType.MOBILE_NUMBER):
                error(field, f"{label} has no mobile number.")
            # From the date of birth when known, else the stated age.
            if participant.person_id and participant.age_at_filing is None:
                error(field, f"{label} has no age.")
        if participant.role == ParticipantRole.ACCUSED:
            if participant.person_id and not (
                participant.contact_details_unknown_declared or _reachable(own)
            ):
                unreachable_people.add(participant.pk)
            if participant.institution_id:
                entry = accused_institutions.setdefault(
                    participant.institution_id,
                    {
                        "participant": participant,
                        # The institution's own contacts, the same for all of them.
                        "reachable": _reachable(of_institution),
                        "declared": False,
                        "has_person": False,
                    },
                )
                entry["declared"] = (
                    entry["declared"] or participant.institution_contact_details_unknown_declared
                )
                entry["has_person"] = entry["has_person"] or bool(participant.person_id)
        address_rows = [
            row for row in [*own, *of_institution] if row.contact_type == ContactType.ADDRESS
        ]
        for row in address_rows:
            if missing := row.address.missing_fields:
                error(field, f"{label} has an incomplete address (missing {', '.join(missing)}).")
        # Stored only when it is not their first address, which is otherwise
        # their permanent one too (§6.4).
        permanent = first(own, ContactType.PERMANENT_ADDRESS)
        if permanent is not None and permanent.address.missing_fields:
            error(
                field,
                f"{label} has an incomplete permanent address "
                f"(missing {', '.join(permanent.address.missing_fields)}).",
            )
        if participant.role in POLICE_STATION_ROLES and any(
            not row.address.police_station for row in address_rows
        ):
            error(field, f"{label} has an address with no police station.")
        # A complainant's authorised representative (PRD LIT-25a); the
        # designation of a person responsible for an accused one is optional (ACC-15).
        if (
            acts_for_institution
            and participant.role == ParticipantRole.COMPLAINANT
            and not participant.designation_at_filing
        ):
            error(field, f"{label} acts for an institution but has no designation.")
        institution = participant.institution
        if institution is not None and not institution.entity_type:
            error(field, f"{label}'s institution has no entity type.")
        if (
            participant.role == ParticipantRole.COMPLAINANT
            and institution is not None
            and not (institution.pan or institution.cin or institution.pan_cin_skip_declared)
        ):
            error(field, f"{label}: {PAN_CIN_REQUIRED_MESSAGE}")

    # An institution's are reported once, on its first participant; then the
    # participant's own.
    for participant in ordered:
        if participant.role != ParticipantRole.ACCUSED:
            continue
        field = f"participants.{participant.id}"
        label = f"Accused #{participant.ordinal}"
        entry = accused_institutions.get(participant.institution_id)
        if entry is not None and entry["participant"] is participant:
            if not entry["has_person"]:
                error(field, f"{label}'s institution names no person responsible.")
            if not (entry["reachable"] or entry["declared"]):
                error(field, f"{label}'s institution {_unreachable_message('its')}")
        if participant.pk in unreachable_people:
            error(field, f"{label} {_unreachable_message('their')}")

    for field, message in _shared_number_errors(case, ordered):
        error(field, message)
    for field, message in _signer_number_errors(case, ordered):
        error(field, message)

    represented = set(
        Representation.objects.active().filter(case=case).values_list("case_participant", flat=True)
    )
    no_signing_advocate = _no_signing_advocate(case) if represented else set()
    for complainant in complainants:
        if complainant.id not in represented and not complainant.is_party_in_person:
            error(
                f"participants.{complainant.id}",
                f"Complainant #{complainant.ordinal} has no advocate and is not marked "
                "as party-in-person.",
            )
        if complainant.id in no_signing_advocate:
            error(
                f"participants.{complainant.id}",
                f"Complainant #{complainant.ordinal} has no approved advocate to sign for them.",
            )
        if complainant.is_party_in_person and not has_visible_text(
            complainant.party_in_person_affidavit
        ):
            error(
                f"participants.{complainant.id}",
                f"Complainant #{complainant.ordinal} appears in person but has no "
                "party-in-person affidavit.",
            )

    if not has_visible_text(case.affidavit):
        error("affidavit", "The affidavit is required.")

    documents = list(
        CaseDocument.objects.active()
        .filter(case=case)
        .only("id", "document_type", "case_participant_id", "case_evidence_id")
    )
    uploaded = {document.document_type for document in documents}

    def linked(document_type, link):
        """Return the ids that active documents of ``document_type`` are linked to by ``link``."""
        return {
            getattr(document, link)
            for document in documents
            if document.document_type == document_type and getattr(document, link)
        }

    # Per-party documents must be linked to their party (spec 0021 §6.3).
    with_identity = linked(DocumentType.IDENTITY_PROOF, "case_participant_id")
    with_vakalatnama = linked(DocumentType.VAKALATNAMA, "case_participant_id")
    for complainant in complainants:
        if complainant.id not in with_identity:
            error(
                "documents.IDENTITY_PROOF",
                f"Complainant #{complainant.ordinal} has no identity proof.",
            )
        if complainant.id in represented and complainant.id not in with_vakalatnama:
            error(
                "documents.VAKALATNAMA",
                f"Complainant #{complainant.ordinal} has an advocate but no vakalatnama.",
            )
    # A replaced advocate's vakalatnama, in correction (spec 0044 #5.1).
    for field, message in correction.replacement_problems(case):
        error(field, message)
    with_poa_document = linked(DocumentType.POA_DOCUMENT, "case_participant_id")
    acting_for = list(
        CaseParticipant.objects.active()
        .filter(
            case=case,
            pk__in=PoaMandate.objects.active().filter(case=case).values("represented_participant"),
        )
        .only("id", "role", "ordinal")
        .order_by(*PARTICIPANT_ORDERING)
    )
    for party in acting_for:
        if party.id not in with_poa_document:
            error(
                "documents.POA_DOCUMENT",
                f"{party.get_role_display()} #{party.ordinal} acts through a POA holder "
                "but has no POA document.",
            )
    # A complainant who says a power of attorney was given (PRD LIT-10) needs
    # the holder, the holder's ID card (DCM-10) and the POA document (DCM-11).
    # The document of one who has a holder is asked for above.
    acting_for_ids = {party.id for party in acting_for}
    holders_of = {}
    for mandate in (
        PoaMandate.objects.active()
        .filter(case=case, poa_participant__is_active=True)
        .select_related("poa_participant")
        .order_by(*POA_MANDATE_ORDERING)
    ):
        holders_of.setdefault(mandate.represented_participant_id, []).append(
            mandate.poa_participant
        )
    for complainant in complainants:
        label = f"Complainant #{complainant.ordinal}"
        if not complainant.poa_given:
            if complainant.id in holders_of and _must_answer_poa_given(case, complainant):
                error(
                    f"participants.{complainant.id}",
                    f"{label} has a POA holder but has not answered that a power of attorney "
                    "was given. Answer yes, or remove the POA holder.",
                )
            continue
        if complainant.id not in holders_of:
            error(
                f"participants.{complainant.id}",
                f"{label} has given a power of attorney but has no POA holder.",
            )
        if complainant.id not in acting_for_ids and complainant.id not in with_poa_document:
            error(
                "documents.POA_DOCUMENT",
                f"{label} has given a power of attorney but has no POA document.",
            )
    # Every active POA holder who acts for someone through an active mandate
    # needs their ID card (DCM-10), whatever ``poa_given`` says: one acting for
    # an institution (which has no such answer) signs too. A holder acting for
    # several parties is reported once, in participant order.
    holders = {holder.id: holder for party in holders_of.values() for holder in party}
    for holder in sorted(holders.values(), key=lambda h: (h.ordinal, str(h.id))):
        if holder.id not in with_identity:
            error(
                "documents.IDENTITY_PROOF",
                f"POA holder #{holder.ordinal} has no identity proof.",
            )
    scan_types = set(EVIDENCE_SCAN_TYPES.values())
    for document_type in config.required_document_types:
        # An evidence item's scan is asked for on the item, below.
        if document_type not in uploaded and document_type not in scan_types:
            error(
                f"documents.{document_type}",
                f"Document type {document_type} is required but not uploaded.",
            )

    evidence = list(CaseEvidence.objects.active().filter(case=case).order_by("ordinal"))
    present = {item.evidence_type for item in evidence}
    for evidence_type in config.required_evidence_types:
        if evidence_type not in present:
            label = EvidenceType(evidence_type).label.lower()
            error(f"evidence.{evidence_type}", f"At least one {label} evidence is required.")
    # Each demand notice needs its own proof of dispatch (PRD DCM-4). Its proof
    # of delivery is optional (DCM-5).
    with_dispatch_proof = linked(DocumentType.PROOF_OF_DISPATCH, "case_evidence_id")
    for item in evidence:
        if (
            item.evidence_type == EvidenceType.LEGAL_DEMAND_NOTICE
            and item.id not in with_dispatch_proof
        ):
            error(
                "documents.PROOF_OF_DISPATCH",
                f"Demand notice #{item.ordinal} has no proof of dispatch.",
            )
    # Writes already check these; a rule tightened since then is caught here.
    # Each cheque, return memo and demand notice is filed with its own scan,
    # linked from the item, of its type. That no two items share one is a
    # database rule (``cases_case_evidence_unique_active_scan``).
    document_types = {document.id: document.document_type for document in documents}
    for item in evidence:
        scan_type = EVIDENCE_SCAN_TYPES.get(item.evidence_type)
        label = EvidenceType(item.evidence_type).label
        if scan_type and not item.case_document_id:
            error(f"documents.{scan_type}", f"{label} #{item.ordinal} has no scan linked.")
        elif (
            item.case_document_id
            and scan_type
            and document_types.get(item.case_document_id) != scan_type
        ):
            error(
                f"evidence.{item.evidence_type}",
                f"{label} #{item.ordinal}: {scan_type_message(scan_type)}",
            )
        has_schema = item.evidence_type in config.evidence_schemas
        for problem in (
            evidence_errors(config, item.evidence_type, item.evidence_info) if has_schema else []
        ):
            error(f"evidence.{item.evidence_type}", f"{label} #{item.ordinal}: {problem}")

    if config.evidence_set_checks:
        for evidence_type, message in config.evidence_set_checks(evidence):
            error(f"evidence.{evidence_type}", message)

    # An unsaved section is still ``{}``, which fails its required fields here.
    sections = get_detail_sections(case)
    for section, data in sections.items():
        for problem in section_errors(config, section, data):
            error(f"details.{section}", str(problem))
    if config.details_evidence_checks:
        for section, problem in config.details_evidence_checks(sections, evidence):
            error(f"details.{section}", str(problem))
    for field, message in _upfront_problems(case):
        error(field, message)
    return problems


def _upfront_problems(case):
    """Return the upfront process choices that cannot be billed (efiling ``PAY-10``, ``PAY-12``).

    Where the state's fee rules cannot be read, none are reported here: the
    payment step refuses the case itself (``FILING_FEES_NOT_CONFIGURED``).
    """
    try:
        return fees.selection_problems(fees.upfront_selection(case))
    except BusinessError as exc:
        if exc.error is not errors.FILING_FEES_NOT_CONFIGURED:
            raise
        return []


# Status transitions (spec 0021 §7)


def submit_for_signing(case_id, user, signing_option=SigningOption.DIGITAL):
    """Freeze a complete draft for signing, recording how every party will sign (SIG-04)."""

    def check(case):
        problems = validation_errors(case)
        if problems:
            _raise_not_ready(errors.FILING_INCOMPLETE, problems)
        # Who signs depends on the state's rule: without it the case does not
        # enter signing (fails closed, spec 0044 #4.5).
        signing_rules.advocate_policy(case)

    return _transition(
        case_id,
        user,
        CaseStatus.DRAFT_IN_PROGRESS,
        CaseStatus.PENDING_SIGN,
        check,
        after=sign_tasks.open_sign_tasks,
        signing_option=signing_option,
    )


def _check_signed(case):
    """Refuse a case whose round still needs a signature, one error per slot (spec 0044 #6).

    The round's package slots and policy decide who must sign (spec 0041 #3,
    spec 0044 #4.4): a complainant who gave a PoA has no slot, and an advocate
    slot another advocate's signature covered is no longer needed. Before the
    package is built nobody can have signed (a signature is recorded against
    it), so every participant slot the round would have is reported.
    """
    package = (
        ComplaintSigningPackage.objects.filter(case=case, status=SigningPackageStatus.OPEN)
        .select_related("case")
        .first()
    )
    if package is not None:
        slots, _, state = package_round(package)
        missing = [slot for slot in slots if slot.key in state.needed]
    else:
        missing = participant_slots(case)
    problems = [
        _error_item(
            f"participants.{slot.key}" if slot.kind == PARTICIPANT else f"signatories.{slot.key}",
            f"{slot.label} has not signed.",
        )
        for slot in missing
    ]
    if problems:
        _raise_not_ready(errors.SIGNATURES_PENDING, problems)


def submit_for_payment(case_id, user):
    """Move a case every signer has signed on to payment, and raise its bill.

    The last signature does this by itself; asked again for a case already
    pending payment, the bill is raised if it is not yet (it is never raised
    twice). With nothing due, the case goes straight on to scrutiny
    (``LIFE-12``). Anyone on the filing side may ask: any of them may pay.
    """
    with transaction.atomic():
        case = lock_case(require_case_editor(case_id, user, editable=False))
        if case.status == CaseStatus.PENDING_SIGN:
            _check_signed(case)
            fees.move(case, CaseStatus.PENDING_PAYMENT, user)
        elif case.status != CaseStatus.PENDING_PAYMENT:
            raise BusinessError(
                errors.INVALID_STATUS_TRANSITION,
                f"Only a case in {CaseStatus.PENDING_SIGN} can move to "
                f"{CaseStatus.PENDING_PAYMENT}; this one is {case.status}.",
            )
        fees.raise_filing_demand(case, user)
    return case


def submit_for_scrutiny(case_id, user):
    """Send a paid case to scrutiny; this is when it counts as filed.

    Payment moves the case by itself (``services.fees``); this asks again,
    for a client that saw the payment succeed first. Refused with
    ``PAYMENT_PENDING`` while the bill is unpaid. A case resubmitted after
    correction keeps its first filing date: limitation and delay run from it.
    """
    with transaction.atomic():
        case = lock_case(require_case_editor(case_id, user, editable=False))
        if case.status != CaseStatus.PENDING_PAYMENT:
            raise BusinessError(
                errors.INVALID_STATUS_TRANSITION,
                f"Only a case in {CaseStatus.PENDING_PAYMENT} can move to "
                f"{CaseStatus.UNDER_SCRUTINY}; this one is {case.status}.",
            )
        fees.file_if_settled(case, user)
    return case


def enter_payment(case, user=None):
    """Move the locked, fully signed ``case`` to PENDING_PAYMENT and raise its bill.

    The one way a completed signing round enters payment, digital (the last
    ``record_signature``) or physical (the last ``physical_sign.confirm``), so
    both bill the same way. The signature that got it here stands whatever
    happens to the bill: when the bill cannot be raised now (the fee rules are
    unreadable, scrutiny is not set up for a case with nothing due), the case
    waits in PENDING_PAYMENT and ``submit-for-payment`` raises it later.
    """
    fees.move(case, CaseStatus.PENDING_PAYMENT, user)
    try:
        with transaction.atomic():
            fees.raise_filing_demand(case, user)
    except (BusinessError, ValidationError) as exc:
        logger.warning("event=FILING_DEMAND_NOT_RAISED case=%s reason=%s", case.pk, exc)
        case.refresh_from_db()


def _transition(case_id, user, from_status, to_status, check=None, after=None, **fields):
    """Move ``user``'s case from ``from_status`` to ``to_status`` once ``check`` passes.

    The case row is locked, so two concurrent submissions cannot both pass the
    status check. A plain ``save()``, so each step is kept in the case's history.
    A callable value in ``fields`` is called with the locked case; ``after`` runs
    with the moved case in the same transaction (e.g. to open its tasks).
    """
    with transaction.atomic():
        case = lock_case(require_case_editor(case_id, user, editable=False))
        if case.status != from_status:
            raise BusinessError(
                errors.INVALID_STATUS_TRANSITION,
                f"Only a case in {from_status} can move to {to_status}; this one is {case.status}.",
            )
        if check is not None:
            check(case)
        case.status = to_status
        case.updated_by = user
        for field, value in fields.items():
            setattr(case, field, value(case) if callable(value) else value)
        case.save(update_fields=["status", *fields, "updated_by", "updated_at"])
        if after is not None:
            after(case)
        clear_preview_cache(case.pk)
    return case


# Signing (spec 0021 §8)


def record_signature(case_id, case_participant_id, user, signature_document_id):
    """Record that a participant has e-signed the filing.

    The e-signing itself happens through ``apps.esign`` first; here the
    document is only accepted if a completed e-sign transaction produced it,
    after the case was submitted for signing, signed by the participant's own
    account where they have one, and not already recorded for anyone else.
    When it was signed is that transaction's ``completed_at``, set on the
    returned participant as ``signed_at``; it is not stored again here.

    Digital signing only: a physically signed case is signed by uploading
    the copy and each signer confirming (``physical_sign``).

    Every signer signs the same complaint PDF, each on top of the previous
    signer's copy: the transaction must have signed the open signing package's
    current file, which then becomes the newly signed one. The last signature
    completes the package. Anyone on the filing side may record it, the
    signer among them (``access.filing_side``); whose e-sign made it is
    checked (``_check_signature``).
    """
    with transaction.atomic():
        # The slot's own signer (matched by their number) or the filing side may
        # record it; anyone else gets 404 (spec 0041 §7).
        case = lock_case(get_signer_case(case_id, user))
        participant = (
            CaseParticipant.objects.active().filter(pk=case_participant_id, case=case).first()
        )
        # The last signature moves the case on to payment, and payment (or a
        # bill of nothing) on to scrutiny, so a repeated signature finds it
        # there: say it is signed, not that the case moved. Only a repeat:
        # a new signature is still taken only in PENDING_SIGN, below.
        if (
            participant is not None
            and participant.has_signed
            and case.status in (CaseStatus.PENDING_PAYMENT, CaseStatus.UNDER_SCRUTINY)
        ):
            raise BusinessError(errors.ALREADY_SIGNED)
        if case.status != CaseStatus.PENDING_SIGN:
            raise BusinessError(
                errors.INVALID_STATUS_TRANSITION,
                f"Signatures are recorded only while the case is {CaseStatus.PENDING_SIGN}; "
                f"this one is {case.status}.",
            )
        if case.signing_option == SigningOption.PHYSICAL:
            raise BusinessError(errors.WRONG_SIGNING_OPTION)
        if participant is None:
            raise NotFound("Case participant not found.")
        if participant.role not in SIGNING_ROLES:
            raise errors.NOT_A_SIGNER.validation_error(
                {"case_participant_id": [errors.NOT_A_SIGNER.message]}
            )
        if participant.has_signed:
            raise BusinessError(errors.ALREADY_SIGNED)
        esign = ESignTransaction.objects.filter(
            signed_file_id=str(signature_document_id),
            status=ESignStatus.SUCCESS.value,
            entity_type=EntityType.CASE_FILING.value,
            entity_id=str(case.pk),
        ).first()
        if esign is None:
            raise errors.SIGNATURE_NOT_FOUND.validation_error(
                {"signature_document_id": [errors.SIGNATURE_NOT_FOUND.message]}
            )
        _check_signature(case, participant, esign, signature_document_id)
        package = (
            ComplaintSigningPackage.objects.select_for_update()
            .filter(case=case, status=SigningPackageStatus.OPEN)
            .first()
        )
        if package is None or esign.source_file_id != str(package.current_file_id):
            raise errors.SIGNED_OLDER_VERSION.validation_error(
                {"signature_document_id": [errors.SIGNED_OLDER_VERSION.message]}
            )
        # The round's stored slots decide who signs (D9): a complainant who gave
        # a PoA has no slot, so may not sign even though their role allows it.
        slot = next(
            (
                slot
                for slot in package_round(package)[0]
                if slot.kind == PARTICIPANT and slot.key == participant.pk
            ),
            None,
        )
        if slot is None:
            raise errors.NOT_A_SIGNER.validation_error(
                {"case_participant_id": [errors.NOT_A_SIGNER.message]}
            )
        participant.has_signed = True
        participant.signature_document_id = signature_document_id
        participant.updated_by = user
        participant.save(
            update_fields=["has_signed", "signature_document", "updated_by", "updated_at"]
        )
        _record_on_package(case, package, slot, signature_document_id, user)
    participant.signed_at = esign.completed_at
    return participant


def record_advocate_signature(case_id, representation_id, user, signature_document_id):
    """Record that an advocate has e-signed the filing (spec 0044 #7.3, efiling ``SIG-03``).

    The advocate signs their slot of the round: one slot per advocate, or one
    per advocate and complainant, as the state's policy froze on the package.
    ``representation_id`` names any representation of that slot; the signature
    is recorded on every representation of it. Accepted on the same terms as
    a participant's (``record_signature``): a completed e-sign of this case's
    open signing package's current file, made after the case entered
    ``PENDING_SIGN``, not recorded for anyone else, and made by the advocate's
    own account. A slot whose complainants another advocate has already
    covered is no longer needed (``E07054``). Returns the representation, with
    ``signed_at``, ``signatory_id`` and ``covers`` set.
    """
    with transaction.atomic():
        case = lock_case(get_signer_case(case_id, user))
        representation = (
            Representation.objects.active()
            .filter(pk=representation_id, case=case)
            .select_related("case_participant")
            .first()
        )
        if representation is None:
            raise NotFound("Representation not found.")
        package = (
            ComplaintSigningPackage.objects.select_for_update(of=("self",))
            .filter(case=case)
            .exclude(status=SigningPackageStatus.SUPERSEDED)
            .order_by("-signing_round")
            .select_related("case")
            .first()
        )
        slot = None
        if package is not None:
            slot = next(
                (
                    slot
                    for slot in package_round(package)[0]
                    if slot.kind == ADVOCATE and representation.pk in slot.representation_ids
                ),
                None,
            )
        # As for a participant: a repeat after the last signature moved the case
        # on says it is signed, not that the case moved.
        if (
            representation.has_signed
            and slot is not None
            and case.status in (CaseStatus.PENDING_PAYMENT, CaseStatus.UNDER_SCRUTINY)
        ):
            raise BusinessError(errors.ALREADY_SIGNED)
        if case.status != CaseStatus.PENDING_SIGN:
            raise BusinessError(
                errors.INVALID_STATUS_TRANSITION,
                f"Signatures are recorded only while the case is {CaseStatus.PENDING_SIGN}; "
                f"this one is {case.status}.",
            )
        if case.signing_option == SigningOption.PHYSICAL:
            raise BusinessError(errors.WRONG_SIGNING_OPTION)
        if package is None or package.status != SigningPackageStatus.OPEN:
            raise errors.SIGNED_OLDER_VERSION.validation_error(
                {"signature_document_id": [errors.SIGNED_OLDER_VERSION.message]}
            )
        if slot is None:
            raise errors.NOT_A_SIGNING_ADVOCATE.validation_error(
                {"representation_id": [errors.NOT_A_SIGNING_ADVOCATE.message]}
            )
        state = package_round(package)[2]
        if slot.key in state.signed:
            raise BusinessError(errors.ALREADY_SIGNED)
        if slot.key in state.not_needed:
            raise BusinessError(errors.ADVOCATE_SIGNATURE_NOT_NEEDED)
        esign = ESignTransaction.objects.filter(
            signed_file_id=str(signature_document_id),
            status=ESignStatus.SUCCESS.value,
            entity_type=EntityType.CASE_FILING.value,
            entity_id=str(case.pk),
        ).first()
        if esign is None:
            raise errors.SIGNATURE_NOT_FOUND.validation_error(
                {"signature_document_id": [errors.SIGNATURE_NOT_FOUND.message]}
            )
        _check_advocate_signature(case, slot, esign, signature_document_id)
        if esign.source_file_id != str(package.current_file_id):
            raise errors.SIGNED_OLDER_VERSION.validation_error(
                {"signature_document_id": [errors.SIGNED_OLDER_VERSION.message]}
            )
        Representation.objects.filter(pk__in=slot.representation_ids).update(
            has_signed=True,
            signature_document_id=signature_document_id,
            updated_by=user,
            updated_at=timezone.now(),
        )
        _record_on_package(case, package, slot, signature_document_id, user)
    representation.refresh_from_db()
    representation.signed_at = esign.completed_at
    representation.signatory_id = slot.key
    representation.covers = list(slot.covers)
    return representation


def _record_on_package(case, package, slot, signature_document_id, user):
    """Chain the signed copy onto the round's package and close what it settles.

    The signed copy becomes the file the next signer signs. The signer's Sign
    task completes, and every advocate slot the signature made redundant has
    its task expired (spec 0041 D11, spec 0044 #10). When nothing more is
    needed the package completes and the case moves on to payment (efiling §4).
    """
    slots, _, state = package_round(package)
    package.current_file_id = signature_document_id
    if state.complete:
        package.status = SigningPackageStatus.COMPLETE
    package.updated_by = user
    package.save(update_fields=["current_file", "status", "updated_by", "updated_at"])
    sign_tasks.complete_sign_task(case, slot, actor=user)
    sign_tasks.expire_not_needed(case, [s for s in slots if s.key in state.not_needed])
    touch(case, user)
    if package.status == SigningPackageStatus.COMPLETE:
        enter_payment(case, user)


def return_to_draft(case_id, user, reason):
    """Send a case pending signature back to draft, so the filer can edit it.

    A case already filed is re-signing after a correction: it goes back to
    ``PENDING_CORRECTION`` instead, keeping its correction scope, so only what
    the court opened can change (spec 0011 §10.2, ``edit_during_resigning``).

    Any edit invalidates every signature (efiling ``LIFE-13``, §18), so every
    signature is cleared and the open signing package is superseded; the next
    ``submit-for-signing`` starts a new round with a newly rendered complaint.
    An e-sign still ``PENDING`` (a signer left the ESP window, or has not come
    back yet) is abandoned, so its late callback is refused and no signature
    completes against a draft; the frontend warns that returning to draft
    discards every signature. Refused only while a signature is being written
    (``SIGNING``: the ESP has answered). The superseded package's files -- the
    complaint, the copy with documents and every signed version -- are deleted
    once this commits (§16, "no retention of superseded versions"); the e-sign
    transactions are kept.
    A plain ``save()``, so the step is kept in the case's history with
    ``reason``.
    """
    with transaction.atomic():
        case = lock_case(require_case_editor(case_id, user, editable=False))
        if case.status != CaseStatus.PENDING_SIGN:
            raise BusinessError(
                errors.INVALID_STATUS_TRANSITION,
                f"Only a case in {CaseStatus.PENDING_SIGN} can return to "
                f"{CaseStatus.DRAFT_IN_PROGRESS}; this one is {case.status}.",
            )
        if abandon_pending(entity_type=EntityType.CASE_FILING.value, entity_id=case.pk):
            # A signature is being written right now: let it finish first. The
            # whole step rolls back, so no attempt is abandoned either.
            raise BusinessError(errors.SIGNING_IN_PROGRESS)
        _clear_signatures(case, user)
        if case.filed_at is None:
            case.status = CaseStatus.DRAFT_IN_PROGRESS
        else:
            case.status = CaseStatus.PENDING_CORRECTION
        case.signing_option = None
        case.updated_by = user
        case._change_reason = reason[:100]
        case.save()
        clear_preview_cache(case.pk)
    return case


# Statuses a filing can be deleted from: up to payment (efiling LIFE-14).
DELETABLE_STATUSES = (
    CaseStatus.DRAFT_IN_PROGRESS,
    CaseStatus.PENDING_SIGN,
    CaseStatus.PENDING_PAYMENT,
)


def delete_draft(case_id, user):
    """Delete a filing its creator no longer wants, up to payment (efiling ``LIFE-14``).

    Only the user who created it (not the rest of the filing side), and only
    while it is a draft, pending signature or pending payment, and has never
    been to scrutiny: a case back in signing after a correction has been
    paid for and filed. As ``return_to_draft``, an e-sign still ``PENDING`` is
    abandoned and one being written (``SIGNING``) refuses the deletion. The
    case's open filing bill is cancelled first,
    so it can no longer be paid (``fees.cancel_open_bill``); a bill with
    money paid on it is not cancelled, and the case is then not deleted.

    The case is marked ``DELETED`` rather than removed: its bills, history and
    payments refer to it. From then on it is not found by anyone. A plain
    ``save()``, so the step is kept in the case's history.
    """
    with transaction.atomic():
        case = lock_case(require_case_editor(case_id, user, editable=False))
        if case.created_by_id != user.pk:
            raise BusinessError(errors.NOT_THE_CREATOR)
        if case.status not in DELETABLE_STATUSES or case.filed_at is not None:
            raise BusinessError(
                errors.INVALID_STATUS_TRANSITION,
                f"A filing can be deleted only until it is paid for; this one is {case.status}.",
            )
        if abandon_pending(entity_type=EntityType.CASE_FILING.value, entity_id=case.pk):
            raise BusinessError(errors.SIGNING_IN_PROGRESS)
        fees.cancel_open_bill(case, user)
        sign_tasks.expire_sign_tasks(case, ClosedReason.NO_LONGER_RELEVANT)
        case.status = CaseStatus.DELETED
        case.updated_by = user
        case._change_reason = "Deleted by its creator (LIFE-14)."
        case.save()
        clear_preview_cache(case.pk)
    return case


def _clear_signatures(case, user=None):
    """Stop counting every signature of ``case`` and supersede its signing package.

    The package is superseded whether open or complete, so the next signing
    round renders the complaint again. Its files -- the complaint, the copy
    with documents and every signed version -- are deleted once the caller's
    transaction commits (efiling §16, "no retention of superseded versions");
    the e-sign transactions are kept.
    """
    from .complaint_pdf import superseded_file_ids

    clear_signed(case)
    file_ids = []
    for package in ComplaintSigningPackage.objects.filter(case=case).exclude(
        status=SigningPackageStatus.SUPERSEDED
    ):
        file_ids += superseded_file_ids(package)
        package.status = SigningPackageStatus.SUPERSEDED
        package.updated_by = user
        package.save(update_fields=["status", "updated_by", "updated_at"])
    # The round's Sign tasks are no longer needed: the signatures are voided.
    sign_tasks.expire_sign_tasks(case, ClosedReason.SUPERSEDED)
    if file_ids:
        transaction.on_commit(lambda: delete_documents(file_ids))


def clear_signed(case, *, keep_documents=False):
    """Stop counting every participant's and advocate's signature of ``case`` (LIFE-13)."""
    cleared = {"has_signed": False, "updated_at": timezone.now()}
    if not keep_documents:
        cleared["signature_document"] = None
    CaseParticipant.objects.filter(case=case, has_signed=True).update(**cleared)
    Representation.objects.filter(case=case, has_signed=True).update(**cleared)


def return_to_signing(case, oaths_to_record=()):
    """Send the locked, corrected ``case`` back to PENDING_SIGN with no signatures.

    Any edit invalidates all signatures (spec 0024 ``LIFE-13``, ``SIG-07``), so
    the case is never back in PENDING_SIGN with an earlier signature still
    counted. The old e-sign transactions are kept; only the participants stop
    counting them, and the earlier round's complaint PDF is superseded, so the
    corrected filing is rendered and signed anew. A plain ``save()``, so the new entry is kept in the case's
    history and ``_check_signature`` dates signatures from it.

    Correction can remove parties, evidence and documents, so the corrected
    filing must pass the completeness check again, as at ``submit_for_signing``.

    ``oaths_to_record`` are the oaths scrutiny wants recorded again at signing
    (spec 0024 #5.3, ``OTH-5``): only their complainants are asked for an oath
    and get the *with oath* signing SMS (efiling §18.3), and the case may not
    leave PENDING_SIGN until they are in (``SIG-06``); every other oath carries
    over. Oath recording and the signing SMS are not built yet, and no state
    requires an oath, so the list is always empty for now; whichever change
    builds them reads it here.
    """
    if case.status != CaseStatus.PENDING_CORRECTION:
        raise BusinessError(
            errors.INVALID_STATUS_TRANSITION,
            f"Only a case in {CaseStatus.PENDING_CORRECTION} can return to "
            f"{CaseStatus.PENDING_SIGN}; this one is {case.status}.",
        )
    problems = validation_errors(case)
    if problems:
        _raise_not_ready(errors.FILING_INCOMPLETE, problems)
    signing_rules.advocate_policy(case)
    _clear_signatures(case)
    case.status = CaseStatus.PENDING_SIGN
    # Re-signing after a send-back chooses the signing option again (SIG-07);
    # digital until the filer chooses otherwise.
    case.signing_option = SigningOption.DIGITAL
    case.save()
    sign_tasks.open_sign_tasks(case)
    clear_preview_cache(case.pk)


def _submitted_for_signing_at(case):
    """Return when ``case`` last entered PENDING_SIGN, or None.

    A corrected case enters it again, so this is the first PENDING_SIGN
    history row after the last row in any other status. Rows are ordered by
    ``history_id``, the insertion order: consecutive saves can share a
    ``history_date`` on a coarse clock.
    """
    left = (
        case.history.exclude(status=CaseStatus.PENDING_SIGN)
        .order_by("-history_id")
        .values_list("history_id", flat=True)
        .first()
    )
    entries = case.history.filter(status=CaseStatus.PENDING_SIGN)
    if left is not None:
        entries = entries.filter(history_id__gt=left)
    return entries.order_by("history_id").values_list("history_date", flat=True).first()


def _document_used(signature_document_id, *, participant_id=None, representation_ids=()):
    """Whether the signed document is already recorded for another signatory (``E07026``)."""
    return (
        CaseParticipant.objects.filter(signature_document_id=signature_document_id)
        .exclude(pk=participant_id)
        .exists()
        or Representation.objects.filter(signature_document_id=signature_document_id)
        .exclude(pk__in=representation_ids)
        .exists()
    )


def _check_signature(case, participant, esign, signature_document_id):
    """Refuse an e-signature that is not this participant's signature of this filing."""
    if _document_used(signature_document_id, participant_id=participant.pk):
        raise errors.SIGNATURE_ALREADY_USED.validation_error(
            {"signature_document_id": [errors.SIGNATURE_ALREADY_USED.message]}
        )
    # Each party signs for themselves (efiling §18): from their own account,
    # or, for a person without one, from the account of the mobile number
    # entered for them on the case.
    if esign.signer is None or not is_signer(participant, esign.signer):
        raise errors.SIGNED_BY_SOMEONE_ELSE.validation_error(
            {"signature_document_id": [errors.SIGNED_BY_SOMEONE_ELSE.message]}
        )
    submitted_at = _submitted_for_signing_at(case)
    if esign.completed_at is None or submitted_at is None or esign.completed_at < submitted_at:
        raise errors.SIGNED_BEFORE_SUBMISSION.validation_error(
            {"signature_document_id": [errors.SIGNED_BEFORE_SUBMISSION.message]}
        )


def _check_advocate_signature(case, slot, esign, signature_document_id):
    """Refuse an e-signature that is not this advocate slot's signature of this filing.

    The signer must be the slot's advocate, by their own account: an advocate
    is never matched by mobile number (spec 0044 D7), and a clerk never signs
    (``ROLE-08``).
    """
    from .signing import advocate_user_ids

    if _document_used(signature_document_id, representation_ids=slot.representation_ids):
        raise errors.SIGNATURE_ALREADY_USED.validation_error(
            {"signature_document_id": [errors.SIGNATURE_ALREADY_USED.message]}
        )
    if esign.signer_id is None or advocate_user_ids([slot]).get(slot.key) != esign.signer_id:
        raise errors.SIGNED_BY_SOMEONE_ELSE.validation_error(
            {"signature_document_id": [errors.SIGNED_BY_SOMEONE_ELSE.message]}
        )
    submitted_at = _submitted_for_signing_at(case)
    if esign.completed_at is None or submitted_at is None or esign.completed_at < submitted_at:
        raise errors.SIGNED_BEFORE_SUBMISSION.validation_error(
            {"signature_document_id": [errors.SIGNED_BEFORE_SUBMISSION.message]}
        )
