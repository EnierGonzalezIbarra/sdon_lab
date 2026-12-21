"""TASK-LE-005 CLI tests: `linkcalc repeaters` (gain-budget planning).

Hard semantics (ruling R-LE004-1/2, CONTRACTS §5.8 A0-7):
* P4's 135.9 dB is a FLAGGED course claim (UNRECONCILABLE) — rendered as
  declared+flagged, NEVER as a computed result.
* The report shows the engine's own requirement, the proposed sum (135),
  the shortfall (0.9) vs the stated claim, and the requirement divergence;
  the proposed amplifier set is NEVER marked sufficient.
* evidence_class gain_budget_estimate is visible (never QoT).
"""

from __future__ import annotations

import json


def test_p4_repeaters_md_declared_flagged_claim(cli, scenario_file):
    result = cli("repeaters", str(scenario_file("course/t23-p4-g655-700km.yaml")))
    assert result.returncode == 0, result.stderr
    out = result.stdout
    # status: infeasible for the proposed set (shortfall > 0)
    assert "**Status: infeasible**" in out
    # the declared course claim, flagged — never presented as computed
    assert "135.90 dB" in out
    assert "FLAGGED declared course claim" in out
    assert "NOT engine-derived" in out
    assert "R-LE004-1" in out
    # engine's own requirement + proposed sum + shortfall + divergence
    assert "engine_required_gain_db" in out
    assert "135.00 dB" in out  # proposed sum (2x30 + 3x25)
    assert "0.90 dB" in out  # shortfall vs the stated claim
    assert "requirement_divergence_db" in out
    # claim provenance echoed from the scenario
    assert "slide arithmetic" in out
    # never sufficient
    assert "NEVER marked sufficient" in out
    # evidence class visible
    assert "gain_budget_estimate" in out
    assert "NEVER a validated QoT result" in out


def test_p4_repeaters_json_dual_reporting(cli, scenario_file):
    result = cli(
        "repeaters",
        str(scenario_file("course/t23-p4-g655-700km.yaml")),
        "--format",
        "json",
    )
    assert result.returncode == 0, result.stderr
    doc = json.loads(result.stdout)
    assert doc["status"] == "infeasible"
    assert doc["evidence_class"] == "gain_budget_estimate"
    assert doc["course_required_gain_db"] == 135.9  # declared claim echo
    assert doc["proposed_gain_db_sum"] == 135.0
    assert doc["engine_required_gain_db"] is None  # unanchored repeater: not evaluated
    assert abs(doc["shortfall_db"] - 0.9) < 1e-6
    assert doc["requirement_divergence_db"] is None  # engine requirement not evaluated


def test_repeaters_absence_is_not_a_validated_pass(cli, scenario_file):
    # PON declares no repeaters: conservative indeterminate, exit 0.
    result = cli("repeaters", str(scenario_file("exams/exam-b-pon-6km.yaml")))
    assert result.returncode == 0, result.stderr
    assert "**Status: indeterminate**" in result.stdout
    assert "absence of repeaters is not a validated pass" in result.stdout
