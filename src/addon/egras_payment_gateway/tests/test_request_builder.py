"""e-Challan form-building tests (spec 0022 #4)."""

from datetime import datetime, timedelta
from decimal import Decimal
from uuid import UUID

from django.test import SimpleTestCase

from addon.egras_payment_gateway import constants, sanitise
from addon.egras_payment_gateway.request_builder import (
    application_number,
    build_remarks,
    build_request,
    financial_year,
    select_bank,
    valid_upto,
)
from apps.payments.providers.base import ProviderPermanentError

from .base import make_config, make_line, make_request


class FinancialYearTests(SimpleTestCase):
    def test_year_boundaries_in_ist(self):
        self.assertEqual(financial_year(datetime(2026, 10, 12, 9, 0, tzinfo=constants.IST)), "2627")
        self.assertEqual(financial_year(datetime(2027, 3, 31, 23, 0, tzinfo=constants.IST)), "2627")
        self.assertEqual(financial_year(datetime(2027, 4, 1, 0, 30, tzinfo=constants.IST)), "2728")


class ValidUptoTests(SimpleTestCase):
    def test_initiated_at_in_ist_plus_horizon(self):
        # 20:00 UTC on 31 Dec is already 1 Jan in IST.
        initiated = datetime.fromisoformat("2026-12-31T20:00:00+00:00")
        self.assertEqual(valid_upto(initiated, timedelta(days=9)), "10/01/2027")


class ApplicationNumberTests(SimpleTestCase):
    def test_deterministic_prefixed_and_bounded(self):
        reference = UUID("0f9d3a6c1b2e4f5a7b8c9d0e1f2a3b4c")
        number = application_number(reference, "DR")
        self.assertTrue(number.startswith("DR"))
        self.assertEqual(len(number), 20)
        self.assertEqual(number, application_number(reference, "DR"))


class RemarksTests(SimpleTestCase):
    def test_short_batch_is_verbatim(self):
        self.assertEqual(
            build_remarks(("DMD-1", "DMD-2"), "Dristi {demand_numbers}"), "Dristi DMD-1 DMD-2"
        )

    def test_large_batch_is_cut_with_and_n_more(self):
        numbers = tuple(f"DMD-{i:04d}" for i in range(100))
        remarks = build_remarks(numbers, "Dristi {demand_numbers}")
        self.assertLessEqual(len(remarks), sanitise.MAX_REMARKS)
        self.assertIn("more", remarks)


class BankSelectionTests(SimpleTestCase):
    def setUp(self):
        self.config = make_config()

    def test_requested_bank_is_used(self):
        self.assertEqual(select_bank({"bank": "UPI"}, self.config), "UPI")

    def test_default_is_used_when_none_requested(self):
        self.assertEqual(select_bank({}, self.config), "SBI")

    def test_invalid_bank_raises_with_field(self):
        with self.assertRaises(ProviderPermanentError) as caught:
            select_bank({"bank": "HDFC"}, self.config)
        self.assertEqual(caught.exception.code, constants.EGRAS_INVALID_BANK)
        self.assertEqual(caught.exception.field, "bank")

    def test_missing_bank_with_no_default_raises(self):
        with self.assertRaises(ProviderPermanentError) as caught:
            select_bank({}, make_config(default_bank=""))
        self.assertEqual(caught.exception.code, constants.EGRAS_BANK_REQUIRED)
        self.assertEqual(caught.exception.field, "bank")


