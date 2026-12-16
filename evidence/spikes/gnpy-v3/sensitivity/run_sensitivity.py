#!/usr/bin/env python3
"""TASK-A4-001 step 5 (brief): sensitivity study of the QoT worker.

Method (per brief): after designed_network(), mutate the network IN MEMORY
(no redesign), re-run propagation only, compare per-channel SNR/OSNR/q_margin
before/after.

Scenarios
  baseline                       : unmodified network
  fiber_loss_plus_0.1dB_per_km   : first span's fiber loss_coef + 0.0001 dB/m
                                   (+0.1 dB/km -> +6 dB on the 60 km span:
                                   graded, measurable degradation)
  fiber_loss_plus_1dB_per_km     : +1 dB/km on the same fiber (+60 dB on the
                                   span): EXTREME case; demonstrates the
                                   worker's RECEIVER_MODEL_UNDEFINED guard
                                   (no fabricated BER when GNPy's internal
                                   total SNR goes negative)
  edfa_nf_plus_2dB               : every Edfa on the candidate path gets
                                   nf1 += 2 dB and nf2 += 2 dB in its
                                   Model_vg -> computed NF +2 dB at any gain
                                   (nf_avg = lin2db(lin(nf1)+lin(nf2)/lin(g1a))
                                    scales by the same linear factor)

Note on magnitudes: the brief (step 5) requires confirming DIRECTION of
degradation for fibre attenuation and amplifier NF, not specific values.

Mode: QPSK-32GBd-RX-HS (SYNTHETIC high-sensitivity receiver profile, see
models/gnpy/README.md) so that q_margin reacts measurably; with the upstream
fixture profile the receiver noise dominates and q_margin barely moves
(observation recorded in summary).

Outputs (this directory): baseline-raw.json, <scenario>-raw.json (full worker
raw evidence), summary.json, summary.md.
"""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]  # evidence/spikes/gnpy-v3/sensitivity -> repo root
sys.path.insert(0, str(REPO))

from gnpy.core import elements  # noqa: E402
from qot.worker import QoTEvaluator  # noqa: E402

EQPT = REPO / "models" / "gnpy" / "eqpt_config_spike.json"
TOPO = (
    REPO / "evidence" / "spikes" / "gnpy-v3" / "inputs" / "meshTopologyExampleV2.json"
)

BASE_REQUEST = {
    "request_id": "sensitivity-lannion-rennes",
    "source": "trx Lannion_CAS",
    "destination": "trx Rennes_STA",
    # no ROADM at Stbrieuc: the intermediate site is an EDFA node pair;
    # candidate_path lists the ROADM hops (verified in raw path_elements)
    "candidate_path": ["roadm Lannion_CAS", "roadm Rennes_STA"],
    "spectrum": {"center_frequency_hz": 193.1e12, "slot_width_hz": 50e9},
    "transceiver": {"trx_type": "sdon-lab-trx", "trx_mode": "QPSK-32GBd-RX-HS"},
    "tx_power_dbm": 0.0,
}

METRICS = ("osnr_db", "gsnr_db", "pre_fec_ber", "q_margin_db", "received_power_dbm")


def loss_db_per_km(fiber: elements.Fiber) -> float:
    return float(np.asarray(fiber.params.loss_coef).ravel()[0] * 1e3)


def evaluate(ev: QoTEvaluator, scenario: str) -> dict:
    raw_out = HERE / f"{scenario}-raw.json"
    result = ev.evaluate(copy.deepcopy(BASE_REQUEST), raw_out=raw_out)
    raw = json.loads(raw_out.read_text())
    return {"contract": result.to_dict(), "path_elements": raw["path_elements"]}


