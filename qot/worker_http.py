"""TASK-A4-001: minimal project-owned QoT worker service — integration option (c).

A stdlib-only HTTP wrapper around the direct in-process evaluator (option (a),
qot.worker.QoTEvaluator). No new dependencies: http.server + json from the
standard library. Exposes one endpoint:

    POST /evaluate   body = QoT request JSON (see qot.worker.QoTEvaluator.evaluate)
                     200  -> QoT result contract JSON (qot.contract)
                     400  -> {"error": "..."} for QoTInputError / bad JSON
                     500  -> {"error": "..."} for unexpected failures

The network is designed ONCE at server start (warm worker); each request is a
single propagation. Evaluations are serialised by a lock (GNPy mutates element
state during propagation). This isolates the QoT computation from the caller's
process and language, at the cost of HTTP serialisation overhead (measured in
evidence/spikes/gnpy-v3/integration/).

Run:
    .venv/bin/python -m qot.worker_http --port 8077 \
        --eqpt models/gnpy/eqpt_config_spike.json \
        --topology evidence/spikes/gnpy-v3/inputs/meshTopologyExampleV2.json
"""

from __future__ import annotations

import argparse
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from qot.worker import QoTEvaluator, QoTInputError

_evaluator: QoTEvaluator | None = None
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

    def do_POST(self):  # noqa: N802
        if self.path != "/evaluate":
            self._send(404, {"error": f"no endpoint {self.path}"})
            return
        try:
            length = int(self.headers.get("Content-Length", 0))
            request = json.loads(self.rfile.read(length) or b"{}")
        except (ValueError, json.JSONDecodeError) as e:
            self._send(400, {"error": f"malformed JSON body: {e}"})
            return
        try:
            with _eval_lock:  # GNPy propagation mutates shared element state
                result = _evaluator.evaluate(request)
            self._send(200, result.to_dict())
        except QoTInputError as e:
            self._send(400, {"error": str(e)})
        except Exception as e:  # noqa: BLE001 - service boundary: never leak a stack
            self._send(500, {"error": f"{type(e).__name__}: {e}"})


def main() -> None:
    ap = argparse.ArgumentParser(description="SDON-lab QoT worker service (option c)")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8077)
    ap.add_argument("--eqpt", required=True)
    ap.add_argument("--topology", required=True)
    args = ap.parse_args()

    ev = build_evaluator(args.eqpt, args.topology)
    print(
        f"QoT worker ready on http://{args.host}:{args.port}/evaluate "
        f"(gnpy {ev.gnpy_version})",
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
