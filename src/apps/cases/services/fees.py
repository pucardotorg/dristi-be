"""The filing bill: drawn from the case, raised as a demand, collected by ``apps.payments``.

Payment is taken upfront, before scrutiny (efiling §19). The flow:

    last signature    -> PENDING_PAYMENT, and the bill is raised as one demand
                         (``raise_filing_demand``); nothing due -> straight on
                         to scrutiny, the payment step skipped
    demand fully paid -> UNDER_SCRUTINY (``on_payment_completed``, from the
                         ``payment_completed`` signal)

``apps.payments`` collects the money: the payer pays the demand through
``/payments/demands/{id}/payments/`` and the provider's callback or poller
confirms it. This module never takes money and never sets a balance.

What is charged comes from the state's rules (``fee_rules``); the case only
supplies facts. After a correction the bill is drawn again and only the
increase is raised, account by account: money paid into one account is never
set against another's. No account getting more raises nothing and skips
payment, with no refund (``LIFE-12``). Process court fee already paid is
netted the same way, as the case's pool (``PMT-04``).

Lock order: the case row, then its ``FilingDemand`` rows. Every path that
takes both keeps it, so a payment notice and a filer's request at the same
moment queue one behind the other instead of deadlocking.
"""

import logging
from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.api.errors import BusinessError
from apps.payments.enums import (
    ChargeType,
    DemandItemStatus,
    DemandStatus,
    PaymentStatus,
    ReferenceType,
)
from apps.payments.models import Demand, DemandItem, Payment
from apps.payments.services import DemandService

from .. import errors
from ..access import require_case_editor, require_case_viewer
from ..models import (
    PARTICIPANT_ORDERING,
    Case,
    CaseDocument,
    CaseEvidence,
    CaseParticipant,
    CaseStatus,
    ComplaintSigningPackage,
    ContactType,
    FilingDemand,
    FilingDemandStatus,
    ParticipantRole,
    Representation,
    UpfrontProcessChoice,
    has_visible_text,
)
from . import correction, fee_rules, pay_tasks
from .case_types import DocumentType, EvidenceType, limitation_deadline
from .contacts import contacts_of, load_contacts
from .services import clear_preview_cache, get_detail_sections

logger = logging.getLogger(__name__)

CENT = Decimal("0.01")
ZERO = Decimal("0.00")
FILING_CHARGE_TYPES = frozenset(ChargeType.values)


def _money(value):
    return Decimal(str(value)).quantize(CENT, rounding=ROUND_HALF_UP)


# Facts (the rule's input)


def delay_condonation_applies(case, today=None):
    """Whether the complaint needs a Delay Condonation Application, against ``today`` (``REF-04``).

    Filed after one calendar month from the cause of action (``JUR-11``). The
    clock is read when the bill is drawn, never cached (``PAY-11``).
    """
    today = today or timezone.localdate()
    jurisdiction = get_detail_sections(case).get("jurisdiction_limitation") or {}
    cause = jurisdiction.get("cause_of_action_date")
    if not cause:
        return False
    try:
        arose = timezone.datetime.fromisoformat(cause).date()
    except (TypeError, ValueError):
        return False
    return today > limitation_deadline(arose)


def _accused(case):
    """Return the active accused, in order, with their contacts loaded."""
    return load_contacts(
        CaseParticipant.objects.active()
        .filter(case=case, role=ParticipantRole.ACCUSED)
        .select_related("institution", "person")
        .order_by(*PARTICIPANT_ORDERING)
    )


def accused_addresses(participant):
    """Return the addresses a process to ``participant`` can go to, in order.

    An institution is served at its own addresses, a person at theirs
    (``ACC-8…12``); every one is charged when selected (``PAY-12``).
    """
    own, of_institution = contacts_of(participant)
    served = of_institution if participant.institution_id else own
    return [row.address for row in served if row.contact_type == ContactType.ADDRESS]


def _accused_label(participant):
    name = participant.entity_name_at_filing or participant.name_at_filing
    label = f"Accused #{participant.ordinal}"
    return f"{label} ({name})" if name else label


