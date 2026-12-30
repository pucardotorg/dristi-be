"""Case parties: complainants, accused, witnesses, advocates and POA holders (spec 0021 §4).

A party write resolves the person and institution (``apps.parties.services``),
stores the address for service of notice, and records the case's own copy of
the party's details on a ``CaseParticipant``. Every row one write touches is
saved in one transaction, and the case row is locked for it, so ordinals are
assigned and renumbered one write at a time.

A party's details have no field the court flags on its own, so in correction
editing a party needs a flag on one of its values or on its section, and adding
or removing one needs its whole section open (``correction.check_write``).
Changing a party's type needs a flag on the type itself (``switch_participant``),
and so do whether a complainant appears in person (``_change_in_person``) and
whether they gave a power of attorney (``_change_poa_given``).
"""

from django.db.models import Q
from django.utils import timezone
from rest_framework import serializers

from apps.address.models import Address
from apps.api import errors as api_errors
from apps.parties.models import Person, normalize_identifier
from apps.parties.services import (
    create_asserted_person,
    fill_missing_details,
    get_or_create_institution,
    get_or_create_self_person,
)
from apps.users.models import AdvocateProfile

from .. import errors, models
from ..models import (
    COMPLAINANT_ONLY_MESSAGE,
    DESIGNATION_NOT_ALLOWED_MESSAGE,
    INSTITUTION_CONTACTS_MESSAGE,
    INSTITUTION_DETAILS_NOT_ALLOWED_MESSAGE,
    INSTITUTION_NAMES_DIFFER_MESSAGE,
    INSTITUTION_ROLES,
    PERMANENT_ADDRESS_MESSAGE,
    PERMANENT_ADDRESS_ROLES,
    PERSON_OF_ANOTHER_USER_MESSAGE,
    PERSON_ONLY_MESSAGE,
    POA_GIVEN_MESSAGE,
    CaseContact,
    CaseParticipant,
    CaseStatus,
    ContactType,
    LitigantType,
    ParticipantRole,
    PoaMandate,
    Representation,
    UpfrontProcessChoice,
    Witness,
    has_visible_text,
)
from . import correction
from .case_types import ADVOCATES_PART, DocumentType
from .contacts import (
    CONTACT_LISTS,
    KEEP_PERMANENT_ADDRESS,
    contacts_of,
    drop,
    move_institution_contacts,
    owner_rows,
    replace_contacts,
    set_permanent_address,
)
from .services import (
    clear_preview_cache,
    deactivate,
    editing,
    editing_or_creating,
    ensure_editable,
    errors_under,
    get_active_case_item,
    get_case_type,
    next_ordinal,
    unlink,
    validated_save,
)

# A mandate's model fields, by the names the API gives them, for a mandate
# created with its POA holder.
MANDATE_FIELD_NAMES = {"represented_participant": "represented_participant_ids"}
# Likewise for a representation created for its advocate.
REPRESENTATION_FIELD_NAMES = {"case_participant": "client_participant_ids"}

# What an edit in place may change on an institution no other filing shares.
INSTITUTION_DETAILS = ("entity_type", "entity_name", "pan_cin_skip_declared")
# The case's own copy of a party's details, taken when it is added (``_snapshot``).
SNAPSHOT_FIELDS = (
    "name_at_filing",
    "gender_at_filing",
    "age_at_filing",
    "designation_at_filing",
    "entity_name_at_filing",
)
# What a party keeps when its type changes, unless the request sends it.
KEPT_ON_SWITCH = (
    "is_party_in_person",
    "resides_within_jurisdiction",
    "party_in_person_affidavit",
    "additional_details",
)
# Sent with an institution's details or contacts, but the case's, not the
# institution row's: ``CaseParticipant.institution_contact_details_unknown_declared``.
INSTITUTION_DECLARATION = "contact_details_unknown_declared"

INSTITUTION_ONLY_MESSAGE = "Only for an institution."
INSTITUTION_CONTACTS_TWICE_MESSAGE = (
    "Send each of the institution's contact lists once, here or under institution."
)
INSTITUTION_SWITCH_MESSAGE = (
    "Only for an institution. To switch between an individual and an institution, "
    "remove the participant and add it again."
)
SWITCH_IN_CORRECTION_MESSAGE = (
    "Only in a correction. In a draft, remove the participant and add it again."
)
SWITCH_ROLE_MESSAGE = "Only for a complainant or an accused."
IN_PERSON_AFFIDAVIT_MESSAGE = "Send the affidavit asking to appear in person."
ALREADY_OF_TYPE_MESSAGE = "The participant is already of this type."
SWITCH_REPRESENTATIVES_MESSAGE = (
    "Others are accused for this institution too, so this one cannot become an individual."
)
INSTITUTION_DECLARATION_TWICE_MESSAGE = (
    "Declare the institution's contact details unknown once, here or under institution."
)


def _save_address(fields, user, field="address"):
    """Return the stored address for ``fields``, reusing an identical row; ``None`` if none.

    Errors are reported under ``field``, the name the request sent it as.
    """
    if fields is None:
        return None
    with errors_under(field):
        address, _ = Address.objects.get_or_create_address(created_by=user, **fields)
    return address


def add_participant(case_or_draft_id, user, role, data):
    """Add a party in ``role``, creating the case on first save.

    ``data`` is a validated ``ParticipantCreateSerializer`` body. The filer's
    own person (``is_self``) is reused unchanged; anyone else named is a new
    person, who keeps their first mobile number, email and address. The
    contacts themselves are the case's (``contacts.replace_contacts``).
    """
    # Raises 404 or 409 before anything is written.
    get_case_type(case_or_draft_id, user)
    with editing_or_creating(case_or_draft_id, user) as case:
        correction.check_write(case, user, role, whole=True)
        participant = _create_participant(case, user, role, data)
    return participant


