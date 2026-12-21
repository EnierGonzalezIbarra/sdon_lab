"""Import-discipline tests for the simulator adapters (CONTRACTS §1/§10.1).

``import optical_engineering.adapters`` must succeed on a simulator-free host
(the common case here) and must NEVER pull gnpy / mnoptical / mininet / docker /
ONOS into ``sys.modules`` — at package import time or at adapter-module import
time. Capability assessment degrades to reports, not crashes.
"""

from __future__ import annotations

import ast
import subprocess
import sys
from pathlib import Path

import pytest

FORBIDDEN_MODULES = ("gnpy", "mnoptical", "mininet", "docker", "onos")

ADAPTERS_DIR = Path(__file__).resolve().parents[3] / "optical_engineering" / "adapters"
REPO_ROOT = Path(__file__).resolve().parents[4]


def _imported_roots(tree: ast.AST) -> list[str]:
    """Root package names of every import that executes at MODULE LOAD time.

    Imports inside function/class bodies are excluded (the contract permits
    guarded lazy imports there); imports at module level — including inside
    top-level ``try``/``if`` — are load-time imports and must never name a
    simulator package. Relative imports (``from .gnpy import ...`` — the
    adapter's OWN submodule) are excluded: they are package-internal.
    """
    roots: list[str] = []

    def visit(stmts):
        for stmt in stmts:
            if isinstance(stmt, ast.Import):
                roots.extend(alias.name.split(".")[0] for alias in stmt.names)
            elif isinstance(stmt, ast.ImportFrom):
                if stmt.module and not stmt.level:
                    roots.append(stmt.module.split(".")[0])
            elif isinstance(stmt, (ast.If, ast.Try)):
                for field in ("body", "orelse", "finalbody"):
                    visit(getattr(stmt, field, []) or [])
                for handler in getattr(stmt, "handlers", []) or []:
                    visit(handler.body)
            # FunctionDef/AsyncFunctionDef/ClassDef bodies are NOT descended:
            # lazy imports there are the sanctioned pattern.

    visit(tree.body)
    return roots


def test_importing_adapters_pulls_no_simulator_stack():
    import optical_engineering  # noqa: F401
    from optical_engineering import adapters  # noqa: F401
    from optical_engineering.adapters import (  # noqa: F401
        gnpy,
        interfaces,
        matrix,
        mininet_optical,
    )

    leaked = [name for name in FORBIDDEN_MODULES if name in sys.modules]
    assert not leaked, f"forbidden simulator imports leaked: {leaked}"


def test_no_load_time_simulator_imports_in_adapter_sources():
    """AST guard: no adapter module imports a simulator at module load.

    Stricter than the contract (which permits function-level lazy imports):
    the CURRENT design has zero simulator imports anywhere, and this test
    keeps it that way at load time while leaving the sanctioned lazy-import
    extension point available inside functions.
    """
    offenders = []
    for path in sorted(ADAPTERS_DIR.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for root in _imported_roots(tree):
            if root in FORBIDDEN_MODULES:
                offenders.append(f"{path.name}: imports {root!r} at module load")
    assert not offenders, f"load-time simulator imports found: {offenders}"


def test_package_import_does_not_pull_adapters():
    """CONTRACTS §10.1: ``import optical_engineering`` alone must not import
    any adapter (fresh interpreter — no session state pollution)."""
    code = (
        "import sys\n"
        f"sys.path.insert(0, {str(REPO_ROOT / 'engineering')!r})\n"
        "import optical_engineering\n"
        "assert 'optical_engineering.adapters' not in sys.modules, "
        "'package import pulled the adapters subtree'\n"
        f"leaked = [m for m in {FORBIDDEN_MODULES!r} if m in sys.modules]\n"
        "assert not leaked, f'forbidden modules leaked: {leaked}'\n"
        "print('OK')\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        timeout=60,
        cwd=str(REPO_ROOT),
    )
    assert result.returncode == 0, f"package-import discipline broken:\n{result.stderr}"
    assert "OK" in result.stdout


def test_assess_degrades_to_reports_without_simulators():
    """The host case: no simulator present — assessment still yields reports."""
    from optical_engineering.adapters import GNPyAdapter
    from optical_engineering.scenario import load_scenario

    scenario = load_scenario(
        REPO_ROOT / "engineering" / "scenarios" / "exams" / "exam-b-10g-g652b-1310.yaml"
    )
    report = GNPyAdapter().assess(scenario, "course-g652b-1310")
    assert report.verdict == "unsupported"
    assert report.reasons  # never a silent verdict
