#!/usr/bin/env python3
"""e0_repeatability.py — EXP-P10-000 (E0) analysis: lab-state repeatability
of the fixed baseline demand across seeds (TASK-A6-004).

Reads N run dirs (one per seed; each needs raw/e0-submit.json — the recorded
admission result: final_state, route, mode, slot, QoT metrics, setup
latency). Exact-equality report across seeds on every recorded field: the
system is deterministic given its inputs, so a mismatch is a FINDING (a
lab-state repeatability failure), recorded — never relabeled or dropped.

Deterministic, sealed-dir-alone (A7): no clock values in outputs; provenance
sidecar per DATA_DICTIONARY §3.8.

Usage:
  e0_repeatability.py RUN_DIR [RUN_DIR ...] [--derive-to DIR]
  (default derive target: first RUN_DIR/derived, pre-seal pattern)
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import DD_BINDINGS, read_json_or_fail, write_json, write_provenance  # noqa: E402

# Fields compared for exact equality (route/mode/slot identity + the full
# QoT metric set + setup latency — everything the seed could vary).
COMPARED_FIELDS = (
    "final_state",
    "route",
    "mode",
    "slot",
    "osnr_db",
    "gsnr_db",
    "pre_fec_ber",
    "q_margin_db",
    "received_power_dbm",
    "setup_latency_s",
)


def _submit_payload(run_dir: Path) -> dict:
    return read_json_or_fail(Path(run_dir) / "raw" / "e0-submit.json")


def analyze(run_dirs: list[Path]) -> dict:
    payloads = {}
    for rd in run_dirs:
        p = _submit_payload(rd)
        if "error" in p:
            raise ValueError(f"{rd}: e0-submit.json incomplete: {p['error']}")
        payloads[rd.name] = p
    names = sorted(payloads)
    if len(names) < 2:
        raise ValueError("repeatability needs >= 2 run dirs (seeds)")

    mismatches = []
    per_field = {}
    for field in COMPARED_FIELDS:
        values = {n: payloads[n].get(field) for n in names}
        distinct = sorted({repr(v) for v in values.values()})
        per_field[field] = {
            "binding": DD_BINDINGS.get(field, "run-recorded"),
            "values": values,
            "identical": len(distinct) == 1,
        }
        if len(distinct) > 1:
            mismatches.append(
                {
                    "field": field,
                    "binding": DD_BINDINGS.get(field, "run-recorded"),
                    "distinct_values": {n: values[n] for n in names},
                }
            )
    return {
        "schema": "campaign-e0-repeatability-v1",
        "seeds": names,
        "n_seeds": len(names),
        "compared_fields": list(COMPARED_FIELDS),
        "per_field": per_field,
        "all_identical": not mismatches,
        "mismatches": mismatches,
        "interpretation": "all_identical=true => the lab reproduced a stable "
        "service setup + consistent QoT across seeds (E0 question). A "
        "mismatch is a lab-state repeatability FINDING (recorded, run not "
        "relabeled).",
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("run_dirs", nargs="+")
    ap.add_argument(
        "--derive-to",
        default=None,
        help="output directory (default: first run dir's derived/)",
    )
    args = ap.parse_args(argv)

    run_dirs = [Path(d) for d in args.run_dirs]
    report = analyze(run_dirs)
    out_dir = Path(args.derive_to) if args.derive_to else run_dirs[0] / "derived"
    out = write_json(out_dir / "repeatability-report.json", report)
    inputs = [Path(d) / "raw" / "e0-submit.json" for d in run_dirs]
    write_provenance(out, Path(__file__).resolve(), inputs)
    print(f"WROTE {out}")
    print(
        f"ALL IDENTICAL: {report['all_identical']} "
        f"({report['n_seeds']} seeds, mismatches: {len(report['mismatches'])})"
    )
    return 0 if report["all_identical"] else 1


if __name__ == "__main__":
    sys.exit(main())
