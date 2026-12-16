"""Shared fixtures for the QoT validation suite (TASK-A4-002 production, plan 6.5).

Runs against the PRODUCTION model set on the FINAL canonical topology:
  eqpt:     models/gnpy/eqpt_config.json
  topology: topology/generated/gnpy/reference-diamond.network.json
            (generated from topology/reference-diamond.yaml, sha256 f639873f...)
"""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pytest

TESTS_DIR = Path(__file__).resolve().parent
REPO = TESTS_DIR.parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from qot.contract import snapshot_sha256  # noqa: E402
from qot.worker import sha256_file  # noqa: E402

EQPT = REPO / "models" / "gnpy" / "eqpt_config.json"
TOPO = REPO / "topology" / "generated" / "gnpy" / "reference-diamond.network.json"
TOPO_ID = "diamond-v1"

# Reference request: primary route R1->R2->R4 (160 km), first fixture grid slot
# (191.35 THz — see models/gnpy/spectrum_definitions.json), cited-fixture RX mode.
BASE_REQUEST = {
    "schema_version": 1,
    "request_id": "test-ref",
    "topology_id": TOPO_ID,
    "topology_sha256": sha256_file(TOPO),
    "active_services_snapshot_sha256": snapshot_sha256([]),
    "source": "trx R1",
    "destination": "trx R4",
    "candidate_path": ["roadm R1", "roadm R2", "roadm R4"],
    "spectrum": {"center_frequency_hz": 191350000000000.0, "slot_width_hz": 50e9},
    "transceiver_mode": "sdon-lab-trx/QPSK-32GBd-RX",
    "directionality": "unidirectional",
    "tx_power_dbm": 0.0,
    "active_spectrum": [],
}

# Long alternative route R1->R3->R4 (200 km), HS mode (line impairments visible
# in q_margin) — used by the controlled-impairment direction tests.
LONG_REQUEST = {
    **BASE_REQUEST,
    "request_id": "test-long",
    "candidate_path": ["roadm R1", "roadm R3", "roadm R4"],
    "transceiver_mode": "sdon-lab-trx/QPSK-32GBd-RX-HS",
}


def make_request(**overrides) -> dict:
    """Build a BASE_REQUEST copy with overrides; keeps the snapshot hash
    consistent with whatever active_spectrum is supplied."""
    req = copy.deepcopy(BASE_REQUEST)
    for k, v in overrides.items():
        req[k] = copy.deepcopy(v)
    req["active_services_snapshot_sha256"] = snapshot_sha256(
        req.get("active_spectrum") or []
    )
    return req


def long_request(**overrides) -> dict:
    req = copy.deepcopy(LONG_REQUEST)
    for k, v in overrides.items():
        req[k] = copy.deepcopy(v)
    req["active_services_snapshot_sha256"] = snapshot_sha256(
        req.get("active_spectrum") or []
    )
    return req


def load_eqpt_dict() -> dict:
    return json.loads(EQPT.read_text())


def write_eqpt(tmp_path: Path, cfg: dict, name: str = "eqpt_test.json") -> Path:
    p = tmp_path / name
    p.write_text(json.dumps(cfg, indent=2))
    return p


def sdon_mode(cfg: dict, mode_format: str) -> dict:
    """Return (a reference into) the named sdon-lab-trx mode of a loaded eqpt dict."""
    for trx in cfg["Transceiver"]:
        if trx.get("type_variety") != "sdon-lab-trx":
            continue
        for m in trx["mode"]:
            if m["format"] == mode_format:
                return m
    raise KeyError(f"no sdon-lab-trx mode {mode_format!r}")


def add_sdon_mode(cfg: dict, mode: dict) -> dict:
    """Return cfg with an extra sdon-lab-trx mode appended (test-only variants)."""
    cfg = copy.deepcopy(cfg)
    for trx in cfg["Transceiver"]:
        if trx.get("type_variety") == "sdon-lab-trx":
            trx["mode"] = [*trx["mode"], mode]
            return cfg
    raise KeyError("no sdon-lab-trx transceiver in eqpt dict")


@pytest.fixture(scope="session")
def evaluator():
    """Session-scoped warm evaluator (production model set, designed once)."""
    from qot.worker import QoTEvaluator

    return QoTEvaluator(EQPT, TOPO)


@pytest.fixture
def fresh_evaluator():
    """Factory for a fresh evaluator (tests that mutate model/topology files)."""
    from qot.worker import QoTEvaluator

    def _make(eqpt: Path = EQPT, topo: Path = TOPO):
        return QoTEvaluator(eqpt, topo)

    return _make
