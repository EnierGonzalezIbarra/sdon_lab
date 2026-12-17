#!/usr/bin/env python3
"""e2_modes.py — EXP-P10-002 (E2) analysis: modulation feasibility tables +
spectral efficiency + adaptive-selection cross-check (TASK-A6-004).

Reads the run dir's raw/mode-evals/*.json (the sweep executor's per-mode
evaluations over paths x impairment levels; same evaluation shape as E1) and
optionally raw/live-mode-runs.json (live fixed/adaptive submissions:
selected mode per run).

Outputs (deterministic; provenance sidecars):
  derived/mode-feasibility-table.csv  mode x path x level: feasibility +
                                      QoT metrics + declared bits/slot
  derived/adaptive-check.json         live adaptive selections vs the
                                      first-feasible prediction over the
                                      DECLARED mode order (mismatch = finding)

Declared constants (cited, not invented):
  MODE_ORDER = QPSK-32GBd, QPSK-32GBd-RX, QPSK-32GBd-RX-HS, QAM16-32GBd,
               QAM16-32GBd-RX (orchestrator/config.py MODE_ORDER;
               evidence/phase6/MODES.md — first-feasible admission order).
  bits/slot: QPSK 64 Gb/s, QAM16 128 Gb/s per 50 GHz slot (MODES.md
  arithmetic; 1 slot/service always — resource consumption declared).

Usage:
  e2_modes.py RUN_DIR [--derive-to DIR]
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

MODE_ORDER = (
    "QPSK-32GBd",
    "QPSK-32GBd-RX",
    "QPSK-32GBd-RX-HS",
    "QAM16-32GBd",
    "QAM16-32GBd-RX",
)
BITS_PER_SLOT = {  # MODES.md arithmetic (declared)
    "QPSK-32GBd": 64e9,
    "QPSK-32GBd-RX": 64e9,
    "QPSK-32GBd-RX-HS": 64e9,
    "QAM16-32GBd": 128e9,
    "QAM16-32GBd-RX": 128e9,
}
SLOT_WIDTH_HZ = 50e9


def analyze(run_dir: Path) -> dict:
    d = Path(run_dir) / "raw" / "mode-evals"
    files = sorted(d.glob("*.json"))
    if not files:
        raise ValueError(f"{run_dir}: no raw/mode-evals/*.json files")
    rows = []
    for f in files:
        doc = read_json_or_fail(f)
        if "error" in doc:
            raise ValueError(str(doc["error"]))
        for e in doc.get("evaluations", [doc]):
            mode = e.get("mode")
            if mode not in BITS_PER_SLOT:
                raise ValueError(f"{f}: undeclared mode {mode!r}")
            rows.append(
                {
                    "level_db": e.get("level_db", doc.get("level_db")),
                    "path": e.get("path_id") or "-".join(e.get("path", [])),
                    "mode": mode,
                    "feasible": e.get("feasible"),
                    "q_margin_db": e.get("q_margin_db"),
                    "osnr_db": e.get("osnr_db"),
                    "pre_fec_ber": e.get("pre_fec_ber"),
                    "bits_per_slot": BITS_PER_SLOT[mode],
                    "spectral_efficiency_bps_per_hz": BITS_PER_SLOT[mode]
                    / SLOT_WIDTH_HZ,
                    "slots_per_service": 1,
                }
            )
    rows.sort(
        key=lambda r: (str(r["level_db"]), str(r["path"]), MODE_ORDER.index(r["mode"]))
    )

    # adaptive cross-check: live runs selected a mode; predicted = first
    # feasible in MODE_ORDER at the run's (path, level) cell
    live = read_json_or_fail(Path(run_dir) / "raw" / "live-mode-runs.json")
    adaptive_check = {"runs": [], "findings": []}
    if "error" not in live:
        feasible_by_cell = {}
        for r in rows:
            if r["feasible"]:
                key = (r["path"], r["level_db"])
                cur = feasible_by_cell.get(key)
                if cur is None or MODE_ORDER.index(r["mode"]) < MODE_ORDER.index(cur):
                    feasible_by_cell[key] = r["mode"]
        for run in live.get("runs", []):
            key = (run.get("path"), run.get("level_db"))
            predicted = feasible_by_cell.get(key)
            # CandidateEntry.mode may carry the "<trx_type>/<trx_mode>" form
            # (config.transceiver_mode) — normalize to the bare MODE_ORDER
            # name for the first-feasible comparison (nulls-semantic)
            selected = (run.get("selected_mode") or "").partition("/")[-1] or None
            adaptive = run.get("adaptive", False)
            ok = (not adaptive) or selected == predicted
            adaptive_check["runs"].append(
                {
                    "request_id": run.get("request_id"),
                    "adaptive": adaptive,
                    "path": run.get("path"),
                    "level_db": run.get("level_db"),
                    "predicted_first_feasible": predicted,
                    "selected_mode": selected,
                    "match": ok,
                }
            )
            if not ok:
                adaptive_check["findings"].append(
                    {
                        "request_id": run.get("request_id"),
                        "predicted": predicted,
                        "selected": selected,
                        "note": "adaptive selection != first-feasible in "
                        "MODE_ORDER (finding; recorded, run not relabeled)",
                    }
                )
    return {
        "schema": "campaign-e2-modes-v1",
        "table_rows": rows,
        "adaptive_check": adaptive_check,
        "bindings": {
            "feasibility": DD_BINDINGS["q_margin_db"],
            "metrics": [
                DD_BINDINGS["q_margin_db"],
                DD_BINDINGS["osnr_db"],
                DD_BINDINGS["pre_fec_ber"],
            ],
            "spectral_efficiency": "MODES.md declared arithmetic (bits/slot)",
            "mode_order_source": "orchestrator/config.py MODE_ORDER + "
            "evidence/phase6/MODES.md",
        },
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
        "path",
        "mode",
        "feasible",
        "q_margin_db",
        "osnr_db",
        "pre_fec_ber",
        "bits_per_slot",
        "spectral_efficiency_bps_per_hz",
        "slots_per_service",
    )
    table = write_csv(
        out_dir / "mode-feasibility-table.csv", list(fields), result["table_rows"]
    )
    check = write_json(out_dir / "adaptive-check.json", result["adaptive_check"])
    script = Path(__file__).resolve()
    inputs = sorted((Path(run_dir) / "raw" / "mode-evals").glob("*.json")) + [
        Path(run_dir) / "raw" / "live-mode-runs.json"
    ]
    # live-mode-runs.json is OPTIONAL (docstring): provenance records only
    # inputs that exist (absence is recorded by the empty adaptive_check)
    inputs = [p for p in inputs if p.exists()]
    write_provenance(table, script, inputs)
    write_provenance(check, script, inputs)
    print(f"WROTE mode-feasibility-table.csv + adaptive-check.json into {out_dir}")
    print(f"ADAPTIVE FINDINGS: {len(result['adaptive_check']['findings'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
