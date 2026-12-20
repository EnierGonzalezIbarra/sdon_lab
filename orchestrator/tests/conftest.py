"""pytest fixtures for the Phase 7 orchestrator suite.

Unit tests (test_unit.py) need NO stack. Integration tests (test_integration.py)
require the live lab (compose stack + adapter + gnpy worker); the session
fixture verifies the preconditions and FAILS LOUDLY if they are not met — the
suite wrapper (phase7_suite.sh) checks preconditions first, so a failure here
is a real failure, never a silent skip.

Evidence helper: ``ev`` fixture returns a factory building paths under
evidence/phase7/<section>/ (created on demand). Tests write their own evidence
artifacts (real outputs only — no fabricated data).
"""

from __future__ import annotations

import json
import sys
import urllib.request
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

EVIDENCE_ROOT = REPO_ROOT / "evidence" / "phase7"


@pytest.fixture(scope="session")
def stack():
    """Live-stack precondition: adapter + gnpy worker reachable and honest."""
    from orchestrator import config

    def _get(url, timeout=10):
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return json.loads(r.read().decode())

    try:
        ah = _get(config.ADAPTER_NB.rstrip("/") + "/health")
    except Exception as e:  # noqa: BLE001
        pytest.fail(
            f"integration precondition FAILED: adapter not reachable at "
            f"{config.ADAPTER_NB} ({e}). Run './scripts/labctl up' + "
            f"'./scripts/labctl adapter up' first.",
            pytrace=False,
        )
    try:
        qh = _get(config.QOT_WORKER.rstrip("/") + "/health")
    except Exception as e:  # noqa: BLE001
        pytest.fail(
            f"integration precondition FAILED: gnpy worker unreachable ({e})",
            pytrace=False,
        )
    if (
        qh.get("topology_id") != config.EXPECTED_TOPOLOGY_ID
        or qh.get("model_sha256") != config.EXPECTED_MODEL_SHA256
    ):
        pytest.fail(
            f"integration precondition FAILED: stale QoT worker {qh} "
            f"(expected topology_id={config.EXPECTED_TOPOLOGY_ID}, "
            f"model_sha256={config.EXPECTED_MODEL_SHA256[:12]}…)",
            pytrace=False,
        )
    return {"adapter": ah, "qot": qh}


@pytest.fixture
def store():
    """A Store on the production ledger DB, closed after the test."""
    from orchestrator import config
    from orchestrator.store import Store

    s = Store(config.DEFAULT_DB_PATH)
    yield s
    s.close()


@pytest.fixture
def ev():
    """Evidence factory: ev('<section>', '<name>') -> Path under evidence/phase7/."""

    def _ev(section: str, name: str) -> Path:
        d = EVIDENCE_ROOT / section
        d.mkdir(parents=True, exist_ok=True)
        return d / name

    return _ev


def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, default=str) + "\n")


def adapter_get(path: str) -> dict:
    from orchestrator import config

    with urllib.request.urlopen(config.ADAPTER_NB.rstrip("/") + path, timeout=15) as r:
        return json.loads(r.read().decode())


def emulator_get(path: str) -> dict:
    from orchestrator import config

    with urllib.request.urlopen(
        config.EMULATOR_REST.rstrip("/") + path, timeout=15
    ) as r:
        return json.loads(r.read().decode())
