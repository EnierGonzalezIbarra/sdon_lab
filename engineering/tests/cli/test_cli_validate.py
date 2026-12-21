"""TASK-LE-005 CLI tests: `linkcalc validate` (validation ONLY, exit codes).

Contract (task-le-005 brief / CONTRACTS §8): valid scenario exits 0; each
negative scenario (dangling node, unknown profile, bad schema, wavelength
out of coverage, missing file) exits 2 with the rule-class prefix in stderr;
`validate` NEVER computes.
"""

from __future__ import annotations

import json


def test_validate_valid_scenario_exits_0(cli, scenario_file):
    result = cli("validate", str(scenario_file("exams/exam-b-pon-6km.yaml")))
    assert result.returncode == 0, result.stderr
    assert "VALIDATE RESULT: PASS" in result.stdout
    assert "no computation performed" in result.stdout
    assert "exam-b-pon-6km" in result.stdout


def test_validate_computes_nothing(cli, scenario_file):
    # t23-p5 has NO power source values at all: if validate computed a power
    # budget it would have to invent them. It must only validate.
    result = cli("validate", str(scenario_file("course/t23-p5-smf-dcf.yaml")))
    assert result.returncode == 0, result.stderr
    assert "validation only" in result.stdout
    for computed_field in (
        "received_power_dbm",
        "physical_loss_db",
        "max_unregenerated_reach",
        "L_smf",
    ):
        assert computed_field not in result.stdout


def test_validate_dangling_node_exits_2(cli, negative_scenario):
    path = negative_scenario(
        "exams/exam-b-pon-6km.yaml",
        "dangling-node",
        {
            "to: S1, fiber_profile_id: course-g652": "to: GHOST, fiber_profile_id: course-g652"
        },
    )
    result = cli("validate", str(path))
    assert result.returncode == 2
    assert "dangling_node:" in result.stderr


def test_validate_unknown_profile_exits_2(cli, negative_scenario):
    path = negative_scenario(
        "exams/exam-b-pon-6km.yaml",
        "unknown-profile",
        {"fiber_profile_id: course-g652": "fiber_profile_id: no-such-fiber"},
    )
    result = cli("validate", str(path))
    assert result.returncode == 2
    assert "unknown_fiber_profile:" in result.stderr


def test_validate_bad_schema_exits_2(cli, negative_scenario):
    path = negative_scenario(
        "exams/exam-b-pon-6km.yaml",
        "bad-schema",
        {"scenario_schema_version: 1": "scenario_schema_version: 99"},
    )
    result = cli("validate", str(path))
    assert result.returncode == 2
    assert "unsupported_schema_version:" in result.stderr


def test_validate_wavelength_out_of_coverage_exits_2(cli, negative_scenario):
    # course-g652b-1310 covers [1280, 1340] with interpolation: null —
    # 1550 nm is outside coverage and must NEVER be extrapolated.
    path = negative_scenario(
        "exams/exam-b-10g-g652b-1310.yaml",
        "wl-out-of-coverage",
        {"wavelength_nm: 1310.0": "wavelength_nm: 1550.0"},
    )
    result = cli("validate", str(path))
    assert result.returncode == 2
    assert "wavelength_out_of_coverage:" in result.stderr


def test_validate_missing_file_exits_2(cli, tmp_path):
    result = cli("validate", str(tmp_path / "does-not-exist.yaml"))
    assert result.returncode == 2
    assert "missing_file:" in result.stderr


def test_validate_json_format(cli, scenario_file):
    result = cli(
        "validate", str(scenario_file("exams/exam-b-pon-6km.yaml")), "--format", "json"
    )
    assert result.returncode == 0, result.stderr
    doc = json.loads(result.stdout)
    assert doc["scenario_id"] == "exam-b-pon-6km"
    assert doc["status"] == "valid"
    assert len(doc["scenario_sha256"]) == 64
    assert "not performed" in doc["computation"]


def test_validate_output_path_writes_file(cli, scenario_file, tmp_path):
    out = tmp_path / "report" / "validate.txt"
    result = cli(
        "validate",
        str(scenario_file("exams/exam-b-pon-6km.yaml")),
        "--output",
        str(out),
    )
    assert result.returncode == 0, result.stderr
    assert out.is_file()
    assert "VALIDATE RESULT: PASS" in out.read_text(encoding="utf-8")
    assert f"written: {out}" in result.stdout


def test_help_text_lists_all_subcommands(cli):
    result = cli("--help")
    assert result.returncode == 0
    for name in (
        "validate",
        "budget",
        "dispersion",
        "pmd",
        "reach",
        "compensate",
        "repeaters",
        "all",
    ):
        assert name in result.stdout
