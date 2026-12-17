#!/usr/bin/env python3
"""e6_crossmodel.py — EXP-P10-006 (E6) analysis: GNPy vs mnoptical
cross-model residuals + sensitivity deltas (TASK-A6-004).

Reads the run dir's:
  raw/gnpy/evals.json       GNPy-side evaluations (pinned worker 3.0.1,
                            identity-verified): [{scenario, path, direction,
                            mode, spectral_loading, osnr_db, gsnr_db,
                            q_margin_db, pre_fec_ber, topology_sha256}]
  raw/mnoptical/monitors.json  mnoptical-side monitor reads (harness mn net,
                            same canonical fixture via the converters):
                            [{scenario, path, direction, mode,
                            spectral_loading, osnr_db, gosnr_db}]

Matched pairs key = (scenario, path, direction, mode, spectral_loading) —
"matched as far as both tools permit" (plan E6 step 2); unmatched keys are
REPORTED (never silently dropped). Provenance: both sides derive from the
SAME canonical fixture via topology/converters/{to_gnpy,to_mnoptical}.py
(recorded in the run manifest; residuals = model-scope differences, plan E6
step 5 — explained, not hidden).

Outputs (deterministic; provenance sidecars):
  derived/cross-model-residuals.csv   per matched pair: osnr/gsnr residuals
  derived/sensitivity-deltas.json     per scenario: delta vs baseline per model
  derived/unmatched-keys.json         honest recording of unmatched pairs

NO pass criterion on agreement — the question IS the measurement (a large
residual is a result, not a failure). The limitations paragraph is protocol
prose (PROTOCOL.md §9), not script output.

Usage:
  e6_crossmodel.py RUN_DIR [--derive-to DIR]
"""

from __future__ import annotations

import argparse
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

KEY_FIELDS = ("scenario", "path", "direction", "mode", "spectral_loading")


def _key(e: dict) -> tuple:
    return tuple(str(e.get(k)) for k in KEY_FIELDS)


def analyze(run_dir: Path) -> dict:
    gnpy_doc = read_json_or_fail(Path(run_dir) / "raw" / "gnpy" / "evals.json")
    mn_doc = read_json_or_fail(Path(run_dir) / "raw" / "mnoptical" / "monitors.json")
    if "error" in gnpy_doc:
        raise ValueError(str(gnpy_doc["error"]))
    if "error" in mn_doc:
        raise ValueError(str(mn_doc["error"]))
    gnpy = {_key(e): e for e in gnpy_doc.get("evaluations", [])}
    mn = {_key(e): e for e in mn_doc.get("monitors", [])}
    if not gnpy or not mn:
        raise ValueError("empty GNPy or mnoptical side")

    rows, unmatched = [], []
    for k in sorted(set(gnpy) | set(mn)):
        g, m = gnpy.get(k), mn.get(k)
        if g is None or m is None:
            unmatched.append(
                {
                    "key": dict(zip(KEY_FIELDS, k)),
                    "side": "gnpy-only" if g else "mnoptical-only",
                }
            )
            continue
        rows.append(
            {
                **dict(zip(KEY_FIELDS, k)),
                "gnpy_osnr_db": g.get("osnr_db"),
                "mn_osnr_db": m.get("osnr_db"),
                "osnr_residual_db": _diff(g.get("osnr_db"), m.get("osnr_db")),
                "gnpy_gsnr_db": g.get("gsnr_db"),
                "mn_gosnr_db": m.get("gosnr_db"),
                "gsnr_residual_db": _diff(g.get("gsnr_db"), m.get("gosnr_db")),
                "gnpy_topology_sha256": g.get("topology_sha256"),
            }
        )
    # sensitivity deltas vs the baseline scenario, per model
    scenarios = sorted({r["scenario"] for r in rows})
    baseline = "baseline"
    deltas = {}
    for sc in scenarios:
        if sc == baseline or baseline not in scenarios:
            continue
        per_pair = []
        for r in rows:
            if r["scenario"] != baseline:
                continue
            base_rows = [
                x
                for x in rows
                if x["scenario"] == baseline
                and all(x[f] == r[f] for f in KEY_FIELDS if f != "scenario")
            ]
            for b in base_rows:
                cur = next(
                    (
                        x
                        for x in rows
                        if x["scenario"] == sc
                        and all(x[f] == b[f] for f in KEY_FIELDS if f != "scenario")
                    ),
                    None,
                )
                if cur:
                    per_pair.append(
                        {
                            "path": b["path"],
                            "direction": b["direction"],
                            "mode": b["mode"],
                            "spectral_loading": b["spectral_loading"],
                            "osnr_delta_db": _diff(
                                cur.get("gnpy_osnr_db"), b.get("gnpy_osnr_db")
                            ),
                            "gsnr_delta_db": _diff(
                                cur.get("gnpy_gsnr_db"), b.get("gnpy_gsnr_db")
                            ),
                        }
                    )
        deltas[sc] = {
            "deltas_vs_baseline": per_pair,
            "binding": [DD_BINDINGS["osnr_db"], DD_BINDINGS["gsnr_db"]],
        }
    return {
        "schema": "campaign-e6-crossmodel-v1",
        "rows": rows,
        "unmatched": unmatched,
        "sensitivity_deltas": deltas,
        "matched_key": list(KEY_FIELDS),
        "bindings": {
            "osnr": DD_BINDINGS["osnr_db"],
            "gsnr": DD_BINDINGS["gsnr_db"],
            "provenance": "both sides from ONE canonical fixture via "
            "topology/converters (run manifest); residuals = model-scope "
            "differences (plan E6 step 5)",
        },
    }


def _diff(a, b):
    if a is None or b is None:
        return None
    try:
        return round(float(a) - float(b), 6)
    except (TypeError, ValueError):
        return None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("run_dir")
    ap.add_argument("--derive-to", default=None)
    args = ap.parse_args(argv)
    run_dir = Path(args.run_dir)
    result = analyze(run_dir)

    out_dir = Path(args.derive_to) if args.derive_to else run_dir / "derived"
    fields = list(KEY_FIELDS) + (
        "gnpy_osnr_db",
        "mn_osnr_db",
        "osnr_residual_db",
        "gnpy_gsnr_db",
        "mn_gosnr_db",
        "gsnr_residual_db",
        "gnpy_topology_sha256",
    )
    res = write_csv(out_dir / "cross-model-residuals.csv", fields, result["rows"])
    sens = write_json(out_dir / "sensitivity-deltas.json", result["sensitivity_deltas"])
    un = write_json(out_dir / "unmatched-keys.json", result["unmatched"])
    script = Path(__file__).resolve()
    inputs = [
        Path(run_dir) / "raw" / "gnpy" / "evals.json",
        Path(run_dir) / "raw" / "mnoptical" / "monitors.json",
    ]
    for out in (res, sens, un):
        write_provenance(out, script, inputs)
    print(
        f"WROTE cross-model-residuals.csv + sensitivity-deltas.json + "
        f"unmatched-keys.json into {out_dir}"
    )
    print(
        f"MATCHED PAIRS: {len(result['rows'])}; unmatched: {len(result['unmatched'])}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