def add_witness(case_or_draft_id, user, data):
    """Add a witness, creating the case on first save (spec 0021 §4.3).

    ``data`` is a validated ``WitnessCreateSerializer`` body. The participant
    is created as for any party, and a ``Witness`` row records which side
    calls them, what they will prove and the body's ``additional_details``.
    """
    get_case_type(case_or_draft_id, user)
    with editing_or_creating(case_or_draft_id, user) as case:
        correction.check_write(case, user, ParticipantRole.WITNESS, whole=True)
        participant = _create_participant(
            case,
            user,
            ParticipantRole.WITNESS,
            {**data, "is_party_in_person": False, "additional_details": {}},
        )
        witness = Witness(
            case_participant=participant,
            side=data["side"],
            what_will_witness_prove=data.get("what_will_witness_prove", ""),
            additional_details=data["additional_details"],
            created_by=user,
            updated_by=user,
        )
        validated_save(witness)
    return participant


def add_poa_holder(case_or_draft_id, user, data):
    """Add a POA holder and one mandate per party they act for (spec 0021 §4.5).

    ``data`` is a validated ``PoaHolderCreateSerializer`` body. The holder is
    a new participant even when the filer is already a party of the case.
    Returns the holder and the new mandates.
    """
    get_case_type(case_or_draft_id, user)
    with editing_or_creating(case_or_draft_id, user) as case:
        correction.check_client_write(
            case,
            user,
            ParticipantRole.POA_HOLDER,
            correction.POA_FOR,
            data["represented_participant_ids"],
        )
        represented = _get_represented(case, data, "represented_participant_ids")
        holder = _create_participant(
            case, user, ParticipantRole.POA_HOLDER, {**data, "is_party_in_person": False}
        )
        mandates = []
        for party in represented:
            mandate = PoaMandate(
                case=case,
                poa_participant=holder,
                represented_participant=party,
                created_by=user,
                updated_by=user,
            )
            validated_save(mandate, renamed=MANDATE_FIELD_NAMES)
            mandates.append(mandate)
    return holder, mandates


def _get_represented(case, data, field):
    """Return the active participants of ``case`` listed in ``data[field]``, in the order given.

    ``PoaMandate.clean`` and ``Representation.clean`` check their roles and
    the rest.
    """
    case_participant_ids = data[field]
    found = CaseParticipant.objects.active().filter(case=case).in_bulk(case_participant_ids)
    if len(found) != len(case_participant_ids):
        raise errors.PARTICIPANT_NOT_ON_CASE.validation_error(
            {field: ["Must be active participants of the same case."]}
        )
    return [found[pk] for pk in case_participant_ids]


def get_mandate(poa_mandate_id, user, case_id=None):
    """Return an active mandate on one of ``user``'s cases (``case_id``, if given), or raise ``NotFound``."""
    return get_active_case_item(PoaMandate, poa_mandate_id, user, case_id)


def revoke_mandate(mandate, user):
    """Revoke a mandate (soft delete); a holder left acting for no one is removed too."""
    ensure_editable(mandate.case)
    with editing(mandate.case, user) as case:
        correction.check_client_write(
            case,
            user,
            ParticipantRole.POA_HOLDER,
            correction.POA_FOR,
            [mandate.represented_participant_id],
        )
        now = timezone.now()
        deactivate(mandate, user, revoked_at=now)
        holder = mandate.poa_participant
        if not holder.poa_mandates_held.active().exists():
            _remove(holder, user, now)


def add_advocate(case_or_draft_id, user, data):
    """Add an advocate for one or more clients, one representation each (spec 0021 §4.4).

    ``data`` is a validated ``AdvocateCreateSerializer`` body. Returns the new
    representations. In correction, an advocate for complainants whose own can
    no longer sign is taken whatever the scope (``correction.may_add_advocate``).
    """
    get_case_type(case_or_draft_id, user)
    advocate = AdvocateProfile.objects.filter(pk=data["advocate_id"]).first()
    if advocate is None:
        raise api_errors.DOES_NOT_EXIST.validation_error({"advocate_id": ["Advocate not found."]})
    with editing_or_creating(case_or_draft_id, user) as case:
        replacing = correction.may_add_advocate(case, data["client_participant_ids"])
        correction.check_client_write(
            case,
            user,
            ADVOCATES_PART,
            correction.ADVOCATES_FOR,
            data["client_participant_ids"],
            permitted=replacing,
        )
        clients = _get_represented(case, data, "client_participant_ids")
        representations = []
        for client in clients:
            representation = Representation(
                case=case,
                advocate=advocate,
                case_participant=client,
                created_by=user,
                updated_by=user,
            )
            validated_save(representation, renamed=REPRESENTATION_FIELD_NAMES)
            representations.append(representation)
    return representations


def get_representation(representation_id, user, case_id=None):
    """Return an active representation on one of ``user``'s cases (``case_id``, if given), or raise ``NotFound``."""
    return get_active_case_item(Representation, representation_id, user, case_id)


def end_representation(representation, user):
    """End a representation (soft delete); the row is kept as the record of who acted when.

    In correction, one whose advocate can no longer sign, or one added to
    replace such an advocate, is ended whatever the scope
    (``correction.may_end_representation``).
    """
    ensure_editable(representation.case)
    with editing(representation.case, user) as case:
        replacing = correction.may_end_representation(case, representation)
        correction.check_client_write(
            case,
            user,
            ADVOCATES_PART,
            correction.ADVOCATES_FOR,
            [representation.case_participant_id],
            permitted=replacing,
        )
        deactivate(representation, user, to_date=timezone.now())


def _create_participant(case, user, role, data):
    """Save a new participant in ``role`` on ``case``, with its contacts, in the caller's transaction."""
    participant = CaseParticipant(
        case=case,
        role=role,
        ordinal=next_ordinal(CaseParticipant.objects.active().filter(case=case, role=role)),
        is_party_in_person=data["is_party_in_person"],
        # Yes unless the filer says otherwise; recorded for an accused only.
        resides_within_jurisdiction=data.get(
            "resides_within_jurisdiction", True if role == ParticipantRole.ACCUSED else None
        ),
        party_in_person_affidavit=data.get("party_in_person_affidavit"),
        additional_details=data["additional_details"],
        created_by=user,
    )
    return _fill_participant(participant, user, data)


