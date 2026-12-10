"""Scheme (head of account) mapping tests (spec 0022 #4.3)."""

from django.test import SimpleTestCase

from addon.egras_payment_gateway import constants
from addon.egras_payment_gateway.schemes import (
    Scheme,
    ServiceCharge,
    build_challan,
    build_schemes,
    resolve_destination,
    resolve_scheme,
)
from apps.payments.providers.base import ProviderPermanentError

from .base import make_line

SCHEME_MAP = {
    "COURT_FEE": "0030-01-501-01-00",
    "0040-02-502-02-00": "0040-02-502-02-00",
    "PROCESS_COURT_FEE": "0050-03-503-03-00",
}


def build(lines, max_schemes=4):
    return build_schemes(lines, scheme_map=SCHEME_MAP, max_schemes=max_schemes)


class ResolveSchemeTests(SimpleTestCase):
    def test_account_head_is_tried_first(self):
        line = make_line("10", charge_type="COURT_FEE", account_head="0040-02-502-02-00")
        self.assertEqual(resolve_scheme(line, SCHEME_MAP), "0040-02-502-02-00")

    def test_unmapped_account_head_code_is_not_used_directly(self):
        """A client-supplied account_head is never a literal scheme code (spec 0022 #4.3)."""
        line = make_line("10", charge_type="UNKNOWN", account_head="9999-99-999-99-99")
        with self.assertRaises(ProviderPermanentError) as caught:
            resolve_scheme(line, SCHEME_MAP)
        self.assertEqual(caught.exception.code, constants.EGRAS_SCHEME_UNMAPPED)

    def test_bogus_account_head_cannot_override_the_charge_type_mapping(self):
        """Reviewer repro: a valid-format account_head must not pick the head of account."""
        line = make_line("10", charge_type="COURT_FEE", account_head="9999-99-999-99-99")
        self.assertEqual(
            resolve_scheme(line, {"COURT_FEE": "0030-01-101-01-01"}), "0030-01-101-01-01"
        )

    def test_charge_type_is_the_fallback(self):
        line = make_line("10", charge_type="COURT_FEE", account_head="")
        self.assertEqual(resolve_scheme(line, SCHEME_MAP), "0030-01-501-01-00")

    def test_unmapped_charge_is_a_permanent_error(self):
        line = make_line("10", charge_type="MYSTERY_FEE", account_head="")
        with self.assertRaises(ProviderPermanentError) as caught:
            resolve_scheme(line, SCHEME_MAP)
        self.assertEqual(caught.exception.code, constants.EGRAS_SCHEME_UNMAPPED)


class BuildSchemesTests(SimpleTestCase):
    def test_lines_on_one_head_are_grouped_and_summed(self):
        schemes = build([make_line("10"), make_line("15")])
        self.assertEqual(schemes, [Scheme("0030-01-501-01-00", 25)])

    def test_two_half_rupee_lines_on_one_head_pass(self):
        schemes = build([make_line("12.50"), make_line("12.50")])
        self.assertEqual(schemes, [Scheme("0030-01-501-01-00", 25)])

    def test_a_lone_fractional_head_fails(self):
        with self.assertRaises(ProviderPermanentError) as caught:
            build([make_line("12.50")])
        self.assertEqual(caught.exception.code, constants.EGRAS_FRACTIONAL_AMOUNT)

    def test_schemes_are_ordered_by_code(self):
        schemes = build(
            [
                make_line("5", charge_type="PROCESS_COURT_FEE"),
                make_line("7", charge_type="COURT_FEE"),
            ]
        )
        self.assertEqual(
            [scheme.code for scheme in schemes], ["0030-01-501-01-00", "0050-03-503-03-00"]
        )

    def test_too_many_schemes_fail(self):
        lines = [
            make_line("1", charge_type="COURT_FEE"),
            make_line("1", charge_type="PROCESS_COURT_FEE"),
        ]
        with self.assertRaises(ProviderPermanentError) as caught:
            build_schemes(lines, scheme_map=SCHEME_MAP, max_schemes=1)
        self.assertEqual(caught.exception.code, constants.EGRAS_TOO_MANY_SCHEMES)


AWF_ACCOUNT = "PUNB0098810-0988102100001192"
SERVICE_MAP = {"ADVOCATE_WELFARE_FUND": AWF_ACCOUNT}


def challan(lines, max_schemes=4, service_account_map=SERVICE_MAP):
    return build_challan(
        lines,
        scheme_map=SCHEME_MAP,
        max_schemes=max_schemes,
        service_account_map=service_account_map,
    )


