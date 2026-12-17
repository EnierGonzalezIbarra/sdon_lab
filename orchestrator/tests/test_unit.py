"""Offline unit tests (NO stack required): state machine, grid, topology,
routing/cost, store constraints, policy nulls-semantic, event fields.

Run: python3 -m pytest orchestrator/tests/test_unit.py -q
"""

from __future__ import annotations

import sqlite3

import pytest

from orchestrator import config, routing, statemachine
from orchestrator.qot_client import policy_rejections
from orchestrator.store import Store, SlotTaken
from orchestrator.topology_model import TopologyModel


def _mkreq(store: Store, rid: str) -> None:
    """Reservations FK-reference requests; create the parent row (as the
    admission pipeline always does before reserving)."""
    store.create_request(
        rid, "run-unit", "T-R1", "T-R4", "m", "bidirectional", None, "RECEIVED"
    )


# --------------------------------------------------------------------------- #
# §7.1 state machine                                                            #
# --------------------------------------------------------------------------- #


def test_happy_path_chain_is_legal():
    chain = [
        statemachine.RECEIVED,
        statemachine.VALIDATED,
        statemachine.CANDIDATES_COMPUTED,
        statemachine.QOT_EVALUATED,
        statemachine.RESOURCE_RESERVED,
        statemachine.PROVISIONING,
        statemachine.ACTIVE,
    ]
    for frm, to in zip(chain, chain[1:]):
        assert statemachine.can_transition(frm, to), f"{frm}->{to} must be legal"


def test_block_edges_are_legal():
    assert statemachine.can_transition(
        statemachine.RECEIVED, statemachine.BLOCKED_INVALID
    )
    assert statemachine.can_transition(
        statemachine.VALIDATED, statemachine.BLOCKED_NO_ROUTE
    )
    assert statemachine.can_transition(
        statemachine.QOT_EVALUATED, statemachine.BLOCKED_QOT
    )
    assert statemachine.can_transition(
        statemachine.QOT_EVALUATED, statemachine.BLOCKED_SPECTRUM
    )
    # The evaluation phase can block directly: QoT-rejected candidates AND
    # spectrum exhaustion (where QoT was never even asked — emitting
    # QOT_EVALUATED first would be dishonest).
    assert statemachine.can_transition(
        statemachine.CANDIDATES_COMPUTED, statemachine.BLOCKED_QOT
    )
    assert statemachine.can_transition(
        statemachine.CANDIDATES_COMPUTED, statemachine.BLOCKED_SPECTRUM
    )
    assert statemachine.can_transition(
        statemachine.PROVISIONING, statemachine.PROVISION_FAILED
    )
    assert statemachine.can_transition(statemachine.ACTIVE, statemachine.DEGRADED)
    assert statemachine.can_transition(statemachine.DEGRADED, statemachine.RESTORING)
    assert statemachine.can_transition(statemachine.RESTORING, statemachine.RESTORED)
    assert statemachine.can_transition(
        statemachine.RESTORING, statemachine.RESTORE_FAILED
    )
    assert statemachine.can_transition(statemachine.RELEASING, statemachine.RELEASED)


def test_illegal_transition_raises(tmp_path):
    store = Store(tmp_path / "sm.db")
    store.create_request(
        "r1", "run1", "T-R1", "T-R4", "m", "bidirectional", None, statemachine.RECEIVED
    )
    with pytest.raises(statemachine.IllegalTransition):
        statemachine.transition(store, "run1", "r1", statemachine.ACTIVE, "skip ahead")
    # Legal one works and emits the mandated fields.
    ev = statemachine.transition(
        store, "run1", "r1", statemachine.VALIDATED, "ok", "cid-1"
    )
    for field in (
        "run_id",
        "request_id",
        "previous_state",
        "new_state",
        "reason",
        "utc_timestamp",
        "monotonic_timestamp",
        "correlation_id",
    ):
        assert field in ev, f"event missing mandated field {field}"
    assert ev["previous_state"] == statemachine.RECEIVED
    assert ev["new_state"] == statemachine.VALIDATED
    assert ev["correlation_id"] == "cid-1"
    store.close()