def _fill_participant(participant, user, data):
    """Make ``participant`` the person and institution ``data`` names, save it and its contacts.

    For a new participant, or one changing type, whose old contacts are gone.
    """
    case, role = participant.case, participant.role
    own_lists = {field: data[field] for field in CONTACT_LISTS if field in data}

    institution = None
    institution_lists = {}
    # The case's declaration for the institution's own contacts; ``None`` when
    # not sent (``_declare_institution_contacts``).
    institution_declared = None
    # Another representative of an institution already accused on the case.
    represented = (
        _accused_institution(case, data["institution_id"]) if "institution_id" in data else None
    )
    if represented is not None:
        institution = represented.institution
    elif "institution" in data:
        institution_fields = dict(data["institution"])
        institution_lists = {
            field: institution_fields.pop(field)
            for field in CONTACT_LISTS
            if field in institution_fields
        }
        # Not a field of the institution row.
        institution_declared = institution_fields.pop(INSTITUTION_DECLARATION, None)
        with errors_under("institution"):
            institution = _get_or_create_institution(user, institution_fields)

    # An individual complainant or POA holder has a permanent address on the
    # case: the one sent when it differs from their first address, else that one.
    permanent_address = None
    if role in PERMANENT_ADDRESS_ROLES and institution is None:
        permanent_address = _save_address(data.get("permanent_address"), user, "permanent_address")

    person = None
    if data["is_self"]:
        with errors_under("self"):
            person = get_or_create_self_person(user)
    elif "person" in data:
        with errors_under("person"):
            person = create_asserted_person(
                user,
                {
                    **data["person"],
                    "phone_number": next(iter(own_lists.get("mobile_numbers", [])), None),
                    "email_address": next(iter(own_lists.get("email_addresses", [])), None),
                },
                institution=institution,
                designation=data.get("designation"),
            )

    participant.person = person
    participant.institution = institution
    participant.poa_given = data.get("poa_given")
    participant.contact_details_unknown_declared = data.get(
        "contact_details_unknown_declared", False
    )
    # Declared below, once the institution's contacts are saved.
    participant.institution_contact_details_unknown_declared = False
    snapshot = _snapshot(person, data, institution)
    for field in SNAPSHOT_FIELDS:
        setattr(participant, field, snapshot.get(field))
    participant.updated_by = user
    if represented is not None:
        # The case's name for the institution, as its other participants have it.
        participant.entity_name_at_filing = represented.entity_name_at_filing
    validated_save(participant)
    # The person acting for an institution carries it on their own contacts.
    replace_contacts(case, user, own_lists, participant=participant, institution=institution)
    if permanent_address is not None:
        set_permanent_address(case, user, participant, permanent_address)
    if institution is not None:
        replace_contacts(
            case, user, institution_lists, institution=institution, path=("institution",)
        )
    if participant.role == ParticipantRole.ACCUSED and institution is not None:
        if institution_declared is None:
            # As the institution's other participants on the case hold it.
            others = _institution_accused(participant).exclude(pk=participant.pk)
            institution_declared = others.filter(
                institution_contact_details_unknown_declared=True
            ).exists()
        _declare_institution_contacts(
            case, user, participant, institution_declared, ("institution",)
        )
    return participant


def _institution_accused(participant):
    """Return the active accused participants of ``participant``'s institution on its case."""
    return CaseParticipant.objects.active().filter(
        case_id=participant.case_id,
        role=ParticipantRole.ACCUSED,
        institution_id=participant.institution_id,
    )


def _declare_institution_contacts(case, user, participant, declared, path):
    """Record whether an accused institution's contacts are declared unknown (PRD ACC-6/7).

    It is the case's answer for the institution, so every accused participant
    of the institution on the case is given ``declared``, as they share its
    name (``_align_representatives``). It holds only while the institution
    has no mobile number or email of its own on the case; otherwise the
    whole write is refused, with the error under ``path``, the field the
    request sent the institution's details in. Runs after the write, as a
    re-link merges contacts.
    """
    if declared and _institution_has_mobile_or_email(case, participant.institution_id):
        raise serializers.ValidationError(
            _under(path, {"contact_details_unknown_declared": [_contact_unknown_error()]})
        )
    for other in _institution_accused(participant).exclude(
        institution_contact_details_unknown_declared=declared
    ):
        other.institution_contact_details_unknown_declared = declared
        other.updated_by = user
        validated_save(other)
    participant.institution_contact_details_unknown_declared = declared


def _declaration_of_residents(participant):
    """Return the declaration of the others accused for ``participant``'s institution, or ``None``.

    ``None`` when there are none: the participant is the first accused for it
    on the case, so its own answer stands. Otherwise their shared answer, which
    ``_declare_institution_contacts`` keeps equal on every participant, is the
    institution's; a participant moved onto it takes it rather than replacing it.
    """
    residents = _institution_accused(participant).exclude(pk=participant.pk)
    if not residents.exists():
        return None
    return residents.filter(institution_contact_details_unknown_declared=True).exists()


def _institution_has_mobile_or_email(case, institution_id):
    """Return whether the institution has a mobile number or email of its own on ``case``."""
    return (
        CaseContact.objects.active()
        .filter(
            case=case,
            case_participant__isnull=True,
            institution_id=institution_id,
            contact_type__in=(ContactType.MOBILE_NUMBER, ContactType.EMAIL),
        )
        .exists()
    )


def _contact_unknown_error():
    return errors.coded(api_errors.INVALID, models.CONTACT_UNKNOWN_MESSAGE)


def _under(path, detail):
    """Return ``detail`` nested under each key of ``path`` in turn."""
    for key in reversed(path):
        detail = {key: detail}
    return detail


def _accused_institution(case, institution_id):
    """Return an active accused participant of ``case`` that is ``institution_id``, or raise 400."""
    found = (
        CaseParticipant.objects.active()
        .filter(case=case, role=ParticipantRole.ACCUSED, institution_id=institution_id)
        .select_related("institution")
        .order_by("ordinal")
        .first()
    )
    if found is None:
        raise api_errors.DOES_NOT_EXIST.validation_error(
            {"institution_id": ["No institution with this id is accused on this case."]}
        )
    return found


