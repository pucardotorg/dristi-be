"""Who may e-sign a case filing (spec 0015 Access, efiling.md §18).

Registered with ``apps.esign`` as the ``CASE_FILING`` authorizer, so it runs
before any request goes to the ESP. A signer may start a transaction only on
the complaint PDF their case is waiting for, one signer at a time, so each
signature lands on the copy the previous signer produced.

A clerk never signs (``ROLE-08``), and a filer signs only as a participant
linked to their own account (``FIL-04``), never by the number they entered for
someone else (spec 0015 ES-12).

Each party signs for themselves (efiling.md §18): "each party must log in with
the phone number entered for them in order to sign -- creating their account".
So a signer is the participant's own account when their person has one, and
otherwise the account whose mobile number is the participant's mobile number
on the case -- the number the filer entered and the party logs in with
(account-creation.md "Implicit account creation at signing"). Nobody signs for
another person; a filer is never a signer on someone else's behalf.
"""

import uuid
from dataclasses import dataclass, field

from django.db.models import OuterRef, Q, Subquery
from rest_framework.exceptions import NotFound

from apps.esign.constants import ACTIVE_STATUSES, EntityType
from apps.esign.models import ESignTransaction
from apps.users.models import Role

from ..models import (
    SIGNING_ROLES,
    Case,
    CaseContact,
    CaseParticipant,
    CaseStatus,
    ComplaintSigningPackage,
    ContactType,
    ParticipantRole,
    PoaMandate,
    SigningOption,
)
from ..models import SigningPackageStatus as Status

# The two kinds of signing slot (spec 0021 §8, spec 0041 #3). Advocate slots
# land with advocate signing; until then ``required_signatories`` returns
# participant slots only.
PARTICIPANT = "PARTICIPANT"
ADVOCATE = "ADVOCATE"


@dataclass(frozen=True)
class Slot:
    """One signature a round needs (spec 0041 #3).

    ``key`` is the ``case_participant_id`` of a participant slot, or the
    ``AdvocateProfile`` id of an advocate slot. ``covers`` lists the litigants an
    advocate slot represents; it is empty for a participant slot.
    """

    kind: str
    key: uuid.UUID
    name: str
    label: str
    covers: tuple = field(default_factory=tuple)


def required_signatories(case):
    """The slots that must sign ``case``'s filing this round (spec 0021 §8).

    Participant slots only until advocate signing ships (spec 0041 #3): each
    active complainant or PoA holder, except a complainant who gave a PoA — the
    PoA holder signs in their place (D9, ``SIG-03``, ``OTH-3``). A PoA holder is
    one slot even when they act for several complainants; its label names them.
    """
    participants = list(
        CaseParticipant.objects.active()
        .filter(case=case, role__in=SIGNING_ROLES)
        .order_by("role", "ordinal")
    )
    label_of = {
        p.pk: f"Complainant {p.ordinal}"
        for p in participants
        if p.role == ParticipantRole.COMPLAINANT
    }
    ordinal_of = {p.pk: p.ordinal for p in participants}
    represented = set()
    holder_covers = {}
    for mandate in PoaMandate.objects.filter(case=case, is_active=True).values(
        "poa_participant_id", "represented_participant_id"
    ):
        represented.add(mandate["represented_participant_id"])
        holder_covers.setdefault(mandate["poa_participant_id"], []).append(
            mandate["represented_participant_id"]
        )
    slots = []
    for p in participants:
        if p.role == ParticipantRole.COMPLAINANT:
            if p.pk in represented:
                continue  # D9: their PoA holder signs instead
            label = label_of[p.pk]
        else:
            covered = sorted(holder_covers.get(p.pk, []), key=lambda pk: ordinal_of.get(pk, 0))
            label = "PoA holder for " + ", ".join(label_of[pk] for pk in covered if pk in label_of)
        name = p.name_at_filing or p.entity_name_at_filing or "-"
        slots.append(Slot(kind=PARTICIPANT, key=p.pk, name=name, label=label))
    return slots


def slot_rows(slots):
    """Serialize ``slots`` for storage on a package's ``signatories`` (spec 0041 #3).

    Participant rows keep the ``{key, name, label}`` shape the complaint PDF,
    the signing serializer and physical signing already read.
    """
    rows = []
    for slot in slots:
        row = {"key": str(slot.key), "name": slot.name, "label": slot.label}
        if slot.kind != PARTICIPANT:
            row["kind"] = slot.kind
        if slot.covers:
            row["covers"] = [str(c) for c in slot.covers]
        rows.append(row)
    return rows


