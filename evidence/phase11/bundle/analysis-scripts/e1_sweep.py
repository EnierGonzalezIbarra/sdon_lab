#!/usr/bin/env python3
"""e1_sweep.py — EXP-P10-001 (E1) analysis: QoT feasibility sweep tables,
route-choice under both declared routing policies, feasibility boundary
(TASK-A6-004).

Reads the run dir's raw/qot-sweep/level-*.json (the offline sweep executor's
output; each file: level_db + variant provenance + per-route evaluations
{route, path, mode, q_margin_db, osnr_db, gsnr_db, pre_fec_ber, feasible}
from the REAL pinned worker over the variant artifact) and the run manifest's
algorithm_config (the DECLARED cost function's constants travel WITH the
run — sealed-dir-alone).

Outputs (all deterministic; provenance sidecars):
  derived/route-choice-table.csv      level x route: feasibility, metrics,
                                      declared-cost components, policy choice
  derived/feasibility-boundary.json   per-route q_margin crossing level
                                      (linear interpolation between the
                                      last feasible and first infeasible level)
  derived/qot-blocking-prediction.json per level: predicted choice under
                                      shortest_path vs qot_aware_k + the
                                      BLOCKED_QOT prediction

Policy semantics (declared, PROTOCOL.md §3.2):
  shortest_path — structurally shortest candidate (hop count); tie -> the
    fixture's declared candidate order (via-r2 before via-r3). Route choice
    is QoT-BLIND: it does not consult feasibility.
  qot_aware_k — rank FEASIBLE candidates by the declared cost function
    (common.cost_components: hop_count + w_occ*occupancy + margin_term,
    occupancy=0 at the empty-baseline sweep); lowest cost wins; no feasible
    candidate -> BLOCKED_QOT prediction.

Usage:
  e1_sweep.py RUN_DIR [--derive-to DIR]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from common import (  # noqa: E402
    DD_BINDINGS,
    cost_components,
    read_json_or_fail,
    read_manifest,
    write_csv,
    write_json,
    write_provenance,
)

# Declared candidate order (topology_model.candidate_paths enumeration,
# verified 2026-12-17: 4 loop-free R1<->R4 paths, two-span first).
CANDIDATE_ORDER = ("via-r2", "via-r3")
HOP_COUNT = {"via-r2": 2, "via-r3": 2}  # both two-span; tie broken by order


def _sweep_files(run_dir: Path) -> list[Path]:
    d = Path(run_dir) / "raw" / "qot-sweep"
    files = sorted(d.glob("level-*.json"))
    if not files:
        raise ValueError(f"{run_dir}: no raw/qot-sweep/level-*.json files")
    return files


def analyze(run_dir: Path) -> dict:
    manifest = read_manifest(run_dir)
    algo = manifest.get("algorithms", {}).get("algorithm_config")
    if not algo:
        raise ValueError(
            f"{run_dir}: manifest lacks algorithms.algorithm_config — the "
            "declared cost function's constants must travel with the run"
        )
    levels = []
    for f in _sweep_files(run_dir):
        doc = read_json_or_fail(f)
        if "error" in doc:
            raise ValueError(str(doc["error"]))
        levels.append(doc)
    levels.sort(key=lambda d: d["level_db"])

    table_rows = []
    boundary = {r: [] for r in CANDIDATE_ORDER}
    predictions = []
    for lev in levels:
        evals = {e["route"]: e for e in lev["evaluations"]}
        # --- per-route rows + boundary sampling ---
        for route in CANDIDATE_ORDER:
            e = evals.get(route)
            if e is None:
                continue
            qm, osnr = e.get("q_margin_db"), e.get("osnr_db")
            cc = cost_components(HOP_COUNT[route], 0.0, qm, osnr, algo)
            table_rows.append(
                {
                    "level_db": lev["level_db"],
                    "route": route,
                    "path": "-".join(e.get("path", [])),
                    "mode": e.get("mode"),
                    "feasible": e.get("feasible"),
                    "q_margin_db": qm,
                    "osnr_db": osnr,
                    "hop_count": cc["hop_count"],
                    "occupancy_fraction": 0.0,
                    "margin_normalized": cc["margin_normalized"],
                    "margin_term": round(cc["margin_term"], 6),
                    "cost": round(cc["cost"], 6),
                    "variant_sha256": lev.get("variant", {}).get("sha256"),
                }
            )
            boundary[route].append((lev["level_db"], qm, e.get("feasible")))
        # --- policy predictions (declared semantics) ---
        sp_choice = next(
            (r for r in CANDIDATE_ORDER if r in evals), None
        )  # shortest: min hops, tie -> fixture order
        feasible_ranked = sorted(
            (
                (
                    cost_components(
                        HOP_COUNT[r],
                        0.0,
                        evals[r].get("q_margin_db"),
                        evals[r].get("osnr_db"),
                        algo,
                    )["cost"],
                    r,
                )
                for r in CANDIDATE_ORDER
                if r in evals and evals[r].get("feasible")
            ),
            key=lambda t: (t[0], CANDIDATE_ORDER.index(t[1])),
        )
        qa_choice = feasible_ranked[0][1] if feasible_ranked else None
        predictions.append(
            {
                "level_db": lev["level_db"],
                "shortest_path_choice": sp_choice,
                "shortest_path_is_feasible": bool(
                    sp_choice and evals[sp_choice].get("feasible")
                ),
                "qot_aware_k_choice": qa_choice,
                "qot_aware_k_blocked_qot": qa_choice is None,
                "divergence": sp_choice != qa_choice,
            }
        )

    # feasibility boundary: q_margin crossing of 0 per route (linear interp)
    boundary_out = {}
    for route, pts in boundary.items():
        crossing = None
        for (l0, q0, f0), (l1, q1, f1) in zip(pts, pts[1:]):
            if f0 and not f1 and q0 is not None and q1 is not None and q0 != q1:
                crossing = l0 + (0.0 - q0) * (l1 - l0) / (q1 - q0)
                break
        boundary_out[route] = {
            "samples": [
                {"level_db": l, "q_margin_db": q, "feasible": f} for l, q, f in pts
            ],
            "crossing_level_db": crossing,
            "binding": DD_BINDINGS["q_margin_db"],
            "method": "linear interpolation between last feasible and first "
            "infeasible level (declared)",
        }
    return {
        "schema": "campaign-e1-sweep-v1",
        "table_rows": table_rows,
        "feasibility_boundary": boundary_out,
        "predictions": predictions,
        "cost_function_source": "run manifest algorithms.algorithm_config "
        "(declared constants travel with the run)",
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("run_dir")
    ap.add_argument("--derive-to", default=None)
    args = ap.parse_args(argv)
    run_dir = Path(args.run_dir)
    result = analyze(run_dir)

    out_dir = Path(args.derive_to) if args.derive_to else run_dir / "derived"
    fields = (
        "level_db",
        "route",
        "path",
        "mode",
        "feasible",
        "q_margin_db",
        "osnr_db",
        "hop_count",
        "occupancy_fraction",
        "margin_normalized",
        "margin_term",
        "cost",
        "variant_sha256",
    )
    table = write_csv(
        out_dir / "route-choice-table.csv", list(fields), result["table_rows"]
    )
    boundary = write_json(
        out_dir / "feasibility-boundary.json", result["feasibility_boundary"]
    )
    pred = write_json(out_dir / "qot-blocking-prediction.json", result["predictions"])
    script = Path(__file__).resolve()
    inputs = _sweep_files(run_dir) + [run_dir / "manifest.yaml"]
    for out in (table, boundary, pred):
        write_provenance(out, script, inputs)
    print(
        f"WROTE route-choice-table.csv + feasibility-boundary.json + "
        f"qot-blocking-prediction.json into {out_dir}"
    )
    div = [p for p in result["predictions"] if p["divergence"]]
    print(
        f"POLICY DIVERGENCE at {len(div)}/{len(result['predictions'])} levels: "
        f"{[p['level_db'] for p in div]}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
