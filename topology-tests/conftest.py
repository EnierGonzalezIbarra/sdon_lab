"""Shared fixtures for the TASK-A2-001 topology test suite."""

import copy
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
CONVERTERS = REPO_ROOT / "topology" / "converters"
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(CONVERTERS))

from canonical import load_topology, sha256_file, validate_topology  # noqa: E402

FIXTURE = REPO_ROOT / "topology" / "reference-diamond.yaml"


@pytest.fixture(scope="session")
def canon_path() -> Path:
    return FIXTURE


@pytest.fixture(scope="session")
def canon_doc() -> dict:
    return load_topology(FIXTURE)


@pytest.fixture
def mutated(canon_doc):
    """Return a deep copy of the canonical doc for negative-test mutation."""
    return copy.deepcopy(canon_doc)


@pytest.fixture(scope="session")
def fixture_sha() -> str:
    return sha256_file(FIXTURE)


def classes_of(errors: list[str]) -> set[str]:
    return {e.split(":", 1)[0] for e in errors}