def slots_of(package):
    """The slots stored on ``package`` when it was built (spec 0041 #3).

    The open package's stored slots decide the round, so the complaint PDF, the
    e-sign authorizer, the fully-signed check and the Sign tasks cannot disagree.
    """
    return [
        Slot(
            kind=row.get("kind", PARTICIPANT),
            key=uuid.UUID(str(row["key"])),
            name=row["name"],
            label=row["label"],
            covers=tuple(uuid.UUID(str(c)) for c in row.get("covers", ())),
        )
        for row in package.signatories
    ]


def can_sign_case_filing(*, user, entity_type, entity_id, organization_id=None, file_id=None):
    """Whether ``user`` may e-sign ``file_id`` as the filing of case ``entity_id``.

    Raises ``NotFound`` (``404 E00105``, spec 0040 A-1) for an unknown case, or
    a caller who neither sees it (``case_ids_visible_to``) nor signs as one of
    its active signatories (``signer_q`` in ``SIGNING_ROLES``): a party with no
    account signs from the account of their number, which no ``Person.user``
    links to the case. Anyone else it refuses gets ``False`` (``403 E03005``).

    True only while the case is pending signature, ``file_id`` is the open
    signing package's current file, ``user`` is a signer of the case who has
    not signed yet, and no other e-sign of the case is in progress. Compares
    ids only and never reads storage (spec 0015 ES-11).
    """
    # Imported here: the selectors import the services, which import this module.
    from ..selectors import case_ids_visible_to

    case_id = _uuid_or_none(entity_id)
    case = (
        Case.objects.filter(pk=case_id).exclude(status=CaseStatus.DELETED).only("pk").first()
        if case_id is not None
        else None
    )
    signatories = CaseParticipant.objects.active().filter(case=case, role__in=SIGNING_ROLES)
    if case is None or not (
        case_ids_visible_to(user).filter(pk=case.pk).exists()
        or signatories.filter(signer_q(user)).exists()
    ):
        raise NotFound("Case not found.")

    package = (
        ComplaintSigningPackage.objects.filter(
            case=case,
            case__status=CaseStatus.PENDING_SIGN,
            status=Status.OPEN,
        )
        # Every party signs the same way (efiling SIG-04): a case being signed
        # on paper takes no e-signature.
        .exclude(case__signing_option=SigningOption.PHYSICAL)
        .only("case_id", "current_file_id", "signatories")
        .first()
    )
    if package is None or not file_id or str(file_id) != str(package.current_file_id):
        return False
    # The round's stored slots decide who still signs, not the role filter (D9):
    # a complainant who gave a PoA has no slot, so may not e-sign. Main's
    # ``signatories`` (active, SIGNING_ROLES) and ``signer_q`` (ES-12: no clerk,
    # no filer by number) still apply.
    slot_ids = [slot.key for slot in slots_of(package)]
    if not signatories.filter(pk__in=slot_ids, has_signed=False).filter(signer_q(user)).exists():
        return False
    return not ESignTransaction.objects.filter(
        status__in=ACTIVE_STATUSES,
        entity_type=EntityType.CASE_FILING.value,
        entity_id=str(package.case_id),
    ).exists()


def signer_q(user):
    """Match the participants ``user`` signs as: their own person, else by their mobile number.

    A person with an account signs only from that account. A person with none
    signs from the account registered to their primary mobile number on the
    case (the first ``MOBILE_NUMBER`` contact, efiling ``LIT-3``/``LIT-13``),
    which logging in with that number creates (§18).

    Two accounts never match (spec 0015 ES-12), checked here so the e-sign
    authorizer, ``record_signature`` and the signing package agree:

    * a clerk's matches nothing: a clerk never signs (``ROLE-08``);
    * the case's filer is never matched by number: they sign only as a
      participant whose person is theirs (``"self": true``, ``FIL-04``).

    Both are checked against accounts as they stand at signing, since a number
    or a role can change after the filing was validated.
    """
    if getattr(user, "role", None) == Role.CLERK:
        return Q(pk__in=[])
    own_mobile = (
        CaseContact.objects.active()
        .filter(
            case_participant_id=OuterRef("pk"),
            contact_type=ContactType.MOBILE_NUMBER,
        )
        .order_by("ordinal")
        .values("value")[:1]
    )
    return Q(person__user=user) | (
        Q(person__user__isnull=True, pk__in=_participants_with_mobile(user, own_mobile))
        & ~Q(case__created_by=user)
    )