class BuildRequestTests(SimpleTestCase):
    def setUp(self):
        self.config = make_config()

    def test_every_field_and_its_source(self):
        request = make_request([make_line("25")])
        built = build_request(request, self.config)
        form = built.form_fields

        self.assertEqual(built.provider_payment_id, form[constants.FIELD_APPLICATION_NUMBER])
        self.assertEqual(form[constants.FIELD_DTO], "01")
        self.assertEqual(form[constants.FIELD_OFFICE_NAME], "0102DDO1")
        self.assertEqual(form[constants.FIELD_PTYPE], constants.PTYPE_NET_BANKING)
        # e-GRAS staging rejects ptype=N without it; 12 Oct + 9-day horizon.
        self.assertEqual(form[constants.FIELD_VALID_UPTO], "21/10/2026")
        self.assertEqual(form[constants.FIELD_UURL], self.config.return_url)
        self.assertEqual(form[constants.FIELD_CHALLAN_YEAR], "2627")
        self.assertEqual(form[constants.FIELD_TOTAL_AMOUNT], "25")
        self.assertEqual(form[constants.FIELD_SCHEME_COUNT], "1")
        self.assertEqual(form[constants.scheme_name_field(1)], "0030-01-501-01-00")
        self.assertEqual(form[constants.fee_amount_field(1)], "25")

    def test_single_scheme_field_names_match_nic_sample(self):
        """NIC v3.6 sample posts the first head as ``SCHEMENAME`` with ``FEEAMOUNT1``."""
        form = build_request(make_request([make_line("25")]), self.config).form_fields
        self.assertIn("SCHEMENAME", form)
        self.assertNotIn("SCHEMENAME1", form)
        self.assertIn("FEEAMOUNT1", form)

    def two_head_request(self):
        return make_request(
            [
                make_line("10", charge_type="COURT_FEE"),
                make_line("15", charge_type="PROCESS_COURT_FEE"),
            ],
            amount=Decimal("25"),
        )

    TWO_HEAD_MAP = {
        "COURT_FEE": "0030-01-501-01-00",
        "PROCESS_COURT_FEE": "0099-09-909-09-09",
    }

    def test_default_refuses_a_second_head(self):
        """Multi-scheme field names are unconfirmed (Q-3): one head unless opted in."""
        config = make_config(scheme_map=self.TWO_HEAD_MAP)
        with self.assertRaises(ProviderPermanentError) as caught:
            build_request(self.two_head_request(), config)
        self.assertEqual(caught.exception.code, constants.EGRAS_TOO_MANY_SCHEMES)

    def test_second_scheme_name_is_suffixed(self):
        """Opted in, a second head posts as ``SCHEMENAME2`` / ``FEEAMOUNT2``."""
        config = make_config(scheme_map=self.TWO_HEAD_MAP, max_schemes=4)
        form = build_request(self.two_head_request(), config).form_fields
        self.assertEqual(form["SCHEMECOUNT"], "2")
        self.assertIn("SCHEMENAME", form)
        self.assertIn("SCHEMENAME2", form)
        self.assertIn("FEEAMOUNT2", form)

    def test_total_equals_sum_of_fee_amounts(self):
        request = make_request(
            [
                make_line("20", charge_type="COURT_FEE"),
                make_line("5", charge_type="PROCESS_COURT_FEE"),
            ],
            amount=Decimal("25"),
        )
        config = make_config(
            scheme_map={
                "COURT_FEE": "0030-01-501-01-00",
                "PROCESS_COURT_FEE": "0099-09-909-09-09",
            },
            max_schemes=4,
        )
        form = build_request(request, config).form_fields
        fees = sum(int(form[constants.fee_amount_field(i)]) for i in (1, 2))
        self.assertEqual(int(form[constants.FIELD_TOTAL_AMOUNT]), fees)

    def test_replay_is_identical(self):
        request = make_request([make_line("25")])
        self.assertEqual(
            build_request(request, self.config).form_fields,
            build_request(request, self.config).form_fields,
        )

    def test_non_inr_currency_is_rejected(self):
        request = make_request([make_line("25")], currency="USD")
        with self.assertRaises(ProviderPermanentError) as caught:
            build_request(request, self.config)
        self.assertEqual(caught.exception.code, constants.EGRAS_UNSUPPORTED_CURRENCY)

    def test_amount_inconsistent_with_scheme_total_is_rejected(self):
        request = make_request([make_line("25")], amount=Decimal("30"))
        with self.assertRaises(ProviderPermanentError) as caught:
            build_request(request, self.config)
        self.assertEqual(caught.exception.code, constants.EGRAS_AMOUNT_INCONSISTENT)


AWF_ACCOUNT = "PUNB0098810-0988102100001192"


