"""TASK-LE-005 CLI tests: `linkcalc compensate` (SMF/DCF compensation).

Hard semantics (plan §8 Phase 4 T2.3 P5 / CONTRACTS §5.7):
* The algebraic SMF length (17.3 km display; full precision 17.27941176470588)
  and the slide's rounded design suggestion (20 km) are DISTINCT, labelled
  values — the suggestion is declared course rounding, never an engine result.
* Compensation without a declared mode is an invalid request -> exit 2.
"""

from __future__ import annotations

import json


def test_p5_compensate_md_algebraic_vs_rounded(cli, scenario_file):
    result = cli("compensate", str(scenario_file("course/t23-p5-smf-dcf.yaml")))
    assert result.returncode == 0, result.stderr
    out = result.stdout
    # algebraic result, labelled, with full precision inline
    assert "ALGEBRAIC" in out
    assert "17.3 km" in out
    assert "17.27941176470588" in out
    # the slide's rounded design suggestion, distinct and labelled
    assert "20.0 km" in out
    assert "rounded design suggestion" in out
    assert "NOT an engine result" in out
    assert "kept DISTINCT" in out
    # solver inputs + signed cancellation
    assert "100.00 ps" in out  # bit period
    assert "25.00 ps" in out  # permitted broadening
    assert "cancels" in out  # signed accumulation, zero residual
    assert "**Status: feasible**" in out


def test_p5_compensate_json_full_precision(cli, scenario_file):
    result = cli(
        "compensate",
        str(scenario_file("course/t23-p5-smf-dcf.yaml")),
        "--format",
        "json",
    )
    assert result.returncode == 0, result.stderr
    doc = json.loads(result.stdout)
    assert doc["status"] == "feasible"
    assert doc["mode"] == "solve_smf_then_dcf_zero_residual"
    assert doc["bit_period_ps"] == 100.0
    assert doc["permitted_broadening_ps"] == 25.0
    assert doc["L_smf_km"] == 17.27941176470588  # full precision in JSON
    assert abs(doc["L_dcf_km"] - 3.671875) < 1e-9
    assert doc["residual_dispersion_ps_nm"] == 0.0  # signed cancellation


def test_compensate_without_declared_mode_exits_2(cli, scenario_file):
    # PON declares no compensation mode: structurally invalid REQUEST -> 2,
    # never a fake engineering verdict.
    result = cli("compensate", str(scenario_file("exams/exam-b-pon-6km.yaml")))
    assert result.returncode == 2
    assert "missing_required_input:" in result.stderr
