"""HTTP surface tests for qot.worker_http (TASK-A4-002 production hardening).

Covers the plan 6.3 trust boundary at the service level:
  - GET /health (readiness + stale-worker detection hashes)
  - POST /evaluate happy path (contract-valid result)
  - 400 for malformed JSON / contract violations
  - 413 for oversized bodies (bounded payloads)
  - 404 for unknown endpoints
  - --results-dir persistence path (raw_result_file populated)

Run in-process (ThreadingHTTPServer on an ephemeral port) so the suite stays
inside the modest-footprint budget; the CLI wiring itself is a thin main().
Exception: test_first_call_osnr_only_fresh_worker_never_500 (TASK-A4-003)
deliberately spawns a real fresh worker subprocess — the regression IS the
cold first-call state, which no shared warm evaluator can reproduce.
"""

from __future__ import annotations

import copy
import json
import socket
import subprocess
import sys
import threading
import time
from http.server import ThreadingHTTPServer

import pytest
import urllib.error
import urllib.request

import qot.worker_http as wh
from conftest import EQPT, REPO, TOPO, make_request
from qot.contract import validate_result


@pytest.fixture(scope="module")
def server():
    """One warm evaluator + server for the whole module (design cost is paid once)."""
    from conftest import EQPT, TOPO

    ev = wh.build_evaluator(str(EQPT), str(TOPO))
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), wh.Handler)
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}", ev
    httpd.shutdown()
    httpd.server_close()


