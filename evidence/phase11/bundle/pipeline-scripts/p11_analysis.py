#!/usr/bin/env python3
"""p11_analysis.py — Phase 11 analysis pipeline (TASK-A7-004, plan §11.1).

Reads ONLY the saved evidence bundle (evidence/phase11/bundle/): run dirs,
A6's analysis outputs, console records. NEVER touches live lab state.

Design (house conventions, experiments/campaign/analysis/common.py):
  - deterministic: sorted keys, fixed field order, no clock values in outputs;
  - reuses the existing versioned analysis scripts (bundle/analysis-scripts/,
    A6 TASK-A6-004) via subprocess for E0/E3/E4/E6 — their outputs carry
    their own provenance sidecars (script + input sha256);
  - new consolidations in this script emit provenance sidecars too;
  - matplotlib/numpy are NOT available in this environment (declared
    boundary — no new deps without A0 ruling): figures are code-generated
    SVG (svgplot.py) alongside CSV/JSON data tables. No manual plot edits.

Outputs (under --out, default <bundle>/derived):
  datasets/    outcomes-merged.csv, selection-summary.csv,
               qot-distributions.json, ber-distributions.json,
               latency-distributions.json, fault-timeline.csv,
               utilization-summary.csv, run-inventory.csv, ABSENCES.md
  selection.json   E3 cell selection (earliest valid sealed dir per identity)
  g11-e0/ g11-e3/ g11-e4/ g11-e6/   reused-script outputs (+ sidecars)
  figures/*.svg
  g11-comparison.json / g11-comparison.md   gate G11: bundle-vs-report

Usage:
  p11_analysis.py [--bundle DIR] [--out DIR] [--no-figures]
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import svgplot  # noqa: E402

# ---------------------------------------------------------------- constants

DIR_RE = re.compile(
    r"^p10-e003-s(10\d\d)-"
    r"(a6-qot-aware-k-first-fit|a9-qot-aware-k-first-fit|"
    r"a9-qot-aware-k-least-loaded|a9-shortest-path-first-fit|"
    r"a9-shortest-path-least-loaded)-(\d{8}T\d{6}Z)$"
)

# report headline citations (evidence-phase10/CAMPAIGN-REPORT.md at tag
# campaign1-final = a149297); locations refer to that file.
REPORT_CITES = {
    "e3_all_zero": ("L9", "all five arms block 0% at the declared load envelope"),
    "e3_spll_carried": ("L180", "carried 9.00/9.00 erlangs, utilization mean 0.565"),
    "e4_median": (
        "E4 section",
        "Median total restoration time 38 051 ms (probe quantization ±100 ms)",
    ),
    "e4_success": ("E4 section", "5/5 restoration success. Success rate 1.0"),
    "e6_osnr": ("L303", "OSNR | 21.9056 dB | 27.526 dB | −5.620 dB"),
    "e6_gsnr": ("L304", "gSNR | 21.7243 dB | 26.799 dB | −5.075 dB"),
    "e0_physics": (
        "E0 section",
        "OSNR 21.90556317230515 dB, gSNR 21.72431839679117 dB",
    ),
    "e0_setup": (
        "E0 section",
        "setup_latency_s (1.1038-1.1133 s — wall-clock timing noise, F-10.1)",
    ),
}


def fnum(s):
    s = (s or "").strip()
    return float(s) if s else None


def percentiles(vals):
    """Linear-interpolation percentiles on a value list (declared method)."""
    import math

    v = sorted(vals)
    n = len(v)
    out = {}
    for p in (5, 25, 50, 75, 95):
        pos = p / 100 * (n - 1)
        lo, hi = int(math.floor(pos)), int(math.ceil(pos))
        out[f"p{p}"] = v[lo] + (v[hi] - v[lo]) * (pos - lo)
    out["min"], out["max"], out["n"] = v[0], v[-1], n
    return out


def read_status(readme: Path):
    """Bundle-only run status: the run-store README carries '- Status: X'."""
    try:
        m = re.search(r"- Status:\s*([A-Z_]+)", readme.read_text(errors="replace"))
        return m.group(1) if m else None
    except OSError:
        return None


def load_common(bundle: Path):
    sys.path.insert(0, str(bundle / "analysis-scripts"))
    import common  # noqa: E402  (house helpers: write_json/write_csv/...)

    return common


# ---------------------------------------------------------------- inventory


def inventory(bundle: Path) -> list[dict]:
    """One row per p10 run dir: identity, seal/status, invalidation."""
    invalidated = {
        ln.strip()
        for ln in (bundle / "evidence-phase10/console/invalidated-cells.txt")
        .read_text()
        .splitlines()
        if ln.strip() and not ln.startswith("#")
    }
    rows = []
    for d in sorted(
        p for p in (bundle / "runs").iterdir() if p.name.startswith("p10-")
    ):
        name = d.name
        m = DIR_RE.match(name)
        rows.append(
            {
                "run_dir": name,
                "experiment": name.split("-")[1],
                "seed": m.group(1)
                if m
                else (name.split("-")[2] if len(name.split("-")) > 2 else ""),
                "arm_slug": m.group(2) if m else "",
                "stamp": m.group(3) if m else "",
                "sealed": (d / ".sealed").exists(),
                "status": read_status(d / "README.md"),
                "invalidated": name in invalidated,
            }
        )
    return rows


def select_e3(rows: list[dict], bundle: Path, common, out: Path) -> list[str]:
    """A6's documented selection rule, derived from the bundle alone:
    sealed + status PASSED + not invalidated; EARLIEST stamp per cell
    identity (seed, arm). Cross-checked against e3-r2's run_ids."""
    by_identity = defaultdict(list)
    for r in rows:
        if r["experiment"] != "e003":
            continue
        m = DIR_RE.match(r["run_dir"])
        if not m:
            continue
        valid = r["sealed"] and r["status"] == "PASSED" and not r["invalidated"]
        by_identity[(m.group(1), m.group(2))].append((r["stamp"], r["run_dir"], valid))
    selected, excluded = {}, {}
    for ident, entries in sorted(by_identity.items()):
        valid_entries = [e for e in entries if e[2]]
        if not valid_entries:
            excluded[str(ident)] = {
                "reason": "no valid dir",
                "dirs": [e[1] for e in entries],
            }
            continue
        earliest = min(valid_entries, key=lambda e: e[0])
        selected[str(ident)] = {
            "dir": earliest[1],
            "stamp": earliest[0],
            "superseded": sorted(e[1] for e in entries if e[1] != earliest[1]),
        }
    sel_dirs = sorted(v["dir"] for v in selected.values())

    # cross-check vs e3-r2 curves run_ids (A6's selection, in the bundle)
    curves = json.loads(
        (bundle / "evidence-phase10/analysis/e3-r2/blocking-curves.json").read_text()
    )
    e3r2_ids = sorted({rid for g in curves.values() for rid in g["run_ids"]})
    check = {
        "n_selected": len(sel_dirs),
        "n_e3r2": len(e3r2_ids),
        "set_equal": sel_dirs == e3r2_ids,
        "only_in_selection": sorted(set(sel_dirs) - set(e3r2_ids)),
        "only_in_e3r2": sorted(set(e3r2_ids) - set(sel_dirs)),
    }

    common.write_json(
        out / "selection.json",
        {
            "rule": "sealed (.sealed) + README status PASSED + not in "
            "invalidated-cells.txt; earliest stamp per (seed, arm) identity",
            "n_identities": len(selected),
            "selected": selected,
            "excluded": excluded,
            "cross_check_vs_e3r2": check,
        },
    )
    return sel_dirs


