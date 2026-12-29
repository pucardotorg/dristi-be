"""Who may read and who may change a filing (spec 0021 §9.6, §13; spec 0040 #4).

Every rule about who is on a case lives here (0040 A-8). Other modules read
``case_ids_visible_to`` and ``filing_side_case_ids`` through
``apps.cases.selectors``, which re-exports them.

**Live relationships** (0040 A-4). A participant counts while ``is_active``
and its ``end_date`` is empty or in the future. A representation counts while
``is_active``, its ``to_date`` is empty or in the future, and its client is a
live participant. A PoA holder counts only while a live mandate gives them a
live party to act for, and is on that party's side (0040 #3, ``ROLE-04``).

``require_case_viewer`` — reading a filing:

* **The filing side** (below), from the first draft.
* **Every party, once registered** — a live party on either side who is the
  user, and a live advocate of any party (``case_ids_visible_to``;
  ``JOIN-28``, View Case ``ASM-02``, ``DET-12``). Not before: registration is
  the cut-off for joining (``JOIN-08a``) and case viewing starts there (View
  Case §1). Until then the case is with the complainant's side and the court,
  and an accused who claimed their record would see in-progress corrections.
  Witnesses are not parties.
* **Court staff, per ``RLE-06``** — once the case is filed at an
  establishment: through scrutiny and registration, anyone allowed an
  establishment action there; once registered, the staff on the list of the
  courtroom the Scrutiny officer chose. Read through ``organizations.selectors``,
  never a Django permission or a staff title (``RLE-08``).

``require_case_editor`` — changing a filing and moving it through filing
(signing, payment, submission, return to draft, correction): **the filing
side**, whoever created the case (efiling ``ROLE-06``, ``ROLE-07``). That is
the filer, a live complainant who is the user, a PoA holder who is the user
with a live mandate for a complainant, and a live advocate of a complainant.
A complainant or PoA holder whose person has no account yet is the user whose
mobile number is their primary mobile on the case (``signer_q``, efiling §18),
until they claim their person record; an OTP login binds nothing (spec 0041
#7, D7). Reading a case gives no right to change it.

Anyone who may not read the case is told it does not exist (``404 E00105``,
0040 A-1), so its existence is not disclosed. Someone who may read it but not
do what they asked gets ``403 E07053`` (0040 A-2).
"""

import uuid

from django.db.models import Exists, OuterRef, Q, Subquery
from django.utils import timezone
from rest_framework.exceptions import NotFound

from apps.api.errors import BusinessError
from apps.organizations import selectors as court
from apps.users.models import Role

from . import errors
from .models import (
    JOINABLE_STATUSES,
    SIGNING_ROLES,
    Case,
    CaseContact,
    CaseParticipant,
    CaseStatus,
    ContactType,
    ParticipantRole,
    PoaMandate,
    Representation,
)

# Statuses in which every party, not only the filing side, reads the case:
# from registration, when it can first be joined (``JOIN-08a``, View Case §1).
PARTY_READABLE_STATUSES = JOINABLE_STATUSES

# Statuses in which the courtroom's staff, not the establishment's, read the
# case. The Scrutiny officer chooses the courtroom at Forward (``SCR-16``), but
# registration still happens at the establishment (scrutiny PRD ``SCR-07``,
# §4: the courtroom takes over from Cognisance onward), so its Case registerer
# keeps reading a case waiting to be registered.
COURTROOM_CHOSEN_STATUSES = (CaseStatus.REGISTERED,)

# Editable: a draft, and a case sent back for correction (writes in scope only).
# Waiting for signatures or payment it is not: the filer returns it to draft
# first (``filing.return_to_draft``; efiling §4 allows only signing or paying).
EDITABLE_STATUSES = (CaseStatus.DRAFT_IN_PROGRESS, CaseStatus.PENDING_CORRECTION)

# The parties a PoA holder may act for (``PoaMandate.clean``).
REPRESENTABLE_ROLES = (ParticipantRole.COMPLAINANT, ParticipantRole.ACCUSED)


# Live relationships (0040 A-4)


def _not_ended(field, now):
    return Q(**{f"{field}__isnull": True}) | Q(**{f"{field}__gt": now})


def live_participant_q(prefix="", now=None):
    """Match live participants: active, with no end date or one still to come.

    ``prefix`` is the lookup path to the participant (``"case_participant__"``).
    """
    now = now or timezone.now()
    return Q(**{f"{prefix}is_active": True}) & _not_ended(f"{prefix}end_date", now)


