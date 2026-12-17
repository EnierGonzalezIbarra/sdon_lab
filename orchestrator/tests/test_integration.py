"""Integration tests against the LIVE lab (compose stack + adapter + gnpy worker).

These are the gate-G7 behaviour proofs, each writing its own evidence under
evidence/phase7/:

  02  grid enforcement        off-grid demand -> BLOCKED_INVALID (ADR-002 §14.7)
  03  QoT-infeasible          declared policy threshold the REAL eval violates
                              -> BLOCKED_QOT with reasons from real metrics
  04  happy path              submit -> ACTIVE (adapter PROVISIONED + emulator
                              verified; never HTTP-200-alone) -> release -> RELEASED
  05  contention (§7.5)       two simultaneous requests, barrier-synchronised at
                              the reservation step: exactly one reserves/provisions,
                              the other BLOCKED_SPECTRUM; no duplicate slot
  06  rollback (§7.6)         REAL fault injection (adapter POST /faults mid_fail):
                              PROVISION_FAILED -> cleanup recorded -> release
  07  reconcile ghost (§7.6)  DB ACTIVE vs world lost: DEGRADED -> RESTORING ->
                              re-provision -> RESTORED
  07  reconcile orphan (§7.6) live adapter path unknown to the DB: cancelled
  08  reconcile coherent      clean ledger -> no action, verdict coherent

REQUIREMENTS: the lab must be up ('./scripts/labctl up' + 'labctl adapter up');
the session fixture fails loudly otherwise. Tests run sequentially (the adapter
hosts ONE lightpath at a time) and each releases what it provisioned.

Run: python3 -m pytest orchestrator/tests/test_integration.py -q
"""

from __future__ import annotations

import json
import threading
import time
import uuid

import pytest

from conftest import adapter_get, emulator_get, write_json

from orchestrator import config
from orchestrator.adapter_client import AdapterClient
from orchestrator.admission import AdmissionPipeline, ServiceRequest
from orchestrator.reconcile import Reconciler
from orchestrator.store import Store


def _rid(tag: str) -> str:
    return f"it-{tag}-{uuid.uuid4().hex[:8]}"


def _db_rows(store: Store, request_id: str) -> dict:
    return {
        "request": store.get_request(request_id),
        "service": store.get_service(request_id),
        "events": store.list_events(request_id=request_id),
        "qot_evaluations": store.list_qot_evaluations(request_id),
        "manifests": [
            m
            for m in [
                store.get_run_manifest(e["run_id"])
                for e in store.list_events(request_id=request_id)
            ]
            if m
        ],
    }


# --------------------------------------------------------------------------- #
# 02 — grid enforcement (ADR-002 amendment 1 §14.7 item 2)                     #
# --------------------------------------------------------------------------- #


def test_grid_enforcement_offgrid(stack, store, ev):
    """The plan §6.3 example 193.1 THz is OUTSIDE the fixture grid
    (8 x 50 GHz, 191.35-191.70 THz) and must be rejected at admission."""
    pipeline = AdmissionPipeline(store)
    req = ServiceRequest(
        source="T-R1",
        destination="T-R4",
        center_frequency_hz=193.1e12,
        request_id=_rid("grid"),
    )
    result = pipeline.run(req)
    assert result.final_state == "BLOCKED_INVALID"
    assert "off the fixed grid" in result.reason
    write_json(
        ev("02-grid", "result.json"),
        {
            "request_id": result.request_id,
            "final_state": result.final_state,
            "reason": result.reason,
            "events": result.events,
        },
    )
    # An on-grid explicit slot works through validation (no provisioning: the
    # spectrum is still free and we stop before reserving by using a strict
    # policy that rejects everything — see 03 for the full infeasible proof).
    req2 = ServiceRequest(
        source="T-R1",
        destination="T-R4",
        slot=1,
        request_id=_rid("grid2"),
        policy={"min_osnr_db": 999.0},
    )
    r2 = pipeline.run(req2)
    assert r2.final_state == "BLOCKED_QOT"  # validated fine; QoT policy rejected


# --------------------------------------------------------------------------- #
# 03 — QoT-infeasible via a DECLARED policy the real eval violates             #
# --------------------------------------------------------------------------- #


