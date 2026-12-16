"""Startup validation of the cases settings."""

from django.conf import settings
from django.core.checks import Error, Tags, Warning, register
from django.db import DatabaseError

from .services import DRAFT_CACHE_ALIAS

DUMMY_CACHE = "django.core.cache.backends.dummy.DummyCache"


@register()
def check_draft_cache(app_configs, **kwargs):
    """Refuse a missing or dummy draft-session cache.

    A draft exists only in this cache until its first save. With a dummy
    backend ``POST /cases`` would still return a draft id, and every save on
    it would then fail with 404 and nothing to say why.
    """
    backend = settings.CACHES.get(DRAFT_CACHE_ALIAS, {}).get("BACKEND")
    if backend is None:
        return [
            Error(
                f"CACHES has no {DRAFT_CACHE_ALIAS!r} alias for case draft sessions.",
                hint="Set STATE_CACHE_REDIS_URL.",
                id="cases.E001",
            )
        ]
    if backend == DUMMY_CACHE:
        return [
            Error(
                f"CACHES[{DRAFT_CACHE_ALIAS!r}] is a dummy cache; case draft sessions would be lost.",
                hint="Point STATE_CACHE_REDIS_URL at a Redis database.",
                id="cases.E002",
            )
        ]
    return []


ADVOCATE_SIGNING_HINT = (
    "Seed the state's data/seed/<state>/signing/ directory, or add an active ADVOCATE_SIGNING "
    "business rule in admin (spec 0044 #4)."
)


@register(Tags.database)
def check_advocate_signing_rule(app_configs, databases=None, **kwargs):
    """Warn when no advocate signing rule exists; refuse one that breaks its contract.

    Without the rule the ``SIG-03`` default applies (spec 0044 #4.5), so the
    state's own choice is not in force: say so at startup (``check
    --database``, ``migrate``). A broken rule refuses every submission for
    signing (``E07052``); a sample case with one represented complainant is
    evaluated, so a rule that only fails on evaluation is caught too.
    """
    if not databases:
        return []
    from apps.core.models import BusinessRule
    from apps.core.rules.exceptions import RuleError

    from . import signing_rules

    try:
        if not BusinessRule.objects.active().filter(code=signing_rules.RULE_CODE).exists():
            return [
                Warning(
                    "No active ADVOCATE_SIGNING rule: the SIG-03 default applies (advocates "
                    "sign, one per complainant).",
                    hint=ADVOCATE_SIGNING_HINT,
                    id="cases.W003",
                )
            ]
        signing_rules.evaluate(
            {
                "case_type": "CHEQUE_BOUNCE",
                "advocate_count": 1,
                "complainants": [
                    {
                        "ordinal": 1,
                        "is_institution": False,
                        "has_poa_holder": False,
                        "is_party_in_person": False,
                        "advocate_count": 1,
                    }
                ],
            }
        )
    except DatabaseError:
        # Not migrated yet: ``migrate`` runs database checks before it creates the tables.
        return []
    except (RuleError, signing_rules.ContractError) as exc:
        return [
            Error(
                f"The ADVOCATE_SIGNING rule cannot decide a signing round: {exc}",
                hint=ADVOCATE_SIGNING_HINT,
                id="cases.E003",
            )
        ]
    return []
