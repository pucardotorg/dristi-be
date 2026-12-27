"""Who may see and pay a demand (spec 0017 #13, Access).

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
access at once, including to payments they made. A deleted case is nobody's:
its demands are ``404``, as the case is (spec 0017 Access PY-5, 0040 A-1).

This is still this module's own copy of "who is on the case". PY-5 replaces it
with the cases module's rule once C-1 (spec 0040 #4) makes
``case_ids_visible_to`` and ``filing_side`` apply end and to dates (A-4), which
the query below does and they do not yet.

``demand_actions`` and ``payment_actions`` give the ``allowed_actions`` of a
demand or payment (spec 0017 Access PY-7), from the same predicates the views
and services check.

The collection desk (spec 0032 #9.2, #10) is not case scoped: it is checked
with the court actions of ``court_actions.py`` at the court of the request's
cases (spec 0017 Access PY-2), never with Django permissions, groups,
``is_staff`` or ``is_superuser`` (spec 0040 A-10). A request's court is the
establishment of each payment's case; a case not yet placed at one (a filing
fee paid before scrutiny) passes for a holder of the action at any
establishment. Every payment of the request must pass.

Everything that decides access goes through the functions below; views,
serializers and services never filter by user themselves.
"""

from django.db.models import Exists, OuterRef, Q, QuerySet
from django.utils import timezone

from apps.api import errors as api_errors
from apps.api.errors import BusinessError
from apps.cases.access import PARTY_READABLE_STATUSES, filing_side
from apps.cases.models import (
    FILING_SIDE_ROLES,
    Case,
    CaseParticipant,
    CaseStatus,
    ParticipantRole,
    Representation,
)
from apps.cases.services.signing import signer_q
from apps.organizations import selectors as court

from . import errors
from .court_actions import (
    CANCEL_COLLECTION,
    RECORD_COLLECTION,
    RECORD_LATE_COLLECTION,
    VIEW_COLLECTIONS,
)
from .enums import DemandItemStatus, DemandStatus, PaymentStatus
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
        .exclude(status=CaseStatus.DELETED)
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


# ``allowed_actions`` (spec 0017 Access PY-7, 0040 A-8)
DEMAND_PAY = "pay"
DEMAND_CANCEL = "cancel"
DEMAND_ACTIONS = (DEMAND_PAY, DEMAND_CANCEL)

PAYMENT_CONFIRM = "confirm"
PAYMENT_CANCEL = "cancel"
PAYMENT_SHOW_ACTION = "show_action"
PAYMENT_ACTIONS = (PAYMENT_CONFIRM, PAYMENT_CANCEL, PAYMENT_SHOW_ACTION)


def demand_actions(user, demand: Demand) -> list[str]:
    """What ``user``, who can see ``demand``, may do with it now.

    ``pay``: the demand is payable and has an unpaid item with no payment in
    flight (``E06001``, ``E06002``, ``E06005`` would not apply). ``cancel``:
    the caller raised it, and it is unpaid with nothing in flight (``E06022``,
    ``E06021`` would not apply). Reads the prefetched payments and their items
    (``selectors.demands_for``).
    """

    open_payments = [payment for payment in demand.payments.all() if payment.is_open]
    in_flight = {row.demand_item_id for payment in open_payments for row in payment.items.all()}
    actions = []
    if demand.is_payable and any(
        item.status == DemandItemStatus.UNPAID and item.pk not in in_flight
        for item in demand.items.all()
    ):
        actions.append(DEMAND_PAY)
    if demand.is_raised_by(user) and demand.status == DemandStatus.RAISED and not open_payments:
        actions.append(DEMAND_CANCEL)
    return actions


def payment_actions(user, payment: Payment) -> list[str]:
    """What ``user``, who can see ``payment``, may do with it now.

    Only the payment's creator follows it up (``E06017``), while it is open
    (``E06011``); its instructions are shown again only while it is
    ``PENDING`` at a provider (``E06025``). A gateway may still refuse a
    cancel (``E06012``, ``E06013``): that is the provider's word, not known here.
    """

    if not payment.is_created_by(user) or not payment.is_open:
        return []
    actions = [PAYMENT_CONFIRM, PAYMENT_CANCEL]
    if payment.status == PaymentStatus.PENDING and payment.provider:
        actions.append(PAYMENT_SHOW_ACTION)
    return actions


# ---------------------------------------------------------------------------
# Collection desk (spec 0017 Access PY-2, spec 0032 #9.2, #10)
# ---------------------------------------------------------------------------
COLLECTION_RECORD = "record"
COLLECTION_RECORD_LATE = "record_late"
COLLECTION_CANCEL = "cancel"
COLLECTION_ACTIONS = (COLLECTION_RECORD, COLLECTION_RECORD_LATE, COLLECTION_CANCEL)

# Payment statuses a late collection may be recorded against (spec 0032 #8.5).
CLOSED_STATUSES = (PaymentStatus.FAILED, PaymentStatus.CANCELLED)