def live_representation_q(now=None):
    """Match live representations: active, not yet ended, of a live client."""
    now = now or timezone.now()
    return (
        Q(is_active=True)
        & _not_ended("to_date", now)
        & live_participant_q("case_participant__", now)
    )


def live_mandate_q(now=None):
    """Match live PoA mandates: active, not revoked, for a live represented party."""
    now = now or timezone.now()
    return (
        Q(is_active=True)
        & _not_ended("revoked_at", now)
        & live_participant_q("represented_participant__", now)
    )


def _acting_for(roles, now):
    """Match PoA holders with a live mandate for a party in one of ``roles``."""
    mandates = PoaMandate.objects.filter(
        live_mandate_q(now), represented_participant__role__in=roles
    ).values("poa_participant_id")
    return Q(role=ParticipantRole.POA_HOLDER, pk__in=mandates)


def filing_side_participant_q(now=None):
    """Match the participants on a case's filing side (0040 #3, ``ROLE-03/04/05``).

    A live complainant, and a live PoA holder with a live mandate for a
    complainant. A PoA holder acting only for an accused is on the accused side;
    one acting for no one is on neither.
    """
    now = now or timezone.now()
    return live_participant_q(now=now) & (
        Q(role=ParticipantRole.COMPLAINANT) | _acting_for([ParticipantRole.COMPLAINANT], now)
    )


