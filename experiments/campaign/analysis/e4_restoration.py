#!/usr/bin/env python3
"""e4_restoration.py — EXP-P10-004 (E4) analysis: restoration timeline +
distribution across the 5 independent physical runs (TASK-A6-004).

Reads the run dir's raw/e4-timeline.json (the runner's ledger-derived
timeline; schema declared below) and emits the cross-run distribution.

raw/e4-timeline.json schema (v1):
  {
    "seed_label": "s1",                  # run-identity label (no RNG)
    "success": true|false|null,          # A5 criteria R-1..R-3 outcome
    "failure_reason": str|null,
    "t_inject_mono_ns": int,             # driver wall+mono at F-P8-001 injection
    "events": [{"state": str, "mono_ns": int, "utc": str, "reason": str}],
    "intervals_ms": {                    # mono_ns-only arithmetic (§2.5)
      "detection": float|null,           # first DEGRADED - t_inject
      "computation": float|null,         # RESTORED-decision leg (RESTORING start - QoT ready)
      "provisioning": float|null,        # RESTORING -> RESTORED
      "total": float|null,               # t_inject -> RESTORED
      "interruption_probe": float|null   # probe-based (0.1 s cadence; ±100 ms quantization declared)
    },
    "path_stretch": 4/3,                 # canonical via-r2 -> via-r3 reference case (§2.3)
    "affected_services": 1               # declared
  }

Outputs (deterministic; provenance sidecars):
  derived/restoration-timeline.csv    one row per run (intervals + success)
  derived/restoration-distribution.json  median/mean/p95 of total + success
  derived/restoration-summary.json    headline (mirrors the manifest's run status)

Usage:
  e4_restoration.py RUN_DIR [RUN_DIR ...] [--derive-to DIR]
"""

from __future__ import annotations

import argparse
import statistics
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from common import (  # noqa: E402
    DD_BINDINGS,
    read_json_or_fail,
    write_csv,
    write_json,
    write_provenance,
)

INTERVAL_FIELDS = (
    "detection",
    "computation",
    "provisioning",
    "total",
    "interruption_probe",
)


def run_row(run_dir: Path) -> dict:
    doc = read_json_or_fail(Path(run_dir) / "raw" / "e4-timeline.json")
    if "error" in doc:
        raise ValueError(str(doc["error"]))
    iv = doc.get("intervals_ms") or {}
    row = {
        "run_dir": Path(run_dir).name,
        "seed_label": doc.get("seed_label"),
        "success": doc.get("success"),
        "failure_reason": doc.get("failure_reason") or "",
        "path_stretch": doc.get("path_stretch"),
        "affected_services": doc.get("affected_services"),
    }
    for k in INTERVAL_FIELDS:
        row[f"{k}_ms"] = iv.get(k)
    return row


def _dist(values: list[float]) -> dict:
    if not values:
        return None
    s = sorted(values)
    n = len(s)
    p95_idx = min(n - 1, int(0.95 * (n - 1) + 0.5))
    return {
        "n": n,
        "median_ms": statistics.median(s),
        "mean_ms": statistics.fmean(s),
        "p95_ms": s[p95_idx],
        "min_ms": s[0],
        "max_ms": s[-1],
    }


def analyze(run_dirs: list[Path]) -> dict:
    rows = [run_row(rd) for rd in run_dirs]
    ok = [r for r in rows if r["success"] is True]
    totals = [r["total_ms"] for r in ok if r["total_ms"] is not None]
    dist = {
        k: _dist([r[f"{k}_ms"] for r in ok if r[f"{k}_ms"] is not None])
        for k in INTERVAL_FIELDS
    }
    return {
        "schema": "campaign-e4-restoration-v1",
        "rows": rows,
        "success_rate": (len(ok) / len(rows)) if rows else None,
        "total_restoration_distribution": dist["total"],
        "interval_distributions": dist,
        "bindings": {
            "intervals": DD_BINDINGS["restoration_intervals"],
            "path_stretch": DD_BINDINGS["path_stretch"],
            "success_criteria": "A5 criteria R-1..R-3 (run pass criteria)",
            "probe_quantization": "0.1 s cadence -> ±100 ms (DD §3.2, A0-ratified)",
        },
        "note": "5 independent physical runs (fresh stack each); no RNG "
        "consumed — seed_label is run identity (manifest random_seed null).",
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("run_dirs", nargs="+")
    ap.add_argument("--derive-to", default=None)
    args = ap.parse_args(argv)
    run_dirs = [Path(d) for d in args.run_dirs]
    result = analyze(run_dirs)

    out_dir = Path(args.derive_to) if args.derive_to else run_dirs[0] / "derived"
    fields = (
        "run_dir",
        "seed_label",
        "success",
        "failure_reason",
        "path_stretch",
        "affected_services",
        "detection_ms",
        "computation_ms",
        "provisioning_ms",
        "total_ms",
        "interruption_probe_ms",
    )
    tl = write_csv(out_dir / "restoration-timeline.csv", list(fields), result["rows"])
    dist = write_json(
        out_dir / "restoration-distribution.json",
        {
            "success_rate": result["success_rate"],
            "total_restoration": result["total_restoration_distribution"],
            "intervals": result["interval_distributions"],
            "bindings": result["bindings"],
        },
    )
    summary = write_json(
        out_dir / "restoration-summary.json",
        {
            "n_runs": len(result["rows"]),
            "success_rate": result["success_rate"],
            "total_ms_median": (result["total_restoration_distribution"] or {}).get(
                "median_ms"
            ),
            "bindings": result["bindings"],
            "note": result["note"],
        },
    )
    script = Path(__file__).resolve()
    inputs = [Path(rd) / "raw" / "e4-timeline.json" for rd in run_dirs]
    for out in (tl, dist, summary):
        write_provenance(out, script, inputs)
    print(
        f"WROTE restoration-timeline.csv + restoration-distribution.json + "
        f"restoration-summary.json into {out_dir}"
    )
    print(f"SUCCESS RATE: {result['success_rate']} over {len(result['rows'])} runs")
    return 0


if __name__ == "__main__":
    sys.exit(main())