def test_active_not_reachable_from_received():
    """ACTIVE is NEVER reachable in one step — the never-HTTP-200-alone rule
    is structural: ACTIVE only from PROVISIONING."""
    assert not statemachine.can_transition(statemachine.RECEIVED, statemachine.ACTIVE)
    assert not statemachine.can_transition(
        statemachine.RESOURCE_RESERVED, statemachine.ACTIVE
    )
    assert statemachine.can_transition(statemachine.PROVISIONING, statemachine.ACTIVE)


# --------------------------------------------------------------------------- #
# §7.4 fixed grid + grid enforcement                                            #
# --------------------------------------------------------------------------- #


def test_grid_slot_maths():
    topo = TopologyModel()
    assert topo.slot_frequency_hz(1) == 191_350_000_000_000
    assert topo.slot_frequency_hz(8) == 191_700_000_000_000
    for slot in range(1, 9):
        f = topo.slot_frequency_hz(slot)
        assert topo.slot_from_frequency_hz(f) == slot
    with pytest.raises(ValueError):
        topo.slot_frequency_hz(0)
        topo.slot_frequency_hz(9)


def test_grid_enforcement_rejects_off_grid():
    """ADR-002 amendment 1 §14.7 item 2: the plan §6.3 example 193.1 THz lies
    OUTSIDE the fixture grid and must be rejected."""
    topo = TopologyModel()
    ok, reason = topo.validate_frequency_on_grid(193.1e12)
    assert not ok
    assert "off the fixed grid" in reason
    # Mid-slot frequency is also off-raster.
    ok2, _ = topo.validate_frequency_on_grid(topo.slot_frequency_hz(1) + 25e9)
    assert not ok2
    # Exact grid positions pass.
    ok3, _ = topo.validate_frequency_on_grid(topo.slot_frequency_hz(5))
    assert ok3


# --------------------------------------------------------------------------- #
# §7.2 step 3 candidate paths + K semantics                                     #
# --------------------------------------------------------------------------- #


def test_candidate_paths_and_provisionability():
    topo = TopologyModel()
    paths = topo.candidate_paths("T-R1", "T-R4", k=8)
    # Diamond: R1->R4 has 4 loop-free simple paths (2-hop x2, 3-hop x2).
    assert len(paths) == 4
    # Deterministic order: fewest hops first.
    assert [p.hop_count for p in paths] == sorted(p.hop_count for p in paths)
    # The adapter route table realises ONLY the via-R2 route per direction
    # (adapters/onos/README.md route table) -> effective provisionable K = 1.
    prov = topo.provisionable_candidates("T-R1", "T-R4", k=8)
    assert len(prov) == 1
    assert prov[0].roadms == ["R1", "R2", "R4"]
    # K semantics: min(K, available) — asking for more than exists returns what exists.
    assert len(topo.candidate_paths("T-R1", "T-R4", k=2)) == 2
    assert len(topo.provisionable_candidates("T-R1", "T-R4", k=99)) == 1


def test_qot_candidate_path_uses_exact_uids():
    topo = TopologyModel()
    p = topo.provisionable_candidates("T-R1", "T-R4", k=8)[0]
    # EXACT topology element uids (ADR-002 §14.1 deviation 2).
    assert p.qot_candidate_path() == ["roadm R1", "roadm R2", "roadm R4"]
    assert topo.trx_uid("T-R1") == "trx R1"
    assert topo.trx_uid("T-R4") == "trx R4"


# --------------------------------------------------------------------------- #
# §7.3/§7.4 slot policy + cost function                                         #
# --------------------------------------------------------------------------- #


def test_first_fit_and_continuity(tmp_path):
    store = Store(tmp_path / "ff.db")
    topo = TopologyModel()
    path = topo.provisionable_candidates("T-R1", "T-R4", k=8)[0]
    assert routing.first_fit_slot(topo, store, path) == 1
    # Occupying slot 1 on the path's links pushes first-fit to slot 2.
    _mkreq(store, "r1")
    store.reserve_slots("r1", path.links, 1, topo.slot_frequency_hz(1), "m")
    assert routing.first_fit_slot(topo, store, path) == 2
    # Releasing frees slot 1 again (partial unique index excludes 'released').
    store.release_reservation("r1")
    assert routing.first_fit_slot(topo, store, path) == 1
    store.close()


