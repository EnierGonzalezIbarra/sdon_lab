"""Shared helpers for the TASK-LE-005 CLI test-suite (A3-owned).

OFFLINE contract: every test invokes the real CLI entry points
(``engineering/optical_engineering/cli.py`` directly and ``scripts/labctl``
for the dispatcher regression) as subprocesses — no Docker, no stack, no
network. sys.path handling for in-process imports lives in the parent
``engineering/tests/conftest.py``.

File-naming rule: this suite uses ``test_cli_*.py`` basenames so they stay
UNIQUE across all engineering suites (pytest collects ``test_*.py``).
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

_TESTS_DIR = Path(__file__).resolve().parent  # engineering/tests/cli
_ENGINEERING_DIR = _TESTS_DIR.parent.parent  # engineering
_REPO_ROOT = _ENGINEERING_DIR.parent  # repository root

CLI_PATH = _ENGINEERING_DIR / "optical_engineering" / "cli.py"
LABCTL_PATH = _REPO_ROOT / "scripts" / "labctl"
SCENARIOS_DIR = _ENGINEERING_DIR / "scenarios"


def _run(argv: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(
        argv, capture_output=True, text=True, cwd=str(_REPO_ROOT), timeout=120
    )


def run_cli(*args: str) -> subprocess.CompletedProcess:
    """Invoke the real linkcalc CLI entry point."""
    return _run([sys.executable, str(CLI_PATH), *args])


def run_labctl(*args: str) -> subprocess.CompletedProcess:
    """Invoke the real labctl dispatcher (offline subcommands only)."""
    return _run(["bash", str(LABCTL_PATH), *args])


def scenario(name: str) -> Path:
    """Absolute path to a landed scenario (relative to engineering/scenarios)."""
    return SCENARIOS_DIR / name


def make_negative_scenario(
    tmp_path: Path, source: str, new_id: str, replacements: dict[str, str]
) -> Path:
    """Write a mutated copy of a landed scenario whose scenario_id matches the
    file-name stem (A1's invalid_id rule) so the INTENDED rule class fires.

    Every replacement key must exist in the source (fixture-drift guard).
    """
    text = (SCENARIOS_DIR / source).read_text(encoding="utf-8")
    text = re.sub(r"(?m)^scenario_id: .*$", f"scenario_id: {new_id}", text, count=1)
    for old, new in replacements.items():
        assert old in text, f"fixture drift: {old!r} not found in {source}"
        text = text.replace(old, new)
    target = tmp_path / f"{new_id}.yaml"
    target.write_text(text, encoding="utf-8")
    return target


def _strip_timestamps(text: str) -> str:
    """Canonical re-dump with the declared non-reproducible fields removed
    (CONTRACTS §5.9: timestamp_utc / generated_utc are excluded from
    byte-identity reproducibility checks)."""
    doc = json.loads(text)

    def _clean(obj):
        if isinstance(obj, dict):
            return {
                key: _clean(value)
                for key, value in obj.items()
                if key not in ("timestamp_utc", "generated_utc")
            }
        if isinstance(obj, list):
            return [_clean(value) for value in obj]
        return obj

    return json.dumps(
        _clean(doc), sort_keys=True, separators=(",", ":"), ensure_ascii=True
    )


def _is_canonical_json(text: str) -> bool:
    """True when *text* is exactly the house canonical serialisation of itself."""
    doc = json.loads(text)
    canonical = json.dumps(
        doc, sort_keys=True, separators=(",", ":"), ensure_ascii=True
    )
    return text.strip() == canonical


@pytest.fixture
def cli():
    return run_cli


@pytest.fixture
def labctl():
    return run_labctl


@pytest.fixture
def scenario_file():
    """Callable fixture: ``scenario_file("exams/x.yaml")`` -> absolute Path."""
    return lambda name: SCENARIOS_DIR / name


@pytest.fixture
def negative_scenario(tmp_path):
    def _make(source: str, new_id: str, replacements: dict[str, str]) -> Path:
        return make_negative_scenario(tmp_path, source, new_id, replacements)

    return _make


@pytest.fixture
def strip_timestamps():
    """Callable fixture: canonical re-dump minus the declared
    non-reproducible fields (CONTRACTS §5.9 byte-identity rule)."""
    return lambda text: _strip_timestamps(text)


@pytest.fixture
def is_canonical():
    """Callable fixture: True when *text* is exactly the house canonical
    serialisation of itself."""
    return lambda text: _is_canonical_json(text)
