"""TASK-LE-005 CLI tests: `linkcalc all` + dispersion/pmd coverage +
option plumbing (--output / --catalog).

* `all` = every calculation in the frozen order under ONE envelope
  {scenario_id, engine_version, generated_utc, results:[...]}.
* A section whose calculation does not apply (compensation without a
  declared mode) renders NOT COMPUTED with its rule-class-prefixed error —
  the scenario is valid, so `all` stays exit 0.
* JSON determinism: byte-identical modulo the declared timestamp fields.
"""

from __future__ import annotations

import json

FROZEN_ORDER = ("budget", "dispersion", "pmd", "reach", "compensate", "repeaters")


def test_all_json_envelope_p4(cli, scenario_file):
    result = cli(
        "all", str(scenario_file("course/t23-p4-g655-700km.yaml")), "--format", "json"
    )
    assert result.returncode == 0, result.stderr
    doc = json.loads(result.stdout)
    assert set(doc) == {"scenario_id", "engine_version", "generated_utc", "results"}
    assert doc["scenario_id"] == "t23-p4-g655-700km"
    assert doc["engine_version"] == "1.0.0"
    sections = [entry["section"] for entry in doc["results"]]
    assert tuple(sections) == FROZEN_ORDER  # ordered, one envelope
    by_section = {entry["section"]: entry for entry in doc["results"]}
    # compensate does not apply (no declared mode) -> NOT COMPUTED, rule-prefixed
    assert by_section["compensate"]["computed"] is False
    assert by_section["compensate"]["error"].startswith("missing_required_input:")
    # the others carry full result dicts
    for name in ("budget", "dispersion", "pmd", "reach", "repeaters"):
        assert "result" in by_section[name], name
        assert by_section[name]["result"]["scenario_id"] == "t23-p4-g655-700km"


def test_all_json_deterministic_modulo_timestamps(
    cli, scenario_file, strip_timestamps, is_canonical
):
    path = str(scenario_file("exams/exam-b-pon-6km.yaml"))
    first = cli("all", path, "--format", "json")
    second = cli("all", path, "--format", "json")
    assert first.returncode == second.returncode == 0
    assert is_canonical(first.stdout)
    assert strip_timestamps(first.stdout) == strip_timestamps(second.stdout)


def test_all_md_ordered_sections_single_envelope(cli, scenario_file):
    result = cli("all", str(scenario_file("exams/exam-b-pon-6km.yaml")))
    assert result.returncode == 0, result.stderr
    out = result.stdout
    positions = [
        out.index(f"## {i}. {name}") for i, name in enumerate(FROZEN_ORDER, start=1)
    ]
    assert positions == sorted(positions)  # ordered
    assert out.count("## Provenance & reproducibility") == 1  # ONE envelope
    # the PON ambiguous-FEC dual rendering appears inside the single report
    assert "fec_treatment_ambiguous" in out
    assert "0.20 dB" in out and "4.20 dB" in out


def test_dispersion_p1b_inverse_bit_rate(cli, scenario_file):
    # T2.3 P1b golden: 0.977 Gbps at 50 km / 3 nm / |D|=3 (plan truncation of
    # 0.9777...; full precision stays in JSON, display rounding is labelled).
    result = cli("dispersion", str(scenario_file("course/t23-p1b-50km.yaml")))
    assert result.returncode == 0, result.stderr
    out = result.stdout
    assert "0.978 Gbps" in out  # display rounding (Gbps 3 dp)
    assert "0.9777777777777777" in out  # stored full precision inline
    assert "315.4 km" in out  # dispersion reach at 1300 nm window
    assert "440" in out and "2.35" in out  # convention factors documented
    doc = json.loads(
        cli(
            "dispersion",
            str(scenario_file("course/t23-p1b-50km.yaml")),
            "--format",
            "json",
        ).stdout
    )
    assert doc["max_bit_rate_gbps"] == 0.9777777777777777


def test_pmd_command_never_passes_without_threshold(cli, scenario_file):
    # Exam 10G arm: PMD coefficient given, threshold not — feasibility must
    # be not_evaluated, never pass/fail; null length -> delay not evaluated.
    result = cli("pmd", str(scenario_file("exams/exam-b-10g-g652b-1310.yaml")))
    assert result.returncode == 0, result.stderr
    out = result.stdout
    assert "**Status: indeterminate**" in out
    assert (
        "| feasibility | `not_evaluated` |" in out
    )  # never pass/fail without a threshold
    doc = json.loads(
        cli(
            "pmd",
            str(scenario_file("exams/exam-b-10g-g652b-1310.yaml")),
            "--format",
            "json",
        ).stdout
    )
    assert doc["feasibility"] == "not_evaluated"
    assert doc["allowable_delay_ps"] is None
    assert doc["pmd_delay_ps"] is None  # edge length null (A0-5) — never invented


def test_catalog_override_missing_root_exits_2(cli, scenario_file, tmp_path):
    missing = tmp_path / "no-such-catalogue"
    result = cli(
        "budget",
        str(scenario_file("exams/exam-b-pon-6km.yaml")),
        "--catalog",
        str(missing),
    )
    assert result.returncode == 2
    assert "missing_field:" in result.stderr


def test_output_path_json_written(cli, scenario_file, tmp_path):
    out_file = tmp_path / "budget.json"
    result = cli(
        "budget",
        str(scenario_file("exams/exam-b-pon-6km.yaml")),
        "--format",
        "json",
        "--output",
        str(out_file),
    )
    assert result.returncode == 0, result.stderr
    doc = json.loads(out_file.read_text(encoding="utf-8"))
    assert doc["scenario_id"] == "exam-b-pon-6km"