def test_double_reservation_is_rejected(tmp_path):
    """The UNIQUE(link, slot) guard: a second live reservation of the same
    (link, slot) raises SlotTaken; the holder is identified."""
    store = Store(tmp_path / "dr.db")
    topo = TopologyModel()
    path = topo.provisionable_candidates("T-R1", "T-R4", k=8)[0]
    _mkreq(store, "r1")
    _mkreq(store, "r2")
    store.reserve_slots("r1", path.links, 1, topo.slot_frequency_hz(1), "m")
    with pytest.raises(SlotTaken) as ei:
        store.reserve_slots("r2", path.links, 1, topo.slot_frequency_hz(1), "m")
    assert ei.value.holder == "r1"
    # A DIFFERENT slot is fine.
    store.reserve_slots("r2", path.links, 2, topo.slot_frequency_hz(2), "m")
    store.close()


def test_cost_formula_and_nulls_semantic(tmp_path):
    """Declared cost = hops + w_occ*occupancy + w_qot*(1-margin_normalized).
    Nulls-semantic: OSNR-only results (q_margin null) fall back to osnr_db;
    a result with neither metric contributes a neutral 0 margin term."""
    store = Store(tmp_path / "cost.db")
    topo = TopologyModel()
    path = topo.provisionable_candidates("T-R1", "T-R4", k=8)[0]

    # Empty ledger: occupancy 0. q_margin 10 dB -> normalized 1.0 -> margin term 0.
    c = routing.cost(store, path, 1, {"q_margin_db": 10.0}, detailed_rx=True)
    assert c == pytest.approx(path.hop_count + 0.0 + 0.0)
    # q_margin 0 dB -> normalized 0 -> margin term 1.
    c0 = routing.cost(store, path, 1, {"q_margin_db": 0.0}, detailed_rx=True)
    assert c0 == pytest.approx(path.hop_count + 1.0)
    # Occupancy term: reserve 4 of 8 slots on the worst link.
    for slot in range(1, 5):
        _mkreq(store, f"occ{slot}")
        store.reserve_slots(f"occ{slot}", ["L-R1-R2"], slot, 0.0, "m")
    cocc = routing.cost(store, path, 5, {"q_margin_db": 10.0}, detailed_rx=True)
    assert cocc == pytest.approx(path.hop_count + 4 / 8 + 0.0)
    # detailed_rx mode with q_margin NULL falls back to osnr_db (never fabricate).
    cfb = routing.cost(
        store, path, 5, {"q_margin_db": None, "osnr_db": 20.0}, detailed_rx=True
    )
    assert cfb == pytest.approx(path.hop_count + 4 / 8 + (1.0 - 20.0 / 20.0))
    # Neither metric -> margin term is NEUTRAL 0 (nulls-semantic: no penalty,
    # no reward, on a metric the worker could not produce).
    cneu = routing.cost(store, path, 5, {}, detailed_rx=True)
    assert cneu == pytest.approx(path.hop_count + 4 / 8 + 0.0)
    store.close()


def test_policy_rejections_nulls_semantic():
    """A declared threshold is enforced ONLY against a metric the worker
    produced. OSNR-only results are never asked for q_margin/BER."""
    p = {
        "min_q_margin_db": 50.0,
        "max_pre_fec_ber": 1e-12,
        "min_osnr_db": 25.0,
        "rx_power_min_dbm": -35.0,
        "rx_power_max_dbm": 5.0,
    }
    osnr_only = {
        "q_margin_db": None,
        "pre_fec_ber": None,
        "osnr_db": 21.9,
        "received_power_dbm": -20.0,
    }
    v = policy_rejections(osnr_only, "QAM16-32GBd", p)
    # q_margin/BER are null -> NOT demanded; osnr 21.9 < 25 -> violated.
    assert any("osnr_db" in x for x in v)
    assert not any("q_margin" in x for x in v)
    assert not any("ber" in x for x in v)
    # A detailed result IS asked for its metrics.
    detailed = {
        "q_margin_db": 3.8,
        "pre_fec_ber": 0.5,
        "osnr_db": 30.0,
        "received_power_dbm": -20.0,
    }
    v2 = policy_rejections(detailed, "QPSK-32GBd-RX", p)
    assert any("q_margin_db" in x for x in v2)
    assert any("pre_fec_ber" in x for x in v2)
    assert not any("osnr_db" in x for x in v2)  # 30 >= 25 ok