def test_qot_infeasible_declared_policy(stack, store, ev):
    """The diamond is margin-rich (real osnr ≈ 21.9 dB), so rejection is proven
    with a declared policy threshold the REAL evaluation violates: min_osnr_db
    25.0 > 21.9. Reasons come from real metrics — nothing is fabricated. The
    run manifest records the effective (overridden) policy."""
    pipeline = AdmissionPipeline(store)
    rid = _rid("qotinf")
    req = ServiceRequest(
        source="T-R1", destination="T-R4", request_id=rid, policy={"min_osnr_db": 25.0}
    )
    result = pipeline.run(req)
    assert result.final_state == "BLOCKED_QOT"

    evals = store.list_qot_evaluations(rid)
    assert evals, "no QoT evaluations recorded"
    # Every recorded evaluation carries REAL metrics and a policy violation
    # naming the real osnr value vs the declared floor.
    policy_violations = [
        e
        for e in evals
        if any(
            "policy:" in r and "osnr_db" in r
            for r in json.loads(e["rejection_reasons_json"])
        )
    ]
    assert policy_violations, "no evaluation recorded a policy osnr violation"
    sample = json.loads(policy_violations[0]["rejection_reasons_json"])
    assert any("osnr_db" in s and "min 25.0" in s for s in sample)

    # The manifest recorded the EFFECTIVE policy (honest evidence).
    run_id = result.run_id
    manifest = store.get_run_manifest(run_id)
    cfg = json.loads(manifest["config_json"])
    assert cfg["policy"]["min_osnr_db"] == 25.0
    assert cfg["policy_override"] == {"min_osnr_db": 25.0}

    write_json(
        ev("03-qot-infeasible", "result.json"),
        {
            "request_id": rid,
            "final_state": result.final_state,
            "reason": result.reason,
            "evaluations": evals,
            "manifest_policy": cfg["policy"],
        },
    )


# --------------------------------------------------------------------------- #
# 04 — happy path: ACTIVE only after adapter PROVISIONED + emulator verified   #
# --------------------------------------------------------------------------- #


def test_happy_path_active_and_cleared(stack, store, ev):
    pipeline = AdmissionPipeline(store)
    rid = _rid("happy")
    req = ServiceRequest(source="T-R1", destination="T-R4", request_id=rid)
    result = pipeline.run(req)
    try:
        assert result.final_state == "ACTIVE", result.reason
        assert result.selected is not None
        sel = result.selected
        assert sel.path.roadms == ["R1", "R2", "R4"]  # the adapter-realised route
        assert sel.mode in [config.transceiver_mode(m) for m in config.MODE_ORDER]

        # DB ledger: request ACTIVE, reservation active, service active.
        rows = _db_rows(store, rid)
        assert rows["request"]["state"] == "ACTIVE"
        assert rows["service"]["state"] == "active"
        assert rows["service"]["slot"] == sel.slot
        live = [r for r in store.list_live_reservations() if r["request_id"] == rid]
        assert {r["link_id"] for r in live} == set(sel.path.links)
        assert all(r["state"] == "active" for r in live)

        # Event chain: the full §7.1 happy path, every transition recorded.
        states = [e["new_state"] for e in rows["events"]]
        assert states == [
            "RECEIVED",
            "VALIDATED",
            "CANDIDATES_COMPUTED",
            "QOT_EVALUATED",
            "RESOURCE_RESERVED",
            "PROVISIONING",
            "ACTIVE",
        ]

        # World: adapter PROVISIONED (NOT merely HTTP 200) + emulator signal.
        rec = adapter_get(f"/paths/{rid}")
        assert rec["state"] == "PROVISIONED"
        mon = emulator_get("/monitor?monitor=T-R4-monitor")
        assert len(mon.get("osnr", {})) > 0, "emulator receiver shows no signal"

        write_json(
            ev("04-happy", "result.json"),
            {
                "request_id": rid,
                "final_state": result.final_state,
                "selected": {
                    "roadms": sel.path.roadms,
                    "slot": sel.slot,
                    "mode": sel.mode,
                    "center_frequency_hz": sel.center_frequency_hz,
                },
                "adapter_record": rec,
                "monitor": mon,
                "db": rows,
            },
        )
    finally:
        # Release so the suite's leak check starts clean.
        cli_release(store, rid)


