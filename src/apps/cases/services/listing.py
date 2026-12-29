"""What each row of ``GET /cases`` says about the caller (spec 0021 §2.2).

``with_list_fields`` annotates what is the same for every caller; this adds
what depends on who is asking, for a whole page at once in a fixed number of
queries, so the frontend routes each row and offers its actions without
opening every case.
"""

from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID

from apps.payments.models import Demand

from ..access import (
    filing_side,
    filing_side_participant_q,
    live_representation_q,
    party_participant_q,
    signer_q,
)
from ..models import (
    Case,
    CaseParticipant,
    CaseStatus,
    FilingDemand,
    FilingDemandStatus,
    ParticipantRole,
    Representation,
)
from .signing import signature_progress

FILER = "FILER"
ADVOCATE = "ADVOCATE"


@dataclass(frozen=True)
class ListRow:
    """The caller's view of one listed case.

    ``my_role``: ``FILER``, ``ADVOCATE``, ``POA_HOLDER``, ``COMPLAINANT`` or
    ``ACCUSED``, the first that applies; ``None`` when none does.
    ``filing_side``: whether the caller may change the filing and move it on
    (``access.filing_side``), which includes a complainant or POA holder
    matched by the mobile number entered for them.
    ``signatures_done`` / ``signatures_total``: ``None`` while the case is a
    draft, before anyone is asked to sign.
    ``my_signature_owed``: the case is waiting for signatures and one of them
    is the caller's.
    ``amount_due``: what is still to pay on the filing bill while the case is
    pending payment; ``None`` otherwise, or before the bill is raised.
    """

    my_role: str | None
    filing_side: bool
    signatures_done: int | None
    signatures_total: int | None
    my_signature_owed: bool
    amount_due: Decimal | None


def list_rows(cases, user) -> dict[UUID, ListRow]:
    """Return ``{case_id: ListRow}`` for a page of ``cases`` as ``user`` sees them."""
    cases = list(cases)
    ids = [case.pk for case in cases]
    if not ids:
        return {}

    on_filing_side = set(
        Case.objects.filter(filing_side(user), pk__in=ids).values_list("pk", flat=True).distinct()
    )
    # An advocate of any party: the accused's advocate lists a registered case too.
    represents = set(
        Representation.objects.filter(
            live_representation_q(), case_id__in=ids, advocate__user=user
        ).values_list("case_id", flat=True)
    )
    is_party = {}
    signs_as = {}
    filing_parties = (
        CaseParticipant.objects.filter(filing_side_participant_q(), case_id__in=ids)
        .filter(signer_q(user))
        .values_list("case_id", "pk", "role")
    )
    for case_id, pk, role in filing_parties:
        is_party.setdefault(case_id, set()).add(role)
        signs_as.setdefault(case_id, set()).add(str(pk))
    # The accused side, and a PoA holder acting for the accused: by account only.
    for case_id, role in CaseParticipant.objects.filter(
        party_participant_q(), case_id__in=ids, person__user=user
    ).values_list("case_id", "role"):
        is_party.setdefault(case_id, set()).add(role)
    # Who must sign comes from the round's slots, so a complainant who gave a
    # PoA (no slot, D9) owes no signature; only slots the caller signs as count.
    progress = signature_progress(cases)
    due = _amounts_due([case for case in cases if case.status == CaseStatus.PENDING_PAYMENT])

    rows = {}
    for case in cases:
        roles = is_party.get(case.pk, set())
        if case.created_by_id == user.pk:
            my_role = FILER
        elif case.pk in represents:
            my_role = ADVOCATE
        elif ParticipantRole.POA_HOLDER in roles:
            my_role = ParticipantRole.POA_HOLDER.value
        elif ParticipantRole.COMPLAINANT in roles:
            my_role = ParticipantRole.COMPLAINANT.value
        elif ParticipantRole.ACCUSED in roles:
            my_role = ParticipantRole.ACCUSED.value
        else:
            my_role = None
        signing = progress[case.pk]
        counted = case.status != CaseStatus.DRAFT_IN_PROGRESS
        rows[case.pk] = ListRow(
            my_role=my_role,
            filing_side=case.pk in on_filing_side,
            signatures_done=len(signing.signed) if counted else None,
            signatures_total=len(signing.signers) if counted else None,
            my_signature_owed=case.status == CaseStatus.PENDING_SIGN
            and bool((signs_as.get(case.pk, set()) & signing.signers) - signing.signed),
            amount_due=due.get(case.pk),
        )
    return rows


def _amounts_due(cases):
    """Return ``{case_id: amount still due}`` on each case's open filing bill."""
    if not cases:
        return {}
    bills = dict(
        FilingDemand.objects.filter(case__in=cases, status=FilingDemandStatus.OPEN).values_list(
            "demand_id", "case_id"
        )
    )
    return {
        bills[demand_id]: amount
        for demand_id, amount in Demand.objects.filter(pk__in=bills).values_list("pk", "due_amount")
    }
