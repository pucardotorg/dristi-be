"""Dependency-direction tests for the addon (spec 0043 #1, #17 "isolation")."""

import ast
from pathlib import Path

from django.test import SimpleTestCase

import addon.sbiepay_payment_gateway

PACKAGE_ROOT = Path(addon.sbiepay_payment_gateway.__file__).parent

DOMAIN_PACKAGE = "apps.payments"

# The addon may import the contract — the provider base class, its dataclasses
# and exceptions — plus the shared settings helpers (``conf``, ``checks``) and
# the label-only ``enums``. It must never reach the domain's behaviour.
FORBIDDEN_MODULES = frozenset(
    {"models", "services", "tasks", "views", "serializers", "urls", "admin", "selectors", "signals"}
)

PROVIDERS_PACKAGE = f"{DOMAIN_PACKAGE}.providers"
PROVIDERS_CONTRACT = f"{PROVIDERS_PACKAGE}.base"


def forbidden_imports(source: str) -> list[str]:
    """Return ``name:line`` for every import of domain behaviour in ``source``."""

    judged_by_name = {DOMAIN_PACKAGE, PROVIDERS_PACKAGE}

    offenders = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if _is_forbidden_module(alias.name):
                    offenders.append(f"{alias.name}:{node.lineno}")
        elif isinstance(node, ast.ImportFrom) and node.module:
            if node.module in judged_by_name:
                for alias in node.names:
                    candidate = f"{node.module}.{alias.name}"
                    if _is_forbidden_module(candidate):
                        offenders.append(f"{candidate}:{node.lineno}")
            elif _is_forbidden_module(node.module):
                offenders.append(f"{node.module}:{node.lineno}")
    return offenders


def _is_forbidden_module(dotted: str) -> bool:
    prefix = f"{DOMAIN_PACKAGE}."
    if not dotted.startswith(prefix):
        return False
    if dotted == PROVIDERS_PACKAGE or dotted.startswith(f"{PROVIDERS_PACKAGE}."):
        return dotted != PROVIDERS_CONTRACT and not dotted.startswith(f"{PROVIDERS_CONTRACT}.")
    return dotted[len(prefix) :].split(".", 1)[0] in FORBIDDEN_MODULES


class AddonIsolationTests(SimpleTestCase):
    """The addon depends on the contract only, and ships no domain surface."""

    def test_no_module_imports_domain_behaviour(self):
        offenders = []
        for path in PACKAGE_ROOT.rglob("*.py"):
            if "tests" in path.parts:
                continue
            for offender in forbidden_imports(path.read_text()):
                offenders.append(f"{path.relative_to(PACKAGE_ROOT)}:{offender}")
        self.assertEqual(offenders, [])

    def test_addon_contributes_no_routes_models_or_errors(self):
        """No models, migrations, URLs, admin or errors.py (spec 0043 #19)."""
        for name in ("models.py", "urls.py", "admin.py", "errors.py", "migrations"):
            self.assertFalse((PACKAGE_ROOT / name).exists(), name)

    def test_no_apps_module_mentions_sbiepay(self):
        """No module under apps.* names the gateway (spec 0043 #1, #17)."""
        apps_payments = (
            Path(addon.sbiepay_payment_gateway.__file__).parents[2] / "apps" / "payments"
        )
        offenders = []
        for path in apps_payments.rglob("*.py"):
            if "tests" in path.parts:
                continue
            if "sbiepay" in path.read_text().lower():
                offenders.append(str(path.name))
        self.assertEqual(offenders, [])
