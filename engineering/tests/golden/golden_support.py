"""Shared helpers for the TASK-LE-004 golden pytest suite (A5-owned).

INDEPENDENCE RULE: every expected value asserted in this suite comes from
``fixtures/golden/expected-values.json`` (wave-1, independently derived from
plan §5/§8 + CONTRACTS §5) or from the wave-2 re-derivations recorded in
DERIVATION.md (appended sections). Nothing is read from implementation
output, ``result_to_dict`` or calculator return values. Tolerances are taken
FROM THE FIXTURE, per value, and are never widened here.

Fixture scenario key -> landed scenario file mapping (A0-1 granularity;
A0-verified complete, 11 fixture keys <-> 12 landed files):

  t23-p1a-1300            -> course/t23-p1a-1300nm.yaml
  t23-p1a-1550            -> course/t23-p1a-1550nm.yaml
  t23-p1b-50km            -> course/t23-p1b-50km.yaml
  t23-p1b-60km-variant    -> (variant of t23-p1b-50km at the statement's
                             60 km — no separate file per A0-1; the variant
                             is exercised by editing the in-memory edge
                             length, never the YAML)
  t23-p2                  -> course/t23-p2-g653-50km.yaml
  t23-p3                  -> course/t23-p3-g653-2p5g.yaml
  t23-p4-exam-v-p2        -> course/t23-p4-g655-700km.yaml
                          + exams/exam-v-g655-700km.yaml (mirror)
  t23-p5                  -> course/t23-p5-smf-dcf.yaml
  exam-b-v-p1-pon-6km     -> exams/exam-b-pon-6km.yaml
                          + exams/exam-v-pon-6km.yaml (mirror)
  exam-b-p2-g652b-1310    -> exams/exam-b-10g-g652b-1310.yaml
  exam-b-p2-g655-1550     -> exams/exam-b-10g-g655-1550.yaml
"""

from __future__ import annotations

import json
from dataclasses import replace
from functools import lru_cache
from pathlib import Path
from typing import Any

import pytest

_TESTS_DIR = Path(__file__).resolve().parent.parent  # engineering/tests
_GOLDEN_DIR = _TESTS_DIR / "fixtures" / "golden"
_SCENARIOS_DIR = _TESTS_DIR.parent / "scenarios"

FIXTURE_PATH = _GOLDEN_DIR / "expected-values.json"

#: fixture scenario key -> landed scenario YAML paths (may be several mirrors)
SCENARIO_FILES: dict[str, tuple[str, ...]] = {
    "t23-p1a-1300": ("course/t23-p1a-1300nm.yaml",),
    "t23-p1a-1550": ("course/t23-p1a-1550nm.yaml",),
    "t23-p1b-50km": ("course/t23-p1b-50km.yaml",),
    "t23-p1b-60km-variant": (),  # in-memory variant of t23-p1b-50km (A0-1)
    "t23-p2": ("course/t23-p2-g653-50km.yaml",),
    "t23-p3": ("course/t23-p3-g653-2p5g.yaml",),
    "t23-p4-exam-v-p2": (
        "course/t23-p4-g655-700km.yaml",
        "exams/exam-v-g655-700km.yaml",
    ),
    "t23-p5": ("course/t23-p5-smf-dcf.yaml",),
    "exam-b-v-p1-pon-6km": (
        "exams/exam-b-pon-6km.yaml",
        "exams/exam-v-pon-6km.yaml",
    ),
    "exam-b-p2-g652b-1310": ("exams/exam-b-10g-g652b-1310.yaml",),
    "exam-b-p2-g655-1550": ("exams/exam-b-10g-g655-1550.yaml",),
}

#: every landed scenario file that MUST be covered by the mapping above
ALL_LANDED_SCENARIOS = (
    "course/t23-p1a-1300nm.yaml",
    "course/t23-p1a-1550nm.yaml",
    "course/t23-p1b-50km.yaml",
    "course/t23-p2-g653-50km.yaml",
    "course/t23-p3-g653-2p5g.yaml",
    "course/t23-p4-g655-700km.yaml",
    "course/t23-p5-smf-dcf.yaml",
    "exams/exam-b-10g-g652b-1310.yaml",
    "exams/exam-b-10g-g655-1550.yaml",
    "exams/exam-b-pon-6km.yaml",
    "exams/exam-v-g655-700km.yaml",
    "exams/exam-v-pon-6km.yaml",
)


