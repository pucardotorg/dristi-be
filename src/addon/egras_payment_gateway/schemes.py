"""Charge lines → e-GRAS scheme and service-charge pairs (spec 0022 #4.3, #4.3.1).

e-GRAS is paid *per government scheme*, not per line item. A line goes either
to a government head of account (``EGRAS_SCHEME_MAP``) or, for money that is
not a government receipt, straight into a bank account as a service charge
(``EGRAS_SERVICE_ACCOUNT_MAP``). There is no default for either — crediting
money to the wrong head or account is worse than refusing the payment — and the
addon never rounds: e-GRAS carries whole rupees while 0017 carries fractional
fees, so a head or account whose lines do not sum to a whole rupee is a
fee-master decision, not a transport one.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from decimal import Decimal

from apps.payments.providers.base import ChargeLine, ProviderPermanentError

from . import constants


@dataclass(frozen=True)
class Scheme:
    """One head of account and the whole-rupee amount collected into it."""

    code: str
    amount: int


@dataclass(frozen=True)
class ServiceCharge:
    """One ``IFSC-AccountNumber`` and the whole-rupee amount credited to it."""

    account: str
    amount: int


@dataclass(frozen=True)
class Challan:
    """Everything one e-GRAS transaction collects, split by destination."""

    schemes: list[Scheme]
    service_charges: list[ServiceCharge] = field(default_factory=list)

    @property
    def total(self) -> int:
        """``TotalAmount``: the sum of every government and service amount."""

        return sum(s.amount for s in self.schemes) + sum(c.amount for c in self.service_charges)


def _unmapped(line: ChargeLine) -> ProviderPermanentError:
    return ProviderPermanentError(
        constants.EGRAS_SCHEME_UNMAPPED,
        f"No e-GRAS scheme or service account is configured for charge {line.charge_type!r} "
        f"(account head {line.account_head!r}).",
    )


def resolve_scheme(line: ChargeLine, scheme_map: Mapping[str, str]) -> str:
    """Return the 17-character scheme code a charge line credits (spec 0022 #4.3).

    Both ``account_head`` and ``charge_type`` are resolved only through the
    operator-controlled ``EGRAS_SCHEME_MAP``; ``account_head`` is tried first
    because it is the fee master's own snapshot. A charge-supplied value is
    never used as a literal scheme code: ``account_head`` can be set by any
    participant raising a demand over REST, so honouring it directly would let
    the client choose which head of account the treasury credits. An unmapped
    charge is a permanent, operator-visible configuration error.
    """

    return resolve_destination(line, scheme_map, {})[1]


def resolve_destination(
    line: ChargeLine,
    scheme_map: Mapping[str, str],
    service_account_map: Mapping[str, str],
) -> tuple[str, str]:
    """Return ``("scheme", code)`` or ``("service", account)`` for a charge line.

    Keys are looked up ``account_head`` first, then ``charge_type``, each in the
    scheme map before the service-account map (a key in both is a configuration
    error, #9.3). Like scheme codes, the account comes **only** from settings:
    the fee rule's ``account`` details on the demand item are never posted, so
    whoever raises a demand cannot choose the account the money goes to.
    """

    for key in (line.account_head, line.charge_type):
        if not key:
            continue
        if key in scheme_map:
            return "scheme", scheme_map[key]
        if key in service_account_map:
            return "service", service_account_map[key]
    raise _unmapped(line)


def _whole_rupees(destination: str, amount: Decimal) -> int:
    if amount != amount.to_integral_value():
        raise ProviderPermanentError(
            constants.EGRAS_FRACTIONAL_AMOUNT,
            f"{destination} sums to {amount}, which is not a whole number of rupees.",
        )
    return int(amount)


def build_challan(
    lines: Iterable[ChargeLine],
    *,
    scheme_map: Mapping[str, str],
    max_schemes: int,
    service_account_map: Mapping[str, str] | None = None,
) -> Challan:
    """Group charge lines by head and by account, in deterministic order.

    Each head's and each account's amount must be a whole number of rupees.
    Heads are limited by ``max_schemes`` (at most the four government slots),
    accounts by the five service-charge slots. Ordering by code / account keeps
    the built request identical on replay (spec 0017 #9.2 rule 2).
    """

    service_account_map = service_account_map or {}
    heads: dict[str, Decimal] = {}
    accounts: dict[str, Decimal] = {}
    for line in lines:
        kind, destination = resolve_destination(line, scheme_map, service_account_map)
        totals = heads if kind == "scheme" else accounts
        totals[destination] = totals.get(destination, Decimal(0)) + line.amount

    schemes = [Scheme(code, _whole_rupees(f"Scheme {code}", heads[code])) for code in sorted(heads)]
    service_charges = [
        ServiceCharge(account, _whole_rupees(f"Service account {account}", accounts[account]))
        for account in sorted(accounts)
    ]

    if service_charges and not schemes:
        # SCHEMENAME (the first government head) is a mandatory challan field;
        # e-GRAS is a government receipt, so a service charge rides along with one.
        raise ProviderPermanentError(
            constants.EGRAS_SERVICE_CHARGE_ONLY,
            "An e-GRAS challan needs at least one government head; pay the service "
            "charge together with a government fee.",
        )
    if len(schemes) > max_schemes:
        raise ProviderPermanentError(
            constants.EGRAS_TOO_MANY_SCHEMES,
            f"{len(schemes)} schemes exceed the e-GRAS limit of {max_schemes}.",
        )
    if len(service_charges) > constants.MAX_SERVICE_ACCOUNTS:
        raise ProviderPermanentError(
            constants.EGRAS_TOO_MANY_SERVICE_ACCOUNTS,
            f"{len(service_charges)} service accounts exceed the e-GRAS limit of "
            f"{constants.MAX_SERVICE_ACCOUNTS}.",
        )

    return Challan(schemes=schemes, service_charges=service_charges)


def build_schemes(
    lines: Iterable[ChargeLine],
    *,
    scheme_map: Mapping[str, str],
    max_schemes: int,
) -> list[Scheme]:
    """Group charge lines by government scheme only (no service accounts)."""

    return build_challan(lines, scheme_map=scheme_map, max_schemes=max_schemes).schemes