def _snapshot(person, data, institution=None):
    """Return the ``*_at_filing`` values for a new participant.

    Taken from the person when there is one. An institution is recorded by the
    name the filer entered, not the one stored for a reused institution; when
    the filer gave none, by the stored one, if ``institution`` has it.
    """
    sent = data.get("institution")
    snapshot = {}
    if sent is not None:
        name = (sent.get("entity_name") or "").strip()
        # Left out while drafting and not stored either, it is ``None``; the
        # completeness check asks for it.
        name = name or (institution.entity_name if institution else None) or None
        snapshot = {"entity_name_at_filing": name}
    if person is not None:
        return {
            **snapshot,
            "name_at_filing": person.name,
            "gender_at_filing": person.gender,
            "age_at_filing": person.current_age,
            "designation_at_filing": data.get("designation"),
        }
    return {
        **snapshot,
        "name_at_filing": snapshot["entity_name_at_filing"],
    }


def _may_change_person(participant, user):
    """Return whether ``user`` may change the participant's person row.

    Anyone filing the case may, until the person registers and claims the row;
    then only that user, an advocate actively representing the participant, or
    a filer who is themselves an active complainant on the case.
    """
    owner_id = participant.person.user_id
    return (
        owner_id in (None, user.pk)
        or participant.representations.active().filter(advocate__user=user).exists()
        or CaseParticipant.objects.active()
        .filter(case_id=participant.case_id, role=ParticipantRole.COMPLAINANT, person__user=user)
        .exists()
    )


def _lock_person(person_id):
    """Return the person row, locked until the caller's transaction ends.

    Taken after the case lock, never before, so writes on two cases sharing
    a person cannot deadlock.
    """
    return Person.objects.select_for_update().get(pk=person_id)


def _change_person(person, user, **fields):
    """Set ``fields`` on the person row, saving only what differs.

    The person row holds current data, so a party write may change it; the
    participant's ``*_at_filing`` snapshot is what the case keeps. Every
    filing showing this person shows these fields, so each one's cached
    preview is dropped (spec 0021 §6.1).
    """
    changed = {field: value for field, value in fields.items() if getattr(person, field) != value}
    if not changed:
        return
    for field, value in changed.items():
        setattr(person, field, value)
    person.updated_by = user
    person.save(update_fields=[*changed, "updated_by", "updated_at"])
    for case_id in person.case_participations.values_list("case_id", flat=True).distinct():
        clear_preview_cache(case_id)


def get_participant(case_participant_id, user, case_id=None):
    """Return an active participant on one of ``user``'s cases (``case_id``, if given), or raise ``NotFound``."""
    return get_active_case_item(CaseParticipant, case_participant_id, user, case_id)