class ServiceChargeTests(SimpleTestCase):
    """Charges credited straight to a bank account (spec 0022 #4.3.1)."""

    def test_service_charge_goes_to_its_account_not_a_head(self):
        result = challan(
            [make_line("10"), make_line("50", charge_type="ADVOCATE_WELFARE_FUND")],
            max_schemes=1,
        )
        self.assertEqual(result.schemes, [Scheme("0030-01-501-01-00", 10)])
        self.assertEqual(result.service_charges, [ServiceCharge(AWF_ACCOUNT, 50)])
        self.assertEqual(result.total, 60)

    def test_service_accounts_do_not_count_against_max_schemes(self):
        result = challan(
            [make_line("10"), make_line("50", charge_type="ADVOCATE_WELFARE_FUND")],
            max_schemes=1,
        )
        self.assertEqual(len(result.schemes), 1)

    def test_lines_on_one_account_are_summed(self):
        result = challan(
            [
                make_line("10"),
                make_line("25", charge_type="ADVOCATE_WELFARE_FUND"),
                make_line("25", charge_type="ADVOCATE_WELFARE_FUND"),
            ]
        )
        self.assertEqual(result.service_charges, [ServiceCharge(AWF_ACCOUNT, 50)])

    def test_account_head_key_selects_the_account(self):
        line = make_line("50", charge_type="OTHER_FEE", account_head="AWF-PANCHKULA")
        self.assertEqual(
            resolve_destination(line, SCHEME_MAP, {"AWF-PANCHKULA": AWF_ACCOUNT}),
            ("service", AWF_ACCOUNT),
        )

    def test_account_head_wins_over_charge_type(self):
        """As for heads: the fee master's account_head is tried before the charge type."""
        line = make_line("50", charge_type="ADVOCATE_WELFARE_FUND", account_head="COURT_FEE")
        self.assertEqual(
            resolve_destination(line, SCHEME_MAP, SERVICE_MAP), ("scheme", "0030-01-501-01-00")
        )

    def test_unmapped_account_details_on_the_line_are_never_used(self):
        """An account the demand names itself is not posted: only settings choose accounts."""
        line = make_line("50", charge_type="ADVOCATE_WELFARE_FUND", account_head=AWF_ACCOUNT)
        with self.assertRaises(ProviderPermanentError) as caught:
            resolve_destination(line, SCHEME_MAP, {})
        self.assertEqual(caught.exception.code, constants.EGRAS_SCHEME_UNMAPPED)

    def test_fractional_service_amount_fails(self):
        with self.assertRaises(ProviderPermanentError) as caught:
            challan([make_line("10"), make_line("12.50", charge_type="ADVOCATE_WELFARE_FUND")])
        self.assertEqual(caught.exception.code, constants.EGRAS_FRACTIONAL_AMOUNT)

    def test_service_charge_alone_is_refused(self):
        """SCHEMENAME is mandatory: a challan needs a government head."""
        with self.assertRaises(ProviderPermanentError) as caught:
            challan([make_line("50", charge_type="ADVOCATE_WELFARE_FUND")])
        self.assertEqual(caught.exception.code, constants.EGRAS_SERVICE_CHARGE_ONLY)

    def test_more_than_five_accounts_fail(self):
        accounts = {f"FUND_{n}": f"PUNB0098810-09881021000011{n:02d}" for n in range(6)}
        lines = [make_line("10")] + [make_line("1", charge_type=key) for key in accounts]
        with self.assertRaises(ProviderPermanentError) as caught:
            challan(lines, service_account_map=accounts)
        self.assertEqual(caught.exception.code, constants.EGRAS_TOO_MANY_SERVICE_ACCOUNTS)

    def test_accounts_are_ordered_deterministically(self):
        accounts = {"B_FUND": "SBIN0000002-200000002", "A_FUND": "SBIN0000001-100000001"}
        result = challan(
            [
                make_line("10"),
                make_line("1", charge_type="B_FUND"),
                make_line("2", charge_type="A_FUND"),
            ],
            service_account_map=accounts,
        )
        self.assertEqual(
            [c.account for c in result.service_charges],
            ["SBIN0000001-100000001", "SBIN0000002-200000002"],
        )

    def test_build_schemes_ignores_service_accounts(self):
        """The government-only helper still refuses a line with no head."""
        with self.assertRaises(ProviderPermanentError) as caught:
            build([make_line("50", charge_type="ADVOCATE_WELFARE_FUND")])
        self.assertEqual(caught.exception.code, constants.EGRAS_SCHEME_UNMAPPED)