def upfront_selection(case, options=None):
    """Return the upfront process rounds of ``case``, one entry per accused and process type.

    Each entry is what the filer chose, or the state's default for a process
    type they have not chosen (``PAY-11``), with the addresses it goes to:
    those chosen, or by default every address the accused has (``PAY-12``).
    Empty where the state offers no upfront payment (``PMT-06``).
    """
    if options is None:
        options = fee_rules.upfront_options(case.case_type, delay_condonation_applies(case))
    if not options.offered:
        return []
    chosen = {
        (row.case_participant_id, row.process_type): row
        for row in UpfrontProcessChoice.objects.filter(case=case)
    }
    selection = []
    for participant in _accused(case):
        addresses = accused_addresses(participant)
        by_id = {str(address.pk): address for address in addresses}
        for option in options.process_types:
            row = chosen.get((participant.pk, option.process_type))
            if row is None:
                rounds, selected, is_default = option.default_rounds, addresses, True
            else:
                # An address removed since it was chosen no longer counts.
                selected = [by_id[i] for i in row.address_ids if i in by_id]
                rounds, is_default = row.rounds, False
            selection.append(
                {
                    "participant": participant,
                    "option": option,
                    "rounds": rounds,
                    "addresses": selected,
                    "is_default": is_default,
                }
            )
    return selection


def selection_problems(selection):
    """Return ``(field, message)`` for each upfront choice the bill cannot be drawn from.

    A process paid for needs at least one address (``PAY-12``), and its rounds
    must be within the state's range (``PAY-10``), which may have changed
    since the choice was saved.
    """
    problems = []
    for entry in selection:
        option, rounds = entry["option"], entry["rounds"]
        field = f"upfront_processes.{entry['participant'].pk}.{option.process_type}"
        label = f"{option.label} for {_accused_label(entry['participant'])}"
        if not option.min_rounds <= rounds <= option.max_rounds:
            problems.append(
                (
                    field,
                    f"{label}: choose between {option.min_rounds} and {option.max_rounds} rounds.",
                )
            )
        # A default goes to every address; an accused with none is reported
        # as having no address by the completeness check.
        elif rounds and not entry["addresses"] and not entry["is_default"]:
            problems.append((field, f"{label}: select at least one address."))
    return problems


def _affidavit_count(case, complainants):
    sworn = 1 if has_visible_text(case.affidavit) else 0
    in_person = sum(
        1
        for complainant in complainants
        if complainant.is_party_in_person
        and has_visible_text(complainant.party_in_person_affidavit)
    )
    uploaded = (
        CaseDocument.objects.active()
        .filter(case=case, document_type=DocumentType.AFFIDAVIT)
        .count()
    )
    return sworn + in_person + uploaded


def fee_facts(case, selection):
    """Return the facts the ``FILING_FEES`` rule draws the bill from."""
    complainants = list(
        CaseParticipant.objects.active()
        .filter(case=case, role=ParticipantRole.COMPLAINANT)
        .order_by("ordinal")
    )
    # A party in person has no representation, so is never counted (PMT-02).
    # An ended representation does not count; one ending later still does.
    now = timezone.now()
    representations = (
        Representation.objects.active()
        .filter(case=case, case_participant__in=complainants)
        .filter(Q(to_date__isnull=True) | Q(to_date__gt=now))
    )
    advocates_of = defaultdict(set)
    for participant_id, advocate_id in representations.values_list(
        "case_participant_id", "advocate_id"
    ):
        advocates_of[participant_id].add(advocate_id)
    cheque_total = sum(
        (
            Decimal(str(item.evidence_info.get("amount") or 0))
            for item in CaseEvidence.objects.active().filter(
                case=case, evidence_type=EvidenceType.CHEQUE
            )
        ),
        Decimal(0),
    )
    processes = [
        {
            "case_participant_id": str(entry["participant"].pk),
            "accused_ordinal": entry["participant"].ordinal,
            "process_type": entry["option"].process_type,
            "description": f"{entry['option'].label} — {_accused_label(entry['participant'])}",
            "rounds": entry["rounds"],
            "addresses": len(entry["addresses"]),
        }
        for entry in selection
        if entry["rounds"] and entry["addresses"]
    ]
    return {
        "case_type": case.case_type,
        "advocate_count": len(set().union(*advocates_of.values())) if advocates_of else 0,
        "complainants": [
            {"ordinal": c.ordinal, "advocate_count": len(advocates_of.get(c.pk, ()))}
            for c in complainants
        ],
        "cheque_total": float(cheque_total),
        "delay_condonation": delay_condonation_applies(case),
        "affidavit_count": _affidavit_count(case, complainants),
        "processes": processes,
    }


