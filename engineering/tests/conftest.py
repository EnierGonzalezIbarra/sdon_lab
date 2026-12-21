"""Shared pytest setup for the engineering catalogue test-suite (TASK-LE-002).

sys.path: repo root + engineering/ (brief test-harness rule) so tests can
`from optical_engineering import ...` regardless of the invocation CWD.
All tests are OFFLINE: no Docker, no network, no simulator imports.

Fixtures:
  * ``catalog``     — the REAL catalogue (engineering/profiles) loaded once.
  * ``tmp_catalog`` — factory building an isolated catalogue root under
    tmp_path; pass {relative-path: yaml-text} to seed files, get a Catalog.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

_TESTS_DIR = Path(__file__).resolve().parent  # engineering/tests
_ENGINEERING_DIR = _TESTS_DIR.parent  # engineering
_REPO_ROOT = _ENGINEERING_DIR.parent  # repository root

for _path in (str(_REPO_ROOT), str(_ENGINEERING_DIR)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

FIXTURES_DIR = _TESTS_DIR / "fixtures" / "profiles"
SCENARIOS_DIR = _ENGINEERING_DIR / "scenarios"


@pytest.fixture(scope="session")
def catalog():
    """The real engineering catalogue (7 fibers + 5 components)."""
    from optical_engineering.catalog import load_catalog

    return load_catalog()


@pytest.fixture
def tmp_catalog(tmp_path):
    """Factory: tmp_catalog({'fibers/x.yaml': yaml_text, ...}) -> Catalog."""
    from optical_engineering.catalog import load_catalog

    def _make(files: dict[str, str] | None = None):
        root = tmp_path / "catalog"
        (root / "fibers").mkdir(parents=True, exist_ok=True)
        (root / "components").mkdir(parents=True, exist_ok=True)
        for relpath, content in (files or {}).items():
            target = root / relpath
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
        return load_catalog(root)

    return _make


@pytest.fixture
def fixture_text():
    """Callable fixture: ``fixture_text("name.yaml")`` reads a fixture YAML."""

    def _read(name: str) -> str:
        return (FIXTURES_DIR / name).read_text(encoding="utf-8")

    return _read
