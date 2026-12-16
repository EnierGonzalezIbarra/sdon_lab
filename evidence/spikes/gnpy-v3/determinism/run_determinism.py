#!/usr/bin/env python3
"""TASK-A4-001 step 8 (brief): determinism check.

Prove the QoT result is a deterministic function of (model set, topology,
request) — no hidden state, no run-to-run drift:

  W-intra : evaluate the same request twice in one process -> contracts and
            raw outputs must be identical.
  W-inter : evaluate the same request in two FRESH OS processes -> raw outputs
            must be byte-identical (rules out hash-seed / dict-order / import
           -order nondeterminism).
  CLI     : run gnpy-path-request twice on the same inputs -> JSON outputs must
            be identical (already observed in COMMANDS.md section 10; re-verified
            here against the project model).

Results: determinism/summary.json + the raw files it diffs.
"""

from __future__ import annotations

import filecmp
import json
import subprocess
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

REQUEST = {
    "request_id": "det-check",
    "source": "trx Lorient_KMA",
    "destination": "trx Vannes_KBE",
    "candidate_path": ["roadm Lorient_KMA", "roadm Vannes_KBE"],
    "spectrum": {"center_frequency_hz": 193.1e12, "slot_width_hz": 50e9},
    "transceiver": {"trx_type": "sdon-lab-trx", "trx_mode": "QPSK-32GBd-RX"},
    "tx_power_dbm": 0.0,
}

# inline runner for the fresh-process evaluations
RUNNER = (
    "import sys, json; sys.path.insert(0, {repo!r});"
    "from qot.worker import QoTEvaluator;"
    "ev = QoTEvaluator({eqpt!r}, {topo!r});"
    "req = json.loads({req!r});"
    "r = ev.evaluate(req, raw_out={out!r});"
    "print(json.dumps(r.to_dict(), sort_keys=True))"
)


def comparable(contract: dict) -> dict:
    return {k: v for k, v in contract.items() if k != "raw_result_file"}


def main() -> None:
    out = {"study": "TASK-A4-001 determinism (brief step 8)", "request": REQUEST}

    # --- W-intra: two evaluations in one process ------------------------- #
    ev = QoTEvaluator(EQPT, TOPO)
    c1 = ev.evaluate(dict(REQUEST), raw_out=HERE / "det-worker-run1-raw.json").to_dict()
    c2 = ev.evaluate(dict(REQUEST), raw_out=HERE / "det-worker-run2-raw.json").to_dict()
    intra_contract = comparable(c1) == comparable(c2)
    intra_raw = filecmp.cmp(
        HERE / "det-worker-run1-raw.json",
        HERE / "det-worker-run2-raw.json",
        shallow=False,
    )
    out["worker_intra_process"] = {
        "contracts_identical": intra_contract,
        "raw_files_byte_identical": intra_raw,
    }
    print(
        f"W-intra: contract identical={intra_contract} raw byte-identical={intra_raw}"
    )

    # --- W-inter: two fresh OS processes ---------------------------------- #
    proc_outs = []
    for i in (1, 2):
        raw = HERE / f"det-worker-proc{i}-raw.json"
        code = RUNNER.format(
            repo=str(REPO),
            eqpt=str(EQPT),
            topo=str(TOPO),
            req=json.dumps(REQUEST),
            out=str(raw),
        )
        subprocess.run(
            [str(REPO / ".venv" / "bin" / "python"), "-c", code],
            check=True,
            cwd=str(REPO),
            capture_output=True,
        )
        proc_outs.append(raw)
    inter_raw = filecmp.cmp(proc_outs[0], proc_outs[1], shallow=False)
    out["worker_inter_process"] = {"raw_files_byte_identical": inter_raw}
    print(f"W-inter: raw byte-identical={inter_raw}")

    # --- CLI: two gnpy-path-request runs ---------------------------------- #
    cli_outs = []
    for i in (1, 2):
        o = HERE / f"det-cli-run{i}.json"
        subprocess.run(
            [
                str(REPO / ".venv" / "bin" / "gnpy-path-request"),
                str(TOPO),
                str(REPO / "models" / "gnpy" / "service_spike.json"),
                "-e",
                str(EQPT),
                "-o",
                str(o),
            ],
            check=True,
            cwd=str(REPO),
            capture_output=True,
        )
        cli_outs.append(o)
    cli_identical = filecmp.cmp(cli_outs[0], cli_outs[1], shallow=False)
    out["cli"] = {"json_outputs_byte_identical": cli_identical}
    print(f"CLI: json byte-identical={cli_identical}")

    all_ok = intra_contract and intra_raw and inter_raw and cli_identical
    out["all_deterministic"] = all_ok
    (HERE / "summary.json").write_text(json.dumps(out, indent=2) + "\n")
    print("ALL DETERMINISTIC:", all_ok)
    if not all_ok:
        sys.exit(1)


if __name__ == "__main__":
    main()