# ---------------------------------------------------------------- datasets


def merge_outcomes(rows: list[dict], bundle: Path, common, out: Path) -> Path:
    """Request-level outcome dataset: every e003 dir's raw/outcomes.csv,
    with source_run_dir; full history (invalidated/lineage included — the
    selection flags live in selection.json / run-inventory.csv)."""
    all_rows, fieldnames = [], None
    inputs = []
    for r in sorted(rows, key=lambda x: x["run_dir"]):
        if r["experiment"] != "e003":
            continue
        p = bundle / "runs" / r["run_dir"] / "raw" / "outcomes.csv"
        if not p.is_file():
            continue
        with p.open(newline="") as fh:
            rd = csv.DictReader(fh)
            if fieldnames is None:
                fieldnames = ["source_run_dir"] + rd.fieldnames
            for row in rd:
                all_rows.append({"source_run_dir": r["run_dir"], **row})
        inputs.append(p)
    dst = common.write_csv(out / "outcomes-merged.csv", fieldnames, all_rows)
    common.write_provenance(dst, Path(__file__).resolve(), inputs)
    print(f"outcomes-merged: {len(all_rows)} rows from {len(inputs)} dirs")
    return dst


def selection_summary(bundle: Path, common, out: Path):
    """Path/modulation selection summary: per arm x phase from merged outcomes."""
    merged = out / "outcomes-merged.csv"
    agg = defaultdict(lambda: defaultdict(int))
    dur = defaultdict(list)
    with merged.open(newline="") as fh:
        for row in csv.DictReader(fh):
            m = DIR_RE.match(row["source_run_dir"])
            arm = m.group(2) if m else row["source_run_dir"]
            key = (arm, row["phase"])
            agg[key]["n"] += 1
            agg[key][f"route:{row['route']}"] += 1
            agg[key][f"mode:{row['mode']}"] += 1
            agg[key][f"state:{row['terminal_state']}"] += 1
            d = fnum(row.get("duration_s"))
            if d is not None:
                dur[key].append(d)
    table = []
    for (arm, phase), counts in sorted(agg.items()):
        routes = sorted((k[6:], v) for k, v in counts.items() if k.startswith("route:"))
        modes = sorted((k[5:], v) for k, v in counts.items() if k.startswith("mode:"))
        states = sorted((k[6:], v) for k, v in counts.items() if k.startswith("state:"))
        table.append(
            {
                "arm": arm,
                "phase": phase,
                "n_requests": counts["n"],
                "routes_top3": "; ".join(f"{r}={c}" for r, c in routes[:3]),
                "modes": "; ".join(f"{m}={c}" for m, c in modes),
                "terminal_states": "; ".join(f"{s}={c}" for s, c in states),
                "duration_s_p50": round(percentiles(dur[(arm, phase)])["p50"], 6)
                if dur[(arm, phase)]
                else "",
            }
        )
    dst = common.write_csv(
        out / "selection-summary.csv",
        [
            "arm",
            "phase",
            "n_requests",
            "routes_top3",
            "modes",
            "terminal_states",
            "duration_s_p50",
        ],
        table,
    )
    common.write_provenance(dst, Path(__file__).resolve(), [merged])
    return dst