@lru_cache(maxsize=1)
def fixture() -> dict:
    return json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))


def fixture_entry(scenario_key: str, value_name: str) -> dict:
    return fixture()["scenarios"][scenario_key]["values"][value_name]


@lru_cache(maxsize=None)
def scenario(relpath: str):
    """Load a landed scenario YAML through A1's real loader (cached)."""
    from optical_engineering.scenario import load_scenario

    return load_scenario(_SCENARIOS_DIR / relpath)


@lru_cache(maxsize=1)
def catalog():
    from optical_engineering.catalog import load_catalog

    return load_catalog()


def value(scenario_key: str, value_name: str) -> Any:
    """The fixture's independently derived expected value."""
    return fixture_entry(scenario_key, value_name)["expected"]


def assert_fixture_value(actual: Any, scenario_key: str, value_name: str) -> None:
    """Assert ``actual`` against the fixture value under the FIXTURE tolerance.

    Tolerance is taken verbatim from the fixture (rel 1e-9 pure arithmetic,
    abs 0.0/1e-9 where recorded); it is never widened here (A5 rule).
    ``None`` tolerance means EXACT equality — used for bool/str/enum
    expectations and for numeric values that are exact echoes of declared
    inputs (e.g. the 135.9 dB course-stated repeater claim, whose fixture
    tolerance is null by design: it is never derived, so the engine must
    echo the declared float bit-for-bit).
    """
    entry = fixture_entry(scenario_key, value_name)
    expected = entry["expected"]
    tol = entry.get("tolerance")
    if (
        isinstance(expected, bool)
        or isinstance(expected, str)
        or expected is None
        or tol is None
    ):
        assert actual == expected, (
            f"{scenario_key}.{value_name}: expected {expected!r}, got {actual!r}"
        )
        return
    if tol["type"] == "rel":
        assert actual == pytest.approx(float(expected), rel=tol["value"]), (
            f"{scenario_key}.{value_name}: expected {expected!r} (rel {tol['value']}), "
            f"got {actual!r}"
        )
    elif tol["type"] == "abs":
        assert actual == pytest.approx(float(expected), abs=tol["value"]), (
            f"{scenario_key}.{value_name}: expected {expected!r} (abs {tol['value']}), "
            f"got {actual!r}"
        )
    else:  # pragma: no cover - fixture schema guard
        raise AssertionError(f"unknown fixture tolerance type {tol['type']!r}")


def constraint(reach_result: Any, name: str):
    for constraint_item in reach_result.constraints:
        if constraint_item.name == name:
            return constraint_item
    raise AssertionError(f"reach result has no constraint {name!r}")


def fec_interpretation(budget_result: Any, treatment: str):
    for interpretation in budget_result.fec_interpretations or ():
        if interpretation.treatment == treatment:
            return interpretation
    raise AssertionError(f"no FEC interpretation {treatment!r} in result")


def with_connectors(scenario_obj: Any, count: int):
    """In-memory connector-count variant (sensitivity sweeps; YAML untouched)."""
    return replace(
        scenario_obj,
        connectors={**scenario_obj.connectors, "count": count},
    )


def with_edge_length(scenario_obj: Any, length_km: float | None):
    """In-memory edge-length variant (A0-5); YAML untouched."""
    return replace(
        scenario_obj,
        edges=tuple(replace(edge, length_km=length_km) for edge in scenario_obj.edges),
    )


def with_splice_policy(scenario_obj: Any, policy: str):
    """In-memory splice-policy variant (policy discrimination; YAML untouched)."""
    return replace(
        scenario_obj,
        splices={**scenario_obj.splices, "policy": policy},
    )


def is_finite(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
    )