def update_participant(participant, user, data):
    """Change the case's copy of a party's details, and an individual's permanent address.

    ``data`` is a validated ``ParticipantUpdateSerializer`` body. The
    ``*_at_filing`` snapshot is changed on the participant; the institution
    row never is. ``permanent_address`` (an individual complainant or POA
    holder) is the case's, a contact (``contacts.set_permanent_address``);
    ``null`` makes it the participant's first address again, as when none is
    sent on create, and is ignored for a party that has no permanent address.
    ``disability_status`` (anyone with a person) is set on the person; once
    another user has claimed the person, only they or their advocate on this
    case may change it.
    ``mobile_numbers``, ``email_addresses`` and ``addresses`` each replace the
    participant's list; inside ``institution``, the institution's own in this
    case (``contacts.replace_contacts``). A witness's side, statement and
    ``additional_details`` are on its ``Witness`` row.
    ``institution`` re-links an institution participant (``_relink_institution``);
    switching between an individual and an institution is a remove and re-add.
    """
    ensure_editable(participant.case)
    data = dict(data)
    institution_fields = data.pop("institution", None)
    institution_lists = {}
    # The case's declaration for an accused institution's own contacts, and
    # the field it was sent in (``_declare_institution_contacts``).
    institution_declared = None
    declared_in = []
    if institution_fields is not None:
        institution_fields = dict(institution_fields)
        institution_lists = {
            field: institution_fields.pop(field)
            for field in CONTACT_LISTS
            if field in institution_fields
        }
        if INSTITUTION_DECLARATION in institution_fields:
            institution_declared = institution_fields.pop(INSTITUTION_DECLARATION)
            declared_in.append("institution")
    # The institution's own lists, sent without re-linking it, or inside
    # ``institution``; reported under whichever field carried them.
    institution_contacts = data.pop("institution_contacts", None)
    institution_lists_field = "institution"
    if institution_contacts is not None:
        institution_contacts = dict(institution_contacts)
        if INSTITUTION_DECLARATION in institution_contacts:
            institution_declared = institution_contacts.pop(INSTITUTION_DECLARATION)
            declared_in.append("institution_contacts")
    sent_twice = set(institution_contacts or {}) & set(institution_lists)
    if institution_contacts is not None:
        institution_lists_field = "institution_contacts"
        institution_lists = {**institution_lists, **institution_contacts}
    own_lists = {field: data.pop(field) for field in CONTACT_LISTS if field in data}
    # Fields of the person row, not the participant.
    person_fields = {field: data.pop(field) for field in ("disability_status",) if field in data}
    sends_permanent_address = "permanent_address" in data
    permanent_address_fields = data.pop("permanent_address", None)
    has_permanent_address = (
        participant.role in PERMANENT_ADDRESS_ROLES
        and participant.person_id
        and not participant.institution_id
    )
    if sends_permanent_address and permanent_address_fields is None and not has_permanent_address:
        # Clearing what the party cannot have changes nothing.
        sends_permanent_address = False
    is_witness = participant.role == ParticipantRole.WITNESS
    witness_fields = {
        field: data.pop(field) for field in ("side", "what_will_witness_prove") if field in data
    }
    if is_witness and "additional_details" in data:
        witness_fields["additional_details"] = data.pop("additional_details")
    problems = {}
    if not is_witness:
        problems.update(
            {
                field: [errors.coded(errors.FIELD_NOT_APPLICABLE, "Only for a witness.")]
                for field in witness_fields
            }
        )
    if participant.role not in INSTITUTION_ROLES and "is_party_in_person" in data:
        problems["is_party_in_person"] = [
            errors.coded(errors.FIELD_NOT_APPLICABLE, "Only for a complainant or an accused.")
        ]
    if data.get("poa_given") is not None and not (
        participant.role == ParticipantRole.COMPLAINANT and not participant.institution_id
    ):
        problems["poa_given"] = [errors.coded(errors.FIELD_NOT_APPLICABLE, POA_GIVEN_MESSAGE)]
    for field in ("resides_within_jurisdiction", "contact_details_unknown_declared"):
        if participant.role != ParticipantRole.ACCUSED and field in data:
            problems[field] = [errors.coded(errors.FIELD_NOT_APPLICABLE, "Only for an accused.")]
    if participant.role != ParticipantRole.COMPLAINANT and "party_in_person_affidavit" in data:
        problems["party_in_person_affidavit"] = [
            errors.coded(errors.FIELD_NOT_APPLICABLE, COMPLAINANT_ONLY_MESSAGE)
        ]
    # In a correction a complainant's advocates go with the change (``_change_in_person``).
    ends_advocates = (
        participant.role == ParticipantRole.COMPLAINANT
        and participant.case.status == CaseStatus.PENDING_CORRECTION
    )
    if (
        data.get("is_party_in_person")
        and not ends_advocates
        and participant.representations.active().exists()
    ):
        problems["is_party_in_person"] = [
            errors.coded(errors.PARTY_IN_PERSON, models.PARTY_HAS_ADVOCATES_MESSAGE)
        ]
    if "designation_at_filing" in data and not (
        is_witness or (participant.person_id and participant.institution_id)
    ):
        problems["designation_at_filing"] = [
            errors.coded(errors.FIELD_NOT_APPLICABLE, DESIGNATION_NOT_ALLOWED_MESSAGE)
        ]
    if institution_fields is not None and not participant.institution_id:
        problems["institution"] = [
            errors.coded(errors.FIELD_NOT_APPLICABLE, INSTITUTION_SWITCH_MESSAGE)
        ]
    if institution_contacts is not None and not participant.institution_id:
        problems["institution_contacts"] = [
            errors.coded(errors.FIELD_NOT_APPLICABLE, INSTITUTION_ONLY_MESSAGE)
        ]
    elif sent_twice:
        problems["institution_contacts"] = [
            errors.coded(api_errors.INVALID, INSTITUTION_CONTACTS_TWICE_MESSAGE)
        ]
    elif len(declared_in) > 1:
        problems["institution_contacts"] = _under(
            (INSTITUTION_DECLARATION,),
            [errors.coded(api_errors.INVALID, INSTITUTION_DECLARATION_TWICE_MESSAGE)],
        )
    if (
        declared_in
        and participant.institution_id
        and participant.role != ParticipantRole.ACCUSED
        and declared_in[0] not in problems
    ):
        problems[declared_in[0]] = _under(
            (INSTITUTION_DECLARATION,),
            [errors.coded(errors.FIELD_NOT_APPLICABLE, models.INSTITUTION_CONTACT_UNKNOWN_MESSAGE)],
        )
    problems.update(_contact_problems(participant, own_lists, data))
    if person_fields:
        if not participant.person_id:
            problems["disability_status"] = [
                errors.coded(errors.FIELD_NOT_APPLICABLE, PERSON_ONLY_MESSAGE)
            ]
        elif not _may_change_person(participant, user):
            problems["disability_status"] = [
                errors.coded(errors.FIELD_NOT_APPLICABLE, PERSON_OF_ANOTHER_USER_MESSAGE)
            ]
    if sends_permanent_address and not has_permanent_address:
        problems["permanent_address"] = [
            errors.coded(errors.FIELD_NOT_APPLICABLE, PERMANENT_ADDRESS_MESSAGE)
        ]
    if not participant.institution_id:
        if "entity_name_at_filing" in data:
            problems["entity_name_at_filing"] = [
                errors.coded(errors.FIELD_NOT_APPLICABLE, INSTITUTION_DETAILS_NOT_ALLOWED_MESSAGE)
            ]
    elif not participant.person_id:
        # An institution alone is named by the institution's name, so the two
        # stay the same: one sent sets both, and both sent must agree.
        if "name_at_filing" in data and "entity_name_at_filing" in data:
            if data["name_at_filing"] != data["entity_name_at_filing"]:
                problems["entity_name_at_filing"] = [
                    errors.coded(api_errors.INVALID, INSTITUTION_NAMES_DIFFER_MESSAGE)
                ]
        elif "name_at_filing" in data:
            data["entity_name_at_filing"] = data["name_at_filing"]
        elif "entity_name_at_filing" in data:
            data["name_at_filing"] = data["entity_name_at_filing"]
    if problems:
        raise serializers.ValidationError(problems)

    with editing(participant.case, user) as case:
        # Read again under the case lock: a concurrent removal is not undone.
        participant = get_participant(participant.pk, user)
        _change_in_person(case, participant, user, data)
        _change_poa_given(case, participant, user, data)
        correction.check_write(
            case, user, participant.role, whole=True, records=_court_records(participant)
        )
        if person_fields:
            # The person may be on other cases, which this case's lock does
            # not serialise.
            participant.person = _lock_person(participant.person_id)
        old_institution_id = participant.institution_id
        if institution_fields is not None:
            if _identified_by_nothing(participant.institution, institution_fields):
                _edit_institution(participant, user, institution_fields, data)
            else:
                _relink_institution(participant, user, institution_fields, data)
        for field, value in data.items():
            setattr(participant, field, value)
        participant.updated_by = user
        validated_save(participant)
        relinked = participant.institution_id != old_institution_id
        # Read before the others of the old institution follow, so that the ones
        # already on the new institution are the only ones found.
        resident_declared = (
            _declaration_of_residents(participant)
            if relinked and participant.role == ParticipantRole.ACCUSED
            else None
        )
        # Only once the participant's rules allow the new institution.
        if relinked:
            move_institution_contacts(
                case,
                user,
                old_institution_id,
                participant.institution,
                replaced={CONTACT_LISTS[field] for field in institution_lists},
            )
        if old_institution_id:
            _align_representatives(participant, user, old_institution_id)
        if participant.person_id:
            replace_contacts(
                case, user, own_lists, participant=participant, institution=participant.institution
            )
        # After the addresses change: ``null`` means the first address, and a
        # permanent address that has become the first one is no longer stored.
        if has_permanent_address and (sends_permanent_address or "addresses" in own_lists):
            permanent_address = (
                _save_address(permanent_address_fields, user, "permanent_address")
                if sends_permanent_address
                else KEEP_PERMANENT_ADDRESS
            )
            set_permanent_address(case, user, participant, permanent_address)
        if participant.institution_id:
            replace_contacts(
                case,
                user,
                institution_lists,
                institution=participant.institution,
                path=(institution_lists_field,),
            )
        # Whenever the institution's declaration, its contacts or the
        # institution itself may have changed. A declaration sent wins. Left
        # out, the answer is the institution's on the case: that of those
        # already accused for the institution a re-link moves to, else the
        # participant's own, kept through the re-link.
        if participant.role == ParticipantRole.ACCUSED and (
            declared_in or institution_lists or institution_fields is not None
        ):
            if institution_declared is None:
                institution_declared = (
                    resident_declared
                    if resident_declared is not None
                    else participant.institution_contact_details_unknown_declared
                )
            _declare_institution_contacts(
                case,
                user,
                participant,
                institution_declared,
                (declared_in[0] if declared_in else institution_lists_field,),
            )
        if person_fields:
            _change_person(participant.person, user, **person_fields)
        if witness_fields:
            _update_witness(participant, user, witness_fields)
    return participant