def party_participant_q(now=None):
    """Match the participants who are parties on either side: live complainants
    and accused, and live PoA holders acting for one of them."""
    now = now or timezone.now()
    return live_participant_q(now=now) & (
        Q(role__in=REPRESENTABLE_ROLES) | _acting_for(REPRESENTABLE_ROLES, now)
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
    or a role can change after the filing was validated. Whether the
    participant is live, and their role, are the caller's to add.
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


def _participants_with_mobile(user, own_mobile):
    mobile = getattr(user, "mobile_number", None)
    if not mobile:
        return CaseParticipant.objects.none().values("pk")
    return (
        CaseParticipant.objects.annotate(primary_mobile=Subquery(own_mobile))
        .filter(primary_mobile=mobile)
        .values("pk")
    )


def _is_user(user):
    return user is not None and user.is_authenticated


# Sets of cases


def filing_side(user):
    """Match the cases ``user`` is on the filing side of.

    The filer, a filing-side participant (``filing_side_participant_q``) who
    is the user, or a live advocate of a complainant. A complainant or PoA
    holder whose person has no account yet counts as the user whose mobile
    number is their primary mobile on the case (``signer_q``, efiling §18):
    the number the filer entered and the party logs in with.
    """
    now = timezone.now()
    as_party = (
        CaseParticipant.objects.filter(filing_side_participant_q(now))
        .filter(signer_q(user))
        .values("case_id")
    )
    as_advocate = Representation.objects.filter(
        live_representation_q(now),
        advocate__user=user,
        case_participant__role=ParticipantRole.COMPLAINANT,
    ).values("case_id")
    return Q(created_by=user) | Q(pk__in=as_party) | Q(pk__in=as_advocate)


def filing_side_case_ids(user):
    """Return the ids of the cases ``user`` is on the complainant filing side of (spec 0040 #4).

    The same rule as changing a filing (``filing_side``). This is also the
    ``SAME_SIDE`` COMPLAINANT audience of a task (spec 0041 #6): everyone here
    sees the case's complainant-side tasks, whether or not they are one of
    the task's users. A deleted case is no one's. A lazy ``QuerySet`` of ids.
    """
    if not _is_user(user):
        return Case.objects.none().values_list("pk", flat=True)
    return (
        Case.objects.filter(filing_side(user))
        .exclude(status=CaseStatus.DELETED)
        .values_list("pk", flat=True)
    )


def case_ids_visible_to(user):
    """Return the ids of the cases ``user`` has a live relationship with (spec 0023 #10.5).

    The filer; a party on either side who is the user (``party_participant_q``:
    a live complainant or accused, or a PoA holder with a live mandate); and a
    live advocate of any party. Whatever the case's status: callers that
    serve the accused side only once registered check that themselves. Advocate
    clerks are not linked to cases or advocates yet, so they see none. A lazy
    ``QuerySet`` of ids, to use inside another query.
    """
    if not _is_user(user):
        return Case.objects.none().values_list("pk", flat=True)
    now = timezone.now()
    party = CaseParticipant.objects.filter(
        party_participant_q(now), case=OuterRef("pk"), person__user=user
    )
    advocate = Representation.objects.filter(
        live_representation_q(now), case=OuterRef("pk"), advocate__user=user
    )
    return Case.objects.filter(Q(created_by=user) | Exists(party) | Exists(advocate)).values_list(
        "pk", flat=True
    )


def _court_reader_q(user):
    """Match the cases ``user`` reads as court staff (``is_court_reader``, for many cases).

    Once a courtroom is chosen (``courtroom_of``), its staff; until then, or
    for a case in such a status with no courtroom, the establishment's.
    """
    establishments = court.establishments_of(user).order_by().values("pk")
    courtrooms = court.courtrooms_of(user).order_by().values("pk")
    courtroom_chosen = Q(status__in=COURTROOM_CHOSEN_STATUSES, court_id__isnull=False)
    return (Q(establishment_id__in=establishments) & ~courtroom_chosen) | (
        courtroom_chosen & Q(court_id__in=courtrooms)
    )


def visible_case_ids(user, *, courts=True):
    """Return the ids of every case ``user`` may read (spec 0040 #4). A lazy ``QuerySet``.

    The filing side's cases, from the first draft; the registered cases the
    user is a party or advocate on (``case_ids_visible_to``); and, with
    ``courts``, the cases they read as court staff, by stage. ``GET cases/``
    passes ``courts=False``: court staff work from the scrutiny, registration
    and hearing lists (spec 0021 §13.3). A deleted case is no one's.
    """
    if not _is_user(user):
        return Case.objects.none().values_list("pk", flat=True)
    readable = filing_side(user) | Q(
        pk__in=case_ids_visible_to(user), status__in=PARTY_READABLE_STATUSES
    )
    if courts:
        readable |= _court_reader_q(user)
    return (
        Case.objects.filter(readable)
        .exclude(status=CaseStatus.DELETED)
        .values_list("pk", flat=True)
        .distinct()
    )


# One case


def _live_case(case_id):
    """Return the case ``case_id`` unless it is deleted, or None."""
    try:
        case_id = uuid.UUID(str(case_id))
    except (TypeError, ValueError):
        return None
    return Case.objects.filter(pk=case_id).exclude(status=CaseStatus.DELETED).first()


def _filing_side_case(case_id, user):
    """Return the case ``case_id`` if ``user`` is on its filing side and it is not deleted. One query."""
    if not _is_user(user):
        return None
    try:
        case_id = uuid.UUID(str(case_id))
    except (TypeError, ValueError):
        return None
    return (
        Case.objects.filter(filing_side(user), pk=case_id)
        .exclude(status=CaseStatus.DELETED)
        .distinct()
        .first()
    )


def is_filing_side(user, case):
    """Whether ``user`` is on ``case``'s filing side."""
    return _is_user(user) and Case.objects.filter(filing_side(user), pk=case.pk).exists()


def courtroom_of(case):
    """Return the id of the courtroom chosen for ``case``, or None before one is chosen."""
    if case.status in COURTROOM_CHOSEN_STATUSES:
        return case.court_id
    return None


def is_court_reader(user, case):
    """Whether ``user`` reads ``case`` as court staff (``RLE-06``).

    A case not yet filed at an establishment — a draft, or one waiting to be
    signed or paid for the first time — has no court reader.
    """
    if case.establishment_id is None:
        return False
    return court.is_court_reader(user, case.establishment_id, courtroom_of(case))


def is_party_reader(user, case):
    """Whether ``user`` reads ``case`` as one of its parties: any side, once registered."""
    if case.status not in PARTY_READABLE_STATUSES:
        return False
    return case_ids_visible_to(user).filter(pk=case.pk).exists()


def can_read(user, case):
    """Whether ``user`` may read ``case``: its filing side, a party once registered, or its court."""
    return is_filing_side(user, case) or is_party_reader(user, case) or is_court_reader(user, case)


def _refuse(case, user):
    """Refuse ``user`` an action on ``case``: ``403`` if they may read it, else ``404``."""
    if case is not None and (is_party_reader(user, case) or is_court_reader(user, case)):
        raise BusinessError(errors.NOT_ON_FILING_SIDE)
    raise NotFound("Case not found.")


def ensure_editable(case):
    """Raise ``CASE_NOT_EDITABLE`` unless the case is a draft or sent back for correction.

    A case in correction takes only writes inside its scope: each write
    checks that with ``correction.check_write`` once the case is locked.
    """
    if case.status not in EDITABLE_STATUSES:
        raise BusinessError(errors.CASE_NOT_EDITABLE)
    # A filed case is never a draft again; it is changed only in correction.
    if case.status == CaseStatus.DRAFT_IN_PROGRESS and case.filed_at is not None:
        raise BusinessError(errors.CASE_NOT_EDITABLE)


def require_case_editor(case_id, user, *, editable=True):
    """Return a case ``user`` may change as its filing side.

    Anyone else who may read the case gets ``403 E07053``; everyone else
    ``404``. With ``editable`` (every write), the case must also still be
    changeable (``ensure_editable``). The steps that move a case through
    filing — validate, submit-for-*, signing, return to draft — pass
    ``editable=False``: each checks the status it starts from itself.
    """
    case = _filing_side_case(case_id, user)
    if case is None:
        _refuse(_live_case(case_id) if _is_user(user) else None, user)
    if editable:
        ensure_editable(case)
    return case


def require_case_viewer(case_id, user):
    """Return a case ``user`` may read — its filing side, a party or its court staff — or raise ``NotFound``."""
    case = _filing_side_case(case_id, user)
    if case is not None:
        return case
    case = _live_case(case_id) if _is_user(user) else None
    if case is None or not (is_party_reader(user, case) or is_court_reader(user, case)):
        raise NotFound("Case not found.")
    return case


def require_filing_reader(case_id, user):
    """Return a case ``user`` may read as its filing side or its court staff.

    For what passes between the filer and the court only — the corrections
    asked for and the scrutiny timeline (spec 0024 §8.4): other parties never
    read them, whatever the case's status. A party who reads the case gets
    ``403 E07053``; anyone else ``404``.
    """
    case = _filing_side_case(case_id, user)
    if case is not None:
        return case
    case = _live_case(case_id) if _is_user(user) else None
    if case is None or not is_court_reader(user, case):
        _refuse(case, user)
    return case


# Starting a filing (spec 0021 §13.4 CS-6)


def may_file(user):
    """Whether ``user``'s account may start a filing: any account but an employee's.

    An employee account (spec 0042) is the court's: an employee files their own
    case from a citizen account, which is not linked to the employee one
    (product, 2026-12). A clerk may file (efiling ``ROLE-07``), and a clerk's
    account is also their Litigant profile (navigation ``NAV-10``), so it is
    not refused here; a clerk who files is the case's filer (0040 #3.1).
    """
    return not getattr(user, "is_employee", False)


def require_may_file(user):
    """Raise ``403 E07052`` unless ``user``'s account may start a filing."""
    if not may_file(user):
        raise BusinessError(errors.MAY_NOT_FILE)


# E-signing the filing (spec 0015 Access, efiling §18)


def can_sign_case_filing(*, user, entity_type, entity_id, organization_id=None, file_id=None):
    """Whether ``user`` may e-sign ``file_id`` as the filing of case ``entity_id``.

    Registered with ``apps.esign`` as the ``CASE_FILING`` authorizer, so it
    runs before any request goes to the ESP. Raises ``NotFound``
    (``404 E00105``, spec 0040 A-1) for an unknown case or a caller who may
    not read it (``can_read``). Anyone else it refuses gets ``False``
    (``403 E03005``).

    True only while the case is pending signature, ``file_id`` is the open
    signing package's current file, ``user`` signs a slot of the round
    (``signer_q``, a live participant) and has not signed yet, and no other
    e-sign of the case is in progress. A signer is always on the filing side.
    Compares ids only and never reads storage (spec 0015 ES-11).
    """
    # Imported here: the services import this module.
    from apps.esign.constants import ACTIVE_STATUSES, EntityType
    from apps.esign.models import ESignTransaction

    from .models import ComplaintSigningPackage, SigningOption, SigningPackageStatus
    from .services.signing import PARTICIPANT, slots_of

    case = _live_case(entity_id) if _is_user(user) else None
    if case is None or not can_read(user, case):
        raise NotFound("Case not found.")

    package = (
        ComplaintSigningPackage.objects.filter(
            case=case,
            case__status=CaseStatus.PENDING_SIGN,
            status=SigningPackageStatus.OPEN,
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
    # a complainant who gave a PoA has no slot, so may not e-sign.
    slot_ids = [slot.key for slot in slots_of(package) if slot.kind == PARTICIPANT]
    signs = (
        CaseParticipant.objects.filter(
            live_participant_q(),
            case=case,
            role__in=SIGNING_ROLES,
            pk__in=slot_ids,
            has_signed=False,
        )
        .filter(signer_q(user))
        .exists()
    )
    if not signs:
        return False
    return not ESignTransaction.objects.filter(
        status__in=ACTIVE_STATUSES,
        entity_type=EntityType.CASE_FILING.value,
        entity_id=str(package.case_id),
    ).exists()
