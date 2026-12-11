"""Who may read and who may change a filing (spec 0021 §9.6, spec 0029 #6.1, #10.3).

Every case view and service goes through one of two checks.

``require_case_viewer`` — reading a filing:

* **The filing side** (below), from the first draft.
* **A complainant or POA holder matched by mobile** — whose person has no
  account yet, read from the account of the mobile number the filer entered
  for them (``signer_case_ids``, efiling §18), once the case has left its
  draft. Reading only.
* **Every party, once registered** — an active party on either side who is
  the user and an active advocate of any party (``selectors.case_ids_visible_to``;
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
the filer, an active complainant or POA holder who is the user, and an active
advocate of a complainant. Reading a case gives no right to change it.

Anyone not allowed is told the case does not exist (``404``), so its
existence is not disclosed.
"""

from django.db.models import Q
from rest_framework.exceptions import NotFound

from apps.api.errors import BusinessError
from apps.organizations import selectors as court

from . import errors
from .models import FILING_SIDE_ROLES, JOINABLE_STATUSES, Case, CaseParticipant, CaseStatus

# Statuses in which every party, not only the filing side, reads the case:
# from registration, when it can first be joined (``JOIN-08a``, View Case §1).
PARTY_READABLE_STATUSES = JOINABLE_STATUSES

# Statuses in which the courtroom's staff, not the establishment's, read the
# case. The Scrutiny officer chooses the courtroom at Forward (``SCR-16``), but
# registration still happens at the establishment (scrutiny PRD ``SCR-07``,
# §4: the courtroom takes over from Cognisance onward), so its Case registerer
# keeps reading a case waiting to be registered.
COURTROOM_CHOSEN_STATUSES = (CaseStatus.REGISTERED,)

# Statuses in which a complainant or POA holder matched only by mobile does not
# read the case (``signer_case_ids``): a draft the filer is still writing, and
# a deleted case, which no one reads.
SIGNER_HIDDEN_STATUSES = (CaseStatus.DRAFT_IN_PROGRESS, CaseStatus.DELETED)

# Editable: a draft, and a case sent back for correction (writes in scope only).
# Waiting for signatures or payment it is not: the filer returns it to draft
# first (``filing.return_to_draft``; efiling §4 allows only signing or paying).
EDITABLE_STATUSES = (CaseStatus.DRAFT_IN_PROGRESS, CaseStatus.PENDING_CORRECTION)


def filing_side(user):
    """Match the cases ``user`` is on the filing side of.

    The filer, an active complainant or POA holder who is the user, or an
    active advocate of a complainant.
    """
    return (
        Q(created_by=user)
        | Q(
            participants__person__user=user,
            participants__is_active=True,
            participants__role__in=FILING_SIDE_ROLES,
        )
        | Q(
            representations__advocate__user=user,
            representations__is_active=True,
            representations__case_participant__role__in=FILING_SIDE_ROLES,
        )
    )


def signer_case_ids(user):
    """Ids of the cases ``user`` reads as a complainant or POA holder matched by mobile.

    The participant's person has no account yet, and the user's mobile number
    is the participant's primary mobile on the case (``signing.signer_q``,
    efiling §18): the number the filer entered and the party logs in with.
    Only once the case has left its draft: the filer is still writing it.
    Reading only; changing the filing stays with the filing side.
    """
    # Imported here: the services import this module.
    from .services.signing import signer_q

    if user is None or not user.is_authenticated:
        return CaseParticipant.objects.none().values("case_id")
    return (
        CaseParticipant.objects.active()
        .filter(role__in=FILING_SIDE_ROLES)
        .filter(signer_q(user))
        .exclude(case__status__in=SIGNER_HIDDEN_STATUSES)
        .values("case_id")
    )


def involved_case_ids(user):
    """Ids of the cases ``user`` is involved in on the complainant's side (``GET /cases``).

    The filing side (``filing_side``): the filer, an active complainant or POA
    holder who is the user, an active advocate of a complainant; and a
    complainant or POA holder matched by mobile (``signer_case_ids``). Each
    is a case ``require_case_viewer`` lets the user open.
    """
    if user is None or not user.is_authenticated:
        return Case.objects.none().values("pk")
    return Case.objects.filter(
        Q(pk__in=Case.objects.filter(filing_side(user)).values("pk"))
        | Q(pk__in=signer_case_ids(user))
    ).values("pk")


def ensure_editable(case):
    """Raise ``CASE_NOT_EDITABLE`` unless the case is a draft or sent back for correction.

    A case in correction takes only writes inside its scope: each write
    checks that with ``correction.check_write`` once the case is locked.
    """
    if case.status not in EDITABLE_STATUSES:
        raise BusinessError(errors.CASE_NOT_EDITABLE)


def require_case_editor(case_id, user, *, editable=True):
    """Return a case ``user`` may change as its filing side, or raise ``NotFound``.

    With ``editable`` (every write), the case must also still be changeable
    (``ensure_editable``). The steps that move a case through filing —
    validate, submit-for-*, signing, return to draft — pass ``editable=False``:
    each checks the status it starts from itself.
    """
    case = None
    if user is not None and user.is_authenticated:
        case = (
            Case.objects.filter(filing_side(user), pk=case_id)
            .exclude(status=CaseStatus.DELETED)
            .distinct()
            .first()
        )
    if case is None:
        raise NotFound("Case not found.")
    if editable:
        ensure_editable(case)
    return case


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
    # Imported here: selectors imports the services, which import this module.
    from .selectors import case_ids_visible_to

    if case.status not in PARTY_READABLE_STATUSES:
        return False
    return case_ids_visible_to(user).filter(pk=case.pk).exists()


def is_signer_reader(user, case):
    """Whether ``user`` reads ``case`` as a complainant or POA holder matched by mobile."""
    return signer_case_ids(user).filter(case=case).exists()


def _require_reader(case_id, user, *, parties):
    try:
        return require_case_editor(case_id, user, editable=False)
    except NotFound:
        pass
    case = Case.objects.filter(pk=case_id).exclude(status=CaseStatus.DELETED).first()
    if case is None or not (
        (parties and is_party_reader(user, case))
        or (parties and is_signer_reader(user, case))
        or is_court_reader(user, case)
    ):
        raise NotFound("Case not found.")
    return case


def require_case_viewer(case_id, user):
    """Return a case ``user`` may read — a party or its court staff — or raise ``NotFound``."""
    return _require_reader(case_id, user, parties=True)


def require_filing_reader(case_id, user):
    """Return a case ``user`` may read as its filing side or its court staff, or raise ``NotFound``.

    For what passes between the filer and the court only — the corrections
    asked for and the scrutiny timeline (spec 0024 §8.4): other parties never
    read them, whatever the case's status.
    """
    return _require_reader(case_id, user, parties=False)