@dataclass(frozen=True)
class SignatureProgress:
    """Who must sign a case's filing this round, and who has (``signature_progress``).

    Both are sets of ``case_participant_id`` strings.
    """

    signers: frozenset
    signed: frozenset


def signature_progress(cases):
    """Return ``{case_id: SignatureProgress}`` for ``cases``, in two queries however many.

    The one place the cases list reads who must sign, so it agrees with the
    fully-signed check (``filing._check_signed``): every active complainant
    and POA holder (``SIGNING_ROLES``). A digital signature is the
    participant's ``has_signed``; a signature on paper is their confirmation
    on the round's signing package (``physical_sign``).

    When signing moves to the round's slots (spec 0041 #3), only this
    function changes.
    """
    cases = list(cases)
    signers = {case.pk: set() for case in cases}
    signed = {case.pk: set() for case in cases}
    rows = (
        CaseParticipant.objects.active()
        .filter(case__in=cases, role__in=SIGNING_ROLES)
        .values_list("case_id", "pk", "has_signed")
    )
    for case_id, pk, has_signed in rows:
        signers[case_id].add(str(pk))
        if has_signed:
            signed[case_id].add(str(pk))
    on_paper = [case.pk for case in cases if case.signing_option == SigningOption.PHYSICAL]
    if on_paper:
        packages = (
            ComplaintSigningPackage.objects.filter(case_id__in=on_paper)
            .exclude(status=Status.SUPERSEDED)
            .order_by("case_id", "-signing_round")
            .values_list("case_id", "physical_confirmed")
        )
        seen = set()
        for case_id, confirmed in packages:
            if case_id in seen:
                continue
            seen.add(case_id)
            signed[case_id] = {key for key in confirmed or () if key in signers[case_id]}
    return {
        pk: SignatureProgress(signers=frozenset(signers[pk]), signed=frozenset(signed[pk]))
        for pk in signers
    }


def signer_ids(case_id, user):
    """Return the ids, as strings, of the active participants of the case ``user`` signs as.

    The same ``signer_q`` rule the e-sign authorizer and ``record_signature``
    apply, evaluated once for the whole case; whether each has signed yet is
    not considered.
    """
    if user is None or not user.is_authenticated:
        return set()
    return {
        str(pk)
        for pk in CaseParticipant.objects.active()
        .filter(case_id=case_id)
        .filter(signer_q(user))
        .values_list("pk", flat=True)
    }


def is_signer(participant, user):
    """Whether ``user`` signs as ``participant`` (see ``signer_q``)."""
    return CaseParticipant.objects.filter(pk=participant.pk).filter(signer_q(user)).exists()


def get_signer_case(case_id, user):
    """Return the case ``user`` may act on for signing, or raise ``NotFound`` (spec 0041 §7).

    A signer the case is waiting on — a participant ``user`` signs as by
    ``signer_q`` (their own account, else the number entered for them on the
    case) — or the filing side (``require_case_editor``). Used by the signing
    package read, the signer's complaint-PDF read and ``record_signature``, so a
    co-signer with no filing-side access can still reach the file and sign.
    """
    from ..access import require_case_editor

    signs = (
        Case.objects.filter(pk=case_id)
        .exclude(status=CaseStatus.DELETED)
        .filter(pk__in=CaseParticipant.objects.active().filter(signer_q(user)).values("case_id"))
        .first()
    )
    if signs is not None:
        return signs
    return require_case_editor(case_id, user, editable=False)


def _participants_with_mobile(user, own_mobile):
    mobile = getattr(user, "mobile_number", None)
    if not mobile:
        return CaseParticipant.objects.none().values("pk")
    return (
        CaseParticipant.objects.annotate(primary_mobile=Subquery(own_mobile))
        .filter(primary_mobile=mobile)
        .values("pk")
    )


def _uuid_or_none(value):
    try:
        return uuid.UUID(str(value))
    except (TypeError, ValueError):
        return None
