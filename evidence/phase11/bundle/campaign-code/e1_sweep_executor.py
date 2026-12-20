#!/usr/bin/env python3
"""e1_sweep_executor.py — offline QoT sweep executor (TASK-A6-004).

Runs INSIDE the pinned gnpy image (`docker compose run gnpy`, bind mounts;
run_campaign.py drives it). For EVERY variant topology under --variants, it
builds the evaluator through the SAME constructor as the live worker
(qot.worker_http.build_evaluator -> QoTEvaluator(eqpt, topology) — identity
chain preserved: same image, same code path, same eqpt file), evaluates each
request template against that variant, and writes one output JSON per
variant:

  --out/qot-sweep/<variant>.json     (default; E1: level-*.json consumed by
                                      analysis/e1_sweep.py)
  --out/mode-evals/<variant>.json    (--mode-set; E2: consumed by
                                      analysis/e2_modes.py)

Output doc: {"variant": {name, sha256, dir}, "level_db": <parsed or null>,
"evaluations": [...]} — one evaluation per (path, mode, loading):
  route (=path_id), path (roadms), mode, loading, direction, feasible,
  osnr_db, gsnr_db, q_margin_db, pre_fec_ber, received_power_dbm,
  rejection_reasons, topology_sha256 (the variant's — the REQUEST's sha is
  rewritten per variant because the worker verifies
  request.topology_sha256 == loaded topology, worker.py:264).

`feasible` is the WORKER's physics verdict (qot_result_schema.json field —
the worker reports it; admission-level policy thresholds are a separate,
later layer — PROTOCOL.md §3.2 declares this). A request that raises
QoTInputError is recorded as {"error": ...} in place (nulls-semantic;
analysis treats missing metrics as None — never fabricated).

Evaluation is SERIAL (worker.py: evaluations on the shared designed network
MUST be serialised — _eval_lock comment). Deterministic: sorted variant
order, fixed field order, no clock values. Stdlib + qot only (no
orchestrator import — the container has neither).

Usage (in-container):
  python /campaign/e1_sweep_executor.py --requests /out/qot-sweep/requests.json \
      --variants /variants --eqpt /lab/models/gnpy/eqpt_config.json \
      --out /out [--mode-set]
"""

from __future__ import annotations

import argparse
import copy
import json
import sys
from pathlib import Path


def parse_level_db(variant_name: str):
    """level-<db> dir names carry the impairment level; other variants
    (baseline, sensitivity-*) -> None (nulls-semantic)."""
    if variant_name.startswith("level-"):
        try:
            return float(variant_name[len("level-") :])
        except ValueError:
            return None
    return None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--requests", required=True)
    ap.add_argument("--variants", required=True)
    ap.add_argument("--eqpt", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument(
        "--mode-set",
        action="store_true",
        help="write to <out>/mode-evals/ instead of <out>/qot-sweep/ (E2)",
    )
    args = ap.parse_args(argv)

    from qot.worker_http import build_evaluator  # same constructor as live

    templates = json.loads(Path(args.requests).read_text())
    variants_root = Path(args.variants)
    out_dir = Path(args.out) / ("mode-evals" if args.mode_set else "qot-sweep")
    out_dir.mkdir(parents=True, exist_ok=True)

    variant_dirs = sorted(
        d for d in variants_root.iterdir() if (d / "network.json").is_file()
    )
    if not variant_dirs:
        print(
            f"FATAL: no variant dirs with network.json under {variants_root}",
            file=sys.stderr,
        )
        return 2

    for vdir in variant_dirs:
        name = vdir.name
        print(f"== variant {name} ==", flush=True)
        ev = build_evaluator(args.eqpt, vdir / "network.json")
        evaluations = []
        for group in templates["path_groups"]:
            for entry in group["requests"]:
                req = copy.deepcopy(entry["request"])
                req["topology_sha256"] = ev.topology_sha256
                try:
                    r = ev.evaluate(req)
                except Exception as e:  # noqa: BLE001 — recorded, never hidden
                    evaluations.append(
                        {
                            "route": entry["path_id"],
                            "path": entry["roadms"],
                            "mode": entry["mode"],
                            "loading": entry["loading"],
                            "direction": entry["direction"],
                            "error": f"{type(e).__name__}: {e}",
                        }
                    )
                    print(
                        f"  ERROR {entry['path_id']}/{entry['mode']}/"
                        f"{entry['loading']}: {e}",
                        flush=True,
                    )
                    continue
                evaluations.append(
                    {
                        "route": entry["path_id"],
                        "path": entry["roadms"],
                        "mode": entry["mode"],
                        "loading": entry["loading"],
                        "direction": entry["direction"],
                        "feasible": r.feasible,
                        "osnr_db": r.osnr_db,
                        "gsnr_db": r.gsnr_db,
                        "q_margin_db": r.q_margin_db,
                        "pre_fec_ber": r.pre_fec_ber,
                        "received_power_dbm": r.received_power_dbm,
                        "rejection_reasons": r.rejection_reasons,
                        "topology_sha256": ev.topology_sha256,
                    }
                )
        doc = {
            "variant": {"name": name, "sha256": ev.topology_sha256, "dir": str(vdir)},
            "level_db": parse_level_db(name),
            "evaluations": evaluations,
        }
        out_path = out_dir / f"{name}.json"
        out_path.write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n")
        print(f"  wrote {out_path} ({len(evaluations)} evaluations)", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