def _collection_establishments(user, action) -> set[str]:
    """Ids of the establishments where ``user`` holds ``action``, from their memoised grants.

    An establishment action is always granted at the establishment (spec 0029
    #5.4), and only at an active one, to an active employee.
    """

    return {grant.organization_id for grant in court.grants_of(user) if grant.action == action.code}


def holds_collection_desk(user, *actions) -> bool:
    """Whether ``user`` holds each of ``actions`` (default: view) at some establishment."""

    return all(
        _collection_establishments(user, action) for action in actions or (VIEW_COLLECTIONS,)
    )


def require_collection_desk(user, *actions) -> None:
    """``403 E06029`` unless ``user`` holds each of ``actions`` at some establishment.

    Every collection endpoint calls it first, before any lookup or row lock, so
    a caller who could never act learns nothing and locks nothing.
    """

    if not holds_collection_desk(user, *actions):
        raise BusinessError(errors.COLLECTION_ACTION_REQUIRED)


def _collection_scope(user, action) -> Q:
    """Payments whose case passes ``action`` for ``user``: at its establishment, or unplaced."""

    held = _collection_establishments(user, action)
    if not held:
        return Q(pk__in=[])
    return Q(demand__case__establishment_id__in=held) | Q(
        demand__case__establishment_id__isnull=True
    )


def _courts_of(payments) -> set | None:
    """The establishment ids of the payments' cases (``None`` for one not yet placed).

    ``None`` when there are no payments: an empty request passes nothing.
    """

    ids = [payment.pk for payment in payments]
    if not ids:
        return None
    return {
        None if pk is None else str(pk)
        for pk in Payment.objects.filter(pk__in=ids).values_list(
            "demand__case__establishment_id", flat=True
        )
    }


def _passes(user, action, courts) -> bool:
    if not courts:
        return False
    held = _collection_establishments(user, action)
    return bool(held) and all(pk is None or pk in held for pk in courts)


def can_collect(user, action, payments) -> bool:
    """Whether every payment's case passes ``action`` for ``user`` (the request's court).

    A placed case needs the action at its establishment; a case not yet placed
    needs it at any establishment (spec 0017 Access, "The request's court").
    """

    return _passes(user, action, _courts_of(payments))


def require_collection(user, action, payments) -> None:
    """Refuse a collection request the caller may not see or act on (A-1, A-2).

    ``404 E00105`` unless ``user`` holds ``payments.view_collections`` at the
    request's court, so a request elsewhere is not revealed; then ``403
    E06029`` unless they hold ``action`` there too. Raises ``BusinessError``,
    never DRF's ``NotFound``: the admin catches only ``BusinessError``.
    """

    if not can_collect(user, VIEW_COLLECTIONS, payments):
        raise BusinessError(api_errors.NOT_FOUND)
    if action != VIEW_COLLECTIONS and not can_collect(user, action, payments):
        raise BusinessError(errors.COLLECTION_ACTION_REQUIRED)


def collection_payments(user, queryset: QuerySet | None = None) -> QuerySet:
    """Payments of ``queryset`` whose case passes ``payments.view_collections`` for ``user``."""

    queryset = Payment.objects.all() if queryset is None else queryset
    return queryset.filter(_collection_scope(user, VIEW_COLLECTIONS))


def visible_collection_groups(user, queryset: QuerySet) -> QuerySet:
    """Rows of ``queryset`` (payments or attestations) whose whole request ``user`` may see.

    A request is left out when any payment sharing its reference is outside
    the caller's courts: a batch across two establishments is seen only by
    someone holding the action at both.
    """

    outside = Payment.objects.filter(
        provider=OuterRef("provider"), provider_payment_id=OuterRef("provider_payment_id")
    ).exclude(_collection_scope(user, VIEW_COLLECTIONS))
    inside = collection_payments(
        user,
        Payment.objects.filter(
            provider=OuterRef("provider"), provider_payment_id=OuterRef("provider_payment_id")
        ),
    )
    return queryset.filter(Exists(inside)).exclude(Exists(outside))


def collection_actions(user, payments, *, recorded: bool = False) -> list[str]:
    """``allowed_actions`` of a collection request the caller can see (spec 0017 Access PY-7).

    ``record``: the request is open. ``record_late``: it failed or was
    cancelled with nothing recorded, and the caller also holds the late action.
    ``cancel``: it is open. Each needs its action at the request's court.
    """

    payments = list(payments)
    courts = _courts_of(payments)
    is_open = all(payment.is_open for payment in payments)
    closed = any(payment.status in CLOSED_STATUSES for payment in payments)
    can_record = _passes(user, RECORD_COLLECTION, courts)
    actions = []
    if is_open and not recorded and can_record:
        actions.append(COLLECTION_RECORD)
    if closed and not recorded and can_record and _passes(user, RECORD_LATE_COLLECTION, courts):
        actions.append(COLLECTION_RECORD_LATE)
    if is_open and _passes(user, CANCEL_COLLECTION, courts):
        actions.append(COLLECTION_CANCEL)
    return actions