# The bill


def _item(line, case):
    """Turn one rule line into a demand item, or None for a line of nothing."""
    unit_amount = _money(line["unit_amount"])
    if unit_amount <= 0:
        return None
    if line["charge_type"] not in FILING_CHARGE_TYPES:
        logger.error(
            "event=FILING_FEES_UNAVAILABLE rule=%s reason=unknown charge type %s",
            fee_rules.FEES_RULE,
            line["charge_type"],
        )
        raise BusinessError(errors.FILING_FEES_NOT_CONFIGURED)
    breakdown = line.get("quantity_breakdown") or {}
    quantity = 1
    for factor in breakdown.values():
        quantity *= factor
    metadata = {"quantity_breakdown": breakdown} if breakdown else {}
    for key in ("case_participant_id", "process_type", "account"):
        if line.get(key):
            metadata[key] = line[key]
    return {
        "charge_type": line["charge_type"],
        "reference_type": ReferenceType.CASE_FILING,
        "reference_id": str(case.pk),
        "description": line["description"],
        "quantity": Decimal(quantity),
        "unit_amount": unit_amount,
        "amount": _money(unit_amount * quantity),
        "account_head": line.get("account_head", ""),
        "metadata": metadata,
    }


def _account(line):
    """Return the account a bill line is paid into: its account head, else its charge type.

    A line with no account head is taken to have an account of its own. This
    is close to, not the same as, how the payment gateway picks a line's
    scheme: it uses the account head only where its scheme map names it, and
    several heads may share one scheme.
    """
    return line.get("account_head") or line["charge_type"]


def _paid_by_account(case):
    """Return ``{account: amount}`` already paid on the case's filing demands."""
    demand_ids = FilingDemand.objects.filter(case=case).values("demand_id")
    paid = defaultdict(lambda: ZERO)
    for account_head, charge_type, amount in DemandItem.objects.filter(
        demand_id__in=demand_ids, status=DemandItemStatus.PAID
    ).values_list("account_head", "charge_type", "paid_amount"):
        paid[_account({"account_head": account_head, "charge_type": charge_type})] += amount
    return paid


def _net(items, paid):
    """Take what was already paid off the bill, account by account (``LIFE-12``, ``PMT-04``).

    Only the increase going to each account is collected: what was paid into
    an account is applied to that account's lines in order, and never to
    another account's, so money is not moved between accounts. A line paid in
    full is dropped; a line paid in part is billed for the rest. Nothing is
    refunded where an account now gets less. Process court fee lines share one
    account, so what was paid on them works as the case's pool (``PMT-04``).
    """
    remaining = dict(paid)
    billed = []
    for item in items:
        account = _account(item)
        credit = min(remaining.get(account, ZERO), item["amount"])
        if credit:
            remaining[account] -= credit
        due = item["amount"] - credit
        if due <= 0:
            continue
        if credit:
            metadata = {**item["metadata"], "already_paid": str(credit)}
            metadata.pop("quantity_breakdown", None)
            item = {
                **item,
                "quantity": Decimal(1),
                "unit_amount": due,
                "amount": due,
                "description": f"{item['description']} (balance)",
                "metadata": metadata,
            }
        billed.append(item)
    return billed