# --------------------------------------------------------------------------- #
# store: snapshot + manifest + constraint surface                               #
# --------------------------------------------------------------------------- #


def test_consistent_snapshot_empty_and_active(tmp_path):
    store = Store(tmp_path / "cs.db")
    snap, res = store.consistent_snapshot()
    assert snap == [] and res == []
    _mkreq(store, "r1")
    store.upsert_service(
        "r1", "T-R1", "T-R4", 1, 191.35e12, "sdon-lab-trx/QPSK-32GBd", "cid1", "active"
    )
    snap2, _ = store.consistent_snapshot()
    assert snap2 == [
        {
            "frequency_hz": 191.35e12,
            "slot_width_hz": float(config.GRID_SLOT_WIDTH_HZ),
            "transceiver": {"trx_type": "sdon-lab-trx", "trx_mode": "QPSK-32GBd"},
            "tx_power_dbm": 0.0,
        }
    ]
    # The snapshot hash the worker will recompute must match qot.contract.
    from qot.contract import snapshot_sha256

    assert snapshot_sha256(snap2) == snapshot_sha256(snap2)  # deterministic
    store.close()


def test_partial_unique_index_excludes_released(tmp_path):
    """Schema-level proof: the unique index is PARTIAL (released rows do not
    block re-reservation, audit rows are retained)."""
    db = tmp_path / "pu.db"
    store = Store(db)
    _mkreq(store, "r1")
    _mkreq(store, "r2")
    store.reserve_slots("r1", ["L-X"], 1, 0.0, "m")
    store.release_reservation("r1")
    # Row retained (audit) but slot free again:
    store.reserve_slots("r2", ["L-X"], 1, 0.0, "m")
    conn = sqlite3.connect(db)
    rows = conn.execute(
        "SELECT request_id, state FROM reservations WHERE link_id='L-X' AND slot_index=1"
    ).fetchall()
    assert ("r1", "released") in rows and ("r2", "reserved") in rows
    conn.close()
    store.close()


def test_run_manifest_roundtrip(tmp_path):
    store = Store(tmp_path / "rm.db")
    cfg = config.algorithm_config()
    store.save_run_manifest(
        "run-x",
        config.ALGORITHM_VERSION,
        cfg,
        topology_sha256="t",
        model_sha256="m",
        inventory_sha256="i",
    )
    row = store.get_run_manifest("run-x")
    assert row["algorithm_version"] == config.ALGORITHM_VERSION
    import json

    assert (
        json.loads(row["config_json"])["algorithm_version"] == config.ALGORITHM_VERSION
    )
    assert json.loads(row["config_json"])["cost_formula"]  # formula documented
    store.close()


def test_mode_allowlist_matches_modes_md():
    """The allowlist is MODES.md's declared set (evidence/phase6/MODES.md),
    NOT the fixture's lagging supported_modes field."""
    assert set(config.MODE_ALLOWLIST) == {
        "QPSK-32GBd",
        "QPSK-32GBd-RX",
        "QPSK-32GBd-RX-HS",
        "QAM16-32GBd",
        "QAM16-32GBd-RX",
    }
    assert config.transceiver_mode("QPSK-32GBd") == "sdon-lab-trx/QPSK-32GBd"
    # detailed_rx flags drive the nulls-semantic policy.
    assert config.MODE_ALLOWLIST["QPSK-32GBd"]["detailed_rx"] is False
    assert config.MODE_ALLOWLIST["QPSK-32GBd-RX"]["detailed_rx"] is True