class ServiceChargeRequestTests(SimpleTestCase):
    """Service charges post in SCHEMENAME5…9 / FEEAMOUNT6…10 (NIC v3.7, spec 0022 #4.3.1)."""

    def setUp(self):
        self.config = make_config(service_account_map={"ADVOCATE_WELFARE_FUND": AWF_ACCOUNT})
        self.request = make_request(
            [
                make_line("60", charge_type="COURT_FEE"),
                make_line("50", charge_type="ADVOCATE_WELFARE_FUND"),
            ]
        )

    def test_service_charge_posts_in_the_first_service_slot(self):
        form = build_request(self.request, self.config).form_fields

        self.assertEqual(form["SCHEMENAME"], "0030-01-501-01-00")
        self.assertEqual(form["FEEAMOUNT1"], "60")
        self.assertEqual(form["SCHEMENAME5"], AWF_ACCOUNT)
        self.assertEqual(form["FEEAMOUNT6"], "50")
        for unused in ("SCHEMENAME2", "SCHEMENAME3", "SCHEMENAME4", "FEEAMOUNT5"):
            self.assertNotIn(unused, form)

    def test_total_and_count_include_the_service_charge(self):
        form = build_request(self.request, self.config).form_fields

        self.assertEqual(form[constants.FIELD_TOTAL_AMOUNT], "110")
        self.assertEqual(form[constants.FIELD_SCHEME_COUNT], "2")
        amounts = [int(v) for k, v in form.items() if k.startswith("FEEAMOUNT")]
        self.assertEqual(sum(amounts), int(form[constants.FIELD_TOTAL_AMOUNT]))

    def test_service_slots_follow_the_government_slots_with_several_heads(self):
        config = make_config(
            scheme_map={"COURT_FEE": "0030-01-501-01-00", "TALWANA_FEE": "0099-09-909-09-09"},
            max_schemes=4,
            service_account_map={"ADVOCATE_WELFARE_FUND": AWF_ACCOUNT},
        )
        request = make_request(
            [
                make_line("10", charge_type="COURT_FEE"),
                make_line("50", charge_type="TALWANA_FEE"),
                make_line("50", charge_type="ADVOCATE_WELFARE_FUND"),
            ]
        )
        form = build_request(request, config).form_fields

        self.assertEqual(form["SCHEMENAME2"], "0099-09-909-09-09")
        self.assertEqual(form["FEEAMOUNT2"], "50")
        self.assertEqual(form["SCHEMENAME5"], AWF_ACCOUNT)
        self.assertEqual(form["FEEAMOUNT6"], "50")
        self.assertEqual(form[constants.FIELD_SCHEME_COUNT], "3")
        self.assertEqual(form[constants.FIELD_TOTAL_AMOUNT], "110")

    def test_metadata_records_the_service_charges(self):
        metadata = build_request(self.request, self.config).metadata

        self.assertEqual(metadata["total"], 110)
        self.assertEqual(metadata["service_charges"], [{"account": AWF_ACCOUNT, "amount": 50}])

    def test_without_service_charges_metadata_is_unchanged(self):
        metadata = build_request(make_request([make_line("25")]), self.config).metadata
        self.assertNotIn("service_charges", metadata)

    def test_amount_must_cover_the_service_charge(self):
        request = make_request(
            [
                make_line("60", charge_type="COURT_FEE"),
                make_line("50", charge_type="ADVOCATE_WELFARE_FUND"),
            ],
            amount=Decimal("60"),
        )
        with self.assertRaises(ProviderPermanentError) as caught:
            build_request(request, self.config)
        self.assertEqual(caught.exception.code, constants.EGRAS_AMOUNT_INCONSISTENT)

    def test_log_line_masks_the_account_number(self):
        with self.assertLogs(constants.LOGGER_NAME, level="INFO") as logs:
            build_request(self.request, self.config)
        line = "\n".join(logs.output)
        self.assertIn("PUNB0098810-****1192", line)
        self.assertNotIn("0988102100001192", line)

    def test_replay_is_identical(self):
        self.assertEqual(
            build_request(self.request, self.config).form_fields,
            build_request(self.request, self.config).form_fields,
        )
