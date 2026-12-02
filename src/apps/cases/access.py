"""Who may read and who may change a filing (spec 0021 §9.6, spec 0029 #6.1, #10.3).

Every case view and service goes through one of two checks.

``require_case_viewer`` — reading a filing:

* **The filing side** (below), from the first draft.
* **Every party, once filed** — an active party on either side who is the
  user and an active advocate of any party (``selectors.case_ids_visible_to``;
  ``JOIN-28``, View Case ``ASM-02``, ``DET-12``). Not before: an accused may
  claim their record while the complainant is still drafting, and a draft is
  the filing side's alone. Witnesses are not parties.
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
from .models import FILING_SIDE_ROLES, Case, CaseStatus

# Statuses in which the courtroom's staff, not the establishment's, read the
# case. The Scrutiny officer chooses the courtroom at Forward (``SCR-16``), but
# registration still happens at the establishment (scrutiny PRD ``SCR-07``,
# §4: the courtroom takes over from Cognisance onward), so its Case registerer
# keeps reading a case waiting to be registered.
COURTROOM_CHOSEN_STATUSES = (CaseStatus.REGISTERED,)

# Editable: a draft, and a case sent back for correction (writes in scope only).
EDITABLE_STATUSES = (CaseStatus.DRAFT_IN_PROGRESS, CaseStatus.PENDING_CORRECTION)
# Also editable until the case is first paid for and filed: an edit sends it
# back to draft first (``services._reopened_if_changed``). A corrected case
# waiting to be signed or paid again is not: its changes were limited to the
# correction scope.
REOPENED_BY_EDIT = (CaseStatus.PENDING_SIGN, CaseStatus.PENDING_PAYMENT)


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


def reopens_on_edit(case):
    """Whether an edit to ``case`` first sends it back to draft: signing or payment, never filed."""
    return case.status in REOPENED_BY_EDIT and case.filed_at is None


def ensure_editable(case):
    """Raise ``CASE_NOT_EDITABLE`` unless the case may still be changed.

    That is a draft; a case waiting for signatures or payment that has never
    been filed, which an edit sends back to draft; and a case sent back for
    correction, which takes only writes inside its scope (each write checks
    that with ``correction.check_write`` once locked).
    """
    if case.status not in EDITABLE_STATUSES and not reopens_on_edit(case):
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
        case = Case.objects.filter(filing_side(user), pk=case_id).distinct().first()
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
    """Whether ``user`` reads ``case`` as one of its parties: any side, once filed."""
    # Imported here: selectors imports the services, which import this module.
    from .selectors import case_ids_visible_to

    if case.filed_at is None:
        return False
    return case_ids_visible_to(user).filter(pk=case.pk).exists()


def require_case_viewer(case_id, user):
    """Return a case ``user`` may read — a party or its court staff — or raise ``NotFound``."""
    try:
        return require_case_editor(case_id, user, editable=False)
    except NotFound:
        pass
    case = Case.objects.filter(pk=case_id).first()
    if case is None or not (is_party_reader(user, case) or is_court_reader(user, case)):
        raise NotFound("Case not found.")
    return case
