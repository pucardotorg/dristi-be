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

from apps.esign.constants import ACTIVE_STATUSES, EntityType, ESignStatus
from apps.esign.exceptions import ESignAlreadyInProgress
from apps.esign.models import ESignTransaction
from apps.users.models import ApprovalStatus, Role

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
    Representation,
    SigningOption,
)
from ..models import SigningPackageStatus as Status
from . import signing_rules
from .signing_rules import (
    EVERY_ADVOCATE,
    ONE_PER_CASE,
    PER_REPRESENTATION,
    AdvocatePolicy,
)

# The two kinds of signing slot (spec 0021 §8, spec 0041 #3, spec 0044 #5).
PARTICIPANT = "PARTICIPANT"
ADVOCATE = "ADVOCATE"
SLOT_KINDS = (PARTICIPANT, ADVOCATE)


@dataclass(frozen=True)
class Slot:
    """One signature a round needs (spec 0041 #3, spec 0044 #5.2).

    ``key`` is the ``case_participant_id`` of a participant slot. An advocate
    slot's key is the ``AdvocateProfile`` id (``PER_ADVOCATE``: one slot per
    advocate) or the ``Representation`` id (``PER_REPRESENTATION``: one per
    advocate and complainant). ``covers`` lists the complainants an advocate
    slot signs for, and ``representation_ids`` the representations its
    signature is recorded on; both are empty for a participant slot.
    """

    kind: str
    key: uuid.UUID
    name: str
    label: str
    covers: tuple = field(default_factory=tuple)
    advocate_id: uuid.UUID | None = None
    representation_ids: tuple = field(default_factory=tuple)


def required_signatories(case, policy=None):
    """The slots that must sign ``case``'s filing this round (spec 0021 §8, spec 0044 #5.1).

    Each active complainant, then each active PoA holder, by ordinal — except
    a complainant who gave a PoA, whose PoA holder signs in their place (D9,
    ``SIG-03``, ``OTH-3``). A PoA holder is one slot even when they act for
    several complainants; its label names them. A PoA holder who acts for no
    active complainant signs for no one, so has no slot.

    Then, where the state's policy has advocates sign (``signing_rules``), the
    complainants' advocates (``SIG-03``, ``DOC-02``). ``policy`` is the round's
    frozen policy; when left out the state's rule is evaluated now.
    """
    return participant_slots(case) + advocate_slots(
        case, signing_rules.advocate_policy(case) if policy is None else policy
    )


