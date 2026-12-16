"""GNPy target converter — canonical topology -> GNPy 3.0.1 network JSON.

Element conventions follow the pinned GNPy example networks
(evidence/spikes/gnpy-v3/inputs/meshTopologyExampleV2.json, sha256 2f0fe7d6...):
ROADMs are `Roadm` elements (baseline default variety), each site has a
`Transceiver` element, and each BIDIRECTIONAL physical span becomes TWO directed
fiber elements (`fiber <id> (A->B)` / `fiber <id> (B->A)`), each with its own
direction EDFA — the pinned example models 24 fibers as 12 physical pairs x 2
directions the same way. This keeps every canonical route traversable in both
directions for path computation.

Source topology version + SHA-256 cannot live in the network JSON itself: GNPy's
loader validates the file against the gnpy-network-topology YANG model and rejects
unknown top-level keys (verified empirically 2026-12-16; libyang LY_EVALID,
evidence/phase3/04-gnpy-load/). The embedding therefore goes to the sidecar
`*.network.provenance.json` produced by the same generation run.
"""

from __future__ import annotations

import json
from pathlib import Path

from .canonical import SCHEMA_VERSION, sha256_file


def _location(city: str) -> dict:
    # GNPy element metadata; coordinates are placeholders (0.0) — NOT physical
    # claims about any real site (recorded in the provenance sidecar).
    return {"city": city, "region": "", "latitude": 0.0, "longitude": 0.0}


def build_gnpy_network(doc: dict) -> dict:
    """Return the GNPy network JSON dict (loadable by gnpy.tools.json_io.load_network)."""
    elements: list[dict] = []
    connections: list[dict] = []

    nodes = doc["nodes"]
    for n in nodes:
        elements.append(
            {
                "uid": f"roadm {n['id']}",
                "type": "Roadm",
                "metadata": {"location": _location(n["site_label"])},
            }
        )
    for t in doc["terminals"]:
        elements.append(
            {
                "uid": f"trx {t['node']}",
                "type": "Transceiver",
                "metadata": {"location": _location(t["node"])},
            }
        )

    for l in doc["links"]:
        fib, amp = l["fiber"], l["amplifier"]
        a, b = l["endpoints"][0]["node"], l["endpoints"][1]["node"]
        # One directed chain per direction (pinned-example convention):
        # roadm A -> edfa(A->B) -> fiber(A->B) -> roadm B, and mirrored.
        for src, dst in ((a, b), (b, a)):
            elements.append(
                {
                    "uid": f"fiber {l['id']} ({src}->{dst})",
                    "type": "Fiber",
                    "type_variety": fib["fiber_type"],
                    "params": {
                        "length": fib["length_km"],
                        "length_units": "km",
                        "loss_coef": fib["loss_db_per_km"],
                        # GNPy fiber physics in SI units (baseline SSMF values; the
                        # validator guarantees canonical == baseline for SSMF):
                        "dispersion": fib["dispersion_ps_nm_km"]
                        * 1e-6,  # ps/(nm·km) -> s/m^2
                        "effective_area": fib["effective_area_m2"],
                        "pmd_coef": fib["pmd_coef"],
                        "con_in": fib["connector_loss_in_db"],
                        "con_out": fib["connector_loss_out_db"],
                    },
                    "metadata": {"location": {"latitude": 0.0, "longitude": 0.0}},
                }
            )
            elements.append(
                {
                    "uid": f"edfa {amp['id']} ({src}->{dst})",
                    "type": "Edfa",
                    "type_variety": amp["edfa_variety"],
                    "operational": {"gain_target": amp["gain_db"], "tilt_target": 0},
                    "metadata": {"location": _location(f"{src}-{dst} span")},
                }
            )
            connections.append(
                {
                    "from_node": f"roadm {src}",
                    "to_node": f"edfa {amp['id']} ({src}->{dst})",
                }
            )
            connections.append(
                {
                    "from_node": f"edfa {amp['id']} ({src}->{dst})",
                    "to_node": f"fiber {l['id']} ({src}->{dst})",
                }
            )
            connections.append(
                {
                    "from_node": f"fiber {l['id']} ({src}->{dst})",
                    "to_node": f"roadm {dst}",
                }
            )

    # Transceiver attachments (both directions, as in the pinned mesh example).
    for t in doc["terminals"]:
        nid = t["node"]
        connections.append({"from_node": f"roadm {nid}", "to_node": f"trx {nid}"})
        connections.append({"from_node": f"trx {nid}", "to_node": f"roadm {nid}"})

    return {
        "network_name": doc["topology_id"],
        "elements": elements,
        "connections": connections,
    }


def build_gnpy_provenance_sidecar(doc: dict, source_path: str | Path) -> dict:
    """Sidecar embedding source topology version + SHA-256 (GNPy rejects extra
    top-level keys in the network JSON itself — see module docstring)."""
    return {
        "artifact": "reference-diamond.network.json",
        "source_topology": {
            "topology_id": doc["topology_id"],
            "schema_version": doc["schema_version"],
            "sha256": sha256_file(source_path),
        },
        "generator": "topology/converters/to_gnpy.py (TASK-A2-001)",
        "gnpy_target_pin": "GNPy v3.0.1 (tag v3.0.1, commit fd32bf544310ac76172224bf2c2054a7d4e6d87a)",
        "notes": [
            "GNPy's loader (gnpy.tools.json_io.load_network) validates the network JSON against the gnpy-network-topology YANG model and rejects unknown top-level keys (libyang LY_EVALID; verified 2026-12-16), so source identity is embedded here instead of inside the network JSON.",
            "Element metadata locations are placeholders (latitude/longitude 0.0) — not physical site claims.",
            "Bidirectional canonical links are modelled as two directed fiber+EDFA chains, following the pinned example-network convention (meshTopologyExampleV2.json: 24 fibers = 12 physical pairs x 2 directions).",
        ],
    }


def generate(doc: dict, source_path: str | Path, out_dir: Path) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    net = build_gnpy_network(doc)
    side = build_gnpy_provenance_sidecar(doc, source_path)
    paths = [
        out_dir / "reference-diamond.network.json",
        out_dir / "reference-diamond.network.provenance.json",
    ]
    for p, obj in zip(paths, (net, side)):
        p.write_text(json.dumps(obj, indent=2) + "\n", encoding="utf-8")
    return paths
