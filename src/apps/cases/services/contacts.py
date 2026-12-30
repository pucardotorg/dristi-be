"""Mobile numbers, emails and addresses of a case's parties (spec 0020 §4.6).

Each is a ``CaseContact`` row of the case. A participant's own rows carry the
participant (and, for the person acting for an institution, the institution
too); an institution's own rows carry the institution and no participant, so
a shared institution keeps separate contacts in every case.

A list sent in a party write replaces the owner's active rows of that type.
Until the case is first filed its rows are a working copy, changed in place
(``is_working_copy``); once filed, only a correction writes, and the old rows
are deactivated and new ones created. ``Address`` rows themselves are never
changed: identical addresses share one row (spec 0020 §7).
"""

from collections import defaultdict

from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers
from rest_framework.fields import get_error_detail

from apps.address.models import Address

from .. import errors
from ..models import CaseContact, ContactType
from .services import deactivate, validated_save

# A contact list's request field, and the type of row it holds.
CONTACT_LISTS = {
    "mobile_numbers": ContactType.MOBILE_NUMBER,
    "email_addresses": ContactType.EMAIL,
    "addresses": ContactType.ADDRESS,
}


def load_contacts(participants):
    """Attach each participant's active contacts, and its institution's in its case.

    Sets ``own_contacts`` and ``institution_contacts`` on every participant,
    with one query for all of them. Returns ``participants`` as a list.
    """
    participants = list(participants)
    if not participants:
        return participants
    own = defaultdict(list)
    of_institution = defaultdict(list)
    rows = (
        CaseContact.objects.active()
        .filter(case_id__in={participant.case_id for participant in participants})
        .select_related("address")
        .order_by("contact_type", "ordinal")
    )
    for row in rows:
        if row.case_participant_id:
            own[row.case_participant_id].append(row)
        else:
            of_institution[row.case_id, row.institution_id].append(row)
    for participant in participants:
        participant.own_contacts = own[participant.pk]
        participant.institution_contacts = (
            of_institution[participant.case_id, participant.institution_id]
            if participant.institution_id
            else []
        )
    return participants


def contacts_of(participant):
    """Return ``(own, institution's)`` active contacts, loading them if not yet attached."""
    if not hasattr(participant, "own_contacts"):
        load_contacts([participant])
    return participant.own_contacts, participant.institution_contacts


def first(contacts, contact_type):
    """Return the primary (first) contact of ``contact_type`` in ``contacts``, or ``None``."""
    return next((row for row in contacts if row.contact_type == contact_type), None)


def owner_rows(case, *, participant=None, institution=None):
    """Return the active contacts of one owner: a participant, else an institution in ``case``."""
    rows = CaseContact.objects.active().filter(case=case)
    if participant is not None:
        return rows.filter(case_participant=participant)
    return rows.filter(case_participant__isnull=True, institution=institution)


def save_addresses(addresses, user, path):
    """Store each address sent, reusing identical rows; return them in order.

    ``path`` is where the list was sent, e.g. ``("institution", "addresses")``.
    Two entries that store as the same address are refused at the second.
    """
    saved = []
    problems = {}
    for index, fields in enumerate(addresses):
        try:
            address, _ = Address.objects.get_or_create_address(created_by=user, **fields)
        except DjangoValidationError as exc:
            problems[index] = get_error_detail(exc)
            continue
        if any(address.pk == other.pk for other in saved):
            problems[index] = [errors.coded(errors.DUPLICATE_CONTACT)]
        saved.append(address)
    if problems:
        raise serializers.ValidationError(_nested(path, problems))
    return saved


