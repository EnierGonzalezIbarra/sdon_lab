#!/usr/bin/env python3
"""TASK-A4-001 step 7 (brief): integration option comparison + latency.

Implements the SAME single-path QoT evaluation (trx Lorient_KMA -> trx
Vannes_KBE, 193.1 THz, 50 GHz, sdon-lab-trx/QPSK-32GBd-RX) three ways and
measures latency + robustness:

  (a) direct in-process API      qot.worker.QoTEvaluator.evaluate
  (b) CLI subprocess + JSON parse  gnpy-path-request (service_spike.json)
  (c) stdlib HTTP worker          qot.worker_http (wraps (a))

Latency protocol: N=10 timed iterations per option after a warm-up, plus a
cold-start measurement for (a) and (c) (process + import + network design).
Robustness probes: one malformed/invalid input per option.

Results: integration/summary.json + summary.md.
"""

from __future__ import annotations

import json
import socket
import statistics
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
sys.path.insert(0, str(REPO))

EQPT = REPO / "models" / "gnpy" / "eqpt_config_spike.json"
TOPO = (
    REPO / "evidence" / "spikes" / "gnpy-v3" / "inputs" / "meshTopologyExampleV2.json"
)
SERVICE = REPO / "models" / "gnpy" / "service_spike.json"
N = 10

REQUEST = {
    "request_id": "bench-single-path",
    "source": "trx Lorient_KMA",
    "destination": "trx Vannes_KBE",
    "candidate_path": ["roadm Lorient_KMA", "roadm Vannes_KBE"],
    "spectrum": {"center_frequency_hz": 193.1e12, "slot_width_hz": 50e9},
    "transceiver": {"trx_type": "sdon-lab-trx", "trx_mode": "QPSK-32GBd-RX"},
    "tx_power_dbm": 0.0,
}


def stats(times_ms: list[float]) -> dict:
    return {
        "n": len(times_ms),
        "mean_ms": round(statistics.mean(times_ms), 2),
        "median_ms": round(statistics.median(times_ms), 2),
        "min_ms": round(min(times_ms), 2),
        "max_ms": round(max(times_ms), 2),
    }


# ---------------------------------------------------------------- option (a) --
def bench_direct() -> dict:
    from qot.worker import QoTEvaluator

    t0 = time.perf_counter()
    ev = QoTEvaluator(EQPT, TOPO)  # includes load + SI design
    cold_ms = (time.perf_counter() - t0) * 1e3
    ev.evaluate(REQUEST)  # warm-up
    times = []
    for _ in range(N):
        t0 = time.perf_counter()
        ev.evaluate(REQUEST)
        times.append((time.perf_counter() - t0) * 1e3)
    # robustness: invalid mode must raise QoTInputError, not fabricate
    robust = "unknown"
    try:
        bad = dict(
            REQUEST, transceiver={"trx_type": "sdon-lab-trx", "trx_mode": "NOPE"}
        )
        ev.evaluate(bad)
        robust = "FAIL: no error raised"
    except Exception as e:  # noqa: BLE001
        robust = f"raised {type(e).__name__}: {str(e)[:80]}"
    return {
        "cold_start_ms": round(cold_ms, 1),
        "per_request": stats(times),
        "robustness_invalid_mode": robust,
    }