def qot_distributions(bundle: Path, common, out: Path):
    """OSNR / Q-margin distributions (modelled quantities — GNPy) + E0 physics."""
    merged = out / "outcomes-merged.csv"
    by_arm = defaultdict(lambda: {"q_margin_db": [], "osnr_db": []})
    with merged.open(newline="") as fh:
        for row in csv.DictReader(fh):
            if row["phase"] != "measured":
                continue
            m = DIR_RE.match(row["source_run_dir"])
            arm = m.group(2) if m else row["source_run_dir"]
            q, o = fnum(row.get("q_margin_db")), fnum(row.get("osnr_db"))
            if q is not None:
                by_arm[arm]["q_margin_db"].append(q)
            if o is not None:
                by_arm[arm]["osnr_db"].append(o)
    result = {
        "note": "modelled QoT quantities (GNPy v3.0.1); measured-phase "
        "rows only; empty q_margin cells recorded as nulls, "
        "never imputed",
        "per_arm": {
            a: {k: (percentiles(v) if v else {"n": 0}) for k, v in d.items()}
            for a, d in sorted(by_arm.items())
        },
    }
    e0 = []
    for d in sorted((bundle / "runs").glob("p10-e000-*")):
        p = d / "raw" / "e0-submit.json"
        if p.is_file():
            j = json.loads(p.read_text())
            e0.append(
                {
                    "run_dir": d.name,
                    "osnr_db": j.get("osnr_db"),
                    "gsnr_db": j.get("gsnr_db"),
                    "pre_fec_ber": j.get("pre_fec_ber"),
                    "q_margin_db": j.get("q_margin_db"),
                    "mode": j.get("mode"),
                    "final_state": j.get("final_state"),
                }
            )
    result["e0_per_seed"] = e0
    dst = common.write_json(out / "qot-distributions.json", result)
    common.write_provenance(dst, Path(__file__).resolve(), [merged])
    return dst, result


def ber_distributions(bundle: Path, common, out: Path):
    """Pre-FEC BER where modelled: E0 submits + E6 sweep evaluations.
    Coverage limits declared in ABSENCES.md."""
    e0 = []
    for d in sorted((bundle / "runs").glob("p10-e000-*")):
        p = d / "raw" / "e0-submit.json"
        if p.is_file():
            j = json.loads(p.read_text())
            e0.append({"run_dir": d.name, "pre_fec_ber": j.get("pre_fec_ber")})
    e6_dir = bundle / "runs" / "p10-e006-s1-20261219T181958Z" / "raw" / "qot-sweep"
    sweep = {}
    if e6_dir.is_dir():
        for f in sorted(e6_dir.glob("*.json")):
            j = json.loads(f.read_text())
            vals = []

            def walk(o):
                if isinstance(o, dict):
                    for k, v in o.items():
                        if k == "pre_fec_ber" and isinstance(v, (int, float)):
                            vals.append(v)
                        else:
                            walk(v)
                elif isinstance(o, list):
                    for v in o:
                        walk(v)

            walk(j)
            sweep[f.name] = {
                "n_ber_values": len(vals),
                "min": min(vals) if vals else None,
                "max": max(vals) if vals else None,
            }
    result = {
        "coverage_note": "pre-FEC BER is modelled by GNPy only where a "
        "QoT evaluation ran: E0 (3 submits) + E6 sweep "
        "scenarios. E3 request rows carry no BER field "
        "in outcomes.csv (declared absence).",
        "e0_pre_fec_ber": e0,
        "e6_sweep": sweep,
    }
    dst = common.write_json(out / "ber-distributions.json", result)
    common.write_provenance(dst, Path(__file__).resolve(), [])
    return dst


def latency_distributions(bundle: Path, common, out: Path):
    """Duration distributions per arm (measured phase, duration_s)."""
    merged = out / "outcomes-merged.csv"
    by_arm = defaultdict(list)
    with merged.open(newline="") as fh:
        for row in csv.DictReader(fh):
            if row["phase"] != "measured":
                continue
            m = DIR_RE.match(row["source_run_dir"])
            arm = m.group(2) if m else row["source_run_dir"]
            d = fnum(row.get("duration_s"))
            if d is not None:
                by_arm[arm].append(d)
    result = {
        "note": "duration_s = service hold duration (active->expiry); "
        "per-request latency percentiles per arm come from "
        "g11-e3/latency-percentiles.json (reused script)",
        "per_arm_duration_s": {a: percentiles(v) for a, v in sorted(by_arm.items())},
    }
    dst = common.write_json(out / "latency-distributions.json", result)
    common.write_provenance(dst, Path(__file__).resolve(), [merged])
    return dst


def fault_timeline(bundle: Path, common, out: Path):
    """Fault-event timeline: the E4 e4-timeline.json records."""
    rows = []
    for d in sorted((bundle / "runs").glob("p10-e004-*")):
        p = d / "raw" / "e4-timeline.json"
        if not p.is_file():
            continue
        j = json.loads(p.read_text())
        ts = j.get("timestamps_raw", {})
        rows.append(
            {
                "run_dir": d.name,
                "seed_label": j.get("seed_label"),
                "fault_id": j.get("fault_id"),
                "success": j.get("success"),
                "t_inject_utc": (ts.get("t_fault_injected") or {}).get("utc"),
                "t_detected_utc": (ts.get("t_fault_detected") or {}).get("utc"),
                "t_cleared_utc": (ts.get("t_fault_cleared") or {}).get("utc"),
                "detection_ms": (j.get("intervals_ms") or {}).get("detection"),
                "provisioning_ms": (j.get("intervals_ms") or {}).get("provisioning"),
                "total_ms": (j.get("intervals_ms") or {}).get("total"),
                "restored_route": "->".join(j.get("restored_route") or []),
            }
        )
    fields = [
        "run_dir",
        "seed_label",
        "fault_id",
        "success",
        "t_inject_utc",
        "t_detected_utc",
        "t_cleared_utc",
        "detection_ms",
        "provisioning_ms",
        "total_ms",
        "restored_route",
    ]
    dst = common.write_csv(out / "fault-timeline.csv", fields, rows)
    common.write_provenance(dst, Path(__file__).resolve(), [])
    return dst


