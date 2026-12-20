#!/usr/bin/env python3
"""One-off selector for the E3 re-derivation (TASK-A6-006, documented in
analysis/e3-r2/derivation-note.json + CAMPAIGN-REPORT addendum).

Rule: earliest VALID dir per cell identity (seed, erl, routing, spectrum).
VALID = sealed PASSED AND not in console/invalidated-cells.txt (the 33
invalidated gen-1 sp*ll dirs). Prints the selected dir list (one per line,
sorted) for e3_blocking.py.
"""

import json
import sys
from pathlib import Path

RUNS = Path("evidence/runs")
EXCL = Path("evidence/phase10/console/invalidated-cells.txt")

excluded = {
    line.strip()
    for line in EXCL.read_text().splitlines()
    if line.strip() and not line.startswith("#")
}
cells: dict[tuple, list[str]] = {}
for d in sorted(RUNS.glob("p10-e003-*")):
    if d.name in excluded or not (d / ".sealed").exists():
        continue
    cell = json.loads((d / "raw" / "cell.json").read_text())
    key = (
        cell["seed"],
        cell["offered_load_erlangs"],
        cell["routing_policy"],
        cell["spectrum_policy"],
    )
    cells.setdefault(key, []).append(d.name)

if len(cells) != 150:
    print(f"FATAL: expected 150 cell identities, got {len(cells)}", file=sys.stderr)
    sys.exit(1)
# manifest status double-check (sealed marker alone is not enough)
selected = []
for key in sorted(cells):
    names = sorted(cells[key])  # same prefix -> lexicographic == stamp order
    chosen = names[0]
    manifest = (RUNS / chosen / "manifest.yaml").read_text()
    if '"status": "PASSED"' not in manifest:
        print(f"FATAL: {chosen} not PASSED", file=sys.stderr)
        sys.exit(1)
    selected.append(chosen)
    if len(names) > 1:
        print(
            f"# dup identity {key}: earliest={chosen} (of {len(names)})",
            file=sys.stderr,
        )
print("\n".join(f"evidence/runs/{n}" for n in selected))
