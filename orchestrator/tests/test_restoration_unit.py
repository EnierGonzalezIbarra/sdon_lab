#!/usr/bin/env python3
"""Phase 8b unit self-checks (TASK-A5-002) — pure logic, no lab required.

Covers the new restoration primitives: timestamp intervals, the monitor
detector's signal predicate, the failed-resources ledger, and the route
table consistency between the adapter (adapters/onos/lab_adapter.py ROUTES)
and the orchestrator (orchestrator/config.py ADAPTER_ROUTES).

Run: python3 orchestrator/tests/test_restoration_unit.py
(or: pytest orchestrator/tests/test_restoration_unit.py)
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "adapters" / "onos"))

import lab_adapter  # noqa: E402  (imports cleanly on host; ADAPTER init is inert)

from orchestrator import config  # noqa: E402
from orchestrator.restoration import MonitorDetector, interval_ms  # noqa: E402
from orchestrator.store import Store  # noqa: E402
from orchestrator.topology_model import get_topology  # noqa: E402


def test_interval_ms():
    a = {"mono_ns": 1_000_000_000, "utc": "2026-12-17T00:00:00Z"}
    b = {"mono_ns": 3_500_000_000, "utc": "2026-12-17T00:00:02Z"}
    assert interval_ms(a, b) == 2500.0
    assert interval_ms(b, a) == -2500.0
    # nulls-semantic: null inputs -> null output (never fabricate).
    assert interval_ms(None, b) is None
    assert interval_ms(a, None) is None
    assert interval_ms(None, None) is None


def test_detector_signal_predicate():
    d = MonitorDetector()  # constructor only builds a URL; no I/O
    assert d._signal_present({"osnr": {"1": {"osnr": 27.5}}}) is True
    assert d._signal_present({"osnr": {}}) is False  # A6's during-fault shape
    assert d._signal_present({"osnr": {"2": {}}}) is False  # wrong channel
    assert d._signal_present(None) is None  # undecidable, NOT a loss
    assert d._signal_present({}) is None
    # default target is A6's detection point
    assert d.monitor == "T-R4-monitor"
    assert "T-R4-monitor" in d.monitor_url


def test_failed_resources_ledger():
    with tempfile.TemporaryDirectory() as td:
        st = Store(Path(td) / "test.db")
        assert st.list_failed_resources() == []
        st.mark_resource_failed("L-R2-R4", "F-P8-001", reason="cut")
        failed = st.list_failed_resources()
        assert len(failed) == 1
        assert failed[0]["resource_id"] == "L-R2-R4"
        assert failed[0]["cleared_utc"] is None
        # re-mark with the same fault id: idempotent (reset, no duplicate row)
        st.mark_resource_failed("L-R2-R4", "F-P8-001", reason="cut again")
        assert len(st.list_failed_resources()) == 1
        # a second, distinct fault on the same resource coexists
        st.mark_resource_failed("L-R2-R4", "F-P8-002")
        assert len(st.list_failed_resources()) == 2
        # clear one fault only
        assert st.clear_resource_failed("L-R2-R4", "F-P8-001") == 1
        assert [r["fault_id"] for r in st.list_failed_resources()] == ["F-P8-002"]
        # clear-all-by-resource
        assert st.clear_resource_failed("L-R2-R4") == 1
        assert st.list_failed_resources() == []
        assert st.list_failed_resources(include_cleared=True) != []
        # clearing an unmarked resource is a no-op
        assert st.clear_resource_failed("L-NOPE") == 0


def test_restored_is_releasable():
    """Phase 8b: a RESTORED service must be releasable (RESTORED -> RELEASING
    -> RELEASED) — otherwise the restored service's spectrum leaks. No other
    edge out of RESTORED (no-preemption: no re-provisioning)."""
    from orchestrator import statemachine

    assert statemachine.can_transition("RESTORED", "RELEASING")
    assert statemachine.can_transition("RELEASING", "RELEASED")
    assert not statemachine.can_transition("RESTORED", "ACTIVE")
    assert not statemachine.can_transition("RESTORED", "RESTORING")


def test_release_reservation_links():
    """Per-link release (Phase 8b restoration): release the dead canonical
    links of a request while its alternate-path reservations stay live."""
    with tempfile.TemporaryDirectory() as td:
        st = Store(Path(td) / "test.db")
        st.create_request(
            "r1",
            "run1",
            "T-R1",
            "T-R4",
            "sdon-lab-trx/QPSK-32GBd",
            "bidirectional",
            None,
            "ACTIVE",
        )
        st.reserve_slots(
            "r1",
            ["L-R1-R2", "L-R2-R4", "L-R1-R3", "L-R3-R4"],
            1,
            191.35e12,
            "QPSK-32GBd",
        )
        st.activate_reservation("r1")
        live = {r["link_id"]: r["state"] for r in st.list_live_reservations()}
        assert live == {
            "L-R1-R2": "active",
            "L-R2-R4": "active",
            "L-R1-R3": "active",
            "L-R3-R4": "active",
        }
        # release the dead canonical links only
        assert st.release_reservation_links("r1", ["L-R1-R2", "L-R2-R4"]) == 2
        live = {r["link_id"]: r["state"] for r in st.list_live_reservations()}
        assert live == {"L-R1-R3": "active", "L-R3-R4": "active"}
        # released rows do NOT block re-reservation (partial unique index)
        st.release_reservation("r1")
        st.reserve_slots("r1", ["L-R1-R2"], 1, 191.35e12, "QPSK-32GBd")
        assert st.list_live_reservations()[0]["link_id"] == "L-R1-R2"
        # empty links: no-op
        assert st.release_reservation_links("r1", []) == 0


def test_route_table_consistency():
    """The adapter's ROUTES and the orchestrator's config.ADAPTER_ROUTES must
    agree (keys + ROADM sequences) — divergence would make restoration pick
    a route the adapter cannot realise (or vice versa)."""
    for key, roadms in config.ADAPTER_ROUTES.items():
        assert key in lab_adapter.ROUTES, f"adapter missing route {key}"
        adapter_seq = [n for n, _i, _o in lab_adapter.ROUTES[key]["roadms"]]
        assert adapter_seq == roadms, (
            f"route {key}: adapter {adapter_seq} != config {roadms}"
        )
    # every adapter route is known to the orchestrator
    for key in lab_adapter.ROUTES:
        assert key in config.ADAPTER_ROUTES, f"config missing route {key}"
    # Phase 8b additions present on both sides
    assert ("T-R1", "T-R4", "via-r3") in lab_adapter.ROUTES
    assert ("T-R1", "T-R4", "via-r3") in config.ADAPTER_ROUTES
    # via-r3 spans: L-R1-R3 + L-R3-R4 (R1 deg3->deg2, R3 deg1->deg2, R4 deg2->drop3)
    fwd = lab_adapter.ROUTES[("T-R1", "T-R4", "via-r3")]["roadms"]
    assert fwd == [("R1", 3, 2), ("R3", 1, 2), ("R4", 2, 3)]
    rev = lab_adapter.ROUTES[("T-R4", "T-R1", "via-r3")]["roadms"]
    assert rev == [("R4", 3, 2), ("R3", 2, 1), ("R1", 2, 3)]


def test_topology_via_r3_candidate():
    """The diamond fixture must yield the via-r3 candidate, provisionable
    only under the 'via-r3' variant (canonical check unchanged)."""
    topo = get_topology()
    paths = topo.candidate_paths("T-R1", "T-R4", k=8)
    by_roadms = {tuple(p.roadms): p for p in paths}
    assert ("R1", "R2", "R4") in by_roadms, "canonical path missing"
    assert ("R1", "R3", "R4") in by_roadms, "via-r3 path missing"
    canon = by_roadms[("R1", "R2", "R4")]
    alt = by_roadms[("R1", "R3", "R4")]
    assert canon.is_provisionable() and not canon.is_provisionable("via-r3")
    assert alt.is_provisionable("via-r3") and not alt.is_provisionable()
    assert set(canon.links).isdisjoint(alt.links), "paths must be link-disjoint"


def main() -> int:
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    fails = 0
    for t in tests:
        try:
            t()
            print(f"PASS: {t.__name__}")
        except AssertionError as e:
            fails += 1
            print(f"FAIL: {t.__name__}: {e}")
    print(
        f"UNIT SELF-CHECK: {'PASS' if not fails else 'FAIL'} ({len(tests) - fails}/{len(tests)})"
    )
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