def utilization_summary(bundle: Path, common, out: Path):
    """Slot utilization per run (from the reused E3 output) rolled to arms."""
    u = json.loads((bundle / "derived" / "g11-e3" / "utilization.json").read_text())
    rows = []
    arm_acc = defaultdict(list)
    for run_dir, v in sorted(u["per_run"].items()):
        m = DIR_RE.match(run_dir)
        arm = m.group(2) if m else run_dir
        arm_acc[arm].append(v["mean_utilization"])
        rows.append(
            {
                "run_dir": run_dir,
                "arm": arm,
                "mean_utilization": v["mean_utilization"],
                "peak_utilization": v["peak_utilization"],
                "slots": v["slots"],
                "window_s": v["window_s"],
            }
        )
    dst = common.write_csv(
        out / "utilization-summary.csv",
        ["run_dir", "arm", "mean_utilization", "peak_utilization", "slots", "window_s"],
        rows,
    )
    common.write_provenance(dst, Path(__file__).resolve(), [])
    arm_mean = {a: sum(v) / len(v) for a, v in sorted(arm_acc.items())}
    common.write_json(
        out / "utilization-by-arm.json",
        {"note": u["note"], "arm_mean_utilization": arm_mean},
    )
    return dst, arm_mean


def absences(out: Path):
    """Honest declaration of what campaign 1 did NOT collect."""
    text = """# Collected-quantity absences (plan §11.1 "where collected")

- **CPU / RAM / host metrics: NOT collected during campaign 1.** No p10 run
  dir carries metrics files; Prometheus had no scrape targets configured
  (the only metrics artifacts in the run store are the two p9-pilot
  `available-series.json` / `export-window.json` pairs from 2026-12-17,
  which honestly record the empty series — "recorded not faked"). Resource
  evidence for this campaign is therefore SPECTRUM-SLOT utilization
  (utilization-summary.csv, DATA_DICTIONARY §2.2), not host CPU/RAM.
- **Throughput:** carried Erlangs per arm (g11-e3/blocking-curves.json,
  `carried_load_erlangs_mean`) is the campaign's throughput measure; no
  network-layer throughput telemetry exists.
- **Pre-FEC BER:** modelled only where a QoT evaluation ran — E0 (3
  submits) and the E6 sweep scenarios (ber-distributions.json). E3 request
  rows carry no BER field (outcomes.csv schema).
- **Q-margin:** NOT recorded on E3 request rows (0/9,916 measured rows;
  the E3 arms run QPSK-32GBd, whose request rows record OSNR only).
  Q-margin exists where a full QoT evaluation ran: E0 (e0-submit.json,
  per seed) and the E6 sweep — see qot-distributions.json /
  ber-distributions.json. Never imputed.
- **Path-stretch for restoration:** the E4 driver did not report it
  (`path_stretch: null`, DD §2.3 binding — never fabricated).
"""
    (out / "ABSENCES.md").write_text(text)
    return out / "ABSENCES.md"


# ---------------------------------------------------------------- reuse


def reuse_existing(sel_dirs, bundle: Path, common, out: Path):
    """Run the existing versioned analysis scripts over BUNDLE dirs,
    --derive-to the bundle's own output dirs (bundle run dirs untouched)."""
    scripts = bundle / "analysis-scripts"
    runs = bundle / "runs"
    log = {}
    # e3_blocking.py imports `workload` (campaign code, lives in
    # bundle/campaign-code/); PYTHONPATH mirrors the worktree layout without
    # modifying the versioned scripts.
    import os

    env = dict(os.environ, PYTHONPATH=str(bundle / "campaign-code"))

    def run(name, argv):
        cmd = [sys.executable, str(scripts / name)] + argv
        p = subprocess.run(cmd, capture_output=True, text=True, env=env)
        tail = p.stdout.strip().splitlines()[-3:] if p.stdout.strip() else []
        log[name] = {"rc": p.returncode, "n_args": len(argv), "stdout_tail": tail}
        if p.returncode != 0:
            log[name]["stderr_tail"] = p.stderr.strip().splitlines()[-5:]
        print(f"  {name}: rc={p.returncode}" + (f" | {tail[-1]}" if tail else ""))
        if p.returncode != 0 and p.stderr.strip():
            print("    stderr:", p.stderr.strip().splitlines()[-1])
        return p.returncode

    e0_dirs = sorted(str(runs / d.name) for d in runs.glob("p10-e000-*"))
    run("e0_repeatability.py", e0_dirs + ["--derive-to", str(out / "g11-e0")])

    run(
        "e3_blocking.py",
        [str(runs / d) for d in sel_dirs] + ["--derive-to", str(out / "g11-e3")],
    )

    e4_dirs = sorted(str(runs / d.name) for d in runs.glob("p10-e004-*"))
    run("e4_restoration.py", e4_dirs + ["--derive-to", str(out / "g11-e4")])

    # E6: every PASSED e006 dir; canonical = latest stamp (the one A6's
    # report cites: p10-e006-s1-20261219T181958Z). FAILED dirs are preserved
    # in the inventory, never fed to analysis.
    e6_passed = sorted(
        d.name
        for d in runs.glob("p10-e006-*")
        if read_status(d / "README.md") == "PASSED"
    )
    canonical = e6_passed[-1] if e6_passed else None
    log["e6_canonical"] = canonical
    log["e6_passed"] = e6_passed
    if canonical:
        run(
            "e6_crossmodel.py",
            [str(runs / canonical), "--derive-to", str(out / "g11-e6")],
        )
    common.write_json(out / "g11-reuse-log.json", log)
    return log, canonical


# ---------------------------------------------------------------- gate G11