# ---------------------------------------------------------------- option (b) --
def bench_cli() -> dict:
    out = HERE / "cli-bench-output.json"
    times = []
    last_rc = None
    for i in range(N):
        o = out  # overwrite same path each run
        t0 = time.perf_counter()
        proc = subprocess.run(
            [
                str(REPO / ".venv" / "bin" / "gnpy-path-request"),
                str(TOPO),
                str(SERVICE),
                "-e",
                str(EQPT),
                "-o",
                str(o),
            ],
            capture_output=True,
            text=True,
            cwd=str(REPO),
        )
        times.append((time.perf_counter() - t0) * 1e3)
        last_rc = proc.returncode
    parsed = None
    if last_rc == 0 and out.exists():
        d = json.loads(out.read_text())
        resp = d["gnpy-path-computation:responses"]["response"][0]
        parsed = {
            m["metric-type"]: m.get("accumulative-value")
            for m in resp["path-properties"]["path-metric"]
        }
    # robustness: malformed service file -> non-zero exit / error
    bad = HERE / "cli-bench-bad.json"
    bad.write_text("{not json")
    proc = subprocess.run(
        [
            str(REPO / ".venv" / "bin" / "gnpy-path-request"),
            str(TOPO),
            str(bad),
            "-e",
            str(EQPT),
            "-o",
            str(HERE / "cli-bench-bad-out.json"),
        ],
        capture_output=True,
        text=True,
        cwd=str(REPO),
    )
    robust = f"exit={proc.returncode}; stderr_tail={proc.stderr.strip().splitlines()[-1][:100] if proc.stderr.strip() else '(none)'}"
    bad.unlink(missing_ok=True)
    note = (
        "CLI JSON carries SNR/OSNR metrics only; NO pre_fec_ber, q_margin_db or "
        "received_power_dbm -> option (b) cannot fill the plan 6.3 contract without "
        "recomputation. Also: N/M:null places the channel at the trx band edge, not "
        "an arbitrary centre frequency (see COMMANDS.md 6a)."
    )
    return {
        "per_request": stats(times),
        "parsed_cli_metrics": parsed,
        "robustness_malformed_service": robust,
        "contract_gap": note,
    }


# ---------------------------------------------------------------- option (c) --
def _wait_ready(port: int, timeout_s: float = 60.0) -> None:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                return
        except OSError:
            time.sleep(0.1)
    raise RuntimeError("HTTP worker did not become ready")


def bench_http() -> dict:
    port = 8097
    proc = subprocess.Popen(
        [
            str(REPO / ".venv" / "bin" / "python"),
            "-m",
            "qot.worker_http",
            "--port",
            str(port),
            "--eqpt",
            str(EQPT),
            "--topology",
            str(TOPO),
        ],
        cwd=str(REPO),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        t0 = time.perf_counter()
        _wait_ready(port)
        cold_ms = (time.perf_counter() - t0) * 1e3  # server process + import + design

        def post(body: bytes) -> tuple[int, dict]:
            req = urllib.request.Request(
                f"http://127.0.0.1:{port}/evaluate",
                data=body,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    return r.status, json.loads(r.read())
            except urllib.error.HTTPError as e:
                return e.code, json.loads(e.read())

        post(json.dumps(REQUEST).encode())  # warm-up
        times = []
        for _ in range(N):
            t0 = time.perf_counter()
            status, _ = post(json.dumps(REQUEST).encode())
            times.append((time.perf_counter() - t0) * 1e3)
            assert status == 200, f"HTTP {status}"
        # robustness: malformed body -> 400
        status_bad, body_bad = post(b"{not json")
        robust = f"malformed body -> HTTP {status_bad} {body_bad.get('error', '')[:60]}"
        return {
            "cold_start_ms": round(cold_ms, 1),
            "per_request": stats(times),
            "robustness_malformed_body": robust,
        }
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


def main() -> None:
    results = {
        "study": "TASK-A4-001 integration comparison (brief step 7)",
        "request": REQUEST,
        "iterations": N,
    }
    print("option (a) direct API ...")
    results["a_direct_api"] = bench_direct()
    print("  ", json.dumps(results["a_direct_api"]["per_request"]))
    print("option (b) CLI subprocess ...")
    results["b_cli_subprocess"] = bench_cli()
    print("  ", json.dumps(results["b_cli_subprocess"]["per_request"]))
    print("option (c) HTTP worker ...")
    results["c_http_worker"] = bench_http()
    print("  ", json.dumps(results["c_http_worker"]["per_request"]))

    (HERE / "summary.json").write_text(json.dumps(results, indent=2) + "\n")
    print("wrote summary.json")


if __name__ == "__main__":
    main()
