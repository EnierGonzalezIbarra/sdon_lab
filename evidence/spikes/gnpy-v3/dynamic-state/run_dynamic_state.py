#!/usr/bin/env python3
"""TASK-A4-001 step 6 (brief): dynamic-state determination.

Question (plan §6.4): how are currently-active channels/spectrum represented
when evaluating an ADDITIONAL request, and what can the CLI not do?

Mechanism under test (the one proposed for the orchestrator): the worker takes
`active_spectrum` — the list of channels currently carrying traffic — merges
them with the candidate carrier into ONE initial spectrum, and GNPy computes
nonlinear interference against the true occupancy. Amplifier design is NOT
redone (the network was designed once on the SI reference); only propagation
sees the live load. This is the "network state carrying active channels"
option from the brief.

Scenarios (2-span path trx Lannion_CAS -> trx Rennes_STA, 125 km, where NLI
accumulates enough to move the candidate's GSNR; a 10 km span showed the
mechanism working but NLI too small to affect GSNR — recorded in summary.md):
  alone            : candidate only
  plus_one_active  : candidate + 1 active carrier 100 GHz above (adjacent-ish)
  plus_three_active: candidate + 3 active carriers around it

Expected: GSNR of the candidate degrades with occupancy (NLI grows);
OSNR-ASE (amplified noise) is occupancy-independent. CLI comparison
(gnpy-transmission-example --spectrum, and the absence of any state input on
gnpy-path-request) is documented in dynamic-state/summary.md.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
sys.path.insert(0, str(REPO))

from qot.worker import QoTEvaluator  # noqa: E402

EQPT = REPO / "models" / "gnpy" / "eqpt_config_spike.json"
TOPO = (
    REPO / "evidence" / "spikes" / "gnpy-v3" / "inputs" / "meshTopologyExampleV2.json"
)

MODE = "QPSK-32GBd-RX-HS"
FREQ = 193.1e12


def request(active_freqs: list[float]) -> dict:
    return {
        "request_id": f"dynamic-{'-'.join(f'{f / 1e12:.2f}' for f in active_freqs) or 'alone'}",
        "source": "trx Lannion_CAS",
        "destination": "trx Rennes_STA",
        "candidate_path": ["roadm Lannion_CAS", "roadm Rennes_STA"],
        "spectrum": {"center_frequency_hz": FREQ, "slot_width_hz": 50e9},
        "transceiver": {"trx_type": "sdon-lab-trx", "trx_mode": MODE},
        "tx_power_dbm": 0.0,
        "active_spectrum": [
            {
                "frequency_hz": f,
                "slot_width_hz": 50e9,
                "transceiver": {"trx_type": "sdon-lab-trx", "trx_mode": MODE},
                "tx_power_dbm": 0.0,
            }
            for f in active_freqs
        ],
    }


def main() -> None:
    ev = QoTEvaluator(EQPT, TOPO)
    scenarios = {
        "alone": [],
        "plus_one_active": [193.2e12],
        "plus_three_active": [193.0e12, 193.2e12, 193.3e12],
    }
    out = {"study": "TASK-A4-001 dynamic state (brief step 6)", "scenarios": {}}
    for name, freqs in scenarios.items():
        res = ev.evaluate(request(freqs), raw_out=HERE / f"worker-{name}-raw.json")
        raw = json.loads((HERE / f"worker-{name}-raw.json").read_text())
        cand = raw["propagated_spectrum"][raw["candidate_index"]]
        out["scenarios"][name] = {
            "active_frequencies_hz": freqs,
            "contract": res.to_dict(),
            "candidate_osnr_nli_db": cand["osnr_nli_db"],
            "active_carrier_report": raw["active_carrier_report"],
        }
        c = res.to_dict()
        print(
            f"{name:18s} gsnr={c['gsnr_db']:.4f} osnr={c['osnr_db']:.4f} "
            f"ber={c['pre_fec_ber']:.3e} q_margin={c['q_margin_db']:.4f} "
            f"nli_db={cand['osnr_nli_db']:.2f} feasible={c['feasible']}"
        )

    (HERE / "summary.json").write_text(json.dumps(out, indent=2) + "\n")
    print("wrote summary.json")


if __name__ == "__main__":
    main()