def gate(bundle: Path, common, out: Path):
    """Bundle-vs-report comparison table (gate G11). Recomputed values come
    from g11-* outputs (reused scripts over bundle dirs); expected values
    from the bundle's own A6 analysis outputs + CAMPAIGN-REPORT.md."""
    rows = []

    def add(section, metric, recomputed, expected, source, match):
        rows.append(
            {
                "section": section,
                "metric": metric,
                "recomputed_from_bundle": recomputed,
                "expected": expected,
                "expected_source": source,
                "match": bool(match),
            }
        )

    # --- E0 ---
    e0_new = json.loads((out / "g11-e0" / "repeatability-report.json").read_text())
    e0_old = json.loads(
        (bundle / "evidence-phase10/analysis/e0/repeatability-report.json").read_text()
    )
    add(
        "E0",
        "all_identical (report: false — setup_latency only)",
        e0_new["all_identical"],
        e0_old["all_identical"],
        "analysis/e0/repeatability-report.json (bundle)",
        e0_new["all_identical"] == e0_old["all_identical"],
    )
    add(
        "E0",
        "n_seeds",
        e0_new["n_seeds"],
        3,
        "CAMPAIGN-REPORT E0 section",
        e0_new["n_seeds"] == 3,
    )
    mm_fields = sorted(m.get("field") for m in e0_new["mismatches"])
    add(
        "E0",
        "mismatch fields (expect only wall-clock setup_latency_s)",
        mm_fields,
        ["setup_latency_s"],
        "CAMPAIGN-REPORT E0 section (F-10.1)",
        mm_fields == ["setup_latency_s"],
    )
    pf = e0_new["per_field"]
    phys_identical = all(
        v["identical"] for k, v in pf.items() if k != "setup_latency_s"
    )
    add(
        "E0",
        "physics fields identical across seeds (all but setup_latency)",
        phys_identical,
        True,
        "CAMPAIGN-REPORT E0 section",
        phys_identical,
    )
    osnr_vals = sorted(set(pf["osnr_db"]["values"].values()))
    gsnr_vals = sorted(set(pf["gsnr_db"]["values"].values()))
    add(
        "E0",
        "OSNR dB (single value across seeds)",
        osnr_vals[0] if len(osnr_vals) == 1 else osnr_vals,
        21.90556317230515,
        f"CAMPAIGN-REPORT {REPORT_CITES['e0_physics'][0]}",
        osnr_vals == [21.90556317230515],
    )
    add(
        "E0",
        "gSNR dB (single value across seeds)",
        gsnr_vals[0] if len(gsnr_vals) == 1 else gsnr_vals,
        21.72431839679117,
        f"CAMPAIGN-REPORT {REPORT_CITES['e0_physics'][0]}",
        gsnr_vals == [21.72431839679117],
    )

    # --- E3 ---
    c_new = json.loads((out / "g11-e3" / "blocking-curves.json").read_text())
    c_old = json.loads(
        (bundle / "evidence-phase10/analysis/e3-r2/blocking-curves.json").read_text()
    )
    add(
        "E3",
        "selection set-equal to e3-r2 run_ids (150)",
        json.loads((out / "selection.json").read_text())["cross_check_vs_e3r2"][
            "set_equal"
        ],
        True,
        "analysis/e3-r2/blocking-curves.json run_ids (bundle)",
        json.loads((out / "selection.json").read_text())["cross_check_vs_e3r2"][
            "set_equal"
        ],
    )
    for key in sorted(c_new):
        n, o = c_new[key], c_old[key]
        bp_n, bp_o = n["blocking_probability"], o["blocking_probability"]
        add(
            "E3",
            f"{key}: blocking_probability block",
            bp_n,
            bp_o,
            "analysis/e3-r2/blocking-curves.json (bundle)",
            bp_n == bp_o,
        )
        add(
            "E3",
            f"{key}: carried_load_erlangs_mean",
            n["carried_load_erlangs_mean"],
            o["carried_load_erlangs_mean"],
            "analysis/e3-r2/blocking-curves.json (bundle)",
            n["carried_load_erlangs_mean"] == o["carried_load_erlangs_mean"],
        )
        add(
            "E3",
            f"{key}: latency_percentiles_pooled_s",
            n["latency_percentiles_pooled_s"],
            o["latency_percentiles_pooled_s"],
            "analysis/e3-r2/blocking-curves.json (bundle)",
            n["latency_percentiles_pooled_s"] == o["latency_percentiles_pooled_s"],
        )
    spll = c_new["A9|shortest_path|least_loaded"]
    all_zero = all(
        c_new[k]["blocking_probability"]["pooled_blocked"] == 0 for k in c_new
    )
    add(
        "E3",
        "report headline: all five arms 0%",
        all_zero,
        True,
        f"CAMPAIGN-REPORT {REPORT_CITES['e3_all_zero'][0]}: '{REPORT_CITES['e3_all_zero'][1]}'",
        all_zero,
    )
    add(
        "E3",
        "sp×ll carried 9.00/9.00 Erlangs",
        [spll["offered_load_erlangs"], spll["carried_load_erlangs_mean"]],
        [9.0, 9.0],
        f"CAMPAIGN-REPORT {REPORT_CITES['e3_spll_carried'][0]} (rounded '9.00/9.00')",
        spll["offered_load_erlangs"] == 9.0
        and spll["carried_load_erlangs_mean"] == 9.0,
    )
    add(
        "E3",
        "sp×ll latency p50 ~2.43 s",
        round(spll["latency_percentiles_pooled_s"]["p50"], 2),
        2.43,
        "CAMPAIGN-REPORT (rounded 'p50 2.43 s')",
        round(spll["latency_percentiles_pooled_s"]["p50"], 2) == 2.43,
    )

    # --- E4 ---
    e4_new = json.loads((out / "g11-e4" / "restoration-distribution.json").read_text())
    e4_old = json.loads(
        (
            bundle / "evidence-phase10/analysis/e4/restoration-distribution.json"
        ).read_text()
    )
    tn, to = e4_new["total_restoration"], e4_old["total_restoration"]
    add(
        "E4",
        "total_restoration block == A6 analysis",
        tn,
        to,
        "analysis/e4/restoration-distribution.json (bundle)",
        tn == to,
    )
    add(
        "E4",
        "report: median 38 051 ms (±100 ms probe quantization)",
        tn["median_ms"],
        38051,
        f"CAMPAIGN-REPORT {REPORT_CITES['e4_median'][0]} (report rounds to 38 051 ms)",
        abs(tn["median_ms"] - 38051) <= 100,
    )
    add(
        "E4",
        "success_rate / n",
        [e4_new["success_rate"], tn["n"]],
        [1.0, 5],
        f"CAMPAIGN-REPORT {REPORT_CITES['e4_success'][0]}",
        e4_new["success_rate"] == 1.0 and tn["n"] == 5,
    )
    add(
        "E4",
        "p95 == max (n=5 — declared, F-A7-7)",
        tn["p95_ms"] == tn["max_ms"],
        True,
        "A7-003 finding F-A7-7 (distributional reference only)",
        tn["p95_ms"] == tn["max_ms"],
    )

    # --- E6 ---
    res = list(
        csv.DictReader((out / "g11-e6" / "cross-model-residuals.csv").open(newline=""))
    )
    if res:
        r0 = res[0]
        add(
            "E6",
            "OSNR residual dB",
            float(r0["osnr_residual_db"]),
            -5.620,
            f"CAMPAIGN-REPORT {REPORT_CITES['e6_osnr'][0]}",
            abs(float(r0["osnr_residual_db"]) - (-5.620)) < 5e-4,
        )
        add(
            "E6",
            "gSNR residual dB",
            float(r0["gsnr_residual_db"]),
            -5.075,
            f"CAMPAIGN-REPORT {REPORT_CITES['e6_gsnr'][0]}",
            abs(float(r0["gsnr_residual_db"]) - (-5.075)) < 5e-4,
        )
        e6_old_p = (
            bundle
            / "runs"
            / "p10-e006-s1-20261219T181958Z"
            / "derived"
            / "cross-model-residuals.csv"
        )
        if e6_old_p.is_file():
            e6_old = list(csv.DictReader(e6_old_p.open(newline="")))
            add(
                "E6",
                "residuals == A6 canonical derived CSV (pre-seal)",
                [r0["osnr_residual_db"], r0["gsnr_residual_db"]],
                [e6_old[0]["osnr_residual_db"], e6_old[0]["gsnr_residual_db"]]
                if e6_old
                else None,
                "run dir derived/ (A6, pre-seal)",
                bool(e6_old)
                and r0["osnr_residual_db"] == e6_old[0]["osnr_residual_db"],
            )

    n_fail = sum(1 for r in rows if not r["match"])
    summary = {
        "gate": "G11",
        "n_checks": len(rows),
        "n_match": len(rows) - n_fail,
        "n_mismatch": n_fail,
        "host_variation_note": "All gate computations are offline and "
        "deterministic (same scripts + same input bytes -> same "
        "outputs; common.py declares no-clock-value derivation). No "
        "host-dependent computation is involved, so no hardware/"
        "runtime variation is expected or observed. Re-running the "
        "LAB (out of scope here) would introduce host variation; the "
        "bundle's pins (version-locks/) bound it.",
        "rows": rows,
    }
    common.write_json(out / "g11-comparison.json", summary)

    md = [
        "# Gate G11 — bundle-vs-report comparison (TASK-A7-004)",
        "",
        f"**{len(rows) - n_fail}/{len(rows)} checks match.** "
        + (
            "ALL MATCH — G11 PASS."
            if n_fail == 0
            else f"{n_fail} MISMATCH(ES) — investigate."
        ),
        "",
        f"Host variation: {summary['host_variation_note']}",
        "",
        "| § | Metric | Recomputed from bundle | Expected | Source | Match |",
        "|---|---|---|---|---|---|",
    ]
    for r in rows:
        md.append(
            f"| {r['section']} | {r['metric']} | `{r['recomputed_from_bundle']}` "
            f"| `{r['expected']}` | {r['expected_source']} | {'✓' if r['match'] else '✗'} |"
        )
    (out / "g11-comparison.md").write_text("\n".join(md) + "\n")
    print(
        f"G11: {len(rows) - n_fail}/{len(rows)} match"
        + ("" if n_fail == 0 else f" — {n_fail} MISMATCH")
    )
    return summary