def main() -> None:
    ev = QoTEvaluator(EQPT, TOPO)
    print(f"evaluator ready (gnpy {ev.gnpy_version}); designing network ...")

    baseline = evaluate(ev, "baseline")
    by_uid = {n.uid: n for n in ev.network.nodes()}
    path_els = [by_uid[uid] for uid in baseline["path_elements"]]
    fibers = [e for e in path_els if isinstance(e, elements.Fiber)]
    edfas = [e for e in path_els if isinstance(e, elements.Edfa)]
    assert fibers, "no fibers on candidate path"
    assert edfas, "no EDFAs on candidate path"
    print(f"path: {len(fibers)} spans, {len(edfas)} EDFAs")

    scenarios: dict[str, dict] = {"baseline": baseline}
    mutations: dict[str, list[dict]] = {}

    def fiber_scenario(name: str, delta_db_per_km: float) -> None:
        target = fibers[0]
        orig_loss = np.asarray(target.params.loss_coef).copy()
        before = loss_db_per_km(target)
        target.params._loss_coef = orig_loss + delta_db_per_km * 1e-3  # dB/m
        mutations[name] = [
            {
                "element": target.uid,
                "loss_db_per_km_before": before,
                "loss_db_per_km_after": loss_db_per_km(target),
                "span_km": float(target.params.length) / 1e3,
            }
        ]
        scenarios[name] = evaluate(ev, name)
        target.params._loss_coef = orig_loss  # restore

    # --- scenario 1: graded +0.1 dB/km on the first span (+6 dB on 60 km) -- #
    fiber_scenario("fiber_loss_plus_0.1dB_per_km", 0.1)

    # --- scenario 2: extreme +1 dB/km on the first span (+60 dB on 60 km) -- #
    fiber_scenario("fiber_loss_plus_1dB_per_km", 1.0)

    # --- scenario 3: +2 dB NF on every Edfa of the path ------------------ #
    saved = []
    for amp in edfas:
        nm = amp.params.nf_model
        assert nm is not None and hasattr(nm, "nf1"), (
            f"{amp.uid}: unexpected NF model {type(nm)}; script supports variable_gain only"
        )
        saved.append((amp, nm))
        amp.params.nf_model = nm._replace(nf1=nm.nf1 + 2.0, nf2=nm.nf2 + 2.0)
    mutations["edfa_nf_plus_2dB"] = [
        {
            "element": amp.uid,
            "nf1_db_before": nm.nf1,
            "nf1_db_after": nm.nf1 + 2.0,
            "nf2_db_before": nm.nf2,
            "nf2_db_after": nm.nf2 + 2.0,
        }
        for amp, nm in saved
    ]
    scenarios["edfa_nf_plus_2dB"] = evaluate(ev, "edfa_nf_plus_2dB")
    for amp, nm in saved:
        amp.params.nf_model = nm  # restore

    # --- restore check: baseline must reproduce exactly ------------------- #
    # (raw_result_file differs by construction: different output filename)
    rerun = evaluate(ev, "baseline-rerun")

    def comparable(contract: dict) -> dict:
        return {k: v for k, v in contract.items() if k != "raw_result_file"}

    restored_ok = comparable(rerun["contract"]) == comparable(baseline["contract"])
    print("restore check (baseline reproduces after mutations):", restored_ok)

    # --- summary ------------------------------------------------------------ #
    summary = {
        "study": "TASK-A4-001 sensitivity (brief step 5)",
        "request": BASE_REQUEST,
        "path_elements": baseline["path_elements"],
        "note": (
            "q_margin/BER use the SYNTHETIC high-sensitivity receiver profile "
            "QPSK-32GBd-RX-HS (models/gnpy/README.md); pre_fec_ber is recomputed "
            "by the worker with GNPy's own pinned ber_lin_ideal_transceiver "
            "(GNPy 3.0.1 does not export BER)."
        ),
        "restore_check_passed": restored_ok,
        "scenarios": {},
    }
    base_c = baseline["contract"]
    for name, sc in scenarios.items():
        c = sc["contract"]
        deltas = {}
        for m in METRICS:
            if c[m] is None or base_c[m] is None:
                deltas[m] = None
            else:
                deltas[m] = c[m] - base_c[m]
        summary["scenarios"][name] = {
            "contract": c,
            "deltas_vs_baseline": deltas,
            "mutations": mutations.get(name, []),
        }

    (HERE / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")

    lines = ["# Sensitivity study summary (TASK-A4-001 step 5)", ""]
    lines.append(f"Path: {' -> '.join(baseline['path_elements'])}")
    lines.append(
        f"Mode: {BASE_REQUEST['transceiver']['trx_mode']} (SYNTHETIC HS receiver)"
    )
    lines.append("")
    header = "| scenario | " + " | ".join(METRICS) + " | feasible |"
    lines.append(header)
    lines.append("|" + "---|" * (len(METRICS) + 2))
    for name, sc in summary["scenarios"].items():
        c = sc["contract"]
        cells = []
        for m in METRICS:
            v = c[m]
            d = sc["deltas_vs_baseline"][m]
            if v is None:
                cells.append("null")
            elif d is None:
                cells.append(f"{v:.4g}")
            else:
                cells.append(f"{v:.4g} ({d:+.4g})")
        lines.append(f"| {name} | " + " | ".join(cells) + f" | {c['feasible']} |")
    lines.append("")
    lines.append(f"restore check passed: {restored_ok}")
    lines.append("")
    lines.append("Mutations applied:")
    for name, muts in mutations.items():
        for m in muts:
            lines.append(f"- {name}: {json.dumps(m)}")
    (HERE / "summary.md").write_text("\n".join(lines) + "\n")
    print("wrote summary.json / summary.md")


if __name__ == "__main__":
    main()
