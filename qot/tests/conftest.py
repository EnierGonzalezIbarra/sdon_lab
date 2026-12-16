"""Shared fixtures for the QoT validation suite (TASK-A4-001, plan section 6.5)."""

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

EQPT = REPO / "models" / "gnpy" / "eqpt_config_spike.json"
TOPO = (
    REPO / "evidence" / "spikes" / "gnpy-v3" / "inputs" / "meshTopologyExampleV2.json"
)

# Reference request: 10 km single span, margin-rich, detailed_rx mode.
BASE_REQUEST = {
    "request_id": "test-ref",
    "source": "trx Lorient_KMA",
    "destination": "trx Vannes_KBE",
    "candidate_path": ["roadm Lorient_KMA", "roadm Vannes_KBE"],
    "spectrum": {"center_frequency_hz": 193.1e12, "slot_width_hz": 50e9},
    "transceiver": {"trx_type": "sdon-lab-trx", "trx_mode": "QPSK-32GBd-RX"},
    "tx_power_dbm": 0.0,
}

# Multi-span reference (125 km) used for sensitivity-direction tests.
MULTI_REQUEST = {
    "request_id": "test-multi",
    "source": "trx Lannion_CAS",
    "destination": "trx Rennes_STA",
    "candidate_path": ["roadm Lannion_CAS", "roadm Rennes_STA"],
    "spectrum": {"center_frequency_hz": 193.1e12, "slot_width_hz": 50e9},
    "transceiver": {"trx_type": "sdon-lab-trx", "trx_mode": "QPSK-32GBd-RX-HS"},
    "tx_power_dbm": 0.0,
}


def make_request(**overrides) -> dict:
    req = copy.deepcopy(BASE_REQUEST)
    for k, v in overrides.items():
        req[k] = copy.deepcopy(v)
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


def set_mode_detailed_rx(cfg: dict, mode_format: str, detailed_rx: dict | None) -> dict:
    """Return a copy of cfg with the named sdon-lab-trx mode's detailed_rx replaced."""
    cfg = copy.deepcopy(cfg)
    m = sdon_mode(cfg, mode_format)
    if detailed_rx is None:
        m.pop("detailed_rx", None)
    else:
        m["detailed_rx"] = detailed_rx
    return cfg


@pytest.fixture(scope="session")
def evaluator():
    """Session-scoped warm evaluator (network designed once) for read-only tests."""
    from qot.worker import QoTEvaluator

    return QoTEvaluator(EQPT, TOPO)


@pytest.fixture
def fresh_evaluator():
    """Factory for a fresh evaluator (for tests that mutate model/topology files)."""
    from qot.worker import QoTEvaluator

    def _make(eqpt: Path = EQPT, topo: Path = TOPO):
        return QoTEvaluator(eqpt, topo)

    return _make