# ---------------------------------------------------------------- figures


def figures(bundle: Path, out: Path):
    fdir = out / "figures"
    fdir.mkdir(exist_ok=True)
    tag_note = (
        "tag campaign1-final = a149297; generated by p11_analysis.py; no manual edits"
    )

    # F1 — E0 repeatability matrix
    e0 = json.loads((out / "g11-e0" / "repeatability-report.json").read_text())
    fields = sorted(e0.get("per_field", {}))
    seeds = e0.get("seeds", [])
    seed_short = [
        f"s{m.group(1)}" if (m := re.search(r"-s(\d+)-", s)) else s for s in seeds
    ]
    diff_fields = {m.get("field") for m in e0.get("mismatches", [])}

    def cell_text(i, j):
        return "wall-clock noise" if fields[i] in diff_fields else "identical"

    def cell_color(i, j):
        return "#FDEBD0" if fields[i] in diff_fields else "#D5F5E3"

    h1 = 110 + 34 * len(fields)
    body = svgplot.matrix_grid(
        len(fields),
        max(len(seeds), 1),
        fields,
        seed_short,
        cell_text,
        cell_color=cell_color,
        width=820,
        height=h1,
    )
    svg = svgplot.assemble(
        820,
        h1,
        "E0 lab-state repeatability — fixed baseline demand, seeds 1-3",
        f"Source runs: {', '.join(seed_short)} ({', '.join(seeds)}); {tag_note}",
        body,
        [
            "'wall-clock noise' = setup_latency_s timing variation (F-10.1, run-recorded, not a system signal); all other fields exact-equal across seeds.",
            "No CI: equality is exact by construction (deterministic lab state given identical inputs).",
        ],
    )
    (fdir / "fig-e0-repeatability.svg").write_text(svg)

    # F2 — E3 blocking probability per arm (all 0; Wilson UB annotated)
    c = json.loads((out / "g11-e3" / "blocking-curves.json").read_text())
    keys = sorted(c)
    vals = [c[k]["blocking_probability"]["run_level_mean"] for k in keys]
    ub = [c[k]["blocking_probability"]["wilson_pooled"][1] for k in keys]
    labels = [k.replace("|", " | ") for k in keys]
    h2 = 500
    body = svgplot.categorical_bars(
        vals,
        labels,
        errors=None,
        fmt_y="{:.3f}",
        width=880,
        height=h2,
        xlabel="arm (offered load | routing | spectrum)",
        ylabel="blocking probability (0/1500 pooled per arm)",
    )
    l, r, t = 80, 850, 46
    slot = (r - l) / len(keys)
    body += "\n".join(
        f'<text x="{l + slot * (i + 0.5):.0f}" y="{t + 12}" font-size="10" '
        f'text-anchor="middle">Wilson 95% UB {ub[i]:.6f}</text>'
        for i in range(len(keys))
    )
    svg = svgplot.assemble(
        880,
        h2,
        "E3 blocking probability by arm — corrected grid (gen-2 sp×ll)",
        f"Source: 150 sealed run dirs (derived/selection.json; 5 arms × 30 seeds); {tag_note}",
        body,
        [
            "All arms block 0/1500 pooled requests. Envelope note: the grid never reached a blocking regime at 6/9 Erlangs — 0% is censored-below (no policy-discrimination power at this load), not proof of equal policy performance.",
            "Wilson bounds are 95% CIs for zero counts (n=1500/arm, pooled; plan §10.1: each RUN is the independent unit).",
        ],
    )
    (fdir / "fig-e3-blocking.svg").write_text(svg)

    # F3 — E3 latency percentiles per arm
    lat = {k: c[k]["latency_percentiles_pooled_s"] for k in keys}
    groups = [
        (k.replace("|", " | "), [lat[k]["p50"], lat[k]["p95"], lat[k]["p99"]])
        for k in keys
    ]
    h3 = 520
    body = svgplot.grouped_bars(
        groups,
        ["p50", "p95", "p99"],
        width=900,
        height=h3,
        xlabel="arm (offered load | routing | spectrum)",
        ylabel="duration_s (s)",
        fmt_y="{:.2f}",
    )
    svg = svgplot.assemble(
        900,
        h3,
        "E3 service-duration latency percentiles by arm (measured phase)",
        f"Source: 150 sealed run dirs (derived/selection.json); {tag_note}",
        body,
        [
            "Values: mean over 30 runs of per-run percentiles (s); each run = 50 measured requests.",
            "CI note: run-level sd of blocking is 0 for all arms; latency percentiles shown without bands (per-run aggregation already spans 30×50 requests).",
        ],
    )
    (fdir / "fig-e3-latency.svg").write_text(svg)

    # F4 — E3 offered vs carried Erlangs
    oc = [
        (
            k.replace("|", " | "),
            [c[k]["offered_load_erlangs"], c[k]["carried_load_erlangs_mean"]],
        )
        for k in keys
    ]
    h4 = 480
    body = svgplot.grouped_bars(
        oc,
        ["offered", "carried (mean over 30 runs)"],
        width=900,
        height=h4,
        xlabel="arm (offered load | routing | spectrum)",
        ylabel="Erlangs",
        fmt_y="{:.1f}",
    )
    svg = svgplot.assemble(
        900,
        h4,
        "E3 offered vs carried load by arm",
        f"Source: 150 sealed run dirs (derived/selection.json); {tag_note}",
        body,
        [
            "A6 arm offered 6 Erlangs (declared-default scaling reference); A9 grid offered 9 Erlangs (4-cell routing × spectrum grid, paired seeds)."
        ],
    )
    (fdir / "fig-e3-carried.svg").write_text(svg)

    # F5 — E4 restoration total per run + median ref
    ft = list(
        csv.DictReader((out / "datasets" / "fault-timeline.csv").open(newline=""))
    )
    pts = [float(r["total_ms"]) for r in ft]
    labels = [r["seed_label"] or r["run_dir"] for r in ft]
    e4d = json.loads((out / "g11-e4" / "restoration-distribution.json").read_text())
    med = e4d["total_restoration"]["median_ms"]
    h5 = 480
    body = svgplot.dot_plot(
        pts,
        labels,
        width=880,
        height=h5,
        xlabel="seed (independent physical run)",
        ylabel="total restoration time (ms)",
        ref_line=med,
        ref_label=f"median {med:.1f} ms",
        fmt_y="{:.0f}",
    )
    svg = svgplot.assemble(
        880,
        h5,
        "E4 total restoration time per run (fiber cut F-P8-001, link L-R2-R4)",
        f"Source runs: {', '.join(r['run_dir'] for r in ft)}; {tag_note}",
        body,
        [
            "n=5 independent physical runs (fresh stack each); probe quantization ±100 ms (DATA_DICTIONARY §3.2).",
            "p95 = max at n=5 (F-A7-7): distributional reference only, not a tail estimate; no CI claimed at n=5.",
        ],
    )
    (fdir / "fig-e4-restoration.svg").write_text(svg)

    # F6 — E6 cross-model residuals
    res = list(
        csv.DictReader((out / "g11-e6" / "cross-model-residuals.csv").open(newline=""))
    )
    if res:
        r0 = res[0]
        groups = [
            (
                "canonical matched pair",
                [float(r0["osnr_residual_db"]), float(r0["gsnr_residual_db"])],
            )
        ]
        h6 = 460
        body = svgplot.grouped_bars(
            groups,
            ["OSNR residual (dB)", "gSNR residual (dB)"],
            width=760,
            height=h6,
            xlabel="quantity (GNPy − Mininet-Optical)",
            ylabel="residual (dB)",
            fmt_y="{:.1f}",
        )
        svg = svgplot.assemble(
            760,
            h6,
            "E6 GNPy vs Mininet-Optical residuals (canonical pair)",
            "Source run: p10-e006-s1-20261219T181958Z (canonical PASSED; lineage + FAILED dirs preserved); "
            + tag_note,
            body,
            [
                "Residual = GNPy value − mn-optical value (dB) for the single canonical matched scenario; unmatched keys recorded, never dropped (unmatched-keys.json).",
                "Interpretation: model discrepancy at the declared operating point — not an error bar.",
            ],
        )
        (fdir / "fig-e6-residuals.svg").write_text(svg)

    # F7 — QoT distribution: OSNR histogram (measured rows). Q-margin is
    # NOT recorded on E3 request rows (0/9,916 — declared in ABSENCES.md);
    # Q-margin exists only for full QoT evaluations (E0/E6), see datasets.
    merged = out / "datasets" / "outcomes-merged.csv"
    osnr = []
    with merged.open(newline="") as fh:
        for row in csv.DictReader(fh):
            if row["phase"] != "measured":
                continue
            o = fnum(row.get("osnr_db"))
            if o is not None:
                osnr.append(o)

    def hist(vals, nbins=24):
        lo, hi = min(vals), max(vals)
        if hi == lo:
            hi = lo + 1.0
        w = (hi - lo) / nbins
        bins = [lo + i * w for i in range(nbins + 1)]
        counts = [0] * nbins
        for v in vals:
            counts[min(int((v - lo) / w), nbins - 1)] += 1
        return bins, counts

    bins_o, cnt_o = hist(osnr)
    h7 = 380
    body = (
        '<g transform="translate(20,0)">'
        + svgplot.histogram_panel(
            bins_o, cnt_o, lo=bins_o[0], hi=bins_o[-1], width=860,
            xlabel="OSNR (dB)", ylabel="requests", fmt_x="{:.1f}")
        + "</g>"
    )
    svg = svgplot.assemble(
        900,
        h7,
        "OSNR distribution — measured-phase E3 requests (modelled, GNPy v3.0.1)",
        f"Source: 150 selected run dirs' raw/outcomes.csv (derived/selection.json); {tag_note}",
        body,
        [
            f"n={len(osnr)} measured requests with recorded OSNR (all five arms pooled; per-arm percentiles in datasets/qot-distributions.json).",
            "Q-margin: not recorded on E3 request rows (0/9,916 — ABSENCES.md); available only for full QoT evaluations (E0/E6 datasets).",
        ],
    )
    (fdir / "fig-qot-distributions.svg").write_text(svg)

    # F8 — slot utilization by arm
    ua = json.loads((out / "datasets" / "utilization-by-arm.json").read_text())
    arms = sorted(ua["arm_mean_utilization"])
    vals = [ua["arm_mean_utilization"][a] for a in arms]
    h8 = 470
    body = svgplot.categorical_bars(
        vals,
        [a.replace("|", " | ") for a in arms],
        width=880,
        height=h8,
        xlabel="arm (offered load | routing | spectrum)",
        ylabel="mean utilization (fraction of 8 slots)",
        fmt_y="{:.2f}",
        note_fmt=lambda v: f"{v:.3f}",
    )
    svg = svgplot.assemble(
        880,
        h8,
        "Mean spectrum-slot utilization by arm (measured window)",
        f"Source: 150 selected run dirs (derived/selection.json); {tag_note}",
        body,
        [
            "Time-weighted reserved_slots/slots over each run's measured window (active→expiry intervals; e3_blocking.py declared sampling rule).",
            "Host CPU/RAM utilization was NOT collected in campaign 1 (datasets/ABSENCES.md) — spectrum-slot utilization is the resource evidence.",
        ],
    )
    (fdir / "fig-utilization.svg").write_text(svg)

    print(f"figures: {len(list(fdir.glob('*.svg')))} SVG files in {fdir}")


