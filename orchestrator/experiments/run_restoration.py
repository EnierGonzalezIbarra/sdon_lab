#!/usr/bin/env python3
"""Phase 8b restoration experiment driver (TASK-A5-002 / G8).

Runs the plan's restoration sequence against a LIVE ACTIVE service on the
phase8b stack (phase8b_stack.sh up = adapter with the diamond-hosts-mn.py
artifact + A6's probe module). Cases:

  baseline            submit the reference service through the FULL Phase 7
                      admission pipeline (QoT-gated, reserved, ACTIVE) and
                      capture the probe baseline.
  run                 happy restoration: start the probe window -> inject the
                      type-1 span cut (A6's proven REST sequence) -> detect
                      (T-R4-monitor ch1 polling) -> restore via the R3
                      alternate -> confirm the probe recovery edge -> switch
                      (RESTORED) -> release failed-path reservations ->
                      fault clear + no-preemption check. Writes the A6
                      measurement record + validates it.
  run-restore-failed  RESTORE_FAILED with clean state: cut the canonical span
                      AND mark the R3 links failed (R3 unavailable), so no
                      candidate remains; assert zero zombie reservations.

Evidence lands under evidence/phase8b/<runstamp>/<case>/ (failed runs are
PRESERVED, never deleted). Nothing here is fabricated: every timestamp is
recorded at the moment it happens; probe numbers come from A6's
probe-icmp-echo-v1 (summarize semantics), never timestamp arithmetic.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))

from orchestrator import config  # noqa: E402
from orchestrator.adapter_client import AdapterClient  # noqa: E402
from orchestrator.admission import AdmissionPipeline, ServiceRequest  # noqa: E402
from orchestrator.restoration import (  # noqa: E402
    FaultContext,
    MonitorDetector,
    RestorationCoordinator,
    interval_ms,
    ts,
)
from orchestrator.store import Store  # noqa: E402

EMU = "http://127.0.0.1:8080"
EVIDENCE_ROOT = REPO_ROOT / "evidence" / "phase8b"

FAULT_ID = "F-P8-001"  # A6's span-cut primitive (L-R2-R4 WSS removal)
FAULT_TYPE = "span_cut"
# A6's proven type-1 cut/reinstall sequence (evidence/phase8/COMMANDS.md):
# remove the WSS cross-connect carrying the span + re-propagate the source.
CUT_REMOVE = f"{EMU}/connect?node=R2&port1=1&port2=2&channels=1&action=remove"
CUT_REINSTALL = f"{EMU}/connect?node=R2&port1=1&port2=2&channels=1"
TURN_ON_SRC = f"{EMU}/turn_on?node=T-R1"

SLOT = 1  # reference lightpath slot (191.35 THz)


# -------------------------------------------------------------------------- #
# helpers                                                                      #
# -------------------------------------------------------------------------- #


def emu_get(url: str):
    with urllib.request.urlopen(url, timeout=10) as resp:
        body = resp.read().decode()
    try:
        return json.loads(body)
    except json.JSONDecodeError:
        return body


def dump(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, default=str) + "\n")


def store() -> Store:
    return Store(config.DEFAULT_DB_PATH)


def service_row(rid: str) -> dict:
    svc = store().get_service(rid)
    if svc is None:
        raise SystemExit(f"no service row for {rid} — run 'baseline' first")
    return svc


def runstamp() -> str:
    return time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())


def monitor_snapshot() -> dict:
    return emu_get(f"{EMU}/monitor?monitor=T-R4-monitor")


def submit_service(rid: str) -> dict:
    """The service under test: FULL Phase 7 admission pipeline (QoT-gated,
    reserved, ACTIVE) — required before the fault lands."""
    pipeline = AdmissionPipeline(store())
    req = ServiceRequest(
        source="T-R1",
        destination="T-R4",
        mode=None,  # first-feasible (declared MODE_ORDER)
        slot=SLOT,  # reference lightpath slot (spectrum continuity for restore)
        request_id=rid,
        correlation_id=rid,
    )
    result = pipeline.run(req)
    return {
        "request_id": result.request_id,
        "run_id": result.run_id,
        "final_state": result.final_state,
        "reason": result.reason,
        "selected": (
            {
                "roadms": result.selected.path.roadms,
                "links": result.selected.path.links,
                "slot": result.selected.slot,
                "center_frequency_hz": result.selected.center_frequency_hz,
                "mode": result.selected.mode,
            }
            if result.selected
            else None
        ),
    }


def start_probe(count: int, interval_s: float, timeout_s: float, loss_threshold: int):
    """Fire the adapter probe window in a background thread. Returns
    (thread, result_box).

    PARAMETER NOTE (declared in the record's probe.params): interval/timeout
    are finer than A6's template defaults (0.5/1.0) because automated
    restoration recovers in ~1-2 s and a failed ping consumes its full -W
    timeout per probe — at 1.0 s timeout a sub-2 s outage can produce fewer
    losses than the loss_threshold=3 qualification floor, and the recovery
    edge would be unresolvable. Definition (probe-icmp-echo-v1) and the
    >=3-consecutive-losses qualification are A6's, unchanged."""
    adapter = AdapterClient()
    box: dict = {}

    def run():
        try:
            box["result"] = adapter.probe(
                count=count,
                interval_s=interval_s,
                timeout_s=timeout_s,
                loss_threshold=loss_threshold,
                src_host="H-R1",
                dst_ip="10.0.0.4",
            )
        except Exception as e:  # noqa: BLE001
            box["error"] = str(e)

    th = threading.Thread(target=run, daemon=True, name="probe-window")
    th.start()
    return th, box


def validate_measurement(record_path: Path) -> tuple[bool, str]:
    cmd = [
        sys.executable,
        str(REPO_ROOT / "observability" / "validate_schemas.py"),
        "--file",
        str(record_path),
        "--schema",
        str(REPO_ROOT / "observability" / "measurement_schema.json"),
    ]
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    # --file mode prints only errors (silent on success) — RC is the verdict.
    out = (
        f"rc={p.returncode} "
        + ("VALID" if p.returncode == 0 else "INVALID")
        + "\n"
        + (p.stdout + p.stderr).strip()
    )
    return p.returncode == 0, out


def build_record(
    fault: FaultContext,
    res,
    probe_result: dict,
    svc: dict,
    notes: str,
    criteria: list,
) -> dict:
    """Assemble the A6 measurement-schema record. A5 fills t_fault_detected..
    t_service_restored + correlation.request_id/run_id + derived; the probe
    block is A6's probe-icmp-echo-v1 result verbatim; t_fault_injected was
    recorded by the injector (A6 convention: dual ts at command completion)."""
    t = res.timestamps
    m = (probe_result or {}).get("measurements") or {}
    restored_route = (res.candidate or {}).get("roadms")
    return {
        "protocol_version": "1.0",
        "fault_id": fault.fault_id,
        "fault_type": fault.fault_type,
        "service": {
            "source": svc["source"],
            "destination": svc["destination"],
            "channel": svc["slot"],
            "route": restored_route or ["R1", "R2", "R4"],
            "note": (
                f"Original route R1,R2,R4 (canonical); restored route "
                f"{restored_route} ({(res.candidate or {}).get('variant', '-')}). "
                f"mode={svc['mode']} slot={svc['slot']}."
            ),
        },
        "correlation": {
            "correlation_id": fault.correlation_id,
            "request_id": fault.request_id,
            "run_id": fault.run_id,
        },
        "timestamps": t,
        "derived": {
            "detection_time_ms": interval_ms(
                t["t_fault_injected"], t["t_fault_detected"]
            ),
            "computation_time_ms": interval_ms(
                t["t_recompute_started"], t["t_recompute_finished"]
            ),
            "restoration_provisioning_time_ms": interval_ms(
                t["t_provision_started"], t["t_service_restored"]
            ),
            "total_restoration_time_ms": interval_ms(
                t["t_fault_injected"], t["t_service_restored"]
            ),
            "service_interruption_duration_ms": m.get("interruption_duration_ms"),
        },
        "probe": {
            "definition": (probe_result or {}).get("definition", "probe-icmp-echo-v1"),
            "ran": bool(probe_result),
            "params": (probe_result or {}).get("params"),
            "measurements": m,
            "per_probe": (probe_result or {}).get("per_probe"),
        },
        "observation": {
            "restore_failed": res.outcome != "restored",
            "observed_by": "monitor poll (T-R4-monitor ch1 absent); optical_gone=True",
            "t_fault_observed": t["t_fault_detected"],
            "criteria_results": criteria,
        },
        "notes": notes,
    }


def criteria_for(res, probe_result: dict) -> list:
    m = (probe_result or {}).get("measurements") or {}
    return [
        {
            "id": "R-1",
            "pass": bool(m.get("service_up_at_start")),
            "detail": f"probe service_up_at_start={m.get('service_up_at_start')}",
        },
        {
            "id": "R-2",
            "pass": res.outcome == "restored",
            "detail": f"restoration outcome={res.outcome}: {res.reason}",
        },
        {
            "id": "R-3",
            "pass": m.get("recovery_mono_ns") is not None,
            "detail": (
                f"probe recovery edge: first_loss={m.get('first_loss_utc')} "
                f"recovery={m.get('recovery_utc')} "
                f"interruption={m.get('interruption_duration_ms')} ms "
                f"(lost_probes={m.get('lost_probes')}/{m.get('total_probes')})"
            ),
        },
    ]


# -------------------------------------------------------------------------- #
# cases                                                                        #
# -------------------------------------------------------------------------- #


def cmd_baseline(args) -> int:
    ev = EVIDENCE_ROOT / args.runstamp / "baseline"
    result = submit_service(args.request_id)
    dump(ev / "submit.json", result)
    if result["final_state"] != "ACTIVE":
        print(
            f"BASELINE FAIL: final_state={result['final_state']} reason={result['reason']}"
        )
        return 1
    # Probe baseline: the service must be UP before the fault lands.
    probe = AdapterClient().probe(count=10, interval_s=0.5)
    dump(ev / "probe-baseline.json", probe)
    m = probe["measurements"]
    ok = m.get("service_up_at_start") and m.get("lost_probes") in (0, None)
    print(
        f"BASELINE {'PASS' if ok else 'FAIL'}: service ACTIVE "
        f"(cid={result['request_id']}, route={result['selected']['roadms']}, "
        f"slot={result['selected']['slot']}, mode={result['selected']['mode']}); "
        f"probe up_at_start={m.get('service_up_at_start')} "
        f"lost={m.get('lost_probes')}/{m.get('total_probes')}"
    )
    return 0 if ok else 1


def cmd_run(args) -> int:
    rs = args.runstamp
    ev = EVIDENCE_ROOT / rs / "run"
    adapter = AdapterClient()
    svc = service_row(args.request_id)
    rid = args.request_id
    old_cid = svc.get("correlation_id")
    print(f"RUN: service {rid} cid={old_cid} slot={svc['slot']} mode={svc['mode']}")

    # -- evidence: before.
    dump(ev / "adapter-state-before.json", adapter.state())
    dump(ev / "monitor-before.json", monitor_snapshot())

    # -- 0. warmup probe (ARP settle + service-up check before the window).
    warm = adapter.probe(count=5, interval_s=0.3)
    dump(ev / "probe-warmup.json", warm)
    if not warm["measurements"].get("service_up_at_start"):
        print("RUN FAIL: warmup probe: service not up before the window")
        return 1

    # -- 1. detector runs BEFORE injection (baseline: service up) so the
    #         detection latency is measured, not assumed.
    detector = MonitorDetector(poll_s=0.5, confirm=2, timeout_s=45.0)
    det_box: dict = {}

    def det_run():
        det_box["ts"] = detector.wait_for_loss()

    det_th = threading.Thread(target=det_run, daemon=True, name="detector")
    det_th.start()

    # -- 2. probe window spans the whole fault -> recovery window.
    #         Params: 0.1 s interval/timeout (A6 template: 0.5/1.0) so the
    #         sub-second automated-restoration outage resolves into >=
    #         loss_threshold consecutive losses — a failed ping consumes its
    #         full -W timeout per probe, and the declared detector's own
    #         debounce (2 x 0.5 s) puts a structural floor of ~0.6 s on any
    #         outage, i.e. >= ~6 probes at 0.1 s. A6's loss_threshold=3
    #         qualification and the probe definition are unchanged; the
    #         params are declared in probe.params.
    th, box = start_probe(
        args.probe_count, args.probe_interval, args.probe_timeout, args.probe_threshold
    )
    time.sleep(2.0)  # detector baseline + a few probe samples inside window

    # -- 3. inject the type-1 span cut (A6's proven sequence).
    emu_get(CUT_REMOVE)
    emu_get(TURN_ON_SRC)
    injected = ts()
    dump(
        ev / "fault-inject.json",
        {"injected": injected, "sequence": [CUT_REMOVE, TURN_ON_SRC]},
    )
    dump(ev / "monitor-during-fault.json", monitor_snapshot())
    print(f"RUN: fault injected at {injected['utc']}")

    # -- 4. detect (A6 recommendation: T-R4-monitor ch1 polling).
    det_th.join(timeout=50)
    detected = det_box.get("ts")
    if detected is None:
        print("RUN FAIL: fault not detected within 50s")
        th.join(timeout=5)
        return 1
    print(f"RUN: fault detected at {detected['utc']}")

    # -- 4-8. restoration sequence.
    fault = FaultContext(
        fault_id=FAULT_ID,
        fault_type=FAULT_TYPE,
        failed_resource="L-R2-R4",
        correlation_id=f"p8-{FAULT_ID}-{rs}",
        request_id=rid,
        run_id=_latest_run_id(rid),
        injected=injected,
        detected=detected,
    )
    coord = RestorationCoordinator(store(), adapter, _qot(), _topo())
    res = coord.restore(fault)
    dump(ev / "restore-result.json", res.__dict__)
    dump(ev / "adapter-state-during.json", adapter.state())
    print(f"RUN: restore outcome={res.outcome}: {res.reason}")

    # -- 9. probe window result -> recovery edge.
    th.join(timeout=args.probe_count * args.probe_interval + 60)
    if "error" in box:
        print(f"RUN FAIL: probe window error: {box['error']}")
        return 1
    probe_result = box["result"]
    dump(ev / "probe-window.json", probe_result)

    # -- 10. switch: RESTORED only with probe recovery; release failed-path
    #         reservations AFTER the alternate is ACTIVE.
    res = coord.confirm_restore(fault, res, probe_result["measurements"])
    dump(ev / "confirm-result.json", res.__dict__)

    # -- 11. fault clear + NO-PREEMPTION reversion policy (declared): the
    #         service STAYS on the restored alternate path.
    cleared = None
    if res.outcome == "restored":
        cleared = _clear_fault(ev)
        fault.cleared = cleared
        res.timestamps["t_fault_cleared"] = cleared
        # Fault cleared on the wire -> the ledger mark follows (the resource
        # is no longer failed; no-preemption means the service still does NOT
        # re-route onto it).
        store().clear_resource_failed("L-R2-R4")
    dump(ev / "adapter-state-after.json", adapter.state())
    dump(ev / "monitor-after.json", monitor_snapshot())

    # -- measurement record + validation.
    criteria = criteria_for(res, probe_result)
    record = build_record(
        fault,
        res,
        probe_result,
        svc,
        notes=(
            "Restoration run (restoration_enabled=true). Fault = A6 F-P8-001 "
            "primitive (WSS cross-connect removal at R2, L-R2-R4) on a LIVE "
            "ACTIVE service provisioned through the full Phase 7 pipeline. "
            "t_fault_injected/t_fault_cleared recorded by the injector "
            "(A6 convention). Detection: T-R4-monitor ch1 polling (emulator "
            "REST /monitor, 2x0.5s debounce). Restoration route: via-r3 "
            "alternate. Probe: A6 probe-icmp-echo-v1 with finer cadence "
            "(0.1s interval/timeout vs A6's 0.5/1.0 template) so the "
            "sub-second automated restoration outage resolves above the "
            ">=3-consecutive-losses qualification floor (params recorded "
            "in probe.params). "
            "No-preemption reversion policy declared: fault cleared, service "
            "stays on the alternate path."
        ),
        criteria=criteria,
    )
    rec_path = ev / "measurement.json"
    dump(rec_path, record)
    ok_validate, vout = validate_measurement(rec_path)
    (ev / "validator-output.txt").write_text(vout + "\n")
    print(f"RUN: validator {'PASS' if ok_validate else 'FAIL'}")
    if not ok_validate:
        print(vout)

    passed = res.outcome == "restored" and ok_validate
    # No-preemption assertions.
    np_ok, np_detail = _no_preemption_checks(ev, adapter, rid)
    print(f"RUN: no-preemption {'PASS' if np_ok else 'FAIL'}: {np_detail}")
    dump(ev / "no-preemption.json", {"pass": np_ok, "detail": np_detail})

    # -- full event streams (brief step 12): orchestrator ledger events for
    #    the service + the adapter audit trail.
    dump(ev / "orchestrator-events.json", store().list_events(request_id=rid))
    dump(ev / "adapter-events.json", adapter.events(limit=500))

    print(
        f"RUN {'PASS' if passed and np_ok else 'FAIL'}: outcome={res.outcome} "
        f"detection={record['derived']['detection_time_ms']} ms "
        f"interruption={record['derived']['service_interruption_duration_ms']} ms "
        f"total={record['derived']['total_restoration_time_ms']} ms"
    )
    return 0 if (passed and np_ok) else 1


def _clear_fault(ev: Path):
    """Fault clear: reinstall the cut WSS cross-connect (A6's proven
    sequence) + re-propagate. Returns the dual ts (A6 convention)."""
    emu_get(CUT_REINSTALL)
    emu_get(TURN_ON_SRC)
    cleared = ts()
    dump(
        ev / "fault-clear.json",
        {"cleared": cleared, "sequence": [CUT_REINSTALL, TURN_ON_SRC]},
    )
    dump(ev / "monitor-after-clear.json", monitor_snapshot())
    return cleared


def _no_preemption_checks(
    ev: Path, adapter: AdapterClient, rid: str
) -> tuple[bool, str]:
    """After fault clear: the service must STAY on the restored alternate
    path — no re-provisioning, same cid, service RESTORED/active."""
    svc = store().get_service(rid)
    req = store().get_request(rid)
    paths = adapter.state().get("paths") or {}
    cur_cid = (svc or {}).get("correlation_id")
    rec = paths.get(cur_cid) if cur_cid else None
    route_variant = (rec or {}).get("route_variant", "")
    ok = (
        svc is not None
        and svc["state"] == "active"
        and req is not None
        and req["state"] == "RESTORED"
        and rec is not None
        and rec["state"] == "PROVISIONED"
        and route_variant == "via-r3"
    )
    detail = (
        f"service={svc and svc['state']} request={req and req['state']} "
        f"adapter cid={cur_cid} state={rec and rec['state']} variant={route_variant!r}"
    )
    return ok, detail


def _latest_run_id(rid: str) -> str:
    events = store().list_events(request_id=rid)
    if events:
        return events[0]["run_id"]
    req = store().get_request(rid)
    return (req or {}).get("run_id", "unknown")


def cmd_run_restore_failed(args) -> int:
    rs = args.runstamp
    ev = EVIDENCE_ROOT / rs / "restore-failed"
    adapter = AdapterClient()
    st = store()
    svc = service_row(args.request_id)
    rid = args.request_id

    # Model the compound fault: canonical span cut (F-P8-001 primitive) +
    # R3 unavailable (A6 type-3 style: mark BOTH R3 links failed so no
    # candidate path remains). The R3 links are marked in the store; the
    # canonical cut is injected on the wire.
    st.mark_resource_failed(
        "L-R1-R3", "F-P8-003-R3-UNAVAILABLE", "R3 node unavailable (compound demo)"
    )
    st.mark_resource_failed(
        "L-R3-R4", "F-P8-003-R3-UNAVAILABLE", "R3 node unavailable (compound demo)"
    )

    dump(ev / "adapter-state-before.json", adapter.state())
    emu_get(CUT_REMOVE)
    emu_get(TURN_ON_SRC)
    injected = ts()
    dump(
        ev / "fault-inject.json",
        {"injected": injected, "sequence": [CUT_REMOVE, TURN_ON_SRC]},
    )
    dump(ev / "monitor-during-fault.json", monitor_snapshot())

    detector = MonitorDetector(poll_s=0.5, confirm=2, timeout_s=30.0)
    detected = detector.wait_for_loss()
    if detected is None:
        print("RESTORE-FAILED FAIL: fault not detected within 30s")
        return 1

    # Compound fault: the wire cut is F-P8-001's primitive, but the SCENARIO
    # (span cut + alternate path unavailable) is A6's F-P8-003 fault id
    # (node_unavailable) so the two cases' correlation_ids stay distinct.
    rf_fault_id = "F-P8-003"
    fault = FaultContext(
        fault_id=rf_fault_id,
        fault_type="node_unavailable",
        failed_resource="L-R2-R4",
        correlation_id=f"p8-{rf_fault_id}-{rs}",
        request_id=rid,
        run_id=_latest_run_id(rid),
        injected=injected,
        detected=detected,
    )
    coord = RestorationCoordinator(st, adapter, _qot(), _topo())
    res = coord.restore(fault)
    dump(ev / "restore-result.json", res.__dict__)
    dump(ev / "adapter-state-after.json", adapter.state())

    # CLEAN STATE assertions: no zombie reservations, service released,
    # adapter path terminal, measurement record has t_service_restored=null.
    live = st.list_live_reservations()
    svc_after = st.get_service(rid)
    clean = (
        res.outcome == "restore_failed"
        and not live
        and svc_after is not None
        and svc_after["state"] == "released"
    )
    probe = adapter.probe(count=8, interval_s=0.5)  # service is genuinely down
    dump(ev / "probe-after.json", probe)
    record = build_record(
        fault,
        res,
        None,  # no probe window ran for this case (service never restored)
        svc,
        notes=(
            "RESTORE_FAILED demo (compound fault, recorded under F-P8-003 "
            "node_unavailable): canonical span L-R2-R4 cut "
            "(F-P8-001 primitive) AND R3 unavailable (L-R1-R3 + L-R3-R4 marked "
            "failed) — no candidate path remains. t_service_restored=null and "
            "restore_failed=true per schema (no fabrication). Clean state: "
            "zero live reservations, service released, adapter path cancelled."
        ),
        criteria=[
            {
                "id": "RF-1",
                "pass": res.outcome == "restore_failed",
                "detail": f"outcome={res.outcome}: {res.reason}",
            },
            {
                "id": "RF-2",
                "pass": not live,
                "detail": f"live reservations after failure: {live}",
            },
            {
                "id": "RF-3",
                "pass": clean,
                "detail": f"service state={svc_after and svc_after['state']}",
            },
        ],
    )
    # t_service_restored must stay null for the failed case.
    record["timestamps"]["t_service_restored"] = None
    record["probe"] = {
        "definition": "probe-icmp-echo-v1",
        "ran": False,
        "params": None,
        "measurements": None,
        "per_probe": None,
    }
    rec_path = ev / "measurement.json"
    dump(rec_path, record)
    ok_validate, vout = validate_measurement(rec_path)
    (ev / "validator-output.txt").write_text(vout + "\n")
    dump(ev / "clean-state.json", {"live_reservations": live, "service": svc_after})
    # Full event streams (brief step 12).
    dump(ev / "orchestrator-events.json", st.list_events(request_id=rid))
    dump(ev / "adapter-events.json", adapter.events(limit=500))

    print(
        f"RESTORE-FAILED {'PASS' if clean and ok_validate else 'FAIL'}: "
        f"outcome={res.outcome} live_reservations={len(live)} "
        f"service={svc_after and svc_after['state']} validator={'PASS' if ok_validate else 'FAIL'}"
    )
    if not ok_validate:
        print(vout)
    return 0 if (clean and ok_validate) else 1


# -------------------------------------------------------------------------- #
# wiring                                                                       #
# -------------------------------------------------------------------------- #


def cmd_reset(args) -> int:
    """Fresh-state guard for a suite run: clear every uncleared failed-resource
    mark (a previous run's marks would silently exclude routes) and REFUSE if
    live reservations exist (never clobber another run's ledger)."""
    st = store()
    cleared = 0
    for r in st.list_failed_resources():
        cleared += st.clear_resource_failed(r["resource_id"], r["fault_id"])
    live = st.list_live_reservations()
    print(
        f"RESET: cleared {cleared} failed-resource mark(s); "
        f"live reservations: {len(live)}"
    )
    if live:
        print("RESET FAIL: live reservations exist — resolve them before a fresh run")
        for r in live:
            print(
                f"  {r['request_id']} {r['link_id']} slot {r['slot_index']} {r['state']}"
            )
        return 1
    return 0


def _qot():
    from orchestrator.qot_client import QoTClient

    return QoTClient()


def _topo():
    from orchestrator.topology_model import get_topology

    return get_topology()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--runstamp", default=None, help="evidence run stamp (default: now UTC)"
    )
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("baseline")
    p.add_argument("--request-id", default="p8b-ref-svc")
    p.set_defaults(fn=cmd_baseline)

    p = sub.add_parser("run")
    p.add_argument("--request-id", default="p8b-ref-svc")
    p.add_argument("--probe-count", type=int, default=400)
    p.add_argument("--probe-interval", type=float, default=0.1)
    p.add_argument("--probe-timeout", type=float, default=0.1)
    p.add_argument("--probe-threshold", type=int, default=3)
    p.set_defaults(fn=cmd_run)

    p = sub.add_parser("run-restore-failed")
    p.add_argument("--request-id", default="p8b-ref-svc")
    p.set_defaults(fn=cmd_run_restore_failed)

    p = sub.add_parser("reset")
    p.set_defaults(fn=cmd_reset)

    args = ap.parse_args(argv)
    if args.runstamp is None:
        args.runstamp = runstamp()
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