def switch_participant(participant, user, data):
    """Turn an individual party into an institution, or the reverse, in a correction (#572).

    ``data`` is a validated ``ParticipantSwitchSerializer`` body: the party as
    it would be added anew. The court must have flagged the party's type
    (``LIT-2``, ``ACC-1``) or opened its section. The participant keeps its id
    and ordinal, so its advocates and documents, and the court's refs to it,
    still hold. What belonged to the old type goes: the details, the contacts,
    the power of attorney it gave, with its document, and the addresses chosen
    for its processes, which are the state's defaults again. A complainant who
    is now an individual may answer whether they gave one. The person and
    institution rows are left as they are, as other cases may share them.
    """
    ensure_editable(participant.case)
    data = dict(data)
    litigant_type = data.pop("litigant_type")
    with editing(participant.case, user) as case:
        # Read again under the case lock: a concurrent removal is not undone.
        participant = get_participant(participant.pk, user)
        _check_switch(case, participant, litigant_type)
        _change_in_person(case, participant, user, data)
        correction.check_write(
            case, user, participant.role, whole=True, records=_court_records(participant)
        )
        _end_power_of_attorney(participant, user)
        if participant.role == ParticipantRole.COMPLAINANT:
            correction.set_open_for(
                case, correction.POA_FOR, participant.pk, bool(data.get("poa_given"))
            )
            if litigant_type == LitigantType.INDIVIDUAL:
                correction.require_field(
                    case, participant.role, "poa_given", participant.ordinal - 1
                )
        old_rows = list(owner_rows(case, participant=participant))
        if participant.institution_id:
            old_rows += owner_rows(case, institution=participant.institution)
        for row in old_rows:
            drop(case, row, user)
        UpfrontProcessChoice.objects.filter(case_participant=participant).delete()
        for field in KEPT_ON_SWITCH:
            if field in data:
                setattr(participant, field, data[field])
        participant = _fill_participant(participant, user, data)
        _check_not_own_advocate(participant)
    return participant


def _change_in_person(case, participant, user, data):
    """Carry out what a complainant's new ``is_party_in_person`` answer means, in a correction (#573).

    Only a flag on the answer itself (``LIT-1``), or its section, opens it.
    One who now appears in person needs the affidavit (``LIT-27``), and their
    advocates and vakalatnama go. One who no longer does loses the affidavit,
    in ``data``, and may be given advocates and a vakalatnama. The caller saves
    ``data``. Outside correction the filer makes each change separately.
    """
    in_person = data.get("is_party_in_person", participant.is_party_in_person)
    if (
        case.status != CaseStatus.PENDING_CORRECTION
        or participant.role != ParticipantRole.COMPLAINANT
        or in_person == participant.is_party_in_person
    ):
        return
    correction.check_field_open(
        case, participant.role, "is_party_in_person", participant.ordinal - 1
    )
    correction.set_open_for(case, correction.ADVOCATES_FOR, participant.pk, not in_person)
    if not in_person:
        data["party_in_person_affidavit"] = None
        return
    if not has_visible_text(
        data.get("party_in_person_affidavit", participant.party_in_person_affidavit)
    ):
        raise api_errors.REQUIRED.validation_error(
            {"party_in_person_affidavit": [IN_PERSON_AFFIDAVIT_MESSAGE]}
        )
    representations = list(participant.representations.active())
    if representations and correction.section_open(case, ADVOCATES_PART):
        # Their removal answers the court's flags on the advocates.
        correction.check_write(case, user, ADVOCATES_PART, whole=True)
    now = timezone.now()
    for representation in representations:
        deactivate(representation, user, to_date=now)
    for document in participant.documents.active().filter(document_type=DocumentType.VAKALATNAMA):
        deactivate(document, user)