def cli_release(store: Store, request_id: str) -> dict:
    """Release a service through the same path the CLI uses (cancel adapter
    path if live, free reservation + service, RELEASING -> RELEASED)."""
    from orchestrator.statemachine import transition

    svc = store.get_service(request_id)
    req = store.get_request(request_id)
    actions = []
    cid = (svc or {}).get("correlation_id")
    adapter = AdapterClient()
    try:
        rec = adapter.get_path(cid) if cid else None
        if rec and rec.get("state") in ("PENDING", "PROVISIONING", "PROVISIONED"):
            code, _ = adapter.cancel_path(cid)
            actions.append(
                {"step": "cancel", "ok": code in (200, 202, 404), "code": code}
            )
        else:
            actions.append(
                {"step": "cancel", "ok": True, "note": "no live adapter path"}
            )
    except Exception as e:  # noqa: BLE001
        actions.append({"step": "cancel", "ok": False, "error": str(e)})
    store.release_reservation(request_id)
    store.release_service(request_id)
    if req is not None and req["state"] in ("ACTIVE", "DEGRADED"):
        run_id = f"release-{uuid.uuid4().hex[:8]}"
        transition(store, run_id, request_id, "RELEASING", "test cleanup", cid)
        transition(store, run_id, request_id, "RELEASED", "released", cid)
    return {"request_id": request_id, "actions": actions}


# --------------------------------------------------------------------------- #
# 05 — §7.5 contention: two simultaneous requests, one slot                    #
# --------------------------------------------------------------------------- #


def test_contention_single_winner(stack, store, ev):
    """Two requests submitted at the same time contend for the same free slot.
    A threading.Barrier synchronises them at the reservation step (the
    pre_reserve_hook seam) so BOTH observe a free slot — the race §7.5 demands.
    Exactly one may reserve/provision; the other must be BLOCKED_SPECTRUM.
    The UNIQUE(link, slot) index is the authoritative guard."""
    pipeline = AdmissionPipeline(store)
    barrier = threading.Barrier(2, timeout=120)
    results: list = []
    lock = threading.Lock()

    def worker(tag: str):
        req = ServiceRequest(source="T-R1", destination="T-R4", request_id=_rid(tag))
        res = pipeline.run(req, pre_reserve_hook=lambda r, sel: barrier.wait())
        with lock:
            results.append(res)

    threads = [threading.Thread(target=worker, args=(t,)) for t in ("raceA", "raceB")]
    t0 = time.time()
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=300)
    elapsed = time.time() - t0

    try:
        assert len(results) == 2, "both pipelines must complete"
        winners = [r for r in results if r.final_state == "ACTIVE"]
        losers = [r for r in results if r.final_state == "BLOCKED_SPECTRUM"]
        assert len(winners) == 1, (
            f"exactly one winner expected, got {[r.final_state for r in results]}"
        )
        assert len(losers) == 1
        loser = losers[0]
        # The loser was blocked at the reservation layer — it NEVER reached ONOS.
        assert "taken" in loser.reason

        # No duplicate active slot assignment: exactly one live reservation per
        # link for the contested slot.
        sel = winners[0].selected
        live = [
            r
            for r in store.list_live_reservations()
            if r["slot_index"] == sel.slot and r["link_id"] in sel.path.links
        ]
        by_link: dict[str, list] = {}
        for r in live:
            by_link.setdefault(r["link_id"], []).append(r["request_id"])
        for link in sel.path.links:
            assert len(by_link.get(link, [])) == 1, f"duplicate assignment on {link}"

        # Adapter side: only the winner has provisioning events.
        loser_cid = loser.request_id
        loser_rec = (
            adapter_get(f"/paths/{loser_cid}") if _adapter_has(loser_cid) else None
        )
        assert loser_rec is None, "the loser must never reach the adapter"
        win_rec = adapter_get(f"/paths/{winners[0].request_id}")
        assert win_rec["state"] == "PROVISIONED"

        write_json(
            ev("05-contention", "result.json"),
            {
                "elapsed_s": round(elapsed, 1),
                "winner": {
                    "request_id": winners[0].request_id,
                    "state": "ACTIVE",
                    "slot": sel.slot,
                    "links": sel.path.links,
                },
                "loser": {
                    "request_id": loser.request_id,
                    "state": loser.final_state,
                    "reason": loser.reason,
                },
                "live_reservations_on_contested_slot": live,
                "note": "barrier synchronised both requests at the reservation step; "
                "the UNIQUE(link, slot_index) index is the authoritative guard",
            },
        )
    finally:
        # Leak-proof: release EVERY live outcome even if an assert above fails.
        released = []
        for r in results:
            if r.final_state in ("ACTIVE", "DEGRADED"):
                released.append(cli_release(store, r.request_id))
        write_json(
            ev("05-contention", "cleanup.json"),
            {"released": released, "note": "winner(s) released after evidence capture"},
        )


