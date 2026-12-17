"""Orchestrator CLI — the operator surface (labctl orchestrate passthrough).

Subcommands:
  submit     run the §7.2 admission pipeline for one demand (exit 0 only on ACTIVE)
  release    release an ACTIVE/DEGRADED service (cancel adapter path, free spectrum)
  reconcile  §7.6 restart reconciliation (fresh process over the persistent SQLite)
  status     dump the ledger (requests / services / reservations / events / manifests)
  probe      QoT worker identity + real per-mode evaluation table (evidence helper)
  test       run the one-command Phase 7 suite (non-zero on failure)

All output is JSON on stdout (machine-readable evidence); human logs go to stderr.
DB/events defaults: runtime/orchestrator/ (config.DEFAULT_DB_PATH / EVENTS_FILE).
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

# Allow running as `python3 -m orchestrator.cli` from the repo root AND as a
# bare script (sys.path[0] = orchestrator/ then).
_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from orchestrator import config  # noqa: E402


def _store():
    from orchestrator.store import Store

    return Store(config.DEFAULT_DB_PATH)


def _emit(obj) -> None:
    print(json.dumps(obj, indent=2, default=str))


# --------------------------------------------------------------------------- #
# submit                                                                        #
# --------------------------------------------------------------------------- #


def cmd_submit(args) -> int:
    from orchestrator.admission import AdmissionPipeline, ServiceRequest
    from orchestrator.statemachine import ACTIVE

    policy = json.loads(args.policy_json) if args.policy_json else None
    req = ServiceRequest(
        source=args.source,
        destination=args.destination,
        directionality=args.directionality,
        mode=args.mode,
        slot=args.slot,
        center_frequency_hz=args.freq_hz,
        hold_time_s=args.hold_time,
        k=args.k,
        request_id=args.request_id,
        correlation_id=args.correlation_id,
        policy=policy,
    )
    pipeline = AdmissionPipeline(_store())
    result = pipeline.run(req)
    _emit(
        {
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
            "cleanup_actions": result.cleanup_actions,
            "events": result.events,
        }
    )
    return 0 if result.final_state == ACTIVE else 1


# --------------------------------------------------------------------------- #
# release                                                                       #
# --------------------------------------------------------------------------- #


def cmd_release(args) -> int:
    from orchestrator.adapter_client import AdapterClient
    from orchestrator.statemachine import transition
    from orchestrator.store import Store

    store = _store()
    svc = store.get_service(args.request_id)
    if svc is None:
        _emit({"error": f"no service row for {args.request_id}"})
        return 1
    req = store.get_request(args.request_id)
    cid = svc.get("correlation_id")
    run_id = f"release-{os.urandom(4).hex()}"
    actions: list[dict] = []

    # Cancel the adapter path if the world still holds it.
    adapter = AdapterClient()
    try:
        rec = adapter.get_path(cid) if cid else None
        if rec and rec.get("state") in ("PENDING", "PROVISIONING", "PROVISIONED"):
            code, payload = adapter.cancel_path(cid)
            actions.append(
                {"step": "cancel", "ok": code in (200, 202, 404), "code": code}
            )
        else:
            actions.append(
                {"step": "cancel", "ok": True, "note": "no live adapter path"}
            )
    except Exception as e:  # noqa: BLE001
        actions.append({"step": "cancel", "ok": False, "error": str(e)})

    store.release_reservation(args.request_id)
    store.release_service(args.request_id)
    if req is not None:
        frm = req["state"]
        # RESTORED is releasable (Phase 8b: a restored service holds its
        # alternate-path spectrum until released — no other edge out).
        if frm in ("ACTIVE", "DEGRADED", "RESTORED"):
            transition(
                store, run_id, args.request_id, "RELEASING", "manual release", cid
            )
            transition(store, run_id, args.request_id, "RELEASED", "released", cid)
    _emit({"request_id": args.request_id, "actions": actions})
    return 0


# --------------------------------------------------------------------------- #
# reconcile                                                                     #
# --------------------------------------------------------------------------- #


def cmd_reconcile(args) -> int:
    from orchestrator.reconcile import Reconciler

    report = Reconciler(_store()).run()
    _emit(report)
    return 0 if report.get("verdict") in ("coherent", "reconciled") else 1


# --------------------------------------------------------------------------- #
# status                                                                        #
# --------------------------------------------------------------------------- #


def cmd_status(args) -> int:
    store = _store()
    out = {
        "db_path": store.db_path,
        "requests": store.list_requests(),
        "services": store.list_services(),
        "live_reservations": store.list_live_reservations(),
        "recent_events": store.list_events()[-50:],
        "run_manifests": [
            store.get_run_manifest(r["run_id"])
            for r in store._conn()
            .execute(  # noqa: SLF001 — CLI read-only dump
                "SELECT run_id FROM run_manifests ORDER BY created_utc DESC LIMIT 5"
            )
            .fetchall()
        ],
    }
    _emit(out)
    return 0


# --------------------------------------------------------------------------- #
# probe                                                                         #
# --------------------------------------------------------------------------- #


def cmd_probe(args) -> int:
    from orchestrator.qot_client import QoTClient, candidate_feasible
    from orchestrator.topology_model import get_topology

    topo = get_topology()
    qot = QoTClient()
    ok, why = qot.verify_worker_identity()
    _emit({"worker_identity_ok": ok, "worker_identity": why, "health": qot.health()})
    cand = topo.provisionable_candidates("T-R1", "T-R4", 8)[0]
    rows = []
    for mode_name in config.MODE_ORDER:
        mode = config.transceiver_mode(mode_name)
        try:
            qreq = qot.build_request(
                topo,
                "probe",
                "T-R1",
                "T-R4",
                cand.qot_candidate_path(),
                mode,
                1,
                "bidirectional",
                [],
            )
            res = qot.evaluate(qreq)
            feas, reasons = candidate_feasible(res, mode_name)
            rows.append(
                {
                    "mode": mode_name,
                    "worker_feasible": res.get("feasible"),
                    "policy_ok": feas,
                    "reasons": reasons,
                    "metrics": {
                        k: res.get(k)
                        for k in (
                            "osnr_db",
                            "gsnr_db",
                            "pre_fec_ber",
                            "q_margin_db",
                            "received_power_dbm",
                        )
                    },
                }
            )
        except Exception as e:  # noqa: BLE001 — record real failures, never fabricate
            rows.append({"mode": mode_name, "error": str(e)})
    _emit(rows)
    return 0


# --------------------------------------------------------------------------- #
# test                                                                          #
# --------------------------------------------------------------------------- #


def cmd_test(args) -> int:
    suite = _REPO_ROOT / "orchestrator" / "tests" / "phase7_suite.sh"
    if not suite.exists():
        print(f"suite not found: {suite}", file=sys.stderr)
        return 1
    return subprocess.call(["bash", str(suite), *args])


# --------------------------------------------------------------------------- #


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="orchestrator", description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("submit", help="run the admission pipeline for one demand")
    s.add_argument("--source", default="T-R1")
    s.add_argument("--destination", default="T-R4")
    s.add_argument(
        "--directionality", default="bidirectional", choices=list(config.DIRECTIONS)
    )
    s.add_argument(
        "--mode", default=None, help="specific mode (default: first-feasible)"
    )
    s.add_argument(
        "--slot", type=int, default=None, help="1-based slot (default: first-fit)"
    )
    s.add_argument(
        "--freq-hz",
        type=float,
        default=None,
        help="explicit centre frequency (grid-enforced)",
    )
    s.add_argument("--hold-time", type=int, default=config.DEFAULT_HOLD_TIME_S)
    s.add_argument("--k", type=int, default=config.DEFAULT_K)
    s.add_argument("--request-id", default=None)
    s.add_argument("--correlation-id", default=None)
    s.add_argument(
        "--policy-json",
        default=None,
        help="JSON object merged over the declared admission policy "
        "(recorded in the run manifest)",
    )
    s.set_defaults(fn=cmd_submit)

    r = sub.add_parser("release", help="release an active service")
    r.add_argument("--request-id", required=True)
    r.set_defaults(fn=cmd_release)

    rc = sub.add_parser("reconcile", help="§7.6 restart reconciliation")
    rc.set_defaults(fn=cmd_reconcile)

    st = sub.add_parser("status", help="dump the ledger")
    st.set_defaults(fn=cmd_status)

    pr = sub.add_parser("probe", help="QoT worker identity + real per-mode table")
    pr.set_defaults(fn=cmd_probe)

    t = sub.add_parser("test", help="run the Phase 7 suite (one command)")
    t.set_defaults(fn=cmd_test)

    args = p.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())