def draw_bill(case, *, strict=True):
    """Return the case's bill now: every line, what was paid before, and what is due.

    Raises ``FILING_FEES_NOT_CONFIGURED`` when the state's rules cannot be
    evaluated. An upfront choice that cannot be billed raises
    ``UPFRONT_SELECTION_INVALID`` when ``strict``; otherwise it is left off the
    bill and reported in ``problems``, as a draft's preview shows it.
    """
    options = fee_rules.upfront_options(case.case_type, delay_condonation_applies(case))
    selection = upfront_selection(case, options)
    problems = selection_problems(selection)
    if problems and strict:
        raise errors.UPFRONT_SELECTION_INVALID.validation_error(
            {field: [message] for field, message in problems}
        )
    if problems:
        invalid = {field for field, _ in problems}
        selection = [
            entry
            for entry in selection
            if f"upfront_processes.{entry['participant'].pk}.{entry['option'].process_type}"
            not in invalid
        ]
    facts = fee_facts(case, selection)
    items = [item for line in fee_rules.fee_lines(facts) if (item := _item(line, case))]
    total = sum((item["amount"] for item in items), ZERO)
    paid = _paid_by_account(case)
    due_items = _net(items, paid)
    return {
        "items": items,
        "total_amount": total,
        "already_paid": sum(paid.values(), ZERO),
        "due_items": due_items,
        "amount_due": sum((item["amount"] for item in due_items), ZERO),
        "options": options,
        "problems": [{"field": field, "message": message} for field, message in problems],
    }


# Raising the demand and acting on payment


def open_filing_demand(case):
    """Return the case's open filing bill, or None."""
    return FilingDemand.objects.filter(case=case, status=FilingDemandStatus.OPEN).first()


def _signing_round(case):
    return (
        ComplaintSigningPackage.objects.filter(case=case)
        .order_by("-signing_round")
        .values_list("signing_round", flat=True)
        .first()
        or 0
    )


def move(case, status, user=None, **fields):
    """Move the locked ``case`` to ``status``; a plain save, so the step is in its history."""
    case.status = status
    if user is not None:
        case.updated_by = user
    for name, value in fields.items():
        setattr(case, name, value)
    case.save()
    clear_preview_cache(case.pk)


def _settled_at(case):
    """When the case's filing bill was paid: the last successful payment on its bills.

    The payment's own completion time, not when its notice was handled, which
    can be later (a payment settled before midnight, noticed after). None when
    nothing was paid: a bill of nothing.
    """
    return (
        Payment.objects.filter(
            demand_id__in=FilingDemand.objects.filter(case=case).values("demand_id"),
            status=PaymentStatus.SUCCESS,
            completed_at__isnull=False,
        )
        .order_by("-completed_at")
        .values_list("completed_at", flat=True)
        .first()
    )


def _file(case, user=None):
    """Send the locked ``case`` to scrutiny: it is filed (efiling ``LIFE``, §4).

    It is filed when its bill was paid (``_settled_at``), whichever path files
    it, the payment notice or the filer's own request; with nothing to pay,
    now. A case resubmitted after correction keeps its first filing date:
    limitation and delay run from it.
    """
    filed_at = case.filed_at or _settled_at(case) or timezone.now()
    move(case, CaseStatus.UNDER_SCRUTINY, user, filed_at=filed_at)


def raise_filing_demand(case, user):
    """Raise the bill of the locked ``case``, just moved to PENDING_PAYMENT.

    Only the amount due is raised: the whole bill the first time, the increase
    after a correction. With nothing due, no demand is raised and the case goes
    straight to scrutiny (``LIFE-12``). Returns the ``FilingDemand``, or None.
    """
    if case.status != CaseStatus.PENDING_PAYMENT:
        raise BusinessError(
            errors.INVALID_STATUS_TRANSITION,
            f"A bill is raised only for a case in {CaseStatus.PENDING_PAYMENT}; "
            f"this one is {case.status}.",
        )
    if (existing := settle_open_demand(case)) is not None:
        return existing
    if FilingDemand.objects.filter(
        case=case, status=FilingDemandStatus.PAID, signing_round=_signing_round(case)
    ).exists():
        # Paid in full while its notice was lost: the case is filed.
        _file(case, user)
        return None
    bill = draw_bill(case)
    if bill["amount_due"] <= 0:
        _file(case, user)
        return None
    # Raised with no actor, so nobody can cancel the bill over REST (spec 0017
    # #13): the case waits on it until it is paid. Who raised it is kept in
    # its metadata.
    demand = DemandService.raise_demand(
        case=case,
        reference_type=ReferenceType.CASE_FILING,
        reference_id=str(case.pk),
        items=[
            {key: value for key, value in item.items() if key != "amount"}
            for item in bill["due_items"]
        ],
        # The filer pays; anyone on the case may (spec 0017 #13).
        user_id=case.created_by_id,
        organization_id=case.court_id,
        metadata={
            "case_type": case.case_type,
            "filing_number": case.filing_number or "",
            "total_amount": str(bill["total_amount"]),
            "already_paid": str(bill["already_paid"]),
            "raised_by": str(user.pk) if user is not None else "",
        },
    )
    filing_demand = FilingDemand.objects.create(
        case=case,
        demand_id=demand.pk,
        signing_round=_signing_round(case),
        total_amount=demand.total_amount,
        lines=[
            {
                key: str(value) if isinstance(value, Decimal) else value
                for key, value in item.items()
            }
            for item in bill["due_items"]
        ],
        created_by=user,
        updated_by=user,
    )
    pay_tasks.open_pay_task(case, filing_demand)
    return filing_demand


