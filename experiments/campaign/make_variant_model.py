#!/usr/bin/env python3
"""make_variant_model.py — variant topology artifacts for the E1/E2 sweeps
(TASK-A6-004; pure file manipulation, stdlib only — no lab, no gnpy import).

Reads the CANONICAL GNPy fixture (topology/generated/gnpy/reference-diamond
.network.json), applies declared impairment deltas to the target span's
fiber element(s), and writes:

  <out>/network.json        the variant fixture (byte-deterministic: same
                            inputs -> same bytes; json.dumps, CANONICAL key
                            order — sort_keys=True output segfaults gnpy's
                            libyang loader, verified TASK-A6-005)
  <out>/delta-record.json   what changed (field, before/after, span uid) +
                            sha256 of both fixtures — the provenance pair
                            every sweep result cites (PROTOCOL.md §3.2)

Mechanism precedent: the A4 sensitivity spike mutated fiber loss_coef /
edfa nf1+nf2 in memory (evidence/spikes/gnpy-v3/sensitivity/run_sensitivity
.py). This module does the same mutations as ARTIFACTS, so the sweep
executor loads them through the worker's normal model-loading path and
every evaluation cites a hashable file.

Fixture facts (verified 2026-12-17 against reference-diamond.network.json):
  - A diamond span carries TWO direction fibers ('fiber L-R2-R4 (R2->R4)'
    + 'fiber L-R2-R4 (R4->R2)'); a link impairment applies to BOTH
    directions (same semantics as the F-P8-001 cut, which removes the
    link). Both are mutated; the delta record lists each.
  - Edfa elements expose operational.gain_target, NOT nf1/nf2 — the NF
    knob exists only on the A4 spike's mesh fixture. Declared limitation:
    diamond-side sensitivity uses fiber loss (+ receiver-SNR refs via the
    -HS mode family); --edfa-nf-delta-db fails loudly on this fixture.

Declared increments (PROTOCOL.md §3.2): fiber_loss_db_delta ∈ {0, 2, 4, 6, 8}
dB total on the target span — loss_coef + delta/length_km per direction
fiber. A zero delta is the control (params unchanged).

Self-check: ``python3 experiments/campaign/make_variant_model.py --selfcheck``.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
CANONICAL_GNPY = (
    REPO / "topology" / "generated" / "gnpy" / "reference-diamond.network.json"
)

# Declared E1 sweep levels (total dB on the target span; CATALOG.yaml binds).
E1_LEVELS_DB = (0.0, 2.0, 4.0, 6.0, 8.0)
DEFAULT_SPAN = "L-R2-R4"  # the via-r2 carrier span (PROTOCOL.md §3.2)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _find_fibers(network: dict, span_fragment: str) -> list[dict]:
    """Locate the Fiber elements whose uid contains the span fragment
    (both directions of a link span — see module docstring)."""
    hits = [
        e
        for e in network.get("elements", [])
        if e.get("type") == "Fiber" and span_fragment in e.get("uid", "")
    ]
    if not hits:
        raise ValueError(f"span {span_fragment!r}: no Fiber element matches")
    return hits


def make_variant(
    canonical_path: Path,
    out_dir: Path,
    span_fragment: str = DEFAULT_SPAN,
    loss_coef_delta_db: float = 0.0,
    length_delta_km: float = 0.0,
    edfa_nf_delta_db: float = 0.0,
) -> dict:
    """Write the variant artifact + delta record into out_dir. Returns the
    delta record. Deterministic: same inputs -> identical bytes."""
    canonical_path = Path(canonical_path)
    out_dir = Path(out_dir)
    network = json.loads(canonical_path.read_text())
    variant = copy.deepcopy(network)

    changes = []
    if loss_coef_delta_db != 0.0 or length_delta_km != 0.0:
        for fiber in _find_fibers(variant, span_fragment):
            params = fiber["params"]
            length_km = params["length"]
            if length_delta_km != 0.0:
                before = params["length"]
                params["length"] = round(before + length_delta_km, 6)
                changes.append(
                    {
                        "element": fiber["uid"],
                        "field": "length",
                        "before": before,
                        "after": params["length"],
                        "units": "km",
                    }
                )
            if loss_coef_delta_db != 0.0:
                # total-delta declaration: loss_coef += delta / length_km
                # (the span carries `delta` dB extra at its declared length)
                before = params["loss_coef"]
                params["loss_coef"] = round(before + loss_coef_delta_db / length_km, 9)
                changes.append(
                    {
                        "element": fiber["uid"],
                        "field": "loss_coef",
                        "before": before,
                        "after": params["loss_coef"],
                        "units": "dB/km",
                        "declared_total_db": loss_coef_delta_db,
                    }
                )
    if edfa_nf_delta_db != 0.0:
        n = 0
        for el in variant["elements"]:
            if el.get("type") == "Edfa":
                p = el.get("params", {})
                for key in ("nf1", "nf2"):
                    if key in p:
                        before = p[key]
                        p[key] = round(before + edfa_nf_delta_db, 9)
                        changes.append(
                            {
                                "element": el["uid"],
                                "field": key,
                                "before": before,
                                "after": p[key],
                                "units": "dB",
                            }
                        )
                        n += 1
        if n == 0:
            raise ValueError(
                "no Edfa elements with nf1/nf2 params — the diamond fixture "
                "exposes only operational.gain_target; the NF knob is "
                "spike-fixture-specific (declared limitation, PROTOCOL.md §3.6)"
            )

    # NO sort_keys here: gnpy's libyang-backed topology loader SEGFAULTS on
    # key-sorted JSON (verified 2026-12-17, TASK-A6-005: canonical-order
    # re-serialization loads; sort_keys=True variant crashes the container).
    # Determinism is preserved — dict insertion order = canonical parse order.
    net_bytes = json.dumps(variant, indent=1).encode() + b"\n"
    canon_bytes = canonical_path.read_bytes()
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "network.json").write_bytes(net_bytes)
    record = {
        "schema": "campaign-variant-v1",
        "canonical": {
            "path": str(canonical_path),
            "sha256": sha256_bytes(canon_bytes),
        },
        "variant": {
            "path": str(out_dir / "network.json"),
            "sha256": sha256_bytes(net_bytes),
        },
        "span_fragment": span_fragment,
        "changes": changes,
        "determinism": "json.dumps(indent=1), canonical key order (sort_keys segfaults gnpy's loader) — same inputs, same bytes",
    }
    (out_dir / "delta-record.json").write_text(
        json.dumps(record, sort_keys=True, indent=1) + "\n"
    )
    return record


def selfcheck() -> int:
    def check(name, cond, detail=""):
        print(
            f"  {'OK ' if cond else 'FAIL'} {name}"
            + (f" — {detail}" if detail and not cond else "")
        )
        return cond

    ok = True
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        canon = json.loads(CANONICAL_GNPY.read_text())
        # positive: +4 dB on L-R2-R4 changes ONLY that link's two direction fibers
        rec = make_variant(CANONICAL_GNPY, td / "v4", loss_coef_delta_db=4.0)
        var = json.loads((td / "v4" / "network.json").read_text())
        ok &= check(
            "two changes recorded (both directions)",
            len(rec["changes"]) == 2,
            str(rec["changes"]),
        )
        ok &= check(
            "targets are L-R2-R4 fibers, field loss_coef",
            all(
                "L-R2-R4" in c["element"] and c["field"] == "loss_coef"
                for c in rec["changes"]
            ),
        )
        # rebuild expectation: loss_coef += 4/80 = +0.05 per direction fiber
        ok &= check(
            "loss_coef delta = 4dB/80km each",
            all(abs(c["after"] - (c["before"] + 0.05)) < 1e-9 for c in rec["changes"]),
            str(rec["changes"]),
        )
        # every OTHER element identical; both changed ones are L-R2-R4 fibers
        diff = [
            (a["uid"], b["uid"])
            for a, b in zip(canon["elements"], var["elements"])
            if a != b
        ]
        ok &= check(
            "exactly the two L-R2-R4 fibers differ",
            len(diff) == 2 and all("L-R2-R4" in u for u, _ in diff),
            str(diff[:3]),
        )
        ok &= check("connections untouched", canon["connections"] == var["connections"])
        # determinism: same inputs -> identical bytes
        rec2 = make_variant(CANONICAL_GNPY, td / "v4-again", loss_coef_delta_db=4.0)
        ok &= check(
            "deterministic bytes (sha match)",
            rec["variant"]["sha256"] == rec2["variant"]["sha256"],
        )
        ok &= check(
            "delta record hashes both fixtures",
            bool(rec["canonical"]["sha256"]) and bool(rec["variant"]["sha256"]),
        )
        # zero delta = control: params unchanged
        rec0 = make_variant(CANONICAL_GNPY, td / "v0", loss_coef_delta_db=0.0)
        ok &= check("zero delta -> no changes recorded", rec0["changes"] == [])
        v0 = json.loads((td / "v0" / "network.json").read_text())
        ok &= check(
            "zero delta -> elements identical to canonical",
            v0["elements"] == canon["elements"],
        )
        # negative: unknown span rejected; NF knob fails loudly on diamond
        try:
            make_variant(
                CANONICAL_GNPY,
                td / "vbad",
                span_fragment="L-X9-Y9",
                loss_coef_delta_db=1.0,
            )
            ok &= check("unknown span rejected", False)
        except ValueError:
            ok &= check("unknown span rejected", True)
        try:
            make_variant(CANONICAL_GNPY, td / "vnf", edfa_nf_delta_db=2.0)
            ok &= check("edfa NF rejected on diamond fixture (no nf1/nf2)", False)
        except ValueError:
            ok &= check("edfa NF rejected on diamond fixture (no nf1/nf2)", True)
        # declared levels all generate (E1 sweep set)
        for lv in E1_LEVELS_DB:
            r = make_variant(CANONICAL_GNPY, td / f"lv{lv:g}", loss_coef_delta_db=lv)
            if lv == 0.0:
                ok &= check("level 0 = control (no changes)", r["changes"] == [])
            else:
                ok &= check(
                    f"level {lv:g} dB generated (2 fibers)",
                    len(r["changes"]) == 2
                    and r["changes"][0]["declared_total_db"] == lv,
                )
    print("VARIANT MODEL SELFCHECK:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--selfcheck", action="store_true")
    ap.add_argument("--canonical", default=str(CANONICAL_GNPY))
    ap.add_argument("--out", help="output directory for the variant artifact")
    ap.add_argument("--span", default=DEFAULT_SPAN)
    ap.add_argument(
        "--loss-delta-db",
        type=float,
        default=0.0,
        help="total dB added to the span's fiber loss",
    )
    ap.add_argument("--length-delta-km", type=float, default=0.0)
    ap.add_argument("--edfa-nf-delta-db", type=float, default=0.0)
    args = ap.parse_args(argv)
    if args.selfcheck:
        return selfcheck()
    if not args.out:
        ap.error("--out required (or --selfcheck)")
    rec = make_variant(
        Path(args.canonical),
        Path(args.out),
        args.span,
        args.loss_delta_db,
        args.length_delta_km,
        args.edfa_nf_delta_db,
    )
    print(json.dumps(rec, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
