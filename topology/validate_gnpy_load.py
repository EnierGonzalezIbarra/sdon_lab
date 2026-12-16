"""GNPy load-verification script — runs INSIDE the sdon-lab/gnpy:local image
(pinned GNPy 3.0.1 + A4 lock; no host-native installs).

Usage (from the repo root, on the host):
  docker run --rm -v "$PWD:/lab/repo:ro" --entrypoint python3 sdon-lab/gnpy:local \
    /lab/repo/topology/validate_gnpy_load.py \
    /lab/repo/models/gnpy/eqpt_config_spike.json \
    /lab/repo/topology/generated/gnpy/reference-diamond.network.json

Steps (the same load path `gnpy-path-request` / the QoT worker use):
  1. load_equipments_and_configs(eqpt)
  2. load_network(network_json, equipment)   <- the artifact under test
  3. designed_network(equipment, network)    <- SI-reference design (one-time step
     identical to gnpy-path-request's design phase)
  4. optional --request REQ.json: evaluate ONE path request through
     qot.worker.QoTEvaluator (bonus end-to-end check; NOT the G3 gate).

Exit 0 only if steps 1-3 succeed. Prints element/connection counts.
"""

from __future__ import annotations

import contextlib
import io
import json
import sys
from collections import Counter
from pathlib import Path


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(__doc__, file=sys.stderr)
        return 2
    eqpt_path, network_path = Path(argv[0]), Path(argv[1])
    request_path = None
    if "--request" in argv:
        request_path = Path(argv[argv.index("--request") + 1])

    from gnpy.tools.json_io import load_equipments_and_configs, load_network
    from gnpy.tools.worker_utils import designed_network

    equipment = load_equipments_and_configs(eqpt_path, [], [])
    print(f"STEP 1 OK: equipment loaded from {eqpt_path}")

    network = load_network(network_path, equipment)
    types = Counter(getattr(n, "__class__", type(n)).__name__ for n in network.nodes())
    n_conn = number_of_edges(network)
    print(
        f"STEP 2 OK: network loaded from {network_path}: "
        f"{len(network.nodes())} elements {dict(sorted(types.items()))}, {n_conn} connections"
    )

    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        _network, _req, _ref = designed_network(equipment, network)
    design_log = buf.getvalue()
    print("STEP 3 OK: designed_network (SI-reference design) completed")
    for line in design_log.strip().splitlines()[-12:]:
        print(f"  [design] {line}")

    if request_path is not None:
        # Bonus end-to-end check (not the G3 gate): one request through the
        # project QoT worker (same code path as the gnpy service).
        sys.path.insert(0, "/app")
        from qot.worker import QoTEvaluator

        request = json.loads(request_path.read_text())
        ev = QoTEvaluator(eqpt_path, network_path, design=False)
        result = ev.evaluate(request)
        print("BONUS: QoT evaluate on one request:")
        print(
            json.dumps(
                result if isinstance(result, dict) else result.__dict__,
                indent=2,
                default=str,
            )[:2000]
        )

    print("GNPY LOAD RESULT: PASS")
    return 0


def number_of_edges(network) -> int:
    try:
        return network.number_of_edges()
    except Exception:
        return sum(1 for _ in network.edges())


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
