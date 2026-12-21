"""Scenario validation: all 12 seeded scenarios load; the negative matrix holds.

Every negative case asserts BOTH the frozen error class AND its rule-class
prefix (house style, errors.py §8).
"""

from __future__ import annotations

import copy
from pathlib import Path

import pytest
import yaml

from optical_engineering.errors import (
    RouteError,
    ScenarioSchemaError,
    UnknownProfileReferenceError,
    WavelengthRangeError,
)
from optical_engineering.scenario import load_scenario, validate_scenario

_ENGINEERING = Path(__file__).resolve().parents[2]  # catalog -> tests -> engineering
SCENARIOS = _ENGINEERING / "scenarios"

# Warnings expected at load time (brief test spec): only the two Exam B 10 Gbps
# arms declare assumed: true connectors. FEC ambiguity on the PON scenarios is
# ENCODED (fec.treatment = ambiguous), never warned at load.
EXPECTED_WARNINGS = {
    "exam-b-10g-g652b-1310": {"assumed_connector_count"},
    "exam-b-10g-g655-1550": {"assumed_connector_count"},
}


def _doc(relpath):
    return yaml.safe_load((SCENARIOS / relpath).read_text(encoding="utf-8"))


def test_all_twelve_scenarios_load_with_expected_warnings():
    scenario_files = sorted(SCENARIOS.rglob("*.yaml"))
    assert len(scenario_files) == 12
    for path in scenario_files:
        scenario = load_scenario(path)
        got = {warning.split(":", 1)[0] for warning in scenario.warnings}
        expected = EXPECTED_WARNINGS.get(scenario.scenario_id, set())
        assert got == expected, (
            f"{scenario.scenario_id}: got {got}, expected {expected}"
        )


# --- negative matrix ---------------------------------------------------------


def test_dangling_node():
    doc = _doc("course/t23-p1a-1300nm.yaml")
    doc["route"]["edges"][0]["to"] = "GHOST"
    with pytest.raises(RouteError) as excinfo:
        validate_scenario(doc)
    assert "dangling_node" in str(excinfo.value)


def test_duplicate_edge_id():
    doc = _doc("course/t23-p1a-1300nm.yaml")
    doc["route"]["edges"].append(copy.deepcopy(doc["route"]["edges"][0]))
    with pytest.raises(RouteError) as excinfo:
        validate_scenario(doc)
    assert "duplicate_edge" in str(excinfo.value)


def test_unknown_fiber_profile_reference():
    doc = _doc("course/t23-p1a-1300nm.yaml")
    doc["route"]["edges"][0]["fiber_profile_id"] = "no-such-fiber"
    with pytest.raises(UnknownProfileReferenceError) as excinfo:
        validate_scenario(doc)
    assert "unknown_fiber_profile" in str(excinfo.value)


def test_unknown_component_profile_reference():
    doc = _doc("course/t23-p1a-1300nm.yaml")
    doc["components"]["connectors"]["component_profile_id"] = "no-such-component"
    with pytest.raises(UnknownProfileReferenceError) as excinfo:
        validate_scenario(doc)
    assert "unknown_component_profile" in str(excinfo.value)


def test_negative_length_km():
    doc = _doc("course/t23-p1a-1300nm.yaml")
    doc["route"]["edges"][0]["length_km"] = -5.0
    with pytest.raises(ScenarioSchemaError) as excinfo:
        validate_scenario(doc)
    assert "impossible_range" in str(excinfo.value)


def test_splice_policy_reel_rate_without_reel_length():
    doc = _doc("course/t23-p1a-1300nm.yaml")
    doc["components"]["splices"]["policy"] = "course_reel_rate"
    doc["components"]["splices"]["count"] = None
    doc["components"]["splices"]["reel_length_km"] = None
    with pytest.raises(ScenarioSchemaError) as excinfo:
        validate_scenario(doc)
    assert "invalid_policy" in str(excinfo.value)


def test_unsupported_scenario_schema_version():
    doc = _doc("course/t23-p1a-1300nm.yaml")
    doc["scenario_schema_version"] = 2
    with pytest.raises(ScenarioSchemaError) as excinfo:
        validate_scenario(doc)
    assert "unsupported_schema_version" in str(excinfo.value)


def test_source_not_in_nodes():
    doc = _doc("course/t23-p1a-1300nm.yaml")
    doc["route"]["source"] = "GHOST"
    with pytest.raises(RouteError) as excinfo:
        validate_scenario(doc)
    assert "endpoint_mismatch" in str(excinfo.value)


def test_wavelength_outside_referenced_profile_coverage():
    # exam-b-10g-g652b-1310 uses course-g652b-1310 (coverage [1280, 1340]).
    doc = _doc("exams/exam-b-10g-g652b-1310.yaml")
    doc["operating_point"]["wavelength_nm"] = 1550.0
    with pytest.raises(WavelengthRangeError) as excinfo:
        validate_scenario(doc)
    assert "wavelength_out_of_coverage" in str(excinfo.value)
