"""Capability-matrix artifact tests (plan §11, CONTRACTS §9/§10.2).

Guards the delivered artifact ``engineering/evidence/implementation/
simulator-capability-matrix.json``:

* frozen CapabilityReport shape on EVERY report (no drift reaches the
  artifact silently — matrix._guard_report_shape enforces this at build
  time, these tests enforce it on the WRITTEN file);
* determinism: rebuild == file, byte-identical across builds, no timestamps;
* coverage: every delivered scenario × referenced profile × adapter;
* evidence-class separation (plan §12.5): simulator capability evidence
  only — no analytical result fields, no simulation-run claims.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from optical_engineering.adapters import (
    ADAPTER_NAMES,
    ADAPTER_VERSION_PINS,
    VERDICTS,
    build_capability_matrix,
)
from optical_engineering.adapters.interfaces import SUITABILITIES
from optical_engineering.adapters.matrix import FROZEN_REPORT_FIELDS

REPO_ROOT = Path(__file__).resolve().parents[4]
ARTIFACT_PATH = (
    REPO_ROOT
    / "engineering"
    / "evidence"
    / "implementation"
    / "simulator-capability-matrix.json"
)
SCENARIOS_DIR = REPO_ROOT / "engineering" / "scenarios"

#: Analytical-result field names that must NEVER appear in a simulator
#: capability report (plan §12.5 evidence-class separation).
ANALYTICAL_RESULT_FIELDS = {
    "margin_db",
    "power_budget_db",
    "received_power_dbm",
    "osnr_db",
    "ber",
    "q_factor",
    "reach_km",
    "attenuation_db",
    "dispersion_ps_nm_km",
}


@pytest.fixture(scope="module")
def matrix():
    return build_capability_matrix()


@pytest.fixture(scope="module")
def artifact():
    assert ARTIFACT_PATH.is_file(), (
        f"capability-matrix artifact missing: {ARTIFACT_PATH} — regenerate with "
        f"python3 -c \"import sys; sys.path.insert(0, 'engineering'); "
        f"from optical_engineering.adapters import write_capability_matrix; "
        f"from pathlib import Path; write_capability_matrix(Path("
        f"'engineering/evidence/implementation/simulator-capability-matrix.json'))\""
    )
    return json.loads(ARTIFACT_PATH.read_text(encoding="utf-8"))


# --- frozen shape on every written report -------------------------------------


def test_every_report_has_exactly_the_frozen_field_set(artifact):
    reports = artifact["reports"]
    assert reports, "matrix must contain reports"
    for report in reports:
        assert set(report) == FROZEN_REPORT_FIELDS, (
            f"report shape drift: {sorted(set(report) ^ FROZEN_REPORT_FIELDS)}"
        )
        assert report["adapter"] in ADAPTER_NAMES
        assert report["adapter_version"] == ADAPTER_VERSION_PINS[report["adapter"]]
        assert report["verdict"] in VERDICTS
        assert report["suitability"] in SUITABILITIES
        assert (
            isinstance(report["band_supported"], bool)
            or report["band_supported"] is None
        )
        assert isinstance(report["reasons"], list)
        assert isinstance(report["checks"], list) and report["checks"]
        for check in report["checks"]:
            assert set(check) == {"field", "required", "available", "fidelity", "note"}
            assert isinstance(check["required"], bool)
            assert isinstance(check["available"], bool)
            assert isinstance(check["note"], str) and check["note"]


def test_reasons_nonempty_whenever_not_supported(artifact):
    for report in artifact["reports"]:
        if report["verdict"] != "supported":
            assert report["reasons"], (
                f"contract violation: {report['scenario_id']} verdict "
                f"{report['verdict']!r} with empty reasons"
            )


def test_check_fidelity_vocabulary(artifact):
    allowed = {"exact", "approximate", "dropped", "unsupported"}
    for report in artifact["reports"]:
        for check in report["checks"]:
            assert check["fidelity"] in allowed, (
                f"invalid fidelity {check['fidelity']!r} in "
                f"{report['scenario_id']}/{report['adapter']}"
            )


# --- determinism (CONTRACTS §10.2) ---------------------------------------------


def test_rebuild_matches_written_artifact(matrix, artifact):
    assert matrix == artifact, (
        "written artifact differs from a fresh build — the artifact is stale "
        "or non-deterministic"
    )


def test_build_is_deterministic_and_timestamp_free(matrix):
    again = build_capability_matrix()
    assert json.dumps(matrix, sort_keys=True) == json.dumps(again, sort_keys=True)
    text = json.dumps(matrix, sort_keys=True).lower()
    for marker in ("timestamp", "generated_at", "created_at", "date"):
        # 'generated_by' identifies the builder (allowed); timestamps are not.
        assert f'"{marker}"' not in text, f"timestamp-like key {marker!r} in matrix"


def test_write_capability_matrix_roundtrip(tmp_path):
    from optical_engineering.adapters import write_capability_matrix

    target = tmp_path / "matrix.json"
    written = write_capability_matrix(target)
    assert target.is_file()
    assert json.loads(target.read_text(encoding="utf-8")) == written


# --- coverage: every delivered scenario × profile × adapter ---------------------


def test_coverage_of_all_delivered_scenarios(matrix):
    scenario_ids = {r["scenario_id"] for r in matrix["reports"]}
    expected = sorted(p.stem for p in SCENARIOS_DIR.rglob("*.yaml") if p.is_file())
    assert sorted(scenario_ids) == expected
    assert len(expected) == 12  # 7 course + 5 exam (delivered set)


def test_multi_fiber_scenario_gets_one_report_per_profile(matrix):
    # t23-p5-smf-dcf routes course-smf-1550 + course-dcf-1550.
    profiles = {
        r["profile_id"]
        for r in matrix["reports"]
        if r["scenario_id"] == "t23-p5-smf-dcf"
    }
    assert profiles == {"course-smf-1550", "course-dcf-1550"}
    # Every (scenario, profile) pair is covered by BOTH adapters.
    pairs = {(r["scenario_id"], r["profile_id"]) for r in matrix["reports"]}
    for scenario_id, profile_id in pairs:
        adapters = {
            r["adapter"]
            for r in matrix["reports"]
            if r["scenario_id"] == scenario_id and r["profile_id"] == profile_id
        }
        assert adapters == set(ADAPTER_NAMES)


def test_summary_counts_consistent(matrix):
    reports = matrix["reports"]
    summary = matrix["summary"]
    assert summary["total_reports"] == len(reports)
    assert summary["scenarios"] == len({r["scenario_id"] for r in reports})
    for name in ADAPTER_NAMES:
        assert summary["by_adapter"][name] == sum(
            1 for r in reports if r["adapter"] == name
        )
    for verdict in VERDICTS:
        assert summary["by_verdict"][verdict] == sum(
            1 for r in reports if r["verdict"] == verdict
        )


# --- evidence-class separation (plan §12.5) -------------------------------------


def test_wrapper_states_evidence_class_separation(artifact):
    policy = artifact["evidence_class_policy"]
    assert "SIMULATOR" in policy
    assert "separate evidence class" in policy


def test_no_analytical_result_fields_in_any_report(artifact):
    for report in artifact["reports"]:
        leaked = ANALYTICAL_RESULT_FIELDS & set(report)
        assert not leaked, (
            f"analytical-result fields leaked into simulator report "
            f"{report['scenario_id']}/{report['adapter']}: {sorted(leaked)}"
        )
        # No check may pretend to be an analytical result.
        for check in report["checks"]:
            assert check["field"] not in ANALYTICAL_RESULT_FIELDS


def test_no_report_claims_a_simulation_was_run(artifact):
    """Capability evidence only: no execution claims anywhere in a report.

    A 'supported' verdict would still mean 'mapping demonstrable', never
    'simulation executed'; with delivered data no report is supported, and
    no report may carry run/execution claims or run receipts. Cautionary
    mentions of simulators/QoT (e.g. "must never be described as ...") are
    legitimate notes, not claims — only execution phrasing is banned.
    """
    banned_phrases = (
        "simulation executed",
        "simulation completed",
        "simulation ran",
        "ran simulator",
        "ran the simulator",
        "executed the simulator",
        "executed a simulation",
    )
    for report in artifact["reports"]:
        blob = json.dumps(report).lower()
        for phrase in banned_phrases:
            assert phrase not in blob, (
                f"execution claim {phrase!r} in report "
                f"{report['scenario_id']}/{report['adapter']}"
            )
        # No execution marker: a capability report is never a run receipt.
        assert "mapping_permitted" not in blob


def test_emulator_reports_never_quantitative(artifact):
    for report in artifact["reports"]:
        if report["adapter"] == "mininet-optical":
            assert report["suitability"] != "quantitative", (
                "the emulator has no QoT engine — quantitative suitability "
                "must never be claimed (plan §12.5)"
            )