def _settle(filing_demand):
    """Bring the locked open ``filing_demand`` in line with its demand; return its status.

    A demand paid while its notice was lost is recorded as paid; one cancelled
    in ``apps.payments`` (its raiser may cancel it there) no longer holds the
    case, and a new bill is raised for it.
    """
    status = Demand.objects.filter(pk=filing_demand.demand_id).values_list("status", flat=True)
    status = status.first()
    if status == DemandStatus.PAID:
        filing_demand.status = FilingDemandStatus.PAID
    elif status in (DemandStatus.CANCELLED, None):
        filing_demand.status = FilingDemandStatus.CANCELLED
    else:
        return filing_demand.status
    filing_demand.save(update_fields=["status", "updated_at"])
    # The payment task follows the bill: a lost notice that paid it completes
    # it; a cancellation in apps.payments expires it (spec 0041 #5.4).
    if filing_demand.status == FilingDemandStatus.PAID:
        pay_tasks.complete_pay_task(filing_demand.case, filing_demand)
    else:
        pay_tasks.expire_pay_task(filing_demand.case, filing_demand)
    return filing_demand.status


def settle_open_demand(case):
    """Return the locked ``case``'s open filing bill after settling it, or None."""
    filing_demand = (
        FilingDemand.objects.select_for_update()
        .filter(case=case, status=FilingDemandStatus.OPEN)
        .first()
    )
    if filing_demand is None or _settle(filing_demand) != FilingDemandStatus.OPEN:
        return None
    return filing_demand


def cancel_open_bill(case, user=None, reason="Draft deleted (LIFE-14)."):
    """Cancel the locked ``case``'s open filing bill, nothing having been paid on it.

    For deleting a filing up to payment (efiling ``LIFE-14``): the delete-draft
    step calls this before the case is deleted, so its ``CASE_FILING`` demand
    is no longer payable. Nothing to cancel returns None. A bill paid in part
    or in full is refused (``DEMAND_NOT_CANCELLABLE``): a case with money
    paid on it is not deleted.
    """
    filing_demand = settle_open_demand(case)
    if filing_demand is None:
        return None
    DemandService.cancel_demand(
        Demand.objects.get(pk=filing_demand.demand_id), reason=reason, actor=user
    )
    filing_demand.status = FilingDemandStatus.CANCELLED
    filing_demand.save(update_fields=["status", "updated_at"])
    pay_tasks.expire_pay_task(case, filing_demand)
    return filing_demand


def bill_settled(case):
    """Whether the locked ``case`` in PENDING_PAYMENT may go on to scrutiny.

    Its open bill is paid, or none is open and nothing is due: paid in this
    signing round, or a bill of nothing.
    """
    if settle_open_demand(case) is not None:
        return False
    if FilingDemand.objects.filter(
        case=case, status=FilingDemandStatus.PAID, signing_round=_signing_round(case)
    ).exists():
        return True
    return draw_bill(case)["amount_due"] <= 0


def file_if_settled(case, user):
    """File the locked ``case`` if its bill is settled; raise ``PAYMENT_PENDING`` otherwise."""
    if not bill_settled(case):
        raise BusinessError(errors.PAYMENT_PENDING)
    _file(case, user)


