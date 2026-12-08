"""Dependency direction (spec 0041 #1, #11 "Isolation").

``apps.workflows`` reads cases only through ``apps.cases.selectors``; and
``apps.users`` never imports ``apps.cases`` (the link runs through a signal).
"""

import ast
from pathlib import Path

from django.test import SimpleTestCase

import apps.users
import apps.workflows

WORKFLOWS_ROOT = Path(apps.workflows.__file__).parent
USERS_ROOT = Path(apps.users.__file__).parent


def _imports_of(source, prefix):
    """``name:line`` for every import of ``prefix`` (or a submodule) in ``source``."""
    offenders = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module:
            names = [node.module]
        else:
            continue
        offenders += [
            f"{n}:{node.lineno}" for n in names if n == prefix or n.startswith(prefix + ".")
        ]
    return offenders


def _modules(root):
    return [
        path
        for path in root.rglob("*.py")
        if "tests" not in path.relative_to(root).parts
    ]


class DependencyDirectionTests(SimpleTestCase):
    def test_the_detector_catches_every_spelling(self):
        for source in (
            "import apps.cases",
            "import apps.cases.models",
            "from apps.cases import models",
            "from apps.cases.services.filing import submit_for_signing",
        ):
            with self.subTest(source=source):
                self.assertTrue(_imports_of(source, "apps.cases"))

    def test_workflows_reads_cases_only_through_selectors(self):
        allowed = {"apps.cases.selectors"}
        offenders = [
            f"{path.relative_to(WORKFLOWS_ROOT)}:{offender}"
            for path in _modules(WORKFLOWS_ROOT)
            for offender in _imports_of(path.read_text(), "apps.cases")
            if offender.rsplit(":", 1)[0] not in allowed
        ]
        self.assertEqual(offenders, [])

    def test_users_never_imports_cases(self):
        offenders = [
            f"{path.relative_to(USERS_ROOT)}:{offender}"
            for path in _modules(USERS_ROOT)
            for offender in _imports_of(path.read_text(), "apps.cases")
        ]
        self.assertEqual(offenders, [])