def participant_slots(case):
    """The complainant and PoA holder slots of ``case`` (D9)."""
    by_role = {role: [] for role in SIGNING_ROLES}
    for participant in (
        CaseParticipant.objects.active()
        .filter(case=case, role__in=SIGNING_ROLES)
        .order_by("ordinal", "pk")
    ):
        by_role[participant.role].append(participant)
    complainants = by_role[ParticipantRole.COMPLAINANT]
    label_of = {p.pk: f"Complainant {p.ordinal}" for p in complainants}
    holder_ids = {p.pk for p in by_role[ParticipantRole.POA_HOLDER]}
    covers = {}
    # Only a mandate between an active holder and an active complainant moves
    # the signature to the holder.
    for holder_id, represented_id in (
        PoaMandate.objects.active()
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


def signing_representations(case):
    """The active representations of ``case``'s complainants whose advocate can sign.

    An advocate signs from their own account (``ROLE-07``), so one not
    approved, or whose account is inactive, has no slot; a clerk never signs
    (``ROLE-08``). The accused's advocates never sign the filing.
    """
    return list(
        Representation.objects.active()
        .filter(
            case=case,
            case_participant__is_active=True,
            case_participant__role=ParticipantRole.COMPLAINANT,
            advocate__approval_status=ApprovalStatus.ACCEPTED,
            advocate__user__is_active=True,
        )
        .exclude(advocate__user__role=Role.CLERK)
        .select_related("advocate__user", "case_participant")
        .order_by("case_participant__ordinal", "from_date", "pk")
    )


def clients_without_signing_advocate(case):
    """The active complainants of ``case`` with an advocate, none of whom can sign.

    Their advocates were all rejected, deactivated or made clerks after being
    added (``signing_representations``). Whether the state's rule has
    advocates sign is for the caller to ask.
    """
    represented = set(
        Representation.objects.active()
        .filter(
            case=case,
            case_participant__is_active=True,
            case_participant__role=ParticipantRole.COMPLAINANT,
        )
        .values_list("case_participant_id", flat=True)
    )
    return represented - {rep.case_participant_id for rep in signing_representations(case)}


def advocate_slots(case, policy):
    """The advocate slots of ``case`` under ``policy`` (spec 0044 #5.1).

    ``PER_ADVOCATE``: one slot per advocate, covering every complainant they
    represent. ``PER_REPRESENTATION``: one slot per advocate and complainant.
    Labelled ``Advocate for Complainant 1, 2`` (``DOC-02``) and ordered by the
    first complainant covered, then by name, so the PDF never reshuffles.
    """
    if not policy.advocate_signs:
        return []
    groups = {}
    for rep in signing_representations(case):
        key = rep.pk if policy.block == PER_REPRESENTATION else rep.advocate_id
        groups.setdefault(key, []).append(rep)
    slots = []
    for key, reps in groups.items():
        clients = sorted({r.case_participant for r in reps}, key=lambda p: (p.ordinal, str(p.pk)))
        advocate = reps[0].advocate
        name = advocate.name or advocate.user.name or "-"
        label = "Advocate for " + ", ".join(f"Complainant {p.ordinal}" for p in clients)
        slots.append(
            (
                (clients[0].ordinal, name, str(key)),
                Slot(
                    kind=ADVOCATE,
                    key=key,
                    name=name,
                    label=label,
                    covers=tuple(p.pk for p in clients),
                    advocate_id=advocate.pk,
                    representation_ids=tuple(r.pk for r in reps),
                ),
            )
        )
    return [slot for _, slot in sorted(slots, key=lambda pair: pair[0])]


def _slot_name(participant):
    """The name a slot prints: the person's, else the institution's."""
    return participant.name_at_filing or participant.entity_name_at_filing or "-"


def slot_rows(slots):
    """Serialize ``slots`` for storage on a package's ``signatories`` (spec 0041 #3).

    Participant rows keep the ``{key, name, label}`` shape the complaint PDF,
    the signing serializer and physical signing already read; advocate rows add
    ``kind``, ``covers``, ``advocate_id`` and ``representation_ids``.
    """
    rows = []
    for slot in slots:
        row = {"key": str(slot.key), "name": slot.name, "label": slot.label}
        if slot.kind != PARTICIPANT:
            row["kind"] = slot.kind
        if slot.covers:
            row["covers"] = [str(c) for c in slot.covers]
        if slot.advocate_id:
            row["advocate_id"] = str(slot.advocate_id)
        if slot.representation_ids:
            row["representation_ids"] = [str(r) for r in slot.representation_ids]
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
            advocate_id=uuid.UUID(row["advocate_id"]) if row.get("advocate_id") else None,
            representation_ids=tuple(uuid.UUID(str(r)) for r in row.get("representation_ids", ())),
        )
        for row in package.signatories
    ]


def policy_of(package):
    """The advocate signing policy frozen on ``package`` (spec 0044 #4.4)."""
    return AdvocatePolicy.from_dict(package.signing_policy)


# Who has signed, and who still must (spec 0044 #6)


@dataclass(frozen=True)
class RoundState:
    """Where one signing round stands (spec 0044 #6).

    Sets of slot keys (``uuid.UUID``): ``signed`` have signed (or confirmed a
    paper copy); ``needed`` must still sign; ``not_needed`` are unsigned
    advocate slots another advocate's signature made redundant. ``complete``
    when nothing is needed.
    """

    signed: frozenset
    needed: frozenset
    not_needed: frozenset

    @property
    def complete(self):
        """Whether every required signature is in."""
        return not self.needed


def round_state(slots, policy, signed):
    """Return the ``RoundState`` of ``slots`` given the ``signed`` slot keys.

    The one rule every reader uses — the fully-signed check, both record
    endpoints, paper confirmation, the e-sign authorizer, the cases list and
    the Sign tasks — so none can disagree (spec 0044 #6). Every participant slot
    is needed until signed. Advocate slots follow the policy's ``coverage``:

    * ``EVERY_ADVOCATE``: each is needed until signed;
    * ``ONE_PER_LITIGANT`` (``SIG-03``, spec 0041 D11): a complainant is covered
      once a signed advocate slot covers them, and an unsigned slot is no
      longer needed once every complainant it covers is covered;
    * ``ONE_PER_CASE``: once any advocate slot is signed, no other is needed.
    """
    signed = frozenset(slot.key for slot in slots if slot.key in signed)
    advocates = [slot for slot in slots if slot.kind == ADVOCATE]
    covered = {c for slot in advocates if slot.key in signed for c in slot.covers}
    needed, not_needed = set(), set()
    for slot in slots:
        if slot.key in signed:
            continue
        if slot.kind == ADVOCATE and (
            (policy.coverage == ONE_PER_CASE and covered)
            or (
                policy.coverage not in (EVERY_ADVOCATE, ONE_PER_CASE)
                and set(slot.covers) <= covered
            )
        ):
            not_needed.add(slot.key)
        else:
            needed.add(slot.key)
    return RoundState(signed=signed, needed=frozenset(needed), not_needed=frozenset(not_needed))


