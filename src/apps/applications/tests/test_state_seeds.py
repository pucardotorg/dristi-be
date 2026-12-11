"""Per-state seed data (data/seed/<state>/applications/) matches the PRDs.

PRDs/application-lifecycle.md v50 ("Application types", "Number formats by state",
ALC-36), payment-logic.md v2.12 §4, state-configuration.md §1.6. Each state is its
own deployment, so each test seeds one state's folder on top of core.
"""

from decimal import Decimal
from io import StringIO

import pytest
from django.conf import settings
from django.core.management import call_command

from apps.applications import conf
from apps.applications.models import ApplicationType
from apps.applications.types import registry
from apps.core.models import Configuration

pytestmark = pytest.mark.django_db

SEED = settings.BASE_DIR.parent / "data" / "seed"
STATES = {"KL": "kerala", "GJ": "gujarat", "PH": "punjab_haryana"}
# Offered in all three states, so seeded from core (v42-v47).
COMMON = {
    "BAIL",
    "EDIT_LITIGANT_DETAILS",
    "CASE_SETTLEMENT",
    "CASE_WITHDRAWAL",
    "DELAY_CONDONATION",
    "GENERIC",
    "ADVANCE_HEARING",
    "POSTPONE_HEARING",
    "POA_CHANGE",
    "PRODUCTION_OF_DOCUMENTS",
    "ADDITION_OF_WITNESS",
    "WARRANT_BY_HAND",
    "ABSENT_APPLICATION",
    "REOPEN_EVIDENCE",
    "OBJECTION",
}
EXTRA = {
    "KL": {"CASE_TRANSFER"},
    "GJ": {"CASE_TRANSFER", "INTERIM_COMPENSATION"},
    "PH": {"INTERIM_COMPENSATION"},
}


@pytest.fixture
def only_core(db, seeded):
    """The applications conftest seeds core types and test numbering; start from core alone."""
    ApplicationType.objects.exclude(code__in=COMMON).delete()
    # The shared world switches on a post-launch type; core seeds it inactive.
    ApplicationType.objects.filter(code="EDIT_LITIGANT_DETAILS").update(is_active=False)
    Configuration.objects.filter(config_set__startswith="applications").delete()


def seed_state(code):
    from django.core.management import call_command

    call_command("seed", str(SEED / STATES[code] / "applications"), "--strict", stdout=StringIO())
    Configuration.objects.update_or_create(
        config_set="tenant", config_key="state_code", defaults={"config_value": code}
    )


def test_core_holds_only_the_types_every_state_offers(only_core):
    assert set(ApplicationType.objects.values_list("code", flat=True)) == COMMON
    post_launch = {"EDIT_LITIGANT_DETAILS", "POA_CHANGE"}
    assert (
        set(ApplicationType.objects.filter(is_active=False).values_list("code", flat=True))
        == post_launch
    )
    assert ApplicationType.objects.get(code="ABSENT_APPLICATION").label == "Exemption Application"


@pytest.mark.parametrize("state", STATES)
def test_each_state_offers_its_types(only_core, state):
    seed_state(state)
    active = set(ApplicationType.objects.active().values_list("code", flat=True))
    post_launch = {"EDIT_LITIGANT_DETAILS", "POA_CHANGE"}
    assert active == (COMMON - post_launch) | EXTRA[state]
    for code in active:
        assert registry.get(code) is not None


@pytest.mark.parametrize(
    ("state", "submission", "replaced", "replacement", "fee", "cis"),
    [
        ("KL", "{filing_number}-AP{n}", True, "CMP/{n}/{year}", Decimal("0"), None),
        ("GJ", "APP/{n}/{year}", False, None, Decimal("3"), None),
        ("PH", "CRM/{n}/{year}", False, "CRM-{n}-{year}", Decimal("20"), 5),
    ],
)
def test_each_state_has_its_numbers_fee_and_cis_outcomes(
    only_core, state, submission, replaced, replacement, fee, cis
):
    seed_state(state)
    settings_ = conf.numbering(state)
    assert settings_["submission_number_format"] == submission
    assert settings_["replace_on_onboarding"] is replaced
    assert settings_["replacement_number_format"] == replacement
    assert conf.fee(state, "BAIL") == fee
    outcomes = conf.cis_outcomes(state)
    assert (len(outcomes) if outcomes else None) == cis


def test_core_alone_cannot_submit(only_core):
    """No numbering in core: a deployment must seed its state (applications.W001)."""
    from apps.applications.checks import numbering_configured

    assert [w.id for w in numbering_configured(databases=["default"])] == ["applications.W001"]
    seed_state("KL")
    assert numbering_configured(databases=["default"]) == []


@pytest.mark.parametrize("state", STATES)
def test_state_seed_is_idempotent(only_core, state):
    seed_state(state)
    out = StringIO()
    call_command("seed", str(SEED / STATES[state] / "applications"), "--strict", stdout=out)
    assert "created 0," in out.getvalue().splitlines()[-1]
