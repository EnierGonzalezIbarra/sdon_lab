"""TASK-LE-005 CLI tests: `linkcalc budget` (power budget rendering).

Golden anchors (plan §8 Phase 4 / CONTRACTS §5.2, A0-9/A0-10):
* Exam B PON: physical 25.8 dB, received -25.8 dBm, available 30.0 dB,
  ambiguous FEC -> BOTH residuals (0.2 penalty / 4.2 gain) + the
  fec_treatment_ambiguous warning, status indeterminate, exit 0.
* T2.3 P2: total allocated 28.8 dB, residual margin 6.2 dB, splice policy
  echoed with the course discrete-reel convention note (24 splices).
* JSON: canonical + deterministic (byte-identical modulo the declared
  timestamp fields).
"""

from __future__ import annotations

import json


def test_pon_budget_md_shows_goldens(cli, scenario_file):
    result = cli("budget", str(scenario_file("exams/exam-b-pon-6km.yaml")))
    assert result.returncode == 0, result.stderr
    out = result.stdout
    # golden physical / received / available figures (display-rounded)
    assert "25.80 dB" in out  # physical_loss_db
    assert "-25.80 dBm" in out  # received_power_dbm
    assert "30.00 dB" in out  # available_power_budget_db (A0-10)
    assert "4.20 dB" in out  # raw_margin_db
    # ambiguous FEC: BOTH interpretations, never a picked number
    assert "coding_gain" in out
    assert "penalty" in out
    assert "0.20 dB" in out  # penalty residual
    assert "4.20 dB" in out  # coding-gain residual
    assert "fec_treatment_ambiguous" in out
    assert "BOTH interpretations" in out
    assert "**Status: indeterminate**" in out
    # rounding is labelled display-only
    assert "ROUNDED FOR DISPLAY ONLY" in out


def test_pon_budget_json_both_fec_interpretations_full_precision(cli, scenario_file):
    result = cli(
        "budget", str(scenario_file("exams/exam-b-pon-6km.yaml")), "--format", "json"
    )
    assert result.returncode == 0, result.stderr
    doc = json.loads(result.stdout)
    assert doc["status"] == "indeterminate"
    assert doc["physical_loss_db"] == 25.8
    assert doc["received_power_dbm"] == -25.8
    assert doc["available_power_budget_db"] == 30.0
    assert doc["residual_margin_db"] is None  # ambiguous -> never a picked number
    assert doc["fec_effective_db"] is None
    interps = {i["treatment"]: i for i in doc["fec_interpretations"]}
    assert set(interps) == {"coding_gain", "penalty"}
    assert abs(interps["coding_gain"]["residual_margin_db"] - 4.2) < 1e-9
    assert abs(interps["penalty"]["residual_margin_db"] - 0.2) < 1e-9
    # FecInterpretation.residual_margin_db is float | None — both are floats here
    assert all(
        isinstance(i["residual_margin_db"], float) for i in doc["fec_interpretations"]
    )


def test_budget_json_canonical_and_deterministic(
    cli, scenario_file, strip_timestamps, is_canonical
):
    path = str(scenario_file("exams/exam-b-pon-6km.yaml"))
    first = cli("budget", path, "--format", "json")
    second = cli("budget", path, "--format", "json")
    assert first.returncode == second.returncode == 0
    assert is_canonical(first.stdout), "output is not the house canonical JSON"
    # byte-identical modulo the declared non-reproducible fields (§5.9)
    assert strip_timestamps(first.stdout) == strip_timestamps(second.stdout)


def test_p2_budget_md_allocated_and_residual(cli, scenario_file):
    result = cli("budget", str(scenario_file("course/t23-p2-g653-50km.yaml")))
    assert result.returncode == 0, result.stderr
    out = result.stdout
    assert "28.80 dB" in out  # total_allocated_db (course: 28.8)
    assert "6.20 dB" in out  # residual_margin_db (course: excess margin 6.2)
    # A0-9: fiber loss 20.0 = fiber 17.5 + aging 2.5, reported separately
    assert "17.50 dB" in out
    assert "2.50 dB" in out
    # splice policy echoed verbatim + course discrete convention note
    assert "discrete_reel_count" in out
    assert "24 splices" in out  # course convention note (T2.3 P2)
    assert "**Status: feasible**" in out


def test_p4_budget_splice_policy_note_continuous(cli, scenario_file):
    result = cli("budget", str(scenario_file("course/t23-p4-g655-700km.yaml")))
    assert result.returncode == 0, result.stderr
    out = result.stdout
    assert "course_reel_rate" in out  # policy echoed verbatim
    assert "0.05 dB/km" in out  # course continuous convention note (T2.3 P4)


def test_exam_10g_budget_shows_assumed_connector_warning(cli, scenario_file):
    result = cli("budget", str(scenario_file("exams/exam-b-10g-g652b-1310.yaml")))
    assert result.returncode == 0, result.stderr
    assert "assumed_connector_count" in result.stdout
    assert "ASSUMED count" in result.stdout