def _adapter_has(cid: str) -> bool:
    try:
        adapter_get(f"/paths/{cid}")
        return True
    except Exception:  # noqa: BLE001 — 404 -> not there
        return False


# --------------------------------------------------------------------------- #
# 06 — §7.6 rollback via REAL fault injection (adapter POST /faults)           #
# --------------------------------------------------------------------------- #


def test_rollback_mid_fail(stack, store, ev):
    """mid_fail: the adapter fails AFTER real partial state (terminals
    connected). The orchestrator must mark PROVISION_FAILED, query the world,
    confirm cleanup, release the reservation — and the emulator must be back
    to baseline (no partial state left behind)."""
    adapter = AdapterClient()
    adapter.set_fault("mid_fail")
    rid = _rid("rollback")
    try:
        pipeline = AdmissionPipeline(store)
        req = ServiceRequest(source="T-R1", destination="T-R4", request_id=rid)
        result = pipeline.run(req)

        assert result.final_state in ("RELEASED",), (
            f"expected RELEASED after cleanup, got {result.final_state}: {result.reason}"
        )
        # The failure was recorded, cleanup actions were taken and recorded.
        states = [e["new_state"] for e in store.list_events(request_id=rid)]
        assert "PROVISION_FAILED" in states
        assert "RELEASING" in states and "RELEASED" in states
        assert result.cleanup_actions, "cleanup actions must be recorded"
        steps = {a["step"] for a in result.cleanup_actions}
        assert {"adapter_record", "emulator_dump", "cancel"} <= steps

        # World: adapter record FAILED with rollback steps; emulator baseline.
        rec = adapter_get(f"/paths/{rid}")
        assert rec["state"] == "FAILED"
        state_after = adapter_get("/state")
        rules = (state_after.get("emulator") or {}).get("rules") or {}
        rule_count = sum(len(v) for v in rules.values() if isinstance(v, dict))
        mon = emulator_get("/monitor?monitor=T-R4-monitor")

        write_json(
            ev("06-rollback", "result.json"),
            {
                "request_id": rid,
                "final_state": result.final_state,
                "reason": result.reason,
                "states": states,
                "cleanup_actions": result.cleanup_actions,
                "adapter_record": rec,
                "rules_after": rules,
                "monitor_after": {"osnr_entries": len(mon.get("osnr", {}))},
            },
        )
        assert rule_count == 0, f"partial state left behind: {rules}"
        assert len(mon.get("osnr", {})) == 0, "receiver signal not cleared"
        # Ledger: reservation released, no live reservation for this request.
        assert not [r for r in store.list_live_reservations() if r["request_id"] == rid]
    finally:
        adapter.set_fault("none")


# --------------------------------------------------------------------------- #
# 07 — §7.6 reconciliation, both directions                                    #
# --------------------------------------------------------------------------- #