def replace_contacts(case, user, lists, *, participant=None, institution=None, path=()):
    """Make the lists in ``lists`` the owner's contacts, in order; lists left out are kept.

    The owner is ``participant`` (with ``institution`` too for the person
    acting for one), or ``institution`` alone for an institution's own. A list
    equal to the current one changes nothing.
    """
    for field, contact_type in CONTACT_LISTS.items():
        if field not in lists:
            continue
        if contact_type == ContactType.ADDRESS:
            wanted = save_addresses(lists[field], user, (*path, field))
            key = "address_id"
        else:
            wanted = lists[field]
            key = "value"
        current = list(
            owner_rows(case, participant=participant, institution=institution)
            .filter(contact_type=contact_type)
            .order_by("ordinal")
        )
        wanted_keys = [item.pk if key == "address_id" else item for item in wanted]
        if [getattr(row, key) for row in current] == wanted_keys:
            continue
        new_row = {
            "case": case,
            "case_participant": participant,
            "institution": institution,
            "contact_type": contact_type,
        }
        if is_working_copy(case):
            _rewrite_in_place(current, wanted_keys, key, user, new_row)
            continue
        for row in current:
            deactivate(row, user)
        for ordinal, item_key in enumerate(wanted_keys, start=1):
            validated_save(
                CaseContact(
                    **new_row, ordinal=ordinal, created_by=user, updated_by=user, **{key: item_key}
                )
            )


def is_working_copy(case):
    """Whether the case's contacts are changed in place: it has never been filed."""
    return case.filed_at is None


def drop(case, row, user):
    """Remove one contact: deleted on a case never filed, else deactivated and kept."""
    if is_working_copy(case):
        row.delete()
    else:
        deactivate(row, user)


# Where a row moving to a new position waits, so two rows never hold one
# position at once (the ordinal is unique per owner and type).
_PARKED_ORDINAL = 1000


def _rewrite_in_place(current, wanted_keys, key, user, new_row):
    """Make ``current`` hold ``wanted_keys`` in order, reusing rows (``key`` is
    ``value`` or ``address_id``).

    A row already holding a wanted value keeps it and only moves; the others
    take the remaining values; rows left over are deleted and missing ones
    created. Each value is held by at most one row throughout, so the
    per-owner uniqueness of values holds at every save; ordinals that change
    are parked first, so it holds for positions too.
    """
    kept = {getattr(row, key): row for row in current if getattr(row, key) in wanted_keys}
    spare = [row for row in current if getattr(row, key) not in kept]
    planned = []  # (row or None, ordinal, key value)
    for ordinal, item_key in enumerate(wanted_keys, start=1):
        row = kept.get(item_key) or (spare.pop(0) if spare else None)
        planned.append((row, ordinal, item_key))
    for row in spare:
        row.delete()
    moving = [(row, ordinal) for row, ordinal, _ in planned if row and row.ordinal != ordinal]
    for index, (row, _) in enumerate(moving):
        row.ordinal = _PARKED_ORDINAL + index
        row.save(update_fields=["ordinal", "updated_at"])
    for row, ordinal, item_key in planned:
        if row is None:
            validated_save(
                CaseContact(
                    **new_row, ordinal=ordinal, created_by=user, updated_by=user, **{key: item_key}
                )
            )
        elif (row.ordinal, getattr(row, key)) != (ordinal, item_key):
            row.ordinal = ordinal
            setattr(row, key, item_key)
            row.updated_by = user
            validated_save(row, update_fields=["ordinal", key, "updated_by", "updated_at"])


def add_contact(participant, contact_type, value, user):
    """Add one mobile number, email or address to a participant's record on its case.

    ``value`` is the number or email, or for ``ADDRESS`` the address's fields.
    It goes on the participant's own contacts, or for an institution with no
    person acting for it on the institution's (spec 0020 §4.6), after those
    already there; an equal active contact is reused. Returns the stored
    value, or the address's id. A malformed value raises Django's
    ``ValidationError``.
    """
    owner = (
        {"participant": participant}
        if participant.person_id or not participant.institution_id
        else {"institution": participant.institution}
    )
    rows = owner_rows(participant.case, **owner).filter(contact_type=contact_type)
    if contact_type == ContactType.ADDRESS:
        address, _ = Address.objects.get_or_create_address(created_by=user, **value)
        stored, match = address.pk, {"address": address}
    else:
        stored, match = value, {"value": value}
    if not rows.filter(**match).exists():
        last = rows.order_by("-ordinal").values_list("ordinal", flat=True).first() or 0
        row = CaseContact(
            case=participant.case,
            case_participant=owner.get("participant"),
            institution=participant.institution if participant.institution_id else None,
            contact_type=contact_type,
            ordinal=last + 1,
            created_by=user,
            updated_by=user,
            **match,
        )
        row.full_clean()
        row.save()
    return stored


