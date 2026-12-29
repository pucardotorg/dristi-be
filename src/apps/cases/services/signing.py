"""Who signs a case filing, and who has signed (spec 0021 §8, spec 0041 #3).

Each round's slots (``required_signatories``), stored on its package, decide
who still signs. Who a user signs as is ``access.signer_q``: their own person,
or a person with no account yet whose primary mobile on the case is theirs
(efiling §18). Whether they may e-sign is ``access.can_sign_case_filing``, the
``CASE_FILING`` authorizer registered with ``apps.esign`` (spec 0015 Access).
"""

import uuid
from dataclasses import dataclass, field

from ..access import live_mandate_q, live_participant_q, signer_q
from ..models import (
    SIGNING_ROLES,
    CaseParticipant,
    ComplaintSigningPackage,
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
    live complainant, then each live PoA holder, by ordinal — except a
    complainant who gave a PoA, whose PoA holder signs in their place (D9,
    ``SIG-03``, ``OTH-3``). A PoA holder is one slot even when they act for
    several complainants; its label names them. A PoA holder who acts for no
    active complainant signs for no one, so has no slot.
    """
    by_role = {role: [] for role in SIGNING_ROLES}
    for participant in CaseParticipant.objects.filter(
        live_participant_q(), case=case, role__in=SIGNING_ROLES
    ).order_by("ordinal", "pk"):
        by_role[participant.role].append(participant)
    complainants = by_role[ParticipantRole.COMPLAINANT]
    label_of = {p.pk: f"Complainant {p.ordinal}" for p in complainants}
    holder_ids = {p.pk for p in by_role[ParticipantRole.POA_HOLDER]}
    covers = {}
    # Only a live mandate between a live holder and a live complainant moves
    # the signature to the holder (spec 0021 §9.6).
    for holder_id, represented_id in (
        PoaMandate.objects.filter(live_mandate_q())
        .filter(
            case=case,
            poa_participant_id__in=holder_ids,
            represented_participant_id__in=label_of,
        )
        .values_list("poa_participant_id", "represented_participant_id")
    ):
        covers.setdefault(holder_id, set()).add(represented_id)
    represented = set().union(*covers.values())

    slots = [
        Slot(kind=PARTICIPANT, key=p.pk, name=_slot_name(p), label=label_of[p.pk])
        for p in complainants
        if p.pk not in represented  # D9: their PoA holder signs instead
    ]
    for holder in by_role[ParticipantRole.POA_HOLDER]:
        covered = [p for p in complainants if p.pk in covers.get(holder.pk, ())]
        if not covered:
            continue
        label = "PoA holder for " + ", ".join(label_of[p.pk] for p in covered)
        slots.append(Slot(kind=PARTICIPANT, key=holder.pk, name=_slot_name(holder), label=label))
    return slots


def _slot_name(participant):
    """The name a slot prints: the person's, else the institution's."""
    return participant.name_at_filing or participant.entity_name_at_filing or "-"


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


@dataclass(frozen=True)
class SignatureProgress:
    """Who must sign a case's filing this round, and who has (``signature_progress``).

    Both are sets of ``case_participant_id`` strings.
    """

    signers: frozenset
    signed: frozenset


def signature_progress(cases):
    """Return ``{case_id: SignatureProgress}`` for ``cases``, in a fixed number of queries.

    The one place the cases list reads who must sign, so it agrees with the
    fully-signed check (``filing._check_signed``): the slots of the round's
    package once it is built (``slots_of``), else the slots the round would
    have now (``required_signatories``' rule: no slot for a complainant who
    gave a PoA, D9). A digital signature is the participant's ``has_signed``;
    a signature on paper is their confirmation on the round's package
    (``physical_sign``). Advocate slots are not counted until advocates can
    sign (spec 0041 #3).
    """
    cases = list(cases)
    ids = [case.pk for case in cases]
    packages = {}
    for package in (
        ComplaintSigningPackage.objects.filter(case_id__in=ids)
        .exclude(status=Status.SUPERSEDED)
        .order_by("case_id", "-signing_round")
        .only("case_id", "signatories", "physical_confirmed")
    ):
        packages.setdefault(package.case_id, package)

    signers = {pk: set() for pk in ids}
    for case_id, package in packages.items():
        signers[case_id] = {str(slot.key) for slot in slots_of(package) if slot.kind == PARTICIPANT}
    unpackaged = [pk for pk in ids if pk not in packages]
    if unpackaged:
        for case_id, keys in _live_slot_keys(unpackaged).items():
            signers[case_id] = keys

    signed = {pk: set() for pk in ids}
    for case_id, pk in CaseParticipant.objects.filter(
        live_participant_q(), case_id__in=ids, has_signed=True
    ).values_list("case_id", "pk"):
        if str(pk) in signers[case_id]:
            signed[case_id].add(str(pk))
    for case in cases:
        package = packages.get(case.pk)
        if case.signing_option == SigningOption.PHYSICAL and package is not None:
            confirmed = {str(key) for key in package.physical_confirmed or ()}
            signed[case.pk] = confirmed & signers[case.pk]
    return {
        pk: SignatureProgress(signers=frozenset(signers[pk]), signed=frozenset(signed[pk]))
        for pk in ids
    }


def _live_slot_keys(case_ids):
    """``{case_id: {participant id, ...}}`` of the slots each case would have now.

    ``required_signatories``' rule for many cases in two queries: every active
    complainant who gave no PoA, and every active PoA holder acting for an
    active complainant (D9).
    """
    participants = CaseParticipant.objects.filter(
        live_participant_q(), case_id__in=case_ids, role__in=SIGNING_ROLES
    ).values_list("case_id", "pk", "role")
    complainants = {}
    holders = {}
    for case_id, pk, role in participants:
        target = complainants if role == ParticipantRole.COMPLAINANT else holders
        target.setdefault(case_id, set()).add(pk)
    acting = {}
    for case_id, holder_id, represented_id in PoaMandate.objects.filter(
        live_mandate_q(), case_id__in=case_ids
    ).values_list("case_id", "poa_participant_id", "represented_participant_id"):
        if represented_id in complainants.get(case_id, ()) and holder_id in holders.get(
            case_id, ()
        ):
            acting.setdefault(case_id, {}).setdefault(holder_id, set()).add(represented_id)
    keys = {}
    for case_id in case_ids:
        mandates = acting.get(case_id, {})
        represented = set().union(*mandates.values()) if mandates else set()
        own = complainants.get(case_id, set()) - represented
        keys[case_id] = {str(pk) for pk in own | set(mandates)}
    return keys


def signer_ids(case_id, user):
    """Return the ids, as strings, of the live participants of the case ``user`` signs as.

    The same ``signer_q`` rule the e-sign authorizer and ``record_signature``
    apply, evaluated once for the whole case; whether each has signed yet is
    not considered.
    """
    if user is None or not user.is_authenticated:
        return set()
    return {
        str(pk)
        for pk in CaseParticipant.objects.filter(live_participant_q(), case_id=case_id)
        .filter(signer_q(user))
        .values_list("pk", flat=True)
    }


def is_signer(participant, user):
    """Whether ``user`` signs as ``participant``, a live participant (see ``signer_q``)."""
    return (
        CaseParticipant.objects.filter(live_participant_q(), pk=participant.pk)
        .filter(signer_q(user))
        .exists()
    )
