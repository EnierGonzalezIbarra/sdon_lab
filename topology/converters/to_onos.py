"""ONOS target converter — canonical topology -> ONOS-facing inventory JSON.

Representation basis (A3 evidence, read-only):
  * adapters/onos/README.md — ONOS Link with optical annotations (inputPort/
    outputPort, channel/spectrum constraints); emulator nodes/links mapped onto
    ONOS device/link objects.
  * evidence/spikes/onos-mininet-optical/COMMANDS.md §3 — the historical
    opticalemulator driver's device-description shape verified present in
    ONOS 2.7.0: DefaultDeviceDescription ctor, Device.Type.ROADM,
    OchPortHelper.ochPortDescription(PortNumber, boolean, OduSignalType,
    boolean, OchSignal, SparseAnnotations), AnnotationKeys.PORT_IN/PORT_OUT/
    CHANNEL_ID.

This is the STRUCTURAL inventory representation for G3 (IDs consistent with the
canonical model, port model documented). Live ONOS registration is Phase 5/G5 —
not attempted here (task brief: "do not build the Phase 5 adapter").

Source topology version + SHA-256 embedded directly (this file has no external
schema constraint, unlike the GNPy network JSON).
"""

from __future__ import annotations

import json
from pathlib import Path

from .canonical import sha256_file

ONOS_TARGET = {
    "onos_version": "2.7.0",
    "port_model_basis": (
        "OchPortHelper.ochPortDescription + Device.Type.ROADM + DefaultDeviceDescription "
        "(verified present in ONOS 2.7.0; evidence/spikes/onos-mininet-optical/COMMANDS.md §3); "
        "link annotations inputPort/outputPort per adapters/onos/README.md"
    ),
    "note": "Structural inventory representation (G3). Live ONOS loading is Phase 5/G5.",
}


def build_onos_inventory(doc: dict, source_path: str | Path) -> dict:
    sp = doc["spectrum"]
    slot_centers = [
        sp["start_frequency_hz"] + i * sp["channel_spacing_hz"]
        for i in range(sp["slot_count"])
    ]
    spectrum_constraints = {
        "grid": sp["grid"],
        "band": sp["band"],
        "band_range_hz": sp["band_range_hz"],
        "slot_width_hz": sp["slot_width_hz"],
        "channel_spacing_hz": sp["channel_spacing_hz"],
        "allowed_center_frequencies_hz": slot_centers,
        "slots_per_lightpath": sp["slots_per_lightpath"],
    }

    devices = []
    node_by_id = {n["id"]: n for n in doc["nodes"]}
    for n in doc["nodes"]:
        ports = []
        for d in n["ports"]["degrees"]:
            ports.append(
                {
                    "port_number": d["port"],
                    "onos_port_type": "OCh",
                    "role": "degree",
                    "link_id": d["link"],
                }
            )
        for a in n["ports"]["add_drop"]:
            ports.append(
                {
                    "port_number": a["port"],
                    "onos_port_type": "OCh",
                    "role": "add_drop",
                    "terminal_id": a["terminal"],
                }
            )
        devices.append(
            {
                "device_id": n["id"],
                "onos_device_type": "ROADM",
                "site_label": n["site_label"],
                "ports": ports,
            }
        )
    for t in doc["terminals"]:
        devices.append(
            {
                "device_id": t["id"],
                "onos_device_type": "TERMINAL",
                "roadm_id": t["node"],
                "wdm_port": t["wdm_port"],
                "transceivers": [
                    {
                        "transceiver_id": tr["id"],
                        "equipment_profile": tr["equipment_profile"],
                        "supported_modes": tr["supported_modes"],
                        "default_mode": tr["default_mode"],
                        "tx_power_dbm": tr["tx_power_dbm"],
                    }
                    for tr in t["transceivers"]
                ],
            }
        )

    links = []
    for l in doc["links"]:
        (a, b) = l["endpoints"][0], l["endpoints"][1]
        links.append(
            {
                "link_id": l["id"],
                "type": "optical",
                "directionality": l["directionality"],
                "source": {"device_id": a["node"], "port": a["port"]},
                "target": {"device_id": b["node"], "port": b["port"]},
                "annotations": {
                    # ONOS annotation keys per adapters/onos/README.md / historical driver:
                    "inputPort": {"deviceId": a["node"], "port": a["port"]},
                    "outputPort": {"deviceId": b["node"], "port": b["port"]},
                    "fiber_length_km": l["fiber"]["length_km"],
                    "amplifier_id": l["amplifier"]["id"],
                },
                "spectrum_constraints_ref": "top-level spectrum_constraints",
            }
        )

    return {
        "schema": "sdon-lab-onos-inventory/1",
        "source_topology": {
            "topology_id": doc["topology_id"],
            "schema_version": doc["schema_version"],
            "sha256": sha256_file(source_path),
        },
        "onos_target": ONOS_TARGET,
        "spectrum_constraints": spectrum_constraints,
        "devices": devices,
        "links": links,
        "traffic": doc["traffic"],
    }


def generate(doc: dict, source_path: str | Path, out_dir: Path) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    p = out_dir / "reference-diamond-inventory.json"
    inv = build_onos_inventory(doc, source_path)
    p.write_text(json.dumps(inv, indent=2) + "\n", encoding="utf-8")
    return [p]
