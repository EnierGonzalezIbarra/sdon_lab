"""TASK-LE-005 CLI tests: forbidden-dependency firewall (plan §12.5,
CONTRACTS §1/§10.1).

cli.py and report.py are pure analytical presentation: importing them must
never pull gnpy / mnoptical / mininet / docker / ONOS, and no simulator
label may appear in analytical output.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

_ENGINEERING_DIR = Path(__file__).resolve().parents[2]
_CLI_SRC = _ENGINEERING_DIR / "optical_engineering" / "cli.py"
_REPORT_SRC = _ENGINEERING_DIR / "optical_engineering" / "report.py"

FORBIDDEN = ("gnpy", "mnoptical", "mininet", "docker", "onos")


def test_sources_have_no_forbidden_imports():
    import_re = re.compile(
        r"^\s*(?:import|from)\s+\S*(?:" + "|".join(FORBIDDEN) + r")",
        re.IGNORECASE | re.MULTILINE,
    )
    for source in (_CLI_SRC, _REPORT_SRC):
        text = source.read_text(encoding="utf-8")
        match = import_re.search(text)
        assert match is None, (
            f"{source.name} has a forbidden import: {match.group(0)!r}"
        )


def test_import_succeeds_with_simulator_modules_unavailable(scenario_file):
    # CONTRACTS §10.1 style: block the forbidden modules, then import.
    probe = (
        "import sys\n"
        "for name in ('gnpy', 'mnoptical', 'mininet', 'docker', 'onos'):\n"
        "    sys.modules[name] = None\n"
        f"sys.path.insert(0, {_ENGINEERING_DIR.as_posix()!r})\n"
        "import optical_engineering.cli\n"
        "import optical_engineering.report\n"
        "assert 'optical_engineering.adapters' not in sys.modules\n"
        "print('IMPORT_FIREWALL_OK')\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", probe], capture_output=True, text=True, timeout=120
    )
    assert result.returncode == 0, result.stderr
    assert "IMPORT_FIREWALL_OK" in result.stdout


def test_analytical_output_carries_no_simulator_labels(cli, scenario_file):
    # Analytical results NEVER carry simulator labels (plan §12.5).
    result = cli(
        "all", str(scenario_file("course/t23-p4-g655-700km.yaml")), "--format", "json"
    )
    assert result.returncode == 0, result.stderr
    lowered = result.stdout.lower()
    for label in FORBIDDEN:
        assert label not in lowered, (
            f"simulator label {label!r} leaked into analytical JSON"
        )