def _change_poa_given(case, participant, user, data):
    """Carry out what a complainant's new ``poa_given`` answer means, in a correction (#561).

    Only a flag on the answer itself (``LIT-10``), or its section, opens it.
    One who now gave a power of attorney may be given a holder, with the
    holder's ID card and the POA document. For one who no longer did, it ends.
    Not answered counts as no. A no sent again where the answer is open also
    ends one left from a case filed with a no and a holder, before that was
    refused (``filing.validation_errors``). Outside correction the filer makes
    each change separately.
    """
    if (
        case.status != CaseStatus.PENDING_CORRECTION
        or participant.role != ParticipantRole.COMPLAINANT
    ):
        return
    given = bool(data.get("poa_given", participant.poa_given))
    if given == bool(participant.poa_given):
        if data.get("poa_given") is False and correction.field_open(
            case, participant.role, "poa_given", participant.ordinal - 1
        ):
            _end_power_of_attorney(participant, user)
        return
    correction.check_field_open(case, participant.role, "poa_given", participant.ordinal - 1)
    correction.set_open_for(case, correction.POA_FOR, participant.pk, given)
    if not given:
        _end_power_of_attorney(participant, user)


def _end_power_of_attorney(participant, user):
    """Revoke the mandates ``participant`` gave and remove its POA document.

    A holder left acting for no one goes too (``_end_mandates``).
    """
    _end_mandates(
        PoaMandate.objects.active().filter(represented_participant=participant),
        user,
        timezone.now(),
    )
    for document in participant.documents.active().filter(document_type=DocumentType.POA_DOCUMENT):
        deactivate(document, user)


def _check_switch(case, participant, litigant_type):
    """Raise unless ``participant`` may become a ``litigant_type`` now."""
    problem = None
    if participant.role not in INSTITUTION_ROLES:
        problem = SWITCH_ROLE_MESSAGE
    elif case.status != CaseStatus.PENDING_CORRECTION:
        problem = SWITCH_IN_CORRECTION_MESSAGE
    elif participant.litigant_type == litigant_type:
        problem = ALREADY_OF_TYPE_MESSAGE
    else:
        correction.check_field_open(
            case, participant.role, "litigant_type", participant.ordinal - 1
        )
        if (
            participant.institution_id
            and participant.role == ParticipantRole.ACCUSED
            and _institution_accused(participant).exclude(pk=participant.pk).exists()
        ):
            problem = SWITCH_REPRESENTATIVES_MESSAGE
    if problem:
        raise errors.FIELD_NOT_APPLICABLE.validation_error({"litigant_type": [problem]})


def _check_not_own_advocate(participant):
    """Refuse a party whose new person is one of the advocates it keeps."""
    user_id = participant.person.user_id if participant.person_id else None
    if user_id and participant.representations.active().filter(advocate__user_id=user_id).exists():
        raise errors.SELF_REPRESENTATION.validation_error(
            {"self": [models.ADVOCATE_FOR_SELF_MESSAGE]}
        )


def _relink_institution(participant, user, fields, data):
    """Point ``participant`` at the institution ``fields`` names, resolved as on create.

    An existing institution with the PAN or CIN is linked, otherwise a new one
    is created. Neither the old nor the matched institution is changed, and
    nor is the person acting for it: other cases may share them. The
    participant keeps its id, so its advocates, mandates, documents and
    contacts stay linked.

    The institution's name is taken from the ``institution`` sent, as on
    create, unless the same request sets ``entity_name_at_filing`` or
    ``name_at_filing``. A person acting for the institution keeps their own
    name.
    """
    with errors_under("institution"):
        participant.institution = _get_or_create_institution(user, fields)
    _name_from(participant, fields, data)


def _get_or_create_institution(user, fields):
    """Return the institution ``fields`` name, filling a matched one's missing type and name.

    The institution row is shared by every filing that names its PAN or CIN,
    and each shows its type and name, so filling them drops each one's cached
    preview, as a change to a person does (``_change_person``; spec 0021 §6.1).
    """
    institution = get_or_create_institution(user, fields)
    if fill_missing_details(institution, user, fields):
        case_ids = institution.case_participations.values_list("case_id", flat=True).distinct()
        for case_id in case_ids:
            clear_preview_cache(case_id)
    return institution


def _identified_by_nothing(institution, fields):
    """Return whether neither ``institution`` nor ``fields`` has a PAN or CIN.

    Such an institution can never be matched by another filing, so it is this
    case's alone and may be edited in place.
    """
    return not any(
        (
            institution.pan,
            institution.cin,
            normalize_identifier(fields.get("pan")),
            normalize_identifier(fields.get("cin")),
        )
    )


def _edit_institution(participant, user, fields, data):
    """Change the participant's institution, one no other filing can share, in place.

    Its type, name and skip declaration become those sent, for every
    participant linked to it; it keeps its id. One left out is kept, and
    ``null`` clears it. The name is the case's too, as on a re-link.
    """
    institution = participant.institution
    changed = {field: fields[field] for field in INSTITUTION_DETAILS if field in fields}
    if changed:
        with errors_under("institution"):
            for field, value in changed.items():
                setattr(institution, field, value)
            institution.updated_by = user
            institution.save()
    _name_from(participant, fields, data)


def _name_from(participant, fields, data):
    """Name the participant after the institution's name sent, unless the request names it itself.

    A blank name is the institution's stored one, if it has one. With no
    ``entity_name`` sent, the case's names for it are kept.
    """
    if "entity_name" not in fields:
        return
    snapshot = _snapshot(None, {"institution": fields}, participant.institution)
    if participant.person_id is not None:
        snapshot = {"entity_name_at_filing": snapshot["entity_name_at_filing"]}
    for field, value in snapshot.items():
        data.setdefault(field, value)


def _align_representatives(participant, user, old_institution_id):
    """Keep every participant of the participant's former institution in step with it.

    The others summoned for the same institution (spec 0020 §4.2) follow a
    re-link to the new institution, and take the case's name for it; one with
    no person is named after it too.
    """
    others = (
        CaseParticipant.objects.active()
        .filter(case_id=participant.case_id, institution_id=old_institution_id)
        .exclude(pk=participant.pk)
    )
    for other in others:
        wanted = {
            "institution_id": participant.institution_id,
            "entity_name_at_filing": participant.entity_name_at_filing,
        }
        if other.person_id is None:
            wanted["name_at_filing"] = participant.entity_name_at_filing
        changed = {
            field: value for field, value in wanted.items() if getattr(other, field) != value
        }
        if not changed:
            continue
        for field, value in changed.items():
            setattr(other, field, value)
        other.updated_by = user
        validated_save(other)