def signed_keys(package, slots=None):
    """The slot keys of ``package``'s round that have signed (spec 0044 #6).

    On paper, the slots whose signatory confirmed the uploaded copy
    (``physical_confirmed``). Digitally, the participants' ``has_signed`` and,
    for an advocate slot, its representations' ``has_signed``.
    """
    slots = slots_of(package) if slots is None else slots
    if package.case.signing_option == SigningOption.PHYSICAL:
        confirmed = {str(key) for key in package.physical_confirmed or ()}
        return {slot.key for slot in slots if str(slot.key) in confirmed}
    return _digital_signed(slots, *_signed_rows([package.case_id]))


def _signed_rows(case_ids):
    """The signed participant and representation ids of ``case_ids``, in two queries."""
    participants = set(
        CaseParticipant.objects.active()
        .filter(case_id__in=case_ids, has_signed=True)
        .values_list("pk", flat=True)
    )
    representations = set(
        Representation.objects.active()
        .filter(case_id__in=case_ids, has_signed=True)
        .values_list("pk", flat=True)
    )
    return participants, representations


def _digital_signed(slots, participants, representations):
    signed = set()
    for slot in slots:
        if slot.kind == PARTICIPANT:
            if slot.key in participants:
                signed.add(slot.key)
        elif slot.representation_ids and set(slot.representation_ids) <= representations:
            signed.add(slot.key)
    return signed


def fewest_advocate_slots(slots, policy):
    """The advocate slots to ask first: the fewest that cover every complainant (#471).

    ``EVERY_ADVOCATE`` needs them all. ``ONE_PER_CASE`` needs one. Otherwise
    (``ONE_PER_LITIGANT``, D11) a greedy cover: repeatedly take the slot that
    covers the most complainants not yet covered, ties in signature-block
    order, so the choice is the same on every call.
    """
    advocates = [slot for slot in slots if slot.kind == ADVOCATE]
    if policy.coverage == EVERY_ADVOCATE:
        return advocates
    if policy.coverage == ONE_PER_CASE:
        return advocates[:1]
    needed = {c for slot in advocates for c in slot.covers}
    chosen = []
    while needed:
        best = max(advocates, key=lambda slot: len(needed & set(slot.covers)))
        chosen.append(best)
        needed -= set(best.covers)
    return [slot for slot in advocates if slot in chosen]


def recorded_signed(package, slots):
    """The slot keys whose signature is recorded (``has_signed``), on paper too.

    On paper a signatory's signature is recorded only when the round completes;
    until then only their confirmation is (``physical_confirmed``).
    """
    return _digital_signed(slots, *_signed_rows([package.case_id]))


def package_round(package):
    """``(slots, policy, RoundState)`` of ``package``'s round."""
    slots = slots_of(package)
    policy = policy_of(package)
    return slots, policy, round_state(slots, policy, signed_keys(package, slots))


