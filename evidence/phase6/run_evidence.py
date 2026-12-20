#!/usr/bin/env python3
"""TASK-A4-002 evidence runner: HTTP end-to-end + two-process snapshot stability.

Phase A starts the PRODUCTION HTTP service (qot.worker_http) as a real OS
subprocess and drives the declared route x mode matrix over HTTP (plan 6.3).
Phase B proves snapshot stability ACROSS PROCESSES: the same request with the
same active-service snapshot is evaluated in two fresh OS processes (fresh
workers, fresh designs) and the raw outputs are hash-compared byte-for-byte
(plan 6.4).

Writes/keeps:
  evidence/phase6/raw/result-<rid>.json        (worker-persisted raw results)
  evidence/phase6/raw/http-<rid>-response.json (HTTP response contracts)
  evidence/phase6/raw/snap-proc-{a,b}.json     (two-process raw outputs)

Run:  .venv/bin/python evidence/phase6/run_evidence.py 2>&1 | tee <logfile>
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
RAW = HERE / "raw"
RAW.mkdir(parents=True, exist_ok=True)

sys.path.insert(0, str(REPO))
from qot.contract import snapshot_sha256  # noqa: E402
from qot.worker import sha256_file  # noqa: E402

PORT = 8123
EQPT = REPO / "models" / "gnpy" / "eqpt_config.json"
TOPO = REPO / "topology" / "generated" / "gnpy" / "reference-diamond.network.json"
TOPO_SHA = sha256_file(TOPO)

PRIMARY = ["roadm R1", "roadm R2", "roadm R4"]
ALT = ["roadm R1", "roadm R3", "roadm R4"]


def request(
    rid: str,
    path: list[str],
    mode: str,
    direction: str = "unidirectional",
    active: list | None = None,
) -> dict:
    active = active or []
    return {
        "schema_version": 1,
        "request_id": rid,
        "topology_id": "diamond-v1",
        "topology_sha256": TOPO_SHA,
        "active_services_snapshot_sha256": snapshot_sha256(active),
        "source": "trx R1",
        "destination": "trx R4",
        "candidate_path": path,
        "spectrum": {"center_frequency_hz": 191350000000000.0, "slot_width_hz": 50e9},
        "transceiver_mode": f"sdon-lab-trx/{mode}",
        "directionality": direction,
        "tx_power_dbm": 0.0,
        "active_spectrum": active,
    }


def post(url: str, obj: dict) -> tuple[int, dict]:
    req = urllib.request.Request(
        url, data=json.dumps(obj).encode(), headers={"Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return resp.status, json.loads(resp.read())
    except urllib.error.HTTPError as e:  # noqa: BLE001
        return e.code, json.loads(e.read())


def phase_a() -> None:
    print("== Phase A: HTTP end-to-end (production service, real subprocess) ==")
    server = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "qot.worker_http",
            "--port",
            str(PORT),
            "--eqpt",
            str(EQPT),
            "--topology",
            str(TOPO),
            "--results-dir",
            str(RAW),
        ],
        cwd=str(REPO),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    base = f"http://127.0.0.1:{PORT}"
    try:
        # wait for readiness
        for _ in range(120):
            try:
                with urllib.request.urlopen(f"{base}/health", timeout=2) as r:
                    health = json.loads(r.read())
                break
            except OSError:
                time.sleep(0.5)
        else:
            raise SystemExit("worker did not become ready")
        print(f"health: {json.dumps(health, sort_keys=True)}")

        active = [
            {
                "frequency_hz": 191400000000000.0,
                "slot_width_hz": 50e9,
                "transceiver": {
                    "trx_type": "sdon-lab-trx",
                    "trx_mode": "QPSK-32GBd-RX-HS",
                },
                "tx_power_dbm": 0.0,
            },
            {
                "frequency_hz": 191450000000000.0,
                "slot_width_hz": 50e9,
                "transceiver": {
                    "trx_type": "sdon-lab-trx",
                    "trx_mode": "QPSK-32GBd-RX-HS",
                },
                "tx_power_dbm": 0.0,
            },
        ]
        matrix = [
            (
                "http-primary-qpsk-rx",
                request("http-primary-qpsk-rx", PRIMARY, "QPSK-32GBd-RX"),
            ),
            (
                "http-primary-qam16-rx",
                request("http-primary-qam16-rx", PRIMARY, "QAM16-32GBd-RX"),
            ),
            ("http-alt-qpsk-rx", request("http-alt-qpsk-rx", ALT, "QPSK-32GBd-RX")),
            ("http-alt-qam16-rx", request("http-alt-qam16-rx", ALT, "QAM16-32GBd-RX")),
            (
                "http-primary-qpsk-rx-bidir",
                request(
                    "http-primary-qpsk-rx-bidir",
                    PRIMARY,
                    "QPSK-32GBd-RX",
                    "bidirectional",
                ),
            ),
            (
                "http-loaded-qpsk-rx",
                request("http-loaded-qpsk-rx", PRIMARY, "QPSK-32GBd-RX", active=active),
            ),
        ]
        failures = 0
        for name, req in matrix:
            status, result = post(f"{base}/evaluate", req)
            out = RAW / f"{name}-response.json"
            out.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
            ok = status == 200 and result.get("feasible") is True
            failures += 0 if ok else 1
            print(
                f"{name:32s} HTTP {status} feasible={result.get('feasible')} "
                f"osnr={result.get('osnr_db')} gsnr={result.get('gsnr_db')} "
                f"ber={result.get('pre_fec_ber')} qm={result.get('q_margin_db')} "
                f"reasons={result.get('rejection_reasons')} -> {out.name}"
            )
        # OSNR-only mode demonstrates null semantics (no fabricated BER/Q)
        status, result = post(
            f"{base}/evaluate", request("http-osnr-only", PRIMARY, "QPSK-32GBd")
        )
        (RAW / "http-osnr-only-response.json").write_text(
            json.dumps(result, indent=2, sort_keys=True) + "\n"
        )
        nulls_ok = (
            status == 200
            and result["pre_fec_ber"] is None
            and result["q_margin_db"] is None
            and result["osnr_db"] is not None
        )
        failures += 0 if nulls_ok else 1
        print(
            f"{'http-osnr-only':32s} HTTP {status} feasible={result.get('feasible')} "
            f"osnr={result.get('osnr_db')} ber={result.get('pre_fec_ber')} "
            f"qm={result.get('q_margin_db')} null-semantics={'OK' if nulls_ok else 'BROKEN'}"
        )
        if failures:
            raise SystemExit(f"Phase A: {failures} request(s) failed")
        print(
            "Phase A: all requests satisfied the contract (feasible where expected; "
            "nulls semantic in OSNR-only mode)"
        )
    finally:
        server.terminate()
        server.wait(timeout=30)


CHILD = """
import json, sys
sys.path.insert(0, {repo!r})
from qot.worker import QoTEvaluator
req = json.loads({req!r})
ev = QoTEvaluator({eqpt!r}, {topo!r})
res = ev.evaluate(req, raw_out={raw_out!r})
print(json.dumps(res.to_dict(), sort_keys=True))
"""


def phase_b() -> None:
    print(
        "\n== Phase B: snapshot stability across two fresh OS processes (plan 6.4) =="
    )
    active = [
        {
            "frequency_hz": 191400000000000.0,
            "slot_width_hz": 50e9,
            "transceiver": {"trx_type": "sdon-lab-trx", "trx_mode": "QPSK-32GBd-RX-HS"},
            "tx_power_dbm": 0.0,
        },
        {
            "frequency_hz": 191450000000000.0,
            "slot_width_hz": 50e9,
            "transceiver": {"trx_type": "sdon-lab-trx", "trx_mode": "QPSK-32GBd-RX-HS"},
            "tx_power_dbm": 0.0,
        },
    ]
    req = request("snap-two-proc", PRIMARY, "QPSK-32GBd-RX-HS", active=active)
    print(
        f"request: snapshot_sha256={req['active_services_snapshot_sha256']} "
        f"({len(active)} active carriers)"
    )

    contracts, raws = [], []
    for tag in ("a", "b"):
        raw_out = RAW / f"snap-proc-{tag}.json"
        code = CHILD.format(
            repo=str(REPO),
            req=json.dumps(req),
            eqpt=str(EQPT),
            topo=str(TOPO),
            raw_out=str(raw_out),
        )
        proc = subprocess.run(
            [sys.executable, "-c", code], capture_output=True, text=True, cwd=str(REPO)
        )
        if proc.returncode != 0:
            raise SystemExit(f"child {tag} failed:\n{proc.stderr[-2000:]}")
        contracts.append(json.loads(proc.stdout))
        raws.append(raw_out.read_bytes())
        print(f"process {tag}: raw sha256={hashlib.sha256(raws[-1]).hexdigest()}")

    ha = hashlib.sha256(raws[0]).hexdigest()
    hb = hashlib.sha256(raws[1]).hexdigest()
    c_a = {k: v for k, v in contracts[0].items() if k != "raw_result_file"}
    c_b = {k: v for k, v in contracts[1].items() if k != "raw_result_file"}
    print(f"raw outputs byte-identical: {ha == hb}")
    print(f"contracts identical (minus output path): {c_a == c_b}")
    if ha != hb or c_a != c_b:
        raise SystemExit("snapshot stability FAILED across processes")
    print(
        "Phase B: same active-service snapshot -> same result, hash-proven "
        "across fresh processes"
    )


if __name__ == "__main__":
    phase_a()
    phase_b()
    print("\nEVIDENCE RUN COMPLETE")
