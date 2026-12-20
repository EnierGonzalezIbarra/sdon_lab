#!/usr/bin/env python3
"""sealed_cells.py — print the campaign cells already sealed PASSED
(TASK-A6-005 resume protocol, 2h-window amendment).

MANIFEST-AUTHORITATIVE: a cell counts iff its run dir under evidence/runs/
has manifest.yaml with run.status == "PASSED". Unsealed dirs (crash / server
restart mid-cell) and FAILED runs never count — the cell re-runs next window
with a new run id. Duplicate sealed runs of one cell are fine (a cell is done
once ANY of its runs sealed PASSED).

One key per line, stdout:
  e000 <seed>                                  E0 (seeds 1-3)
  e001 1 / e002 1 / e006 1                     E1 / E2 / E6
  e004 <seed>                                  E4 (seeds 1-5)
  e003 <seed> <level:g> <routing> <spectrum>   E3 (from raw/cell.json)

RESUME AMENDMENT (TASK-A6-006, A0-ruled): --exclude-dir <file> lists run-dir
basenames (one per line, # comments allowed) that are INVALIDATED despite
being sealed PASSED — e.g. generation-1 sp*least_loaded dirs whose 66-char
request ids violated the QoT contract (F-10.7 / A7 F-A7-1). Invalidated
cells re-run with new ids; the sealed dirs stay untouched (immutable
history). Without the flag the scan is unchanged (manifest-authoritative).

Usage: python3 sealed_cells.py [--exclude-dir <file>]
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

# console/ -> phase10/ -> evidence/ -> repo root (parents[3], NOT [2] —
# same off-by-one class as analysis/common.py, fixed TASK-A6-005).
REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "observability"))

import yamlmini  # noqa: E402

RUNS = REPO / "evidence" / "runs"


def cell_key(run_dir: Path, manifest: dict) -> str | None:
    """Cell identity key from the SEALED run dir, or None if unparseable."""
    cell = run_dir / "raw" / "cell.json"
    if cell.is_file():
        # E3 traffic cell — structured identity travels with the run.
        try:
            c = json.loads(cell.read_text())
        except (json.JSONDecodeError, OSError):
            return None
        return "e003 {} {:g} {} {}".format(
            c["seed"],
            c["offered_load_erlangs"],
            c["routing_policy"],
            c["spectrum_policy"],
        )
    # E0/E1/E2/E4/E6 — run_id encodes identity: p10-e<nn>-s<seed>-<stamp>
    # (split on "-": [p10, e<nn>, s<seed>, <stamp>, ...])
    run = manifest.get("run") or {}
    rid = run.get("run_id") or run_dir.name
    parts = rid.split("-")
    if (
        len(parts) < 3
        or parts[0] != "p10"
        or not parts[1].startswith("e")
        or not parts[2].startswith("s")
    ):
        return None
    return f"{parts[1]} {parts[2][1:]}"


def main(argv: list[str]) -> int:
    exclude: set[str] = set()
    if argv and argv[0] == "--exclude-dir":
        if len(argv) < 2:
            print("sealed_cells: --exclude-dir needs a file path", file=sys.stderr)
            return 2
        xpath = Path(argv[1])
        if not xpath.is_file():
            print(f"sealed_cells: exclusion file not found: {xpath}", file=sys.stderr)
            return 2
        for line in xpath.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                exclude.add(line)
    elif argv:
        print(f"sealed_cells: unknown args: {argv}", file=sys.stderr)
        return 2
    if not RUNS.is_dir():
        return 0
    seen: set[str] = set()
    for d in sorted(RUNS.glob("p10-*")):
        if d.name in exclude:
            continue  # invalidated generation (TASK-A6-006): sealed, never counts
        mpath = d / "manifest.yaml"
        if not mpath.is_file():
            continue  # unsealed (crash mid-cell) — never counts
        try:
            manifest = yamlmini.loads(mpath.read_text())
        except Exception:  # noqa: BLE001 — unreadable manifest never counts
            continue
        if (manifest.get("run") or {}).get("status") != "PASSED":
            continue  # FAILED stays preserved; the cell re-runs next window
        key = cell_key(d, manifest)
        if key:
            seen.add(key)
    for k in sorted(seen):
        print(k)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
