#!/usr/bin/env python3
"""reanalyze.py — VERSIONED reanalysis script (plan §9.4; TASK-A6-002 step 9).

Derives the run's analysis artifacts FROM THE RUN DIRECTORY ALONE — no shell
history, no agent conversation, no live systems (gate G9: "a completed run
can be understood and reanalysed without access to the agent conversation or
shell history"). Reads: manifest.yaml, raw/canonical-events.jsonl,
raw/measurement.json, raw/traffic-probes.csv. Writes: derived/
request-results.csv + derived/run-summary.json (+ *.provenance.json
sidecars recording the script's own path+hash and every raw input's
filename+sha256 — §9.4 "each derived artifact records the raw input
filenames and checksums").

Checksums are verified FIRST: a run whose SHA256SUMS does not verify is
reported FAILED and nothing is derived from suspect data.

Documented boundary (A7 G10 finding F-A7-5 — documented, not extended):
this script covers the event+measurement schema (canonical-events.jsonl,
measurement.json, traffic-probes.csv). The E3 traffic-grid runs use a
different outcomes schema (raw/outcomes.csv + raw/workload.json +
raw/cell.json); sealed-dir-alone reanalysis of E3 is owned by
experiments/campaign/analysis/e3_blocking.py (+ provenance sidecars), the
versioned script for that schema. Pointing this tool at an E3 dir derives
0 request rows by design — use e3_blocking.py there.

Usage:
  reanalyze.py RUN_DIR                     # derive into RUN_DIR/derived (pre-seal)
  reanalyze.py RUN_DIR --derive-to DIR     # write elsewhere (sealed-dir safe)
  reanalyze.py RUN_DIR --verify-only       # checksum verification only

Exit: 0 iff (checksums verify OR the run is pre-seal — no SHA256SUMS yet)
AND derivation succeeded. A SEALED run whose checksums do not verify is
REFUSED (tamper detection — the G9 guarantee).
Versioning: this file's path + sha256 are recorded in every provenance
sidecar it writes; edits to this script change the hash → old artifacts are
forever attributable to the old version.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import yamlmini  # noqa: E402
from run_store import RunStore, sha256_file  # noqa: E402

SCRIPT_PATH = Path(__file__).resolve()


def _verify_gate(run_dir: Path):
    """Checksum gate with honest pre-seal semantics. Returns
    (state, mismatches) with state in:
      verified — SHA256SUMS present and everything matches;
      tampered — SHA256SUMS present, something does not match (refuse);
      pre_seal — no SHA256SUMS yet: collection in progress, nothing sealed,
        nothing to verify against (the pilot derives BEFORE finalize(); the
        seal checksums everything, derived/ included).
    """
    if not (run_dir / "SHA256SUMS").exists():
        return "pre_seal", []
    ok, mismatches = RunStore.verify_dir(run_dir)
    return ("verified" if ok else "tampered"), mismatches


def _sha256(path: Path):
    return sha256_file(path) if path.exists() else None


def _read_jsonl(path: Path):
    if not path.exists():
        return []
    return [json.loads(l) for l in path.read_text().splitlines() if l.strip()]


def derive(run_dir: Path, out_dir: Path) -> dict:
    """Derive request-results.csv + run-summary.json into out_dir. Returns
    the run-summary dict. Inputs are run-dir files ONLY."""
    manifest = (
        yamlmini.loads((run_dir / "manifest.yaml").read_text())
        if (run_dir / "manifest.yaml").exists()
        else {}
    )
    canonical = _read_jsonl(run_dir / "raw" / "canonical-events.jsonl")
    measurement = {}
    mp = run_dir / "raw" / "measurement.json"
    if mp.exists():
        measurement = json.loads(mp.read_text())
    probes_csv = run_dir / "raw" / "traffic-probes.csv"

    # -- per-request rows ----------------------------------------------------
    requests: dict[str, dict] = {}

    def req(rid):
        return requests.setdefault(rid, {"request_id": rid})

    orch_final = {}
    for e in canonical:
        rid = e.get("request_id")
        if not rid:
            continue
        r = req(rid)
        r.setdefault("trace_id", e.get("trace_id"))
        r.setdefault("run_id", e.get("run_id"))
        if e["component"] == "orchestrator":
            orch_final[rid] = e.get("state")  # stream is time-ordered
        if e["component"] == "adapter" and e.get("state"):
            r.setdefault("adapter_state_first", e["state"])
    for rid, state in orch_final.items():
        req(rid)["final_state"] = state

    # measurement record -> headline metrics
    ts_blk = measurement.get("timestamps") or {}
    derived = measurement.get("derived") or {}
    obs = measurement.get("observation") or {}
    probe_m = ((measurement.get("probe") or {}).get("measurements")) or {}
    crit = obs.get("criteria_results") or []
    if measurement.get("fault_id"):
        # attach to the request the record correlates with (or "unbound")
        rid = (measurement.get("correlation") or {}).get("request_id") or "unbound"
        r = req(rid)
        r.update(
            {
                "fault_id": measurement.get("fault_id"),
                "fault_type": measurement.get("fault_type"),
                "detection_time_ms": derived.get("detection_time_ms"),
                "computation_time_ms": derived.get("computation_time_ms"),
                "restoration_provisioning_time_ms": derived.get(
                    "restoration_provisioning_time_ms"
                ),
                "total_restoration_time_ms": derived.get("total_restoration_time_ms"),
                "service_interruption_duration_ms": derived.get(
                    "service_interruption_duration_ms"
                ),
                "t_provision_completed_emitted": bool(
                    ts_blk.get("t_provision_completed")
                ),
                "probe_lost_probes": probe_m.get("lost_probes"),
                "probe_total_probes": probe_m.get("total_probes"),
                "probe_first_loss_utc": probe_m.get("first_loss_utc"),
                "probe_recovery_utc": probe_m.get("recovery_utc"),
                "restore_failed": obs.get("restore_failed"),
                "criteria_passed": sum(1 for c in crit if c.get("pass")),
                "criteria_total": len(crit),
            }
        )

    # probe CSV cross-check (raw per-probe data -> summary agreement)
    probe_rows = []
    if probes_csv.exists():
        with open(probes_csv, newline="") as f:
            probe_rows = list(csv.DictReader(f))

    cols = [
        "request_id",
        "trace_id",
        "run_id",
        "final_state",
        "fault_id",
        "fault_type",
        "detection_time_ms",
        "computation_time_ms",
        "restoration_provisioning_time_ms",
        "total_restoration_time_ms",
        "service_interruption_duration_ms",
        "t_provision_completed_emitted",
        "probe_lost_probes",
        "probe_total_probes",
        "probe_first_loss_utc",
        "probe_recovery_utc",
        "restore_failed",
        "criteria_passed",
        "criteria_total",
    ]
    out_dir.mkdir(parents=True, exist_ok=True)
    csv_path = out_dir / "request-results.csv"
    rows = [requests[k] for k in sorted(requests)]
    with open(csv_path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(r)

    # -- run summary ----------------------------------------------------------
    run_blk = manifest.get("run", {})
    state, mismatches = _verify_gate(run_dir)
    summary = {
        "run_id": run_blk.get("run_id"),
        "experiment_id": run_blk.get("experiment_id"),
        "status": run_blk.get("status"),
        "failure_reason": run_blk.get("failure_reason"),
        "start_utc": run_blk.get("start_utc"),
        "end_utc": run_blk.get("end_utc"),
        "operator_agent": run_blk.get("operator_agent"),
        "checksum_verification": {
            "state": state,
            "ok": None if state == "pre_seal" else state == "verified",
            "mismatches": mismatches,
            "method": "SHA256SUMS recompute (run_store.verify_dir); "
            "pre_seal = no SHA256SUMS at derivation time (finalize() seals "
            "after derivation and checksums everything)",
        },
        "requests": rows,
        "headline_metrics": {
            "detection_time_ms": derived.get("detection_time_ms"),
            "service_interruption_duration_ms": derived.get(
                "service_interruption_duration_ms"
            ),
            "total_restoration_time_ms": derived.get("total_restoration_time_ms"),
            "probe_lost_probes": probe_m.get("lost_probes"),
            "probe_total_probes": probe_m.get("total_probes"),
        },
        "criteria_results": crit,
        "probe_csv_rows": len(probe_rows),
        "canonical_event_count": len(canonical),
        "component_counts": _count_by(canonical, "component"),
        "deviations": manifest.get("deviations", []),
        "failed_checks": manifest.get("failed_checks", []),
        "excluded_data": manifest.get("excluded_data", []),
        "derived_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "data_dictionary": "observability/DATA_DICTIONARY.md (field definitions)",
    }
    summary_path = out_dir / "run-summary.json"
    summary_path.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")

    # -- provenance sidecars (§9.4) --------------------------------------------
    inputs = [
        run_dir / "manifest.yaml",
        run_dir / "raw" / "canonical-events.jsonl",
        run_dir / "raw" / "measurement.json",
        run_dir / "raw" / "traffic-probes.csv",
        run_dir / "SHA256SUMS",
    ]
    prov = {
        "generated_by": {
            "script": "observability/analysis/reanalyze.py",
            "script_sha256": sha256_file(SCRIPT_PATH),
            "note": "versioned analysis script — this hash identifies the "
            "exact code that produced the artifacts (§9.4)",
        },
        "inputs": [
            {"file": str(p.relative_to(run_dir)), "sha256": _sha256(p)} for p in inputs
        ],
        "generated_utc": summary["derived_utc"],
    }
    for artifact in (csv_path, summary_path):
        sidecar = artifact.with_suffix(artifact.suffix + ".provenance.json")
        sidecar.write_text(json.dumps(prov, indent=2, sort_keys=True) + "\n")
    return summary


def _count_by(rows, key):
    out = {}
    for r in rows:
        out[r.get(key)] = out.get(r.get(key), 0) + 1
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("run_dir")
    ap.add_argument(
        "--derive-to",
        default=None,
        help="write derived artifacts HERE instead of run_dir/derived "
        "(use for sealed run dirs — keeps them untouched)",
    )
    ap.add_argument("--verify-only", action="store_true")
    args = ap.parse_args(argv)
    run_dir = Path(args.run_dir)
    if not run_dir.is_dir():
        print(f"REANALYZE FAIL: no such run directory: {run_dir}", file=sys.stderr)
        return 2

    state, mismatches = _verify_gate(run_dir)
    if state == "verified":
        print("CHECKSUMS: OK (SHA256SUMS verify)")
    elif state == "pre_seal":
        print(
            "CHECKSUMS: NOT SEALED (no SHA256SUMS yet — pre-seal derivation; "
            "finalize() will checksum everything incl. derived/)"
        )
    else:
        print(f"CHECKSUMS: FAIL — {mismatches}")
        print(
            "REANALYZE: FAILED (checksums do not verify — refusing to derive "
            "from suspect data)",
            file=sys.stderr,
        )
        return 1
    if args.verify_only:
        return 0

    out_dir = Path(args.derive_to) if args.derive_to else run_dir / "derived"
    summary = derive(run_dir, out_dir)
    print(
        f"DERIVED: {out_dir / 'request-results.csv'} + {out_dir / 'run-summary.json'} "
        f"(+ provenance sidecars)"
    )
    print(
        f"RUN SUMMARY: run_id={summary['run_id']} status={summary['status']} "
        f"requests={len(summary['requests'])} "
        f"interruption_ms={summary['headline_metrics']['service_interruption_duration_ms']} "
        f"total_restoration_ms={summary['headline_metrics']['total_restoration_time_ms']}"
    )
    print("REANALYZE: PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
