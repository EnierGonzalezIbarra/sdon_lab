"""TASK-LE-005 CLI tests: `linkcalc reach` (constraints + limiting impairment).

Hard semantics (A0-verified / CONTRACTS §5.6):
* P4: max_reach full precision 63.555555555555564 (plan's ≈63.5 is a
  TRUNCATION of the stored value), dispersion reach 352.0, limiting =
  attenuation, overall status INDETERMINATE because PMD is never evaluable
  in v1 (no scenario declares pmd.allowable_delay_ps). NEVER collapsed to
  feasible; the not_evaluated constraint names its missing input.
* Exam B 10G: both arms attenuation-limited.
"""

from __future__ import annotations

import json


def test_p4_reach_md(cli, scenario_file):
    result = cli("reach", str(scenario_file("course/t23-p4-g655-700km.yaml")))
    assert result.returncode == 0, result.stderr  # indeterminate is NOT an error
    out = result.stdout
    # overall indeterminate + per-constraint detail, never collapsed
    assert "**Status: indeterminate**" in out
    # attenuation constraint: display-rounded AND full precision inline
    assert "63.6 km" in out  # display rounding (km 1 dp)
    assert (
        "63.555555555555564" in out
    )  # stored full precision (plan's 63.5 is a truncation)
    assert "352.0 km" in out  # chromatic-dispersion reach
    assert "limiting_impairment: `attenuation`" in out
    # PMD constraint: not_evaluated with the missing input NAMED (never 0/pass)
    assert "`pmd` | `not_evaluated`" in out
    assert "pmd.allowable_delay_ps (no stated threshold)" in out
    # A0-6 attenuation-reach detail
    assert "course-atten-reach-v1" in out
    assert "30.00 dB" in out  # available_db
    assert "1.40 dB" in out  # fixed_db
    assert "0.45 dB/km" in out  # per_km_db


def test_p4_reach_json_full_precision(cli, scenario_file):
    result = cli(
        "reach", str(scenario_file("course/t23-p4-g655-700km.yaml")), "--format", "json"
    )
    assert result.returncode == 0, result.stderr
    doc = json.loads(result.stdout)
    assert doc["status"] == "indeterminate"
    assert doc["max_unregenerated_reach_km"] == 63.555555555555564
    assert doc["limiting_impairment"] == "attenuation"
    constraints = {c["name"]: c for c in doc["constraints"]}
    assert constraints["attenuation"]["status"] == "evaluated"
    assert constraints["chromatic_dispersion"]["status"] == "evaluated"
    assert constraints["chromatic_dispersion"]["value_km"] == 352.0
    assert constraints["pmd"]["status"] == "not_evaluated"
    assert (
        constraints["pmd"]["missing_input"]
        == "pmd.allowable_delay_ps (no stated threshold)"
    )
    # three-state constraint statuses only (CONTRACTS §5.1)
    assert all(
        c["status"] in ("evaluated", "not_evaluated", "infeasible")
        for c in doc["constraints"]
    )


def test_exam_10g_both_arms_attenuation_limited(cli, scenario_file):
    g652b = cli("reach", str(scenario_file("exams/exam-b-10g-g652b-1310.yaml")))
    g655 = cli("reach", str(scenario_file("exams/exam-b-10g-g655-1550.yaml")))
    assert g652b.returncode == g655.returncode == 0
    assert "limiting_impairment: `attenuation`" in g652b.stdout
    assert "limiting_impairment: `attenuation`" in g655.stdout
    assert "33.2 km" in g652b.stdout  # ≈33.2 (display rounding of 33.1914...)
    assert "42.2 km" in g655.stdout  # ≈42.2 (display rounding of 42.1621...)
    # both arms indeterminate: PMD threshold missing in every source
    assert "**Status: indeterminate**" in g652b.stdout
    assert "**Status: indeterminate**" in g655.stdout


def test_reach_never_shows_zero_for_missing(cli, scenario_file):
    # The not_evaluated PMD row must never render a 0 km value.
    result = cli("reach", str(scenario_file("course/t23-p4-g655-700km.yaml")))
    pmd_row = [
        line for line in result.stdout.splitlines() if line.startswith("| `pmd`")
    ]
    assert len(pmd_row) == 1
    assert " 0.0 km" not in pmd_row[0]
    assert "not evaluated" in pmd_row[0]
