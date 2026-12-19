#!/usr/bin/env python3
"""common.py — shared helpers for the Phase 10 campaign analysis scripts
(TASK-A6-004). Deterministic + stdlib-only: every script emits CSV/JSON with
sorted keys / fixed field order and NO clock values in derived artifacts, so
a sealed run's derived output reproduces byte-identically from the run dir
alone (the A7-reproduction requirement). Provenance sidecars (DATA_DICTIONARY
§3.8) record the script path+sha256 and every raw input's path+sha256.
"""

from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path

PROVENANCE_SCHEMA = "campaign-derived-provenance-v1"


def sha256_file(path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write_json(path: Path, obj) -> Path:
    """Deterministic JSON: sort_keys, fixed indent, trailing newline."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, sort_keys=True, indent=1) + "\n")
    return path


def write_csv(path: Path, fieldnames: list[str], rows: list[dict]) -> Path:
    """Deterministic CSV: fixed field order, rows in caller's (sorted) order."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fieldnames, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(r)
    return path


def read_csv(path: Path) -> list[dict]:
    with Path(path).open(newline="") as fh:
        return list(csv.DictReader(fh))


def write_provenance(
    out_path: Path, script_path: Path, input_paths: list[Path]
) -> Path:
    """§3.8 sidecar: <out>.provenance.json — script identity + every raw
    input's identity. NO timestamp (byte-identical reproduction)."""
    sidecar = {
        "schema": PROVENANCE_SCHEMA,
        "script": {"path": str(script_path), "sha256": sha256_file(script_path)},
        "inputs": [
            {"path": str(p), "sha256": sha256_file(p)} for p in sorted(input_paths)
        ],
        "output": str(out_path),
        "determinism": "no clock values; sorted keys; fixed field order — "
        "sealed-dir-alone reproduction (A7)",
    }
    return write_json(Path(str(out_path) + ".provenance.json"), sidecar)


def read_json_or_fail(path: Path) -> dict:
    """JSON read with an explicit error payload (never raises on missing/
    invalid input — analysis scripts report the error into their output)."""
    path = Path(path)
    if not path.exists():
        return {"error": f"missing: {path}"}
    try:
        return json.loads(path.read_text())
    except json.JSONDecodeError as e:
        return {"error": f"invalid JSON in {path}: {e}"}


def read_manifest(run_dir: Path) -> dict:
    """manifest.yaml of a run dir (yamlmini; pre-seal and sealed alike)."""
    import sys

    # analysis/common.py sits THREE levels under the repo root
    # (experiments/campaign/analysis/) — parents[3], not [2].
    obs = Path(__file__).resolve().parents[3] / "observability"
    sys.path.insert(0, str(obs))
    import yamlmini  # noqa: E402

    return yamlmini.loads((Path(run_dir) / "manifest.yaml").read_text())


def cost_components(
    hop_count: int, occupancy_fraction: float, q_margin_db, osnr_db, algo_cfg: dict
) -> dict:
    """The DECLARED routing cost function (config.cost_formula_documentation,
    verbatim): cost = hop_count + w_occ*occupancy_fraction + margin_term;
    margin_term = w_qot * (1 - margin_normalized); margin_normalized =
    clamp(q_margin_db/ref, 0, 1) for detailed_rx else clamp(osnr_db/ref, 0, 1);
    neither metric present -> margin_term = 0 (neutral, nulls-semantic).
    Lower cost is better. algo_cfg = the run manifest's algorithm_config
    (sealed-dir-only: the formula's constants travel WITH the run)."""
    w_occ = algo_cfg["cost_weights"]["w_occ"]
    w_qot = algo_cfg["cost_weights"]["w_qot"]
    refs = algo_cfg["cost_refs"]
    if q_margin_db is not None:
        ref = refs["q_margin_ref_db"]
        norm = min(1.0, max(0.0, q_margin_db / ref))
    elif osnr_db is not None:
        ref = refs["osnr_ref_db"]
        norm = min(1.0, max(0.0, osnr_db / ref))
    else:
        norm = None  # neutral
    margin_term = 0.0 if norm is None else w_qot * (1.0 - norm)
    return {
        "hop_count": hop_count,
        "occupancy_fraction": occupancy_fraction,
        "margin_normalized": norm,
        "margin_term": margin_term,
        "cost": hop_count + w_occ * occupancy_fraction + margin_term,
    }


# Metric -> DATA_DICTIONARY binding (every analysis output cites this map).
DD_BINDINGS = {
    "osnr_db": "DATA_DICTIONARY §1.1",
    "gsnr_db": "DATA_DICTIONARY §1.2",
    "pre_fec_ber": "DATA_DICTIONARY §1.3",
    "q_margin_db": "DATA_DICTIONARY §1.4",
    "received_power_dbm": "evidence/phase6/MODES.md rx window",
    "setup_latency": "DATA_DICTIONARY §2.4",
    "restoration_intervals": "DATA_DICTIONARY §2.5",
    "blocking_probability": "DATA_DICTIONARY §2.2",
    "path_stretch": "DATA_DICTIONARY §2.3",
    "carried_load_erlangs": "DATA_DICTIONARY §2.1",
}