def _contact_problems(participant, own_lists, data):
    """Return the problems with the person's own contacts a PATCH sends, as ``{field: …}``.

    Only a person has contacts of their own; an institution's go under
    ``institution`` or ``institution_contacts``, and so does the declaration
    that they are unknown (``_declare_institution_contacts``). A person's own
    can be declared unknown only while no mobile number or email of their own
    is left; an institution's contacts do not count for them.
    """
    problems = {}
    if not participant.person_id:
        for field in own_lists:
            problems[field] = [
                errors.coded(errors.FIELD_NOT_APPLICABLE, INSTITUTION_CONTACTS_MESSAGE)
            ]
        # Whatever the value: a ``false`` here would otherwise be accepted
        # and leave the institution's declaration as it was.
        if "contact_details_unknown_declared" in data:
            problems["contact_details_unknown_declared"] = [
                errors.coded(errors.FIELD_NOT_APPLICABLE, models.PERSON_CONTACT_UNKNOWN_MESSAGE)
            ]
        return problems
    declared = data.get(
        "contact_details_unknown_declared", participant.contact_details_unknown_declared
    )
    if declared and _has_mobile_or_email(participant, own_lists):
        problems["contact_details_unknown_declared"] = [_contact_unknown_error()]
    return problems


def _has_mobile_or_email(participant, own_lists):
    """Return whether the person has a mobile number or email of their own once the lists apply."""
    own, _ = contacts_of(participant)
    for field, contact_type in CONTACT_LISTS.items():
        if contact_type == models.ContactType.ADDRESS:
            continue
        if field in own_lists:
            if own_lists[field]:
                return True
        elif any(row.contact_type == contact_type for row in own):
            return True
    return False


def _update_witness(participant, user, fields):
    """Apply ``fields``, by the API's names, to the participant's ``Witness`` row."""
    witness = participant.witness
    for field, value in fields.items():
        setattr(witness, field, value)
    witness.updated_by = user
    validated_save(witness)


def remove_participant(participant, user):
    """Remove a party from its case (soft delete) and end what depended on them.

    The remaining participants of the role are renumbered 1…n. The party's
    representations end, and every mandate they hold or are represented by is
    revoked; a POA holder left with no active mandate is removed in turn, as
    they no longer act for anyone.
    """
    ensure_editable(participant.case)
    with editing(participant.case, user) as case:
        if participant.role == ParticipantRole.POA_HOLDER:
            represented = participant.poa_mandates_held.active().values_list(
                "represented_participant", flat=True
            )
            correction.check_client_write(
                case, user, participant.role, correction.POA_FOR, represented
            )
        else:
            correction.check_write(case, user, participant.role, whole=True)
        # Read again under the case lock, so a second removal finds nothing.
        _remove(get_participant(participant.pk, user), user, timezone.now())


def _court_records(participant):
    """Return the court's record indexes of the party whose values ``participant`` holds.

    A party's index is its place among its role's active parties (spec 0024
    #3.2: accused 2 is ``1``). A POA holder's values sit on the record of each
    complainant they act for.
    """
    if participant.role != ParticipantRole.POA_HOLDER:
        return (participant.ordinal - 1,)
    ordinals = (
        participant.poa_mandates_held.active()
        .filter(represented_participant__is_active=True)
        .values_list("represented_participant__ordinal", flat=True)
        .order_by("represented_participant__ordinal")
        .distinct()
    )
    return tuple(ordinal - 1 for ordinal in ordinals)


def _remove(participant, user, now):
    """Remove ``participant`` and end what depended on them, within the caller's transaction.

    Documents linked to them (an identity proof, a vakalatnama) stay on the
    case, unlinked, as when a document's evidence is removed. A POA holder's ID
    card goes with them in a correction, where the filer could not remove it.
    """
    deactivate(participant, user, end_date=now)
    _renumber(participant.case_id, participant.role, user)
    if (
        participant.role == ParticipantRole.POA_HOLDER
        and participant.case.status == CaseStatus.PENDING_CORRECTION
    ):
        for document in participant.documents.active().filter(
            document_type=DocumentType.IDENTITY_PROOF
        ):
            deactivate(document, user)
    unlink(participant.documents.active(), "case_participant", user)

    for representation in participant.representations.active():
        deactivate(representation, user, to_date=now)

    _end_mandates(
        PoaMandate.objects.active().filter(
            Q(poa_participant=participant) | Q(represented_participant=participant)
        ),
        user,
        now,
        removed=participant,
    )


def _end_mandates(mandates, user, now, *, removed=None):
    """Revoke ``mandates``, and remove each holder left acting for no one.

    ``removed`` is a holder already being removed.
    """
    holders = {}
    for mandate in mandates.select_related("poa_participant"):
        deactivate(mandate, user, revoked_at=now)
        if removed is None or mandate.poa_participant_id != removed.pk:
            holders[mandate.poa_participant_id] = mandate.poa_participant
    for holder in holders.values():
        if holder.is_active and not holder.poa_mandates_held.active().exists():
            _remove(holder, user, now)


def _renumber(case_id, role, user):
    """Number the active participants of ``role`` 1…n, keeping their order.

    Ascending order means each target ordinal is already free, so the
    unique-active-ordinal constraint holds after every single update.
    """
    remaining = CaseParticipant.objects.active().filter(case_id=case_id, role=role)
    for ordinal, other in enumerate(remaining.order_by("ordinal"), start=1):
        if other.ordinal != ordinal:
            other.ordinal = ordinal
            other.updated_by = user
            other.save(update_fields=["ordinal", "updated_by", "updated_at"])