# Pass to ``set_permanent_address`` to keep the stored one, unless it is now the first address.
KEEP_PERMANENT_ADDRESS = object()


def set_permanent_address(case, user, participant, address):
    """Make ``address`` the participant's permanent address on ``case``.

    It is stored only while it differs from their first address: ``None``, or
    the first address itself, leaves no row, and the first address is then
    their permanent one too (PRD LIT-8, LIT-15). ``KEEP_PERMANENT_ADDRESS``
    keeps the stored one. Call it after the addresses change, so a permanent
    address that has become the first is dropped.
    """
    rows = list(
        owner_rows(case, participant=participant)
        .filter(contact_type__in=(ContactType.ADDRESS, ContactType.PERMANENT_ADDRESS))
        .order_by("ordinal")
    )
    first_id = next(
        (row.address_id for row in rows if row.contact_type == ContactType.ADDRESS), None
    )
    current = next((row for row in rows if row.contact_type == ContactType.PERMANENT_ADDRESS), None)
    if address is KEEP_PERMANENT_ADDRESS:
        wanted_id = current.address_id if current else None
    else:
        wanted_id = address.pk if address is not None else None
    if wanted_id == first_id:
        wanted_id = None
    if (current.address_id if current else None) == wanted_id:
        return
    if current is not None and wanted_id is not None and is_working_copy(case):
        current.address_id = wanted_id
        current.updated_by = user
        validated_save(current, update_fields=["address", "updated_by", "updated_at"])
        return
    if current is not None:
        drop(case, current, user)
    if wanted_id is not None:
        validated_save(
            CaseContact(
                case=case,
                case_participant=participant,
                contact_type=ContactType.PERMANENT_ADDRESS,
                ordinal=1,
                address_id=wanted_id,
                created_by=user,
                updated_by=user,
            )
        )


def move_institution_contacts(case, user, old_institution_id, institution, *, replaced=()):
    """Re-point the case's contacts of ``old_institution_id`` to ``institution``.

    For a re-linked institution: its own contacts in this case, and those of
    the person acting for it, follow the participant to the new institution.
    The new institution may already have contacts on the case: those of a
    type in ``replaced`` (which the same request sends a new list for) are
    left behind, deactivated; the others are merged after the ones there,
    dropping what is already held.
    """
    moving = (
        CaseContact.objects.active()
        .filter(case=case, institution_id=old_institution_id)
        .order_by("contact_type", "ordinal")
    )
    held = defaultdict(list)
    for row in owner_rows(case, institution=institution):
        held[row.contact_type].append(row)
    taken = {
        contact_type: {row.value or row.address_id for row in group}
        for contact_type, group in held.items()
    }
    next_ordinal = {
        contact_type: max(row.ordinal for row in group) + 1 for contact_type, group in held.items()
    }
    for row in moving:
        contact_type = row.contact_type
        # The person's own rows cannot clash: they are keyed by participant.
        if row.case_participant_id is None:
            key = row.value or row.address_id
            if contact_type in replaced or key in taken.get(contact_type, ()):
                drop(case, row, user)
                continue
            taken.setdefault(contact_type, set()).add(key)
            row.ordinal = next_ordinal.get(contact_type, 1)
            next_ordinal[contact_type] = row.ordinal + 1
        row.institution = institution
        row.updated_by = user
        row.save(update_fields=["institution", "ordinal", "updated_by", "updated_at"])


def _nested(path, detail):
    """Return ``detail`` nested under each key of ``path`` in turn."""
    for key in reversed(path):
        detail = {key: detail}
    return detail
