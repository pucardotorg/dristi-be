"""Who may see and pay a demand (spec 0017 #13).

Access follows ``Demand.case``: anyone involved in the case may list, retrieve
and pay its demands, whatever ``Demand.user_id`` says; everyone else gets
``404 E00105``. "Involved" is read from the cases module (spec 0020):

* the user who filed the case (``Case.created_by``);
* a complainant, accused or POA holder: an active ``CaseParticipant`` whose
  ``Person`` is the user's;
* an advocate: an active ``Representation`` of anyone on the case.

Until the case is registered only its **filing side** is involved: the
filer, complainants and their POA holders, and complainants' advocates
(``apps.cases.access.filing_side``), which also counts a complainant or POA
holder with no account yet as the user of the mobile number entered for them.
The accused side reaches a case from
registration, as it does the case itself (``JOIN-08a``, View Case §1;
``cases.access.PARTY_READABLE_STATUSES``), so an accused who claimed their
record does not see the filing fee of a case still being filed.

Witnesses are not included: #13 lists advocates, clerks, litigants, PoA holders
and parties in person. Clerks are not covered yet, because the cases module does
not link a clerk to an advocate or a case. A participant or advocate who is
removed from the case (soft-deleted, or with an end date that has passed) loses
access at once, including to payments they made.

Everything that decides access goes through the functions below; views,
serializers and services never filter by user themselves.
"""

from django.db.models import Q, QuerySet
from django.utils import timezone

from apps.cases.access import PARTY_READABLE_STATUSES, filing_side
from apps.cases.models import (
    FILING_SIDE_ROLES,
    Case,
    CaseParticipant,
    ParticipantRole,
    Representation,
)
from apps.cases.services.signing import signer_q

from .models import Demand, Payment

# Roles that make a person's participation count as involvement in the case.
INVOLVED_ROLES = (
    ParticipantRole.COMPLAINANT,
    ParticipantRole.ACCUSED,
    ParticipantRole.POA_HOLDER,
)


def involved_case_ids(user) -> QuerySet:
    """Ids of the cases ``user`` is involved in, as a subquery."""

    now = timezone.now()
    as_participant = (
        CaseParticipant.objects.active()
        .filter(
            Q(person__user=user, role__in=INVOLVED_ROLES)
            # A complainant or POA holder with no account yet, by mobile.
            | (signer_q(user) & Q(role__in=FILING_SIDE_ROLES))
        )
        .filter(Q(end_date__isnull=True) | Q(end_date__gt=now))
        .values("case_id")
    )
    as_advocate = (
        Representation.objects.active()
        .filter(advocate__user=user)
        .filter(Q(to_date__isnull=True) | Q(to_date__gt=now))
        .values("case_id")
    )
    on_filing_side = Case.objects.filter(filing_side(user)).values("pk")
    return (
        Case.objects.filter(Q(created_by=user) | Q(pk__in=as_participant) | Q(pk__in=as_advocate))
        .filter(Q(status__in=PARTY_READABLE_STATUSES) | Q(pk__in=on_filing_side))
        .values("pk")
    )


def visible_demands(user, queryset: QuerySet | None = None) -> QuerySet:
    """Demands ``user`` may list, retrieve and pay."""

    queryset = Demand.objects.all() if queryset is None else queryset
    if user is None or not user.is_authenticated:
        return queryset.none()
    return queryset.filter(case_id__in=involved_case_ids(user))


def visible_payments(user, queryset: QuerySet | None = None) -> QuerySet:
    """Payments on demands ``user`` may see."""

    queryset = Payment.objects.all() if queryset is None else queryset
    return queryset.filter(demand__in=visible_demands(user).values("pk"))