def can_sign_case_filing(*, user, entity_type, entity_id, organization_id=None, file_id=None):
    """Whether ``user`` may e-sign ``file_id`` as the filing of case ``entity_id``.

    Raises ``NotFound`` (``404 E00105``, spec 0040 A-1) for an unknown case, or
    a caller who neither sees it (``case_ids_visible_to``) nor signs as one of
    its active signatories (``signer_q`` in ``SIGNING_ROLES``): a party with no
    account signs from the account of their number, which no ``Person.user``
    links to the case. Anyone else it refuses gets ``False`` (``403 E03005``).

    True only while the case is pending signature, ``file_id`` is the open
    signing package's current file, ``user`` signs a slot of the round still
    needed — as a participant (``signer_q``) or as the advocate of an advocate
    slot, by their own account (spec 0044 #7.2) — and no other e-sign of the
    case is in progress. Compares ids only and never reads storage (spec 0015
    ES-11).

    A signer who may sign but must wait for another signer's live attempt, or
    for one already ``SIGNING`` (the ESP has answered), gets
    ``ESignAlreadyInProgress`` (``409 E03011``) instead of ``False``: only
    such a signer reaches that check, so anyone else refused learns nothing
    about a signature in progress. Their own ``PENDING`` attempt is not
    "another" e-sign: having closed the ESP window, they may start again, and
    ``apps.esign`` supersedes it (after ``ESIGN_RESTART_COOLDOWN_SECONDS``).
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
        .select_related("case")
        .first()
    )
    if package is None or not file_id or str(file_id) != str(package.current_file_id):
        return False
    # The round's stored slots decide who still signs, not the role filter (D9):
    # a complainant who gave a PoA has no slot, so may not e-sign; nor may an
    # advocate whose complainants another advocate has covered (D11).
    # Participant slots still go through ``signer_q`` (ES-12: no clerk, no
    # filer by number); advocate slots match the advocate's own account.
    slots, _, state = package_round(package)
    needed = [slot for slot in slots if slot.key in state.needed]
    if not _signs_any(package.case_id, needed, user):
        return False
    # Only now, for someone who may sign this copy: one signer at a time.
    if (
        ESignTransaction.objects.filter(
            status__in=ACTIVE_STATUSES,
            entity_type=EntityType.CASE_FILING.value,
            entity_id=str(package.case_id),
        )
        .exclude(status=ESignStatus.PENDING.value, signer_id=getattr(user, "pk", None))
        .exists()
    ):
        raise ESignAlreadyInProgress()
    return True


def lock_case_filing(*, entity_id):
    """Lock case ``entity_id``'s row until the transaction ends (``apps.esign`` entity lock).

    E-sign initiation takes it before it asks ``can_sign_case_filing`` again and
    creates the attempt, as ``lock_case`` does for every write on the case: a
    return to draft, a switch to paper or a deletion made while the document
    was being prepared is then seen, and no attempt is left for a superseded
    file. An unknown case is left to ``can_sign_case_filing``.
    """
    case_id = _uuid_or_none(entity_id)
    if case_id is not None:
        list(Case.objects.select_for_update().filter(pk=case_id).values_list("pk", flat=True))


def advocate_user_ids(slots):
    """``{advocate slot key: user id}`` of the advocates of ``slots`` who can still sign.

    An advocate signs only from their own account, and only while it is active,
    approved and not a clerk's (``ROLE-07``, ``ROLE-08``).
    """
    from apps.users.models import AdvocateProfile

    advocate_ids = {slot.advocate_id for slot in slots if slot.kind == ADVOCATE}
    if not advocate_ids:
        return {}
    users = dict(
        AdvocateProfile.objects.filter(
            pk__in=advocate_ids,
            approval_status=ApprovalStatus.ACCEPTED,
            user__is_active=True,
        )
        .exclude(user__role=Role.CLERK)
        .values_list("pk", "user_id")
    )
    return {
        slot.key: users[slot.advocate_id]
        for slot in slots
        if slot.kind == ADVOCATE and slot.advocate_id in users
    }


def _signs_any(case_id, slots, user):
    """Whether ``user`` signs one of ``slots``: a participant by ``signer_q``, or as its advocate.

    Two queries at most, however many slots.
    """
    if user is None or not user.is_authenticated:
        return False
    if any(uid == user.pk for uid in advocate_user_ids(slots).values()):
        return True
    participant_keys = [slot.key for slot in slots if slot.kind == PARTICIPANT]
    return bool(participant_keys) and (
        CaseParticipant.objects.active()
        .filter(case_id=case_id, pk__in=participant_keys)
        .filter(signer_q(user))
        .exists()
    )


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

    Sets of slot keys as strings: a participant slot's is the
    ``case_participant_id``. ``signers`` are the slots signed or still needed;
    an advocate slot another advocate's signature made redundant is in neither
    (spec 0044 #6), so the total can drop as advocates sign.
    """

    signers: frozenset
    signed: frozenset


