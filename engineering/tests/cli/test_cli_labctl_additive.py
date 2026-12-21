"""TASK-LE-005 CLI tests: `scripts/labctl` dispatcher integration (additive gate).

* `labctl linkcalc validate <valid>` exits 0 through the REAL dispatcher.
* Existing subcommands keep working (`labctl topology validate` regression).
* The labctl diff is additive: every pre-existing command case is still
  present, and the usage text still lists the old commands.
"""

from __future__ import annotations

from pathlib import Path

# engineering/tests/cli/<this file> -> parents[3] = repository root
LABCTL_PATH = Path(__file__).resolve().parents[3] / "scripts" / "labctl"

# Pre-existing labctl command cases (must ALL remain present, unchanged).
PRE_EXISTING_CASES = (
    "doctor)   cmd_doctor",
    "build)    cmd_build",
    "up)       cmd_up",
    "status)   cmd_status",
    "down)     cmd_down",
    "reset)    cmd_reset",
    "logs)     cmd_logs",
    "validate) cmd_validate",
    "topology) cmd_topology",
    "emulation) cmd_emulation",
    "adapter) cmd_adapter",
    "orchestrate) cmd_orchestrate",
)


def test_labctl_linkcalc_validate_via_dispatcher(labctl, scenario_file):
    result = labctl(
        "linkcalc", "validate", str(scenario_file("exams/exam-b-pon-6km.yaml"))
    )
    assert result.returncode == 0, result.stderr
    assert "VALIDATE RESULT: PASS" in result.stdout
    assert "no computation performed" in result.stdout


def test_labctl_topology_validate_regression(labctl, scenario_file):
    # The pre-existing topology subcommand must behave identically (offline).
    result = labctl("topology", "validate", "topology/reference-diamond.yaml")
    assert result.returncode == 0, result.stderr
    assert "VALIDATE RESULT: PASS" in result.stdout


def test_labctl_existing_command_cases_still_present():
    text = LABCTL_PATH.read_text(encoding="utf-8")
    for case in PRE_EXISTING_CASES:
        assert case in text, f"pre-existing labctl case missing: {case!r}"
    # the new additive case
    assert "linkcalc) cmd_linkcalc" in text
    assert "cmd_linkcalc()" in text


def test_labctl_usage_text_lists_old_and_new(labctl):
    result = labctl("help")
    assert result.returncode == 0
    for command in (
        "doctor",
        "topology validate",
        "emulation up",
        "adapter",
        "orchestrate",
    ):
        assert command in result.stdout
    assert "linkcalc" in result.stdout


def test_labctl_unknown_linkcalc_subcommand_fails(labctl):
    result = labctl("linkcalc", "bogus-subcommand", "x.yaml")
    assert result.returncode != 0
    assert "unknown linkcalc subcommand" in result.stderr


def test_labctl_linkcalc_without_subcommand_fails(labctl):
    result = labctl("linkcalc")
    assert result.returncode != 0
    assert "usage: labctl linkcalc" in result.stderr
