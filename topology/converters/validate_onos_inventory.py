"""ONOS inventory structural validator — G3 scope (live ONOS loading is Phase 5/G5).

Usage: python3 topology/converters/validate_onos_inventory.py <inventory.json> <canonical.yaml>

Checks (all must hold; any failure => non-zero exit):
  1. embedded source_topology.sha256 == sha256 of the canonical fixture;
  2. device set == canonical nodes (ROADM) + terminals (TERMINAL), exact IDs;
  3. every device port == the canonical port map (degrees + add_drop), exact
     numbers/roles; terminal wdm_port matches;
  4. transceiver IDs/modes match the canonical terminals;
  5. link set == canonical links, exact IDs; source/target device+port match the
     canonical endpoints; directionality bidirectional; required annotations
     (inputPort/outputPort/fiber_length_km/amplifier_id) present;
  6. spectrum constraints match the canonical grid (slot centers derived);
  7. no orphan/unknown IDs anywhere.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from canonical import load_topology, sha256_file  # noqa: E402


def validate(inventory: dict, doc: dict, fixture_sha: str) -> list[str]:
    errors: list[str] = []

    src = inventory.get("source_topology") or {}
    if src.get("sha256") != fixture_sha:
        errors.append(
            f"source sha256 mismatch: inventory={src.get('sha256')} fixture={fixture_sha}"
        )
    if src.get("topology_id") != doc.get("topology_id") or src.get(
        "schema_version"
    ) != doc.get("schema_version"):
        errors.append(f"source topology identity mismatch: {src}")

    # --- devices -----------------------------------------------------------
    devices = {d.get("device_id"): d for d in inventory.get("devices", [])}
    exp_devices = {n["id"]: "ROADM" for n in doc["nodes"]}
    exp_devices.update({t["id"]: "TERMINAL" for t in doc["terminals"]})
    if set(devices) != set(exp_devices):
        errors.append(
            f"device set mismatch: extra={sorted(set(devices) - set(exp_devices))} missing={sorted(set(exp_devices) - set(devices))}"
        )
    for did, dtype in exp_devices.items():
        d = devices.get(did)
        if d is None:
            continue
        if d.get("onos_device_type") != dtype:
            errors.append(
                f"device {did}: type {d.get('onos_device_type')!r} != {dtype}"
            )

    node_by_id = {n["id"]: n for n in doc["nodes"]}
    for n in doc["nodes"]:
        d = devices.get(n["id"])
        if d is None:
            continue
        exp_ports = {}
        for e in n["ports"]["degrees"]:
            exp_ports[e["port"]] = ("degree", e["link"])
        for a in n["ports"]["add_drop"]:
            exp_ports[a["port"]] = ("add_drop", a["terminal"])
        live_ports = {
            p.get("port_number"): (
                p.get("role"),
                p.get("link_id") or p.get("terminal_id"),
            )
            for p in d.get("ports", [])
        }
        if live_ports != exp_ports:
            errors.append(
                f"device {n['id']}: port map {live_ports} != canonical {exp_ports}"
            )

    for t in doc["terminals"]:
        d = devices.get(t["id"])
        if d is None:
            continue
        if d.get("roadm_id") != t["node"]:
            errors.append(
                f"terminal {t['id']}: roadm_id {d.get('roadm_id')!r} != {t['node']!r}"
            )
        if d.get("wdm_port") != t["wdm_port"]:
            errors.append(
                f"terminal {t['id']}: wdm_port {d.get('wdm_port')!r} != {t['wdm_port']!r}"
            )
        live_trx = {tr.get("transceiver_id"): tr for tr in d.get("transceivers", [])}
        exp_trx = {tr["id"]: tr for tr in t["transceivers"]}
        if set(live_trx) != set(exp_trx):
            errors.append(
                f"terminal {t['id']}: transceiver set {sorted(live_trx)} != {sorted(exp_trx)}"
            )
        for tid, tr in exp_trx.items():
            l = live_trx.get(tid, {})
            if l.get("equipment_profile") != tr["equipment_profile"]:
                errors.append(f"transceiver {tid}: equipment_profile mismatch")
            if l.get("supported_modes") != tr["supported_modes"]:
                errors.append(f"transceiver {tid}: supported_modes mismatch")

    # --- links ---------------------------------------------------------------
    links = {l.get("link_id"): l for l in inventory.get("links", [])}
    exp_links = {l["id"]: l for l in doc["links"]}
    if set(links) != set(exp_links):
        errors.append(
            f"link set mismatch: extra={sorted(set(links) - set(exp_links))} missing={sorted(set(exp_links) - set(links))}"
        )
    for lid, cl in exp_links.items():
        l = links.get(lid)
        if l is None:
            continue
        (a, b) = cl["endpoints"][0], cl["endpoints"][1]
        if l.get("source") != {"device_id": a["node"], "port": a["port"]}:
            errors.append(f"link {lid}: source {l.get('source')} != canonical {a}")
        if l.get("target") != {"device_id": b["node"], "port": b["port"]}:
            errors.append(f"link {lid}: target {l.get('target')} != canonical {b}")
        if l.get("directionality") != "bidirectional":
            errors.append(
                f"link {lid}: directionality {l.get('directionality')!r} != bidirectional"
            )
        ann = l.get("annotations") or {}
        for key in ("inputPort", "outputPort", "fiber_length_km", "amplifier_id"):
            if key not in ann:
                errors.append(f"link {lid}: missing annotation {key}")
        if ann.get("amplifier_id") != cl["amplifier"]["id"]:
            errors.append(
                f"link {lid}: annotation amplifier_id {ann.get('amplifier_id')!r} != {cl['amplifier']['id']!r}"
            )
        if ann.get("fiber_length_km") != cl["fiber"]["length_km"]:
            errors.append(f"link {lid}: annotation fiber_length_km mismatch")
        if ann.get("inputPort") != {"deviceId": a["node"], "port": a["port"]}:
            errors.append(
                f"link {lid}: inputPort annotation != canonical source endpoint"
            )
        if ann.get("outputPort") != {"deviceId": b["node"], "port": b["port"]}:
            errors.append(
                f"link {lid}: outputPort annotation != canonical target endpoint"
            )

    # --- spectrum constraints -------------------------------------------------
    sp = doc["spectrum"]
    cons = inventory.get("spectrum_constraints") or {}
    exp_centers = [
        sp["start_frequency_hz"] + i * sp["channel_spacing_hz"]
        for i in range(sp["slot_count"])
    ]
    if cons.get("allowed_center_frequencies_hz") != exp_centers:
        errors.append("spectrum_constraints: allowed_center_frequencies_hz mismatch")
    for k in (
        "grid",
        "band",
        "band_range_hz",
        "slot_width_hz",
        "channel_spacing_hz",
        "slots_per_lightpath",
    ):
        if cons.get(k) != sp[k]:
            errors.append(
                f"spectrum_constraints: {k} mismatch ({cons.get(k)!r} != {sp[k]!r})"
            )

    # --- traffic ----------------------------------------------------------------
    if inventory.get("traffic") != doc.get("traffic"):
        errors.append("traffic block mismatch vs canonical")

    return errors


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(
            "usage: validate_onos_inventory.py <inventory.json> <canonical.yaml>",
            file=sys.stderr,
        )
        return 2
    inv_path, canon_path = argv
    with open(inv_path, encoding="utf-8") as f:
        inventory = json.load(f)
    doc = load_topology(canon_path)
    fixture_sha = sha256_file(canon_path)
    errors = validate(inventory, doc, fixture_sha)
    print(f"ONOS inventory structural validation: {inv_path}")
    print(f"  canonical fixture: {canon_path} sha256 {fixture_sha}")
    if errors:
        for e in errors:
            print(f"  FAIL: {e}")
        print(f"ONOS INVENTORY RESULT: FAIL ({len(errors)} errors)")
        return 1
    n_dev = len(inventory["devices"])
    n_link = len(inventory["links"])
    print(
        f"  devices: {n_dev} (ROADM+TERMINAL), links: {n_link}, ports/transceivers/annotations consistent with canonical model"
    )
    print("ONOS INVENTORY RESULT: PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
