"""The dependency direction stays one-way (spec 0028 #1).

Processes calls cases, hearings, payments and locations; none of them, nor
the orders module that will start processes, imports processes. Processes
imports no addon.
"""

import ast
import re
from pathlib import Path

import pytest

APPS_ROOT = Path(__file__).resolve().parents[2]
# A string reference reaches processes without an import, e.g. a lazy FK
# "processes.Process" or an import_string("apps.processes...").
PROCESSES_STRING = re.compile(r"^(apps\.processes(\.|$)|processes\.\w+$)")


def imported_modules(path):
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            yield node.module


def docstrings(tree):
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            body = node.body
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
                yield body[0].value


def references_processes(path):
    """Whether the module imports processes or names it in a string; prose does not count."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    if any(
        m == "apps.processes" or m.startswith("apps.processes.") for m in imported_modules(path)
    ):
        return True
    skip = {id(node) for node in docstrings(tree)}
    return any(
        isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and id(node) not in skip
        and PROCESSES_STRING.match(node.value)
        for node in ast.walk(tree)
    )


def sources(app):
    return sorted((APPS_ROOT / app).rglob("*.py"))


@pytest.mark.parametrize("upstream", ["cases", "hearings", "payments", "locations", "orders"])
def test_upstream_never_references_processes(upstream):
    offenders = [
        str(path.relative_to(APPS_ROOT)) for path in sources(upstream) if references_processes(path)
    ]
    assert offenders == []


def test_processes_imports_no_addon():
    offenders = [
        f"{path.relative_to(APPS_ROOT)}: {module}"
        for path in sources("processes")
        for module in imported_modules(path)
        if module == "addon" or module.startswith("addon.")
    ]
    assert offenders == []