def _post(base: str, body: bytes) -> tuple[int, dict]:
    req = urllib.request.Request(
        f"{base}/evaluate", data=body, headers={"Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.status, json.loads(resp.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def test_health_reports_identity_hashes(server):
    base, ev = server
    with urllib.request.urlopen(f"{base}/health", timeout=10) as resp:
        assert resp.status == 200
        h = json.loads(resp.read())
    assert h["status"] == "ok"
    assert h["gnpy_version"] == ev.gnpy_version
    assert h["model_sha256"] == ev.model_sha256
    assert h["topology_sha256"] == ev.topology_sha256
    assert h["topology_id"] == ev.topology_id


def test_evaluate_happy_path_valid_contract(server):
    base, _ = server
    body = json.dumps(make_request(request_id="http-ok")).encode()
    status, result = _post(base, body)
    assert status == 200
    assert validate_result(result) == []
    assert result["request_id"] == "http-ok"
    assert result["feasible"] is True
    assert result["raw_result_file"] is None  # --results-dir unset


def test_evaluate_malformed_json_400(server):
    base, _ = server
    status, err = _post(base, b"{not json")
    assert status == 400
    assert "error" in err


def test_evaluate_contract_violation_400(server):
    base, _ = server
    bad = make_request()
    bad["topology_sha256"] = "0" * 64  # stale-worker guard
    status, err = _post(base, json.dumps(bad).encode())
    assert status == 400
    assert "topology_sha256 mismatch" in err["error"]


def test_evaluate_oversized_body_413(server):
    # Raw-socket: declare an oversized Content-Length; the handler rejects on
    # the header BEFORE reading the body, so we send no body at all and
    # half-close (clean FIN, no unread bytes server-side -> no RST risk).
    base, _ = server
    host, port = base.split("//")[1].split(":")
    s = socket.create_connection((host, int(port)), timeout=10)
    try:
        s.sendall(
            b"POST /evaluate HTTP/1.1\r\n"
            b"Host: localhost\r\n"
            b"Content-Length: 2000000\r\n"
            b"Content-Type: application/json\r\n\r\n"
        )
        s.shutdown(socket.SHUT_WR)
        resp = b""
        while True:
            chunk = s.recv(4096)
            if not chunk:
                break
            resp += chunk
        status_line = resp.split(b"\r\n", 1)[0]
        assert b" 413 " in status_line  # HTTP/1.0 default: version-agnostic check
        body = resp.split(b"\r\n\r\n", 1)[1]
        assert b"exceeds limit" in body
    finally:
        s.close()


def test_unknown_endpoint_404(server):
    base, _ = server
    try:
        urllib.request.urlopen(f"{base}/nope", timeout=10)
    except urllib.error.HTTPError as e:
        assert e.code == 404
    else:
        pytest.fail("expected 404")


def test_results_dir_persists_raw_output(server, tmp_path):
    base, _ = server
    original = wh._results_dir
    wh._results_dir = tmp_path
    try:
        req = make_request(request_id="http-raw")
        status, result = _post(base, json.dumps(req).encode())
        assert status == 200
        assert result["raw_result_file"] is not None
        raw_path = tmp_path / "result-http-raw.json"
        assert raw_path.exists()
        raw = json.loads(raw_path.read_text())
        assert raw["request"]["request_id"] == "http-raw"
        assert raw["model_sha256"] == result["model_sha256"]
        # the response contract carries model identity, not topology identity;
        # the raw file records both
        assert raw["topology_sha256"] == server[1].topology_sha256
        # same request again -> byte-identical raw persistence (determinism)
        status2, result2 = _post(base, json.dumps(req).encode())
        assert status2 == 200
        assert raw_path.read_bytes() == (tmp_path / "result-http-raw.json").read_bytes()
    finally:
        wh._results_dir = original


def test_results_dir_rejects_unsafe_request_id(server, tmp_path):
    # request_id with path-hostile characters must be rejected by the contract
    # before any file could be written (belt-and-braces in the handler too).
    base, _ = server
    req = make_request(request_id="http-raw2")
    req["request_id"] = "../escape"
    status, err = _post(base, json.dumps(req).encode())
    assert status == 400
    assert not any(tmp_path.iterdir())


def test_first_call_osnr_only_fresh_worker_never_500():
    """TASK-A4-003 regression: the FIRST request to a FRESH worker process is an
    OSNR-only (non-detailed_rx) mode, and it must return a valid typed result —
    never HTTP 500.

    Root cause: GNPy's Transceiver does not initialise ``raw_snr_tot`` (it is
    only assigned on the receiver-aware / detailed_rx path). The worker used to
    read it unconditionally, so on a fresh worker — where no detailed evaluation
    has run yet — the very first OSNR-only call raised
    ``AttributeError: 'Transceiver' object has no attribute 'raw_snr_tot'`` and
    the HTTP handler surfaced it as a 500. The fix references the attribute only
    on the detailed path (and treats absence as "not produced"), so an OSNR-only
    first call is served.

    This test drives a real fresh subprocess (not the shared warm evaluator) so
    the first-call state is genuinely cold.
    """
    import socket as _socket

    # ephemeral port, then release it for the child to bind
    probe = _socket.socket()
    probe.bind(("127.0.0.1", 0))
    port = probe.getsockname()[1]
    probe.close()

    proc = subprocess.Popen(
        [
            sys.executable,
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
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    base = f"http://127.0.0.1:{port}"
    try:
        # wait for readiness (network design runs once at start)
        for _ in range(120):
            try:
                urllib.request.urlopen(f"{base}/health", timeout=2).read()
                break
            except OSError:
                time.sleep(0.5)
        else:
            pytest.fail("fresh worker did not become ready")

        # FIRST request = OSNR-only mode (the exact TASK-A4-003 trigger)
        req = make_request(
            request_id="first-call-osnr",
            transceiver_mode="sdon-lab-trx/QPSK-32GBd",
        )
        status, result = _post(base, json.dumps(req).encode())
        assert status == 200, f"first OSNR-only call returned HTTP {status}: {result}"
        assert validate_result(result) == []
        assert result["request_id"] == "first-call-osnr"
        assert result["feasible"] is True
        # OSNR-only mode: OSNR produced, BER/Q null (never fabricated)
        assert result["osnr_db"] is not None
        assert result["pre_fec_ber"] is None
        assert result["q_margin_db"] is None
        assert result["rejection_reasons"] == []
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=30)
        except subprocess.TimeoutExpired:
            proc.kill()
