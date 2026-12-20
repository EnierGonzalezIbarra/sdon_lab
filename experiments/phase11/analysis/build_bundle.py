#!/usr/bin/env python3
"""build_bundle.py — assemble the Phase 11 reproducibility bundle (TASK-A7-004,
plan §11.3). Reads ONLY the tag campaign1-final working tree + the run store;
never touches the lab.

SIZE DECISION (measured with du -sh / find before writing this, 2026-12-20):
  - The run store totals 3.8 GB across 223 p10 dirs, but 4.03 GB of that is
    220 manifest.yaml files (cumulative append-only-ledger snapshots:
    run_manifests ~20.5 MB + requests ~5.1 MB + services ~4.2 MB per dir —
    the same ledger state, re-dumped per dir). The actual evidence payload
    (raw/ derived/ logs/ inputs/ environment/ snapshots/ plots/ README
    SHA256SUMS sanitize-report.json .sealed) is 14 MB / 5,568 files total.
  - Decision: FULL dirs (with manifest.yaml) for the small experiments
    (e000/e001/e002 — ≤356 KB each, ~2 MB total, so the sealed-manifest
    format is represented end-to-end); PAYLOAD-ONLY dirs for e003/e004/e006
    (manifest.yaml excluded — 4 GB bulk; each dir's own SHA256SUMS +
    sanitize-report.json are kept so the payload stays verifiable against
    the sealed record; the manifest.yaml line in those SHA256SUMS refers to
    the working tree at tag campaign1-final, which remains the canonical
    location). Documented in bundle/README.md + the task report.

Deterministic: no clock values written; copies preserve source bytes.
Usage:
  build_bundle.py [--worktree DIR] [--runs DIR] [--out DIR]
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

FULL_MANIFEST_PREFIXES = ("p10-e000", "p10-e001", "p10-e002")
PAYLOAD_SUBDIRS = (
    "raw",
    "derived",
    "logs",
    "inputs",
    "environment",
    "snapshots",
    "plots",
)
PAYLOAD_FILES = ("README.md", "SHA256SUMS", "sanitize-report.json", ".sealed")

CAMPAIGN_CODE_FILES = (
    "run_campaign.py",
    "workload.py",
    "CATALOG.yaml",
    "PROTOCOL.md",
    "validate_catalog.py",
    "e1_sweep_executor.py",
    "e6_mn_session.py",
    "make_variant_model.py",
)
OBSERVABILITY_FILES = (
    "sanitize.py",
    "run_store.py",
    "manifest.py",
    "normalize.py",
    "canonical_event.schema.json",
    "measurement_schema.json",
    "fault_protocol.schema.json",
    "DATA_DICTIONARY.md",
    "yamlmini.py",
    "validate_schemas.py",
)


def copy_payload_only(src: Path, dst: Path) -> None:
    dst.mkdir(parents=True, exist_ok=True)
    for name in PAYLOAD_SUBDIRS:
        s = src / name
        if s.is_dir():
            shutil.copytree(s, dst / name, dirs_exist_ok=True)
    for name in PAYLOAD_FILES:
        s = src / name
        if s.is_file():
            shutil.copy2(s, dst / name)


def build(worktree: Path, runs: Path, out: Path) -> int:
    if out.exists():
        print(f"REFUSING to overwrite existing {out} (rm -rf it first)")
        return 1
    out.mkdir(parents=True)

    # --- runs -------------------------------------------------------------
    runs_out = out / "runs"
    runs_out.mkdir()
    n_full = n_payload = 0
    for d in sorted(p for p in runs.iterdir() if p.name.startswith("p10-")):
        if not d.is_dir():
            continue
        if d.name.startswith(FULL_MANIFEST_PREFIXES):
            shutil.copytree(d, runs_out / d.name)
            n_full += 1
        else:
            copy_payload_only(d, runs_out / d.name)
            n_payload += 1
    print(f"runs: {n_full} full dirs + {n_payload} payload-only dirs")

    # --- code -------------------------------------------------------------
    an = out / "analysis-scripts"
    an.mkdir()
    for f in sorted((worktree / "experiments/campaign/analysis").glob("*.py")):
        shutil.copy2(f, an / f.name)

    cc = out / "campaign-code"
    cc.mkdir()
    for name in CAMPAIGN_CODE_FILES:
        s = worktree / "experiments/campaign" / name
        if s.is_file():
            shutil.copy2(s, cc / name)
    shutil.copytree(
        worktree / "experiments/campaign/tests",
        cc / "tests",
        dirs_exist_ok=True,
        ignore=shutil.ignore_patterns("__pycache__"),
    )

    ob = out / "observability"
    ob.mkdir()
    for name in OBSERVABILITY_FILES:
        s = worktree / "observability" / name
        if s.is_file():
            shutil.copy2(s, ob / name)

    # --- topology/equipment (canonical copy from one gen-2 E3 dir; the same
    #     inputs/ live inside every run dir) -------------------------------
    topo_src = (
        runs
        / "p10-e003-s1001-a9-shortest-path-least-loaded-20261219T191001Z"
        / "inputs"
    )
    if topo_src.is_dir():
        shutil.copytree(topo_src, out / "topology-equipment")

    # --- fault definitions + adapter + GNPy model configs (paper methods
    #     must be writable from preserved data: no guessed parameters) -----
    for src_rel, dst_name in (
        ("experiments/instances", "fault-definitions"),
        ("adapters/onos", "adapter-onos"),
        ("models/gnpy", "models-gnpy"),
        ("qot", "qot-method"),
    ):
        s = worktree / src_rel
        if s.is_dir():
            shutil.copytree(
                s, out / dst_name, ignore=shutil.ignore_patterns("__pycache__")
            )

    # --- phase-10 evidence (reports, findings, resume, analysis, console) ---
    shutil.copytree(worktree / "evidence/phase10", out / "evidence-phase10")

    # --- phase-11 pipeline scripts (this task's own tooling, self-contained) --
    ps = out / "pipeline-scripts"
    ps.mkdir()
    for f in sorted((worktree / "experiments/phase11/analysis").glob("*.py")):
        shutil.copy2(f, ps / f.name)

    # --- version locks ------------------------------------------------------
    vl = out / "version-locks"
    vl.mkdir()
    shutil.copy2(worktree / ".env.example", vl / "env.example")
    d2 = worktree / "evidence/phase2/01-images/digests.txt"
    if d2.is_file():
        shutil.copy2(d2, vl / "phase2-digests.txt")
    print(
        "version-locks: env.example + phase2-digests.txt (+ IMAGE-PINS.md written by hand)"
    )

    # runtime bytecode never ships in the release bundle
    for pc in out.glob("**/__pycache__"):
        shutil.rmtree(pc)

    print(f"BUNDLE SKELETON READY: {out}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--worktree", default="/workspaces/sdon_lab-wt/phase10-a7")
    ap.add_argument("--runs", default="/workspaces/sdon_lab-wt/phase9-a6/evidence/runs")
    ap.add_argument("--out", default="evidence/phase11/bundle")
    args = ap.parse_args(argv)
    return build(Path(args.worktree), Path(args.runs), Path(args.out))


if __name__ == "__main__":
    sys.exit(main())