def on_payment_completed(demand_id, demand_paid):
    """Act on a payment of the demand ``demand_id``; idempotent.

    Once the case's open bill is fully paid, the case is filed and goes to
    scrutiny. A demand the case did not raise, a part payment, or one already
    acted on changes nothing. Returns whether the case moved.

    The case is locked before its bill, as everywhere else (see the module
    docstring): a filer asking for scrutiny at the same moment then waits for
    this, or this for them, instead of the two deadlocking.
    """
    if not demand_paid:
        return False
    with transaction.atomic():
        # A bill never changes case, so its case can be read before locking.
        case_id = (
            FilingDemand.objects.filter(demand_id=demand_id)
            .values_list("case_id", flat=True)
            .first()
        )
        if case_id is None:
            return False
        case = Case.objects.select_for_update().get(pk=case_id)
        # Read again under the lock: the filer may have settled it meanwhile.
        filing_demand = FilingDemand.objects.select_for_update().get(demand_id=demand_id)
        if filing_demand.status != FilingDemandStatus.OPEN:
            return False
        if not Demand.objects.filter(pk=demand_id, status=DemandStatus.PAID).exists():
            return False
        filing_demand.status = FilingDemandStatus.PAID
        filing_demand.save(update_fields=["status", "updated_at"])
        pay_tasks.complete_pay_task(case, filing_demand)
        if case.status != CaseStatus.PENDING_PAYMENT:
            logger.warning(
                "event=FILING_PAID_OUT_OF_STATUS case=%s status=%s demand=%s",
                case.pk,
                case.status,
                demand_id,
            )
            return False
        _file(case)
    logger.info("event=CASE_FILED_ON_PAYMENT case=%s demand=%s", case.pk, demand_id)
    return True


# Upfront process choices (efiling §19.2)


def upfront_choice_problem(option, participant, rounds, address_ids):
    """Return ``(field, message)`` for an upfront choice the case cannot bill, or None.

    ``option`` is the state's option for the process type (None when it is not
    offered), ``participant`` the accused. The one rule for every way a choice
    is saved: the filing API and the admin.
    """
    if option is None:
        return "process_type", "This process type is not offered for upfront payment."
    if not option.min_rounds <= rounds <= option.max_rounds:
        return "rounds", f"Choose between {option.min_rounds} and {option.max_rounds} rounds."
    known = {str(address.pk) for address in accused_addresses(participant)}
    if unknown := [i for i in address_ids if i not in known]:
        return "address_ids", f"Not an address of this accused: {', '.join(unknown)}."
    if rounds and not address_ids:
        return "address_ids", "Select at least one address."
    return None