def test_reconcile_ghost_restore(stack, store, ev):
    """Direction A (stale DB vs world): a service the DB believes ACTIVE but
    the world lost (out-of-band cancel — a real adapter API operation). The
    reconciler must DEGRADED -> RESTORING -> re-provision with a NEW cid ->
    RESTORED, and never trust the stale SQLite row blindly."""
    pipeline = AdmissionPipeline(store)
    rid = _rid("ghost")
    req = ServiceRequest(source="T-R1", destination="T-R4", request_id=rid)
    result = pipeline.run(req)
    assert result.final_state == "ACTIVE", result.reason
    cid = rid  # correlation_id defaults to request_id

    try:
        # Out-of-band: the world loses the path (real DELETE on the adapter).
        code, _ = AdapterClient().cancel_path(cid)
        assert code in (200, 202)
        assert adapter_get(f"/paths/{cid}")["state"] == "CANCELLED"

        # Orchestrator "restart": a FRESH reconciler over the persistent DB.
        report = Reconciler(store).run()
        assert report["verdict"] in ("reconciled", "coherent"), report.get("errors")
        kinds = [a.get("kind") for a in report["actions"]]
        assert "restored" in kinds, f"ghost not restored: {report['actions']}"

        restored = next(a for a in report["actions"] if a["kind"] == "restored")
        new_cid = restored["new_cid"]
        assert new_cid != cid
        # DB corrected: request RESTORED, service points at the new cid.
        req_row = store.get_request(rid)
        assert req_row["state"] == "RESTORED"
        assert store.get_service(rid)["correlation_id"] == new_cid
        # World: the new cid is PROVISIONED and verified.
        assert adapter_get(f"/paths/{new_cid}")["state"] == "PROVISIONED"

        write_json(ev("07-reconcile-ghost", "report.json"), report)
        write_json(ev("07-reconcile-ghost", "db-after.json"), _db_rows(store, rid))
    finally:
        cli_release(store, rid)


def test_reconcile_orphan(stack, store, ev):
    """Direction B (world vs stale DB): a live adapter path the DB never saw
    (provisioned out-of-band, outside admission). The reconciler must cancel
    it (admission is the only sanctioned lifecycle) and prove the emulator
    footprint cleared."""
    adapter = AdapterClient()
    orphan_cid = f"orphan-{uuid.uuid4().hex[:8]}"
    status, _ = adapter.submit_path(orphan_cid, "T-R1", "T-R4", 2)
    assert status in (200, 202)
    try:
        rec = adapter.wait_for_terminal(orphan_cid, timeout=180)
        assert rec["state"] == "PROVISIONED", rec

        report = Reconciler(store).run()
        kinds = [a.get("kind") for a in report["actions"]]
        assert "orphan_cancelled" in kinds, f"orphan not handled: {report['actions']}"
        assert not report["errors"], report["errors"]
        orphan_action = next(
            a for a in report["actions"] if a["kind"] == "orphan_cancelled"
        )
        assert orphan_action.get("rules_changed_nodes"), "cancel changed no rules"
        assert adapter_get(f"/paths/{orphan_cid}")["state"] == "CANCELLED"
        mon = emulator_get("/monitor?monitor=T-R4-monitor")
        assert len(mon.get("osnr", {})) == 0

        write_json(ev("07-reconcile-orphan", "report.json"), report)
    finally:
        # Belt and braces: ensure the orphan is gone even if reconcile failed.
        try:
            r = adapter.get_path(orphan_cid)
            if r and r.get("state") in ("PENDING", "PROVISIONING", "PROVISIONED"):
                adapter.cancel_path(orphan_cid)
        except Exception:  # noqa: BLE001
            pass


def test_reconcile_coherent_noop(stack, store, ev):
    """Clean ledger + clean world -> reconciliation is a no-op (verdict
    coherent). This is the orchestrator-restart-with-coherent-state case."""
    # Ensure nothing live is left from earlier tests.
    live_services = store.list_services(state="active") + store.list_services(
        state="degraded"
    )
    live_res = store.list_live_reservations()
    state = adapter_get("/state")
    live_paths = {
        c: r
        for c, r in (state.get("paths") or {}).items()
        if r.get("state") in ("PENDING", "PROVISIONING", "PROVISIONED")
    }
    if live_services or live_res or live_paths:
        pytest.skip(
            f"precondition: ledger/world not clean (services={len(live_services)}, "
            f"reservations={len(live_res)}, adapter_live={list(live_paths)}) — "
            "earlier test left state behind"
        )
    report = Reconciler(store).run()
    assert report["verdict"] == "coherent", report
    assert report["actions"] == []
    assert not report["errors"], report["errors"]
    assert report["onos_netcfg"]["ok"], report["onos_netcfg"]
    write_json(ev("08-reconcile-coherent", "report.json"), report)