# ---------------------------------------------------------------- main


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--bundle", default="evidence/phase11/bundle")
    ap.add_argument("--out", default=None, help="default: <bundle>/derived")
    ap.add_argument("--no-figures", action="store_true")
    args = ap.parse_args(argv)
    bundle = Path(args.bundle).resolve()
    out = Path(args.out) if args.out else bundle / "derived"
    out.mkdir(parents=True, exist_ok=True)
    (out / "datasets").mkdir(exist_ok=True)
    common = load_common(bundle)

    print("== inventory + selection ==")
    rows = inventory(bundle)
    inv_dst = common.write_csv(
        out / "datasets" / "run-inventory.csv",
        [
            "run_dir",
            "experiment",
            "seed",
            "arm_slug",
            "stamp",
            "sealed",
            "status",
            "invalidated",
        ],
        rows,
    )
    common.write_provenance(inv_dst, Path(__file__).resolve(), [])
    sel_dirs = select_e3(rows, bundle, common, out)
    print(f"E3 selection: {len(sel_dirs)} dirs")

    print("== datasets ==")
    merge_outcomes(rows, bundle, common, out / "datasets")
    selection_summary(bundle, common, out / "datasets")
    qot_distributions(bundle, common, out / "datasets")
    ber_distributions(bundle, common, out / "datasets")
    latency_distributions(bundle, common, out / "datasets")
    fault_timeline(bundle, common, out / "datasets")
    absences(out / "datasets")

    print("== reused analysis scripts (bundle dirs only) ==")
    reuse_existing(sel_dirs, bundle, common, out)
    utilization_summary(bundle, common, out / "datasets")

    print("== figures ==")
    if not args.no_figures:
        figures(bundle, out)

    print("== gate G11 ==")
    summary = gate(bundle, common, out)
    return 0 if summary["n_mismatch"] == 0 else 2


if __name__ == "__main__":
    sys.exit(main())
