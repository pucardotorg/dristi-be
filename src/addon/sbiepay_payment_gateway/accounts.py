"""Charge lines → SBIePay Multiaccount settlement split (spec 0043 #4.5).

SBIePay can settle one transaction into several of the merchant's accounts, each
named by an *account identifier* configured in the SBIePay merchant panel. This
is the SBIePay counterpart of e-GRAS heads of account, with the same rule: money
in the wrong account is worse than a refused payment, so **there is no default
account** and a charge-supplied value is never used directly as an identifier.
The split is off by default; when off every rupee settles into the merchant's
single account and this module is not used.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from decimal import Decimal

from apps.payments.providers.base import ChargeLine, ProviderPermanentError

from . import constants, packets


@dataclass(frozen=True)
class AccountInstruction:
    """One settlement account and the amount directed to it."""

    identifier: str
    amount: Decimal


def resolve_identifier(line: ChargeLine, account_map: Mapping[str, str]) -> str:
    """Return the settlement-account identifier a charge line credits (#4.5).

    ``account_head`` is looked up first (the fee master's own snapshot), then
    ``charge_type``, both only through the operator-controlled map. An unmapped
    charge is a permanent, operator-visible configuration error — never a default
    account — because whoever raises a demand must not choose where money lands.
    """

    for key in (line.account_head, line.charge_type):
        if key and key in account_map:
            return account_map[key]
    raise ProviderPermanentError(
        constants.SBIEPAY_ACCOUNT_UNMAPPED,
        f"No SBIePay settlement account is configured for charge {line.charge_type!r} "
        f"(account head {line.account_head!r}).",
    )


def build_account_packet(
    lines: Iterable[ChargeLine],
    *,
    account_map: Mapping[str, str],
    total: Decimal,
) -> tuple[str, list[AccountInstruction]]:
    """Group charge lines by settlement account into the Multiaccount packet.

    ``amt1|INR|acct1||amt2|INR|acct2||…`` in deterministic identifier order
    (spec 0017 #9.2 rule 2). The account amounts must sum to ``total`` (the
    request amount) exactly, else ``SBIEPAY_AMOUNT_INCONSISTENT``. A batch across
    several demands produces one split for the whole transaction.
    """

    groups: dict[str, Decimal] = {}
    for line in lines:
        identifier = resolve_identifier(line, account_map)
        groups[identifier] = groups.get(identifier, Decimal(0)) + line.amount

    instructions = [
        AccountInstruction(identifier=identifier, amount=groups[identifier])
        for identifier in sorted(groups)
    ]

    summed = sum((instruction.amount for instruction in instructions), Decimal(0))
    if summed != total:
        raise ProviderPermanentError(
            constants.SBIEPAY_AMOUNT_INCONSISTENT,
            f"The SBIePay account split sums to {summed}, not the request amount {total}.",
        )

    packet = "||".join(
        packets.pipe_join(
            [
                packets.format_amount(instruction.amount),
                constants.ACCOUNT_CURRENCY,
                instruction.identifier,
            ]
        )
        for instruction in instructions
    )
    return packet, instructions
