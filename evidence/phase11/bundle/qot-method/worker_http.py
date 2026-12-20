"""SDON lab QoT worker service — minimal project-owned HTTP surface (option (c)).

TASK-A4-001 spike, productionised in TASK-A4-002 (Phase 6). A stdlib-only HTTP
wrapper around the direct in-process evaluator (option (a), qot.worker.
QoTEvaluator). No new dependencies: http.server + json from the standard
library. Endpoints:

    POST /evaluate   body = QoT request JSON (qot.contract.QOT_REQUEST_SCHEMA)
                     200  -> QoT result contract JSON (qot.contract)
                     400  -> {"error": "..."} for QoTInputError / bad JSON /
                             contract violations
                     413  -> {"error": "..."} for bodies over MAX_BODY_BYTES
                     500  -> {"error": "..."} for unexpected failures
    GET  /health     200  -> {"status", "gnpy_version", "model_sha256",
                             "topology_sha256", "topology_id"} — readiness and
                             stale-worker detection for the orchestrator
                             (ADR-002 limitation 7: model changes need a worker
                             restart; callers must check the hashes).

The network is designed ONCE at server start (warm worker); each request is a
single propagation (two for directionality=bidirectional).

CONCURRENCY (documented design, A5 must respect it): evaluations are
SERIALISED by a module lock — GNPy mutates element state during propagation,
so there is no parallel QoT throughput from one warm worker. Throughput budget:
~2-4 ms per unidirectional evaluation on the 4-vCPU dev host (ADR-002 section
4); an admission pass over dozens of candidate paths stays well inside budget.

Run:
    .venv/bin/python -m qot.worker_http --port 8077 \
        --eqpt models/gnpy/eqpt_config.json \
        --topology topology/generated/gnpy/reference-diamond.network.json \
        [--results-dir evidence/phase6/raw]
"""

from __future__ import annotations

import argparse
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from qot.worker import QoTEvaluator, QoTInputError

# Bounded payloads: a QoT request is small JSON; anything larger is a misuse or
# an attack. 1 MiB is orders of magnitude above the largest legitimate request
# (a full C-band active_spectrum would still be a few KB).
MAX_BODY_BYTES = 1 << 20

_evaluator: QoTEvaluator | None = None
_results_dir: Path | None = None
# GNPy mutates element state (amp pin/gain, trx metrics) during propagation, so
# evaluations on the shared designed network MUST be serialised.
_eval_lock = threading.Lock()


def build_evaluator(eqpt: str, topology: str) -> QoTEvaluator:
    global _evaluator
    _evaluator = QoTEvaluator(eqpt, topology)
    return _evaluator


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):  # keep stderr quiet; benchmark measures time
        pass

    def _send(self, code: int, obj: dict) -> None:
        body = json.dumps(obj).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):  # noqa: N802
        if self.path != "/health":
            self._send(404, {"error": f"no endpoint {self.path}"})
            return
        ev = _evaluator
        self._send(
            200,
            {
                "status": "ok",
                "gnpy_version": ev.gnpy_version,
                "model_sha256": ev.model_sha256,
                "topology_sha256": ev.topology_sha256,
                "topology_id": ev.topology_id,
            },
        )

    def do_POST(self):  # noqa: N802
        if self.path != "/evaluate":
            self._send(404, {"error": f"no endpoint {self.path}"})
            return
        try:
            length = int(self.headers.get("Content-Length", 0))
        except ValueError:
            self._send(400, {"error": "invalid Content-Length"})
            return
        if length > MAX_BODY_BYTES:
            self._send(
                413,
                {
                    "error": f"request body {length} bytes exceeds limit {MAX_BODY_BYTES}"
                },
            )
            return
        try:
            request = json.loads(self.rfile.read(length) or b"{}")
        except (ValueError, json.JSONDecodeError) as e:
            self._send(400, {"error": f"malformed JSON body: {e}"})
            return
        try:
            raw_out = None
            if _results_dir is not None and isinstance(request, dict):
                rid = request.get("request_id")
                # request_id is contract-validated (^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$)
                # before evaluate() is called; the check here keeps the file name
                # safe even if validation ordering ever changes.
                if (
                    isinstance(rid, str)
                    and rid.replace("-", "").replace(".", "").isalnum()
                ):
                    raw_out = _results_dir / f"result-{rid}.json"
            with _eval_lock:  # GNPy propagation mutates shared element state
                result = _evaluator.evaluate(request, raw_out=raw_out)
            self._send(200, result.to_dict())
        except QoTInputError as e:
            self._send(400, {"error": str(e)})
        except Exception as e:  # noqa: BLE001 - service boundary: never leak a stack
            self._send(500, {"error": f"{type(e).__name__}: {e}"})


def main() -> None:
    global _results_dir
    ap = argparse.ArgumentParser(description="SDON-lab QoT worker service (option c)")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8077)
    ap.add_argument("--eqpt", required=True)
    ap.add_argument("--topology", required=True)
    ap.add_argument(
        "--results-dir",
        default=None,
        help="directory for per-request raw results (raw_result_file populated); "
        "unset -> raw_result_file stays null",
    )
    args = ap.parse_args()

    if args.results_dir:
        _results_dir = Path(args.results_dir)
        _results_dir.mkdir(parents=True, exist_ok=True)

    ev = build_evaluator(args.eqpt, args.topology)
    print(
        f"QoT worker ready on http://{args.host}:{args.port}/evaluate "
        f"(gnpy {ev.gnpy_version}, topology {ev.topology_id}, "
        f"model {ev.model_sha256[:12]}...)",
        file=sys.stderr,
    )
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
