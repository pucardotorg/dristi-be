"""Who may read and who may change a filing (spec 0021 §9.6, spec 0029 #6.1, #10.3).

Reading a filing — ``get_viewable_case``:

* **The filing side** — the filer, an active complainant or POA holder who is
  the user, and an active advocate of a complainant (spec 0021 §9.6). The
  accused and witnesses never read the filing here, whatever its status.
* **Court staff, per ``RLE-06``** — once the case is filed at an
  establishment: before a courtroom is chosen, anyone allowed an
  establishment action there; once the Scrutiny officer has chosen one, the
  staff on that courtroom's list. Read through ``organizations.selectors``,
  never a Django permission or a staff title (``RLE-08``).

Anyone else is told the case does not exist (``404``), so its existence is
not disclosed.

Changing a filing stays with the filer (``services.get_case``,
``get_active_case_item``), and acting as its filing side (signing, returning
to draft, correcting) with the filing side (``get_filing_side_case``). Reading
a case gives court staff no right to change it.
"""

from django.db.models import Q
from rest_framework.exceptions import NotFound

from apps.organizations import selectors as court

from .models import FILING_SIDE_ROLES, Case, CaseStatus

# Statuses in which ``Case.court`` is the courtroom the Scrutiny officer chose
# (``SCR-16``). Before them it is at most the filer's choice, which routes nothing.
COURTROOM_CHOSEN_STATUSES = (CaseStatus.PENDING_REGISTRATION, CaseStatus.REGISTERED)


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


def _find_case(found, case_id):
    case = found.filter(pk=case_id).distinct().first()
    if case is None:
        raise NotFound("Case not found.")
    return case


def get_filing_side_case(case_id, user):
    """Return a case ``user`` may act on as its filing side, or raise ``NotFound``.

    Court staff who may read the case are not its filing side: viewing a case
    is no right to answer for its filer.
    """
    return _find_case(Case.objects.filter(filing_side(user)), case_id)


def get_viewable_case(case_id, user):
    """Return a case ``user`` may read — its filing side or its court staff — or raise ``NotFound``."""
    if user is None or not user.is_authenticated:
        raise NotFound("Case not found.")
    case = Case.objects.filter(filing_side(user), pk=case_id).distinct().first()
    if case is not None:
        return case
    case = Case.objects.filter(pk=case_id).first()
    if case is None or not is_court_reader(user, case):
        raise NotFound("Case not found.")
    return case