def save_upfront_processes(case, user, choices):
    """Replace the filer's upfront process choices on the locked, editable ``case``.

    ``choices`` are ``{case_participant_id, process_type, rounds, address_ids}``.
    Each accused and process type sent is set; one not sent keeps its choice or
    the default. Refused where the state offers no upfront payment
    (``UPFRONT_NOT_OFFERED``), and for an accused, process type, rounds or
    address the state or the case does not allow. In a correction the accused
    must be open, as their addresses may have changed since the choice.
    """
    options = fee_rules.upfront_options(case.case_type, delay_condonation_applies(case))
    if not options.offered:
        raise BusinessError(errors.UPFRONT_NOT_OFFERED)
    accused = {participant.pk: participant for participant in _accused(case)}
    problems = {}
    rows = []
    seen = set()
    for index, choice in enumerate(choices):
        prefix = f"processes[{index}]"
        participant = accused.get(choice["case_participant_id"])
        option = options.get(choice["process_type"])
        if participant is None:
            problems[f"{prefix}.case_participant_id"] = ["Must be an active accused of this case."]
            continue
        key = (participant.pk, choice["process_type"])
        if key in seen:
            problems[prefix] = ["Each accused and process type may be given only once."]
            continue
        seen.add(key)
        rounds = choice["rounds"]
        address_ids = list(dict.fromkeys(str(i) for i in choice.get("address_ids", [])))
        if problem := upfront_choice_problem(option, participant, rounds, address_ids):
            field, message = problem
            problems[f"{prefix}.{field}"] = [message]
            continue
        rows.append((participant, option.process_type, rounds, address_ids))
    if problems:
        raise errors.UPFRONT_SELECTION_INVALID.validation_error(problems)
    for participant, process_type, rounds, address_ids in rows:
        existing = UpfrontProcessChoice.objects.filter(
            case_participant=participant, process_type=process_type
        ).first()
        old = {"rounds": existing.rounds, "address_ids": existing.address_ids} if existing else {}
        new = {"rounds": rounds, "address_ids": address_ids}
        correction.check_write(
            case,
            user,
            ParticipantRole.ACCUSED,
            correction.changes(case, ParticipantRole.ACCUSED, old, new, field="processes"),
            # An institution's representatives share its addresses, so a change
            # made through one may leave the choices for the others without any.
            records=[
                other.ordinal - 1
                for other in accused.values()
                if other.pk == participant.pk
                or (
                    participant.institution_id
                    and other.institution_id == participant.institution_id
                )
            ],
        )
        if existing is None:
            UpfrontProcessChoice.objects.create(
                case=case,
                case_participant=participant,
                process_type=process_type,
                rounds=rounds,
                address_ids=address_ids,
                created_by=user,
                updated_by=user,
            )
        elif old != new:
            existing.rounds = rounds
            existing.address_ids = address_ids
            existing.updated_by = user
            existing.save()


# What the endpoints return


def _demand_summary(filing_demand):
    if filing_demand is None:
        return None
    demand = Demand.objects.filter(pk=filing_demand.demand_id).first()
    if demand is None:
        return None
    return {
        "demand_id": demand.pk,
        "demand_number": demand.demand_number,
        "status": demand.status,
        "total_amount": demand.total_amount,
        "paid_amount": demand.paid_amount,
        "due_amount": demand.due_amount,
    }


def get_fees(case):
    """Return the bill of ``case`` as it stands, and the open demand raised for it.

    A choice that cannot be billed is reported in ``problems`` and left off.
    """
    bill = draw_bill(case, strict=False)
    return {
        "case_id": case.pk,
        "case_status": case.status,
        "currency": "INR",
        "lines": bill["items"],
        "total_amount": bill["total_amount"],
        "already_paid": bill["already_paid"],
        "amount_due": bill["amount_due"],
        "problems": bill["problems"],
        "demand": _demand_summary(open_filing_demand(case)),
    }


def get_upfront_processes(case):
    """Return the upfront process options of ``case`` and each accused's choices."""
    options = fee_rules.upfront_options(case.case_type, delay_condonation_applies(case))
    selection = upfront_selection(case, options) if options.offered else []
    by_accused = defaultdict(list)
    for entry in selection:
        by_accused[entry["participant"].pk].append(entry)
    accused = (
        [
            {
                "participant": participant,
                "name": participant.entity_name_at_filing or participant.name_at_filing,
                "addresses": accused_addresses(participant),
                "processes": by_accused[participant.pk],
            }
            for participant in _accused(case)
        ]
        if options.offered
        else []
    )
    return {
        "case_id": case.pk,
        "offered": options.offered,
        "process_types": [
            {
                "process_type": option.process_type,
                "label": option.label,
                "min_rounds": option.min_rounds,
                "max_rounds": option.max_rounds,
                "default_rounds": option.default_rounds,
            }
            for option in options.process_types
        ],
        "accused": accused,
    }


def fees_for(case_id, user):
    """Return the bill of a case ``user`` may preview (spec 0021 §9.6)."""
    return get_fees(require_case_viewer(case_id, user))


def upfront_processes_for(case_id, user):
    """Return the upfront process choices of a case ``user`` may preview."""
    return get_upfront_processes(require_case_viewer(case_id, user))


def set_upfront_processes(case_id, user, choices):
    """Save ``user``'s upfront process choices on their own editable case; return them all."""
    from .services import editing

    with editing(require_case_editor(case_id, user), user) as case:
        save_upfront_processes(case, user, choices)
    return get_upfront_processes(case)
