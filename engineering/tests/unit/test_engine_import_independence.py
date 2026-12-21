"""Boundary tests: the analytical core stays independent of the simulator stack
and free of fiber-identity branches (CONTRACTS §1/§10.3, ADR-003).

Importing the engine must NEVER pull gnpy / mnoptical / mininet / docker / ONOS
into ``sys.modules``. And no module may branch on fiber identity: no
``profile_id ==`` / ``fiber_class ==`` checks, no fiber-variant name literals
(A5 greps for this — self-grep keeps it honest from inside).
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

FORBIDDEN_MODULES = ("gnpy", "mnoptical", "mininet", "docker", "onos")

# Fiber-variant name literals that must never appear in engine modules (the
# engine resolves profile DATA, it never branches on variant identity).
FORBIDDEN_VARIANT_LITERALS = (
    "g652",
    "g653",
    "g655",
    "g.652",
    "g.653",
    "g.655",
)

FORBIDDEN_BRANCHES = (
    re.compile(r"profile_id\s*=="),
    re.compile(r"fiber_class\s*=="),
    re.compile(r"fiber_profile_id\s*=="),
)

ENGINE_DIR = Path(__file__).resolve().parents[2] / "optical_engineering"

A2_MODULES = (
    "units.py",
    "results.py",
    "budget.py",
    "reach.py",
    "compensation.py",
    "repeaters.py",
    "models/__init__.py",
    "models/interfaces.py",
    "models/attenuation.py",
    "models/chromatic_dispersion.py",
    "models/pmd.py",
)


def test_importing_a2_modules_pulls_no_simulator_stack():
    import optical_engineering  # noqa: F401
    from optical_engineering import (  # noqa: F401
        budget,
        compensation,
        reach,
        repeaters,
        results,
        units,
    )
    from optical_engineering.models import (  # noqa: F401
        attenuation,
        chromatic_dispersion,
        interfaces,
        pmd,
    )

    leaked = [name for name in FORBIDDEN_MODULES if name in __import__("sys").modules]
    assert not leaked, f"forbidden simulator imports leaked: {leaked}"


def test_no_fiber_variant_literals_in_a2_modules():
    offenders = []
    for relpath in A2_MODULES:
        text = (ENGINE_DIR / relpath).read_text(encoding="utf-8").lower()
        for literal in FORBIDDEN_VARIANT_LITERALS:
            if literal in text:
                offenders.append(f"{relpath}: {literal!r}")
    assert not offenders, f"fiber-variant literals found: {offenders}"


def test_no_fiber_identity_branches_in_a2_modules():
    offenders = []
    for relpath in A2_MODULES:
        text = (ENGINE_DIR / relpath).read_text(encoding="utf-8")
        for pattern in FORBIDDEN_BRANCHES:
            if pattern.search(text):
                offenders.append(f"{relpath}: {pattern.pattern}")
    assert not offenders, f"fiber-identity branches found: {offenders}"


def test_conventions_document_the_course_factors():
    # The 440 reach coefficient and 2.35 Gaussian factor must be documented as
    # COURSE conventions, not universal constants (plan §12.3).
    from optical_engineering.models import chromatic_dispersion as cd

    conventions = " ".join(cd.CONVENTIONS.values()).lower()
    assert "course" in conventions
    assert "not a universal constant" in conventions or "not universal" in conventions
    assert "440" in conventions
    assert "2.35" in conventions