def signature_progress(cases):
    """Return ``{case_id: SignatureProgress}`` for ``cases``, in a fixed number of queries.

    The one place the cases list reads who must sign, so it agrees with the
    fully-signed check (``round_state``): the slots and policy of the round's
    package once it is built, else the participant slots the round would have
    now (``required_signatories``' rule: no slot for a complainant who gave a
    PoA, D9). Advocate slots are counted once the package stores them: before
    it is built nobody has signed, and the state's rule is not evaluated per
    listed case.
    """
    cases = list(cases)
    ids = [case.pk for case in cases]
    by_id = {case.pk: case for case in cases}
    packages = {}
    for package in (
        ComplaintSigningPackage.objects.filter(case_id__in=ids)
        .exclude(status=Status.SUPERSEDED)
        .order_by("case_id", "-signing_round")
        .only("case_id", "signatories", "signing_policy", "physical_confirmed")
    ):
        packages.setdefault(package.case_id, package)

    participants, representations = _signed_rows(ids)
    progress = {}
    for case_id, package in packages.items():
        slots = slots_of(package)
        if by_id[case_id].signing_option == SigningOption.PHYSICAL:
            confirmed = {str(key) for key in package.physical_confirmed or ()}
            signed = {slot.key for slot in slots if str(slot.key) in confirmed}
        else:
            signed = _digital_signed(slots, participants, representations)
        state = round_state(slots, policy_of(package), signed)
        progress[case_id] = SignatureProgress(
            signers=frozenset(str(k) for k in state.signed | state.needed),
            signed=frozenset(str(k) for k in state.signed),
        )
    unpackaged = [pk for pk in ids if pk not in packages]
    if unpackaged:
        for case_id, keys in _live_slot_keys(unpackaged).items():
            done = {key for key in keys if uuid.UUID(key) in participants}
            progress[case_id] = SignatureProgress(signers=frozenset(keys), signed=frozenset(done))
    return progress


def _live_slot_keys(case_ids):
    """``{case_id: {participant id, ...}}`` of the slots each case would have now.

    ``required_signatories``' rule for many cases in two queries: every active
    complainant who gave no PoA, and every active PoA holder acting for an
    active complainant (D9).
    """
    participants = (
        CaseParticipant.objects.active()
        .filter(case_id__in=case_ids, role__in=SIGNING_ROLES)
        .values_list("case_id", "pk", "role")
    )
    complainants = {}
    holders = {}
    for case_id, pk, role in participants:
        target = complainants if role == ParticipantRole.COMPLAINANT else holders
        target.setdefault(case_id, set()).add(pk)
    acting = {}
    for case_id, holder_id, represented_id in (
        PoaMandate.objects.active()
        .filter(case_id__in=case_ids)
        .values_list("case_id", "poa_participant_id", "represented_participant_id")
    ):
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


def signer_ids(case_id, user, slots=()):
    """Return the slot keys, as strings, of the case that ``user`` signs as.

    The participants ``signer_q`` matches (the rule the e-sign authorizer and
    ``record_signature`` apply), plus the advocate slots of ``slots`` whose
    advocate is ``user`` (spec 0044 #8.1). Whether each has signed yet is not
    considered.
    """
    if user is None or not user.is_authenticated:
        return set()
    keys = {
        str(pk)
        for pk in CaseParticipant.objects.active()
        .filter(case_id=case_id)
        .filter(signer_q(user))
        .values_list("pk", flat=True)
    }
    keys |= {str(key) for key, uid in advocate_user_ids(slots).items() if uid == user.pk}
    return keys


def is_signer(participant, user):
    """Whether ``user`` signs as ``participant`` (see ``signer_q``)."""
    return CaseParticipant.objects.filter(pk=participant.pk).filter(signer_q(user)).exists()


def get_signer_case(case_id, user):
    """Return the case ``user`` may act on for signing, or raise ``NotFound`` (spec 0041 §7).

    The filing side (``require_case_editor``) — which already counts a
    complainant or PoA holder matched by the number entered for them
    (``access.filing_side``) — or, while the case is ``PENDING_SIGN``, the
    signer of a slot of the round's open package (``signer_q``, or the slot's
    advocate). Nobody else:
    an accused or witness whose account or number matches their own record is
    no signer and does not learn the case exists (spec 0040 A-1, A-4; efiling
    §3). Used by the signing package read, the signer's complaint-PDF read and
    ``record_signature``.
    """
    from ..access import require_case_editor

    try:
        return require_case_editor(case_id, user, editable=False)
    except NotFound:
        pass
    case = (
        Case.objects.filter(pk=case_id, status=CaseStatus.PENDING_SIGN).only("pk", "status").first()
    )
    package = (
        ComplaintSigningPackage.objects.filter(case_id=case_id, status=Status.OPEN)
        .only("signatories")
        .first()
        if case is not None
        else None
    )
    if package is None or not _signs_a_slot(case_id, package, user):
        raise NotFound("Case not found.")
    return Case.objects.get(pk=case_id)


def _signs_a_slot(case_id, package, user):
    """Whether ``user`` signs as one of ``package``'s slots (participant or advocate)."""
    return _signs_any(case_id, slots_of(package), user)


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
