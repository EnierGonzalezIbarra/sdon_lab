#!/usr/bin/env python3
"""e3_blocking.py — EXP-P10-003 (E3) analysis: request-results rollup,
blocking breakdown/curves, latency percentiles, slot utilization
(TASK-A6-004).

Reads one or more run dirs; each needs:
  raw/outcomes.csv   one row per request (arrival_index, phase
                     [warmup|measured], scheduled_s, actual_submit_s,
                     terminal_state, reason, route, slot, mode, q_margin_db,
                     osnr_db, hold_s_enforced, active_s, expiry_s, release_s,
                     duration_s [submit->active, accepted only])
  raw/workload.json  the declared workload for the run (seed, offered_load,
                     lambda, warmup/measured counts, generation model)
  raw/cell.json      the cell identity (offered_load_erlangs, routing_policy,
                     spectrum_policy) — pairs runs into curve groups

The blocking counting rule is the FIXED one (workload.classify: one terminal
state = first and only cause; categories mutually exclusive; sum invariant
asserted). Statistics per plan §10.1: each RUN is the independent unit —
run-level proportions get Wilson intervals on the pooled run-level counts
(labeled as pooled), run-level mean/sd across replications; latency
percentiles pooled across measured-window requests (declared interpolation
method). Warmup rows are EXCLUDED from all measured statistics but kept in
the rollup (honest recording).

Deterministic, sealed-dir-alone (A7): no clock values; provenance sidecars.

Usage:
  e3_blocking.py RUN_DIR [RUN_DIR ...] [--derive-to DIR]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))  # experiments/campaign (workload)
from common import (  # noqa: E402
    DD_BINDINGS,
    read_csv,
    read_json_or_fail,
    write_csv,
    write_json,
    write_provenance,
)
import workload  # noqa: E402

ROLLUP_FIELDS = (
    "run_dir",
    "request_id",
    "arrival_index",
    "phase",
    "terminal_state",
    "category",
    "reason",
    "route",
    "slot",
    "mode",
    "q_margin_db",
    "osnr_db",
    "hold_s_enforced",
    "duration_s",
)


def _f(row, key, cast=float):
    v = row.get(key)
    if v in (None, "", "None"):
        return None
    try:
        return cast(v)
    except (TypeError, ValueError):
        return None


def run_summary(run_dir: Path) -> dict:
    """Per-run measured-window statistics (warmup excluded)."""
    outcomes = read_csv(Path(run_dir) / "raw" / "outcomes.csv")
    if not outcomes:
        raise ValueError(f"{run_dir}: raw/outcomes.csv missing or empty")
    wl = read_json_or_fail(Path(run_dir) / "raw" / "workload.json")
    if "error" in wl:
        raise ValueError(f"{run_dir}: {wl['error']}")
    measured = [o for o in outcomes if o.get("phase") == "measured"]
    if not measured:
        raise ValueError(f"{run_dir}: no measured-window rows")
    s = workload.summarize(measured)
    # cross-check the recorded category column against the fixed rule
    for o in measured:
        assert workload.classify(o["terminal_state"]) == o.get("category"), (
            f"{run_dir}: row {o['request_id']} category disagrees with the "
            "fixed counting rule"
        )
    accepted = [o for o in measured if o["terminal_state"] == "ACTIVE"]
    lat = [_f(o, "duration_s") for o in accepted]
    lat = [x for x in lat if x is not None]
    lat_pct = workload.percentiles(lat) if lat else None
    # time-weighted slot utilization on the occupied route's links, from
    # (active_s, expiry_s) intervals over the measured window (declared
    # sampling rule: intervals, not events — equivalent at run end, finer)
    iv = [(_f(o, "active_s"), _f(o, "expiry_s")) for o in accepted]
    iv = [(a, b) for a, b in iv if a is not None and b is not None]
    util = _time_weighted_utilization(iv, wl) if iv else None
    return {
        "run_dir": Path(run_dir).name,
        "seed": wl.get("seed"),
        "offered_erlangs": wl.get("offered_load_erlangs"),
        "lambda_per_s": wl.get("lambda_per_s"),
        "n_measured": len(measured),
        "counts": s["counts"],
        "total_blocking": s["total_blocking"],
        "blocking_probability": s["blocking_probability"],
        "category_probability": s["category_probability"],
        "unknown_finding": s["unknown_finding"],
        "carried_load_erlangs": workload.carried_load_erlangs(
            measured, wl.get("offered_load_erlangs", 0.0)
        ),
        "latency_percentiles_s": lat_pct,
        "utilization": util,
        "n_warmup_excluded": sum(1 for o in outcomes if o.get("phase") == "warmup"),
    }


def _time_weighted_utilization(intervals, wl, slots: int = 8) -> dict:
    """Mean + max of reserved_slots/slots over the covered time range.
    Single-lightpath lab: one service occupies one slot on its route's links;
    utilization = concurrent services / slot_count (declared approximation —
    per-link identical for single-route traffic)."""
    if not intervals:
        return None
    t0 = min(a for a, _ in intervals)
    t1 = max(b for _, b in intervals)
    if t1 <= t0:
        return None
    # piecewise-constant occupancy on the interval boundary grid
    bounds = sorted({t0, t1} | {x for iv in intervals for x in iv if t0 < x < t1})
    area = 0.0
    peak = 0
    for lo, hi in zip(bounds, bounds[1:]):
        mid = (lo + hi) / 2
        occ = sum(1 for a, b in intervals if a <= mid < b)
        area += occ * (hi - lo)
        peak = max(peak, occ)
    return {
        "mean_utilization": (area / (t1 - t0)) / slots,
        "peak_slots": peak,
        "peak_utilization": peak / slots,
        "window_s": t1 - t0,
        "slots": slots,
    }


def analyze(run_dirs: list[Path]) -> dict:
    summaries = [run_summary(rd) for rd in run_dirs]
    # curve groups: (offered_erlangs, routing, spectrum) from raw/cell.json
    groups = {}
    for rd, s in zip(run_dirs, summaries):
        cell = read_json_or_fail(Path(rd) / "raw" / "cell.json")
        if "error" in cell:
            raise ValueError(f"{rd}: {cell['error']}")
        key = (
            cell["offered_load_erlangs"],
            cell.get("routing_policy"),
            cell.get("spectrum_policy"),
        )
        groups.setdefault(key, []).append(s)

    curves = {}
    for (erl, routing, spectrum), rs in sorted(
        groups.items(), key=lambda kv: str(kv[0])
    ):
        probs = [r["blocking_probability"] for r in rs]
        pooled_requests = sum(r["n_measured"] for r in rs)
        pooled_blocked = sum(r["total_blocking"] for r in rs)
        lo, hi = workload.wilson_interval(pooled_blocked, pooled_requests)
        mean = sum(probs) / len(probs)
        sd = (
            (sum((p - mean) ** 2 for p in probs) / (len(probs) - 1)) ** 0.5
            if len(probs) > 1
            else 0.0
        )
        curves[f"A{erl:g}|{routing}|{spectrum}"] = {
            "offered_load_erlangs": erl,
            "routing_policy": routing,
            "spectrum_policy": spectrum,
            "n_runs": len(rs),
            "run_ids": [r["run_dir"] for r in rs],
            "blocking_probability": {
                "run_level_mean": mean,
                "run_level_sd": sd,
                "pooled_requests": pooled_requests,
                "pooled_blocked": pooled_blocked,
                "wilson_pooled": [lo, hi],
                "binding": DD_BINDINGS["blocking_probability"],
                "unit_note": "each RUN is the independent experimental unit "
                "(plan §10.1); Wilson on pooled counts is labeled pooled",
            },
            "carried_load_erlangs_mean": sum(r["carried_load_erlangs"] for r in rs)
            / len(rs),
            "latency_percentiles_pooled_s": _pool_latency(rs),
            "utilization_mean": sum(
                (r["utilization"] or {}).get("mean_utilization", 0.0) for r in rs
            )
            / len(rs),
        }
    return {
        "schema": "campaign-e3-blocking-v1",
        "n_runs": len(summaries),
        "runs": summaries,
        "curves": curves,
        "counting_rule": "fixed rule (workload.py): the pipeline gives each "
        "request exactly ONE terminal state -> category = terminal state; "
        "categories mutually exclusive; sum of category counts = total "
        "blocking (refines DATA_DICTIONARY §2.2; the 'sum can exceed total' "
        "case cannot arise in this lab — declared with the reason)",
    }


def _pool_latency(rs: list[dict]):
    """Percentiles are pooled at the run-summary level only when raw values
    are available; summaries carry per-run percentiles, so pool the run-level
    p50s/p95s/p99s (declared: run-level aggregation, not request-level)."""
    out = {}
    for k in ("p50", "p95", "p99", "mean"):
        vals = [r["latency_percentiles_s"][k] for r in rs if r["latency_percentiles_s"]]
        if vals:
            out[k] = sum(vals) / len(vals)  # run-level mean of the statistic
            out[f"{k}_note"] = "mean over runs of per-run " + k
    return out or None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("run_dirs", nargs="+")
    ap.add_argument("--derive-to", default=None)
    args = ap.parse_args(argv)

    run_dirs = [Path(d) for d in args.run_dirs]
    result = analyze(run_dirs)

    out_dir = Path(args.derive_to) if args.derive_to else run_dirs[0] / "derived"
    # 1. request-results rollup (one row per request, all runs, warmup kept)
    rollup_rows = []
    for rd in run_dirs:
        for o in read_csv(Path(rd) / "raw" / "outcomes.csv"):
            rollup_rows.append(
                {
                    "run_dir": rd.name,
                    "request_id": o.get("request_id"),
                    "arrival_index": o.get("arrival_index"),
                    "phase": o.get("phase"),
                    "terminal_state": o.get("terminal_state"),
                    "category": workload.classify(o.get("terminal_state", "")),
                    "reason": o.get("reason"),
                    "route": o.get("route"),
                    "slot": o.get("slot"),
                    "mode": o.get("mode"),
                    "q_margin_db": o.get("q_margin_db"),
                    "osnr_db": o.get("osnr_db"),
                    "hold_s_enforced": o.get("hold_s_enforced"),
                    "duration_s": o.get("duration_s"),
                }
            )
    rollup = write_csv(
        out_dir / "request-results-rollup.csv", list(ROLLUP_FIELDS), rollup_rows
    )
    # 2. blocking breakdown (one row per run)
    breakdown_fields = (
        "run_dir",
        "seed",
        "offered_erlangs",
        "n_measured",
        "accepted",
        "qot",
        "spectrum",
        "no_route",
        "provisioning_failure",
        "invalid",
        "unknown",
        "total_blocking",
        "blocking_probability",
        "carried_load_erlangs",
        "n_warmup_excluded",
    )
    rows = []
    for s in result["runs"]:
        c = s["counts"]
        rows.append(
            {
                "run_dir": s["run_dir"],
                "seed": s["seed"],
                "offered_erlangs": s["offered_erlangs"],
                "n_measured": s["n_measured"],
                "accepted": c["accepted"],
                "qot": c["qot"],
                "spectrum": c["spectrum"],
                "no_route": c["no_route"],
                "provisioning_failure": c["provisioning_failure"],
                "invalid": c["invalid"],
                "unknown": c["unknown"],
                "total_blocking": s["total_blocking"],
                "blocking_probability": round(s["blocking_probability"], 6),
                "carried_load_erlangs": round(s["carried_load_erlangs"], 4),
                "n_warmup_excluded": s["n_warmup_excluded"],
            }
        )
    breakdown = write_csv(
        out_dir / "blocking-breakdown.csv", list(breakdown_fields), rows
    )
    # 3. blocking curves + 4. latency percentiles
    curves = write_json(out_dir / "blocking-curves.json", result["curves"])
    lat = write_json(
        out_dir / "latency-percentiles.json",
        {
            "binding": DD_BINDINGS["setup_latency"],
            "note": "submit->active per accepted request (§2.4); includes "
            "serialization queueing (lab property, PROTOCOL W4); warmup "
            "excluded; percentiles pooled per run then run-level mean "
            "(declared aggregation)",
            "per_run": {
                s["run_dir"]: s["latency_percentiles_s"] for s in result["runs"]
            },
            "curve_groups": {
                k: v["latency_percentiles_pooled_s"]
                for k, v in result["curves"].items()
            },
        },
    )
    util = write_json(
        out_dir / "utilization.json",
        {
            "note": "time-weighted reserved_slots/slots over each run's "
            "measured window (declared sampling rule: active->expiry "
            "intervals)",
            "per_run": {s["run_dir"]: s["utilization"] for s in result["runs"]},
        },
    )
    inputs = []
    for rd in run_dirs:
        inputs += [
            Path(rd) / "raw" / "outcomes.csv",
            Path(rd) / "raw" / "workload.json",
            Path(rd) / "raw" / "cell.json",
        ]
    script = Path(__file__).resolve()
    for out in (rollup, breakdown, curves, lat, util):
        write_provenance(out, script, inputs)
    print(f"WROTE 5 derived artifacts into {out_dir} (+ provenance sidecars)")
    print(
        f"RUNS: {result['n_runs']}; unknown-category findings: "
        f"{sum(s['unknown_finding'] for s in result['runs'])}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
