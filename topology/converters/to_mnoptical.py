"""Mininet-Optical target converter — canonical topology -> mn topology script +
machine-readable graph description.

API facts below were verified against the PINNED mininet-optical 7ba048f inside
the built emulator image (probe runs captured in evidence/phase3/05-mn-smoke/):

  * node.ports is {intf: port_number}; every node also has 'lo' at port 0.
  * OpticalLink(src, dst, port1=, port2=, spans=[L*km, (ampName, {params})]) —
    a trailing amplifier in `spans` compensates the span; amp names get a
    '<src>-<dst>-' prefix. Intra-site terminal attachments use spans=[1.0*m]
    (the pinned examples/singleroadm.py pattern for its t3 attachment).
  * OpticalLink(bidirectional=True) (the default) creates phyLink1 AND phyLink2;
    a unidirectional link has no phyLink2. The smoke asserts phyLink2 presence
    (bidirectionality tested, not assumed — plan Phase 4 limitations).
  * phyLinkN.spans: SpanTuple(span, amplifier); Span.length is in METRES
    (5 km -> 5000.0), Span.fibre_type defaults to 'SMF'; Amplifier.target_gain in dB.
  * Terminal transceivers live at node.model.transceivers (Transceiver objects
    with .id/.name/.operation_power in W).
  * mn's pexec requires os.environ['SHELL'] (A3 COMMANDS.md); the generated
    script sets a default itself.
  * mn deletes /tmp/*.log on every invocation — the script writes NO state
    under /tmp (dumps go to stdout).

Canonical-model mapping: the 5 fiber spans become 5 bidirectional OpticalLinks
(one per canonical link). Each terminal's add/drop attachment to its ROADM
becomes one 1 m bidirectional OpticalLink at the canonical ROADM add_drop port
and the terminal wdm port (attachment, NOT a fiber span: no amplifier, no
fiber physics claim).

DEFERRED TO PHASE 4 (stated, not boxed in): packet-side hosts/switches (only
"required by the chosen emulation mode", plan Phase 4 step 1), ROADM connect
rules, lightpath creation/monitoring, REST-driven operation. The mnoptical Span
physical model is upstream-fixed (SMF default; dispersion 1.67e-5 s/m^2,
nonlinear coefficient 1.27 W^-1 km^-1 hardcoded upstream — the dispersion value
coincides with the canonical baseline SSMF value); per-span fibre physics
tuning is a Phase 4 decision.
"""

from __future__ import annotations

import json
from pathlib import Path

from .canonical import sha256_file

ATTACHMENT_SPAN_M = 1.0  # intra-site attachment length (singleroadm.py pattern)


# --------------------------------------------------------------------------
# Expected-graph construction (single source for BOTH emitted artifacts)
# --------------------------------------------------------------------------


def build_expected_graph(doc: dict) -> dict:
    """Machine-readable expected graph: the smoke test asserts the LIVE mn
    topology against exactly this structure."""
    nodes = [{"name": n["id"], "class": "ROADM"} for n in doc["nodes"]]
    links = []
    for l in doc["links"]:
        a, b = l["endpoints"][0], l["endpoints"][1]
        links.append(
            {
                "endpoints": [[a["node"], a["port"]], [b["node"], b["port"]]],
                "span_km": l["fiber"]["length_km"],
                "amplifier": {
                    "name": l["amplifier"]["id"],
                    "target_gain_db": l["amplifier"]["gain_db"],
                    "edfa_variety": l["amplifier"]["edfa_variety"],
                },
            }
        )
    terminals = []
    attachments = []
    node_by_id = {n["id"]: n for n in doc["nodes"]}
    for t in doc["terminals"]:
        terminals.append(
            {
                "name": t["id"],
                "roadm": t["node"],
                "wdm_port": t["wdm_port"],
                "transceivers": [
                    {
                        "name": tr["id"],
                        "power_dbm": tr["tx_power_dbm"],
                        "band": doc["spectrum"]["band"],
                    }
                    for tr in t["transceivers"]
                ],
            }
        )
        # add/drop attachment: ROADM add_drop port <-> terminal wdm port.
        add_drop = next(
            e
            for e in node_by_id[t["node"]]["ports"]["add_drop"]
            if e["terminal"] == t["id"]
        )
        attachments.append(
            {
                "roadm": t["node"],
                "roadm_port": add_drop["port"],
                "terminal": t["id"],
                "terminal_port": t["wdm_port"],
                "span_m": ATTACHMENT_SPAN_M,
            }
        )
    return {
        "topology_id": doc["topology_id"],
        "schema_version": doc["schema_version"],
        "nodes": nodes,
        "links": links,
        "terminals": terminals,
        "attachments": attachments,
    }


# --------------------------------------------------------------------------
# mn topology script template (placeholders replaced; deterministic output)
# --------------------------------------------------------------------------

_TEMPLATE = '''#!/usr/bin/env python3
"""reference-diamond-mn.py — GENERATED Mininet-Optical topology (do not edit).

Generator: topology/converters/to_mnoptical.py (TASK-A2-001). Regenerate with:
    ./scripts/labctl topology generate --target mininet-optical
Source topology: @@SOURCE_ID@@ (schema @@SOURCE_SV@@, sha256 @@SOURCE_SHA@@).
Target runtime: mininet-optical @@MN_PIN@@ inside sdon-lab/optical-emulator:local.

Run inside the emulator container (host OVS socket + /lab/topology:ro mounted,
same pattern as compose.yaml):
    python3 /lab/topology/generated/mininet-optical/reference-diamond-mn.py
Modes:
    (default) smoke: start network -> dump live topology (JSON on stdout) ->
                verify against the embedded expected graph -> stop.
                Non-zero exit on ANY mismatch.
    --serve    additionally start the mnoptical REST server (binds localhost:8080
                INSIDE the container — runbook §5) and keep running (Phase 4 hook).

What this smoke ASSERTS (test, don't assume — plan Phase 4 limitations):
  * node set + classes (4 ROADM, 4 Terminal);
  * exactly 5 fiber links + 4 terminal attachments, each ONE bidirectional
    OpticalLink (phyLink2 present; NOT unidirectional links);
  * live port numbers equal the canonical port map (port mapping is a known
    mn integration-error source);
  * span lengths (metres) and per-span EDFA target gains;
  * terminal transceiver names (canonical transceiver IDs) + wdm ports.
What it DEFERS to Phase 4: packet-side hosts/switches, ROADM connect rules,
lightpath creation/monitoring/release, REST-driven operation. The mnoptical
Span physics is upstream-fixed (SMF default; see generator docstring).

NOTE: mn requires os.environ['SHELL'] (A3 COMMANDS.md) — default set below.
NOTE: mn deletes /tmp/*.log on every invocation — this script writes no state
under /tmp; dumps go to stdout.
"""

import json
import os
import sys

os.environ.setdefault("SHELL", "/bin/bash")

from mnoptical.dataplane import (Terminal, ROADM, OpticalLink,
                                 OpticalNet as Mininet, km, m, dB, dBm)
from mininet.topo import Topo
from mininet.log import setLogLevel, error
from mininet.clean import cleanup

SOURCE_TOPOLOGY_ID = "@@SOURCE_ID@@"
SOURCE_SHA256 = "@@SOURCE_SHA@@"

EMBEDDED_JSON = \'\'\'@@EMBEDDED@@\'\'\'
EXPECTED = json.loads(EMBEDDED_JSON)


class DiamondTopo(Topo):
    "reference-diamond: 4 ROADM sites + 1 terminal each + 5 bidirectional spans"

    def build(self):
        exp = EXPECTED
        # Optical nodes in canonical order (deterministic port assignment).
        for n in exp["nodes"]:
            if n["class"] != "ROADM":
                raise ValueError(f"unexpected node class {n['class']!r} in expected graph")
            # insertion_loss_dB comes from the FIXTURE (roadm_model.
            # insertion_loss_db, read at generation time — TASK-A2-003: no
            # hidden generator default). The declared value 0.0 dB is a
            # SYNTHETIC lab assumption with a §3.3 provenance record: the
            # mnoptical default (17 dB, pin 7ba048f) puts the reference
            # lightpath out of budget (gOSNR ~10.5 < 20 dB rx threshold);
            # 0 dB keeps it in budget under the canonical design rule
            # (amp target_gain = span loss). See
            # evidence/phase4/00-mode-declaration.md (finding 5).
            self.addSwitch(n["name"], cls=ROADM, insertion_loss_dB=@@ROADM_IL@@)
        for t in exp["terminals"]:
            txs = [(tr["name"], tr["power_dbm"] * dBm, tr["band"])
                   for tr in t["transceivers"]]
            self.addSwitch(t["name"], cls=Terminal, transceivers=txs,
                           monitor_mode="in")
        # Fiber links: explicit ports = canonical port map; one line EDFA per
        # span at the far end (target_gain = span loss, canonical design rule).
        for l in exp["links"]:
            (n1, p1), (n2, p2) = l["endpoints"]
            amp = l["amplifier"]
            spans = [l["span_km"] * km,
                     (amp["name"], {"target_gain": amp["target_gain_db"] * dB})]
            self.addLink(n1, n2, cls=OpticalLink, port1=p1, port2=p2, spans=spans)
        # Terminal add/drop attachments (intra-site, no amplifier).
        for a in exp["attachments"]:
            self.addLink(a["roadm"], a["terminal"], cls=OpticalLink,
                         port1=a["roadm_port"], port2=a["terminal_port"],
                         spans=[a["span_m"] * m])


def dump_live(net):
    "Structured dump of the LIVE topology (stdout evidence)."
    # net.values() also contains Monitor objects (terminal monitor_mode='in');
    # dump only real switches (everything with a .ports map).
    switches = [n for n in net.values() if hasattr(n, "ports")]
    nodes = []
    for n in sorted(switches, key=lambda x: x.name):
        ports = {str(pno): intf.name for intf, pno in n.ports.items() if pno > 0}
        rec = {"name": n.name, "class": type(n).__name__, "ports": ports}
        if isinstance(n, Terminal):
            rec["transceivers"] = [
                {"id": tr.id, "name": tr.name, "power_w": tr.operation_power}
                for tr in n.model.transceivers
            ]
        nodes.append(rec)
    links = []
    for link in net.links:
        n1, n2 = link.intf1.node, link.intf2.node
        p1, p2 = n1.ports[link.intf1], n2.ports[link.intf2]
        rec = {
            "endpoints": [[n1.name, p1], [n2.name, p2]],
            "type": type(link).__name__,
            "bidirectional": getattr(link, "phyLink2", None) is not None,
            "spans": [],
        }
        for phy in (link.phyLink1, getattr(link, "phyLink2", None)):
            if phy is None:
                continue
            rec["spans"].append({
                "direction": f"{phy.src_node.name}->{phy.dst_node.name}",
                "segments": [{
                    "length_m": st.span.length,
                    "fibre_type": st.span.fibre_type,
                    # mnoptical reports an absent span amplifier as [] (falsy), not None.
                    "amplifier": None if not st.amplifier else {
                        "name": st.amplifier.name,
                        "target_gain_db": st.amplifier.target_gain,
                    },
                } for st in phy.spans],
            })
        links.append(rec)
    return {
        "topology_id": SOURCE_TOPOLOGY_ID,
        "source_sha256": SOURCE_SHA256,
        "nodes": nodes,
        "links": links,
    }


def _match_link(dump_links, endpoints):
    "Find the unique live link with exactly the given endpoint pair."
    (e1, p1), (e2, p2) = endpoints
    out = []
    for rec in dump_links:
        (n1, lp1), (n2, lp2) = rec["endpoints"]
        if {n1, n2} == {e1, e2} and {(n1, lp1), (n2, lp2)} == {(e1, p1), (e2, p2)}:
            out.append(rec)
    return out


def _segment(rec, direction):
    for d in rec["spans"]:
        if d["direction"] == direction and d["segments"]:
            return d["segments"][0]
    return None


def verify(dump, failures):
    "Assert the live topology against the embedded expected graph."
    exp = EXPECTED
    # Node set + classes (ROADMs from exp["nodes"], terminals from exp["terminals"]).
    live_nodes = {n["name"]: n["class"] for n in dump["nodes"]}
    exp_nodes = {n["name"]: n["class"] for n in exp["nodes"]}
    exp_nodes.update({t["name"]: "Terminal" for t in exp["terminals"]})
    if live_nodes != exp_nodes:
        failures.append(f"node set/class mismatch: live={live_nodes} expected={exp_nodes}")

    # Fiber links: one bidirectional OpticalLink each, canonical ports/spans/gains.
    for l in exp["links"]:
        (en1, ep1), (en2, ep2) = l["endpoints"]
        matches = [r for r in _match_link(dump["links"], l["endpoints"])
                   if r["type"] == "OpticalLink" and r["bidirectional"]]
        if len(matches) != 1:
            failures.append(f"link {en1}-{en2}: expected exactly 1 bidirectional OpticalLink at canonical ports, got {len(matches)}")
            continue
        rec = matches[0]
        seg = _segment(rec, f"{en1}->{en2}")
        if seg is None:
            failures.append(f"link {en1}-{en2}: no {en1}->{en2} segment in dump")
            continue
        if abs(seg["length_m"] - l["span_km"] * 1000.0) > 1e-6:
            failures.append(f"link {en1}-{en2}: span length {seg['length_m']} m != {l['span_km']} km")
        amp = l["amplifier"]
        exp_name = f"{en1}-{en2}-{amp['name']}"
        a = seg["amplifier"]
        if a is None or a["name"] != exp_name or abs(a["target_gain_db"] - amp["target_gain_db"]) > 1e-9:
            failures.append(f"link {en1}-{en2}: amplifier {a} != expected {exp_name} @ {amp['target_gain_db']} dB")

    # Terminal attachments: bidirectional OpticalLink at canonical ports, 1 m span.
    for at in exp["attachments"]:
        endpoints = [[at["roadm"], at["roadm_port"]], [at["terminal"], at["terminal_port"]]]
        matches = [r for r in _match_link(dump["links"], endpoints)
                   if r["type"] == "OpticalLink" and r["bidirectional"]]
        if len(matches) != 1:
            failures.append(f"attachment {at['roadm']}-{at['terminal']}: expected exactly 1 bidirectional OpticalLink, got {len(matches)}")
            continue
        rec = matches[0]
        seg = _segment(rec, f"{at['roadm']}->{at['terminal']}")
        if seg is None or abs(seg["length_m"] - at["span_m"]) > 1e-9 or seg["amplifier"] is not None:
            failures.append(f"attachment {at['roadm']}-{at['terminal']}: segment {seg} != {at['span_m']} m without amplifier")

    # Total link count (no stray links).
    n_expected = len(exp["links"]) + len(exp["attachments"])
    if len(dump["links"]) != n_expected:
        failures.append(f"link count mismatch: live={len(dump['links'])} expected={n_expected}")

    # Per-node port sets: every declared port live; nothing undeclared (besides lo, excluded from dump).
    declared = {}
    for n in exp["nodes"]:
        declared[n["name"]] = set()
    for t in exp["terminals"]:
        declared[t["name"]] = set()
    for l in exp["links"]:
        (n1, p1), (n2, p2) = l["endpoints"]
        declared[n1].add(p1)
        declared[n2].add(p2)
    for at in exp["attachments"]:
        declared[at["roadm"]].add(at["roadm_port"])
        declared[at["terminal"]].add(at["terminal_port"])
    for n in dump["nodes"]:
        live = {int(k) for k in n["ports"]}
        want = declared.get(n["name"], set())
        if live != want:
            failures.append(f"node {n['name']}: live ports {sorted(live)} != declared {sorted(want)}")

    # Terminal transceivers (canonical transceiver IDs as mn transceiver names).
    for t in exp["terminals"]:
        rec = next((n for n in dump["nodes"] if n["name"] == t["name"]), None)
        if rec is None or "transceivers" not in rec:
            failures.append(f"terminal {t['name']}: missing from dump or no transceivers")
            continue
        live_trx = sorted(tr["name"] for tr in rec["transceivers"])
        exp_trx = sorted(tr["name"] for tr in t["transceivers"])
        if live_trx != exp_trx:
            failures.append(f"terminal {t['name']}: transceivers {live_trx} != expected {exp_trx}")


def main(argv):
    serve = "--serve" in argv
    cleanup()  # just in case (mn semantics; A3-proven)
    setLogLevel("info")
    topo = DiamondTopo()
    net = Mininet(topo=topo, controller=None)
    net.start()
    if serve:
        from mnoptical.rest import RestServer
        rest = RestServer(net)
        rest.start()
        print("MN SERVE MODE: REST server started (localhost:8080 inside container); idling", flush=True)
        import time
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            pass
        rest.stop()
    dump = dump_live(net)
    print("===MN-DUMP-BEGIN===")
    print(json.dumps(dump, indent=2))
    print("===MN-DUMP-END===")
    failures = []
    verify(dump, failures)
    net.stop()
    if failures:
        for f in failures:
            error(f"SMOKE FAIL: {f}\\n")
        print(f"MN SMOKE RESULT: FAIL ({len(failures)} mismatches)")
        return 1
    print(f"MN SMOKE RESULT: PASS ({len(dump['nodes'])} nodes, {len(dump['links'])} bidirectional OpticalLinks verified: ports, spans, gains, transceivers)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
'''


def render_script(doc: dict, source_path: str | Path) -> str:
    expected = build_expected_graph(doc)
    embedded = json.dumps(expected, indent=2)
    return (
        _TEMPLATE.replace("@@SOURCE_ID@@", doc["topology_id"])
        .replace("@@SOURCE_SV@@", str(doc["schema_version"]))
        .replace("@@SOURCE_SHA@@", sha256_file(source_path))
        .replace("@@MN_PIN@@", "7ba048f4b91413baf1e0e916fa4d2bc3d963bea7")
        # TASK-A2-003: ROADM insertion loss is a FIXTURE field (roadm_model),
        # not a generator constant — repr() keeps a valid Python float literal.
        .replace("@@ROADM_IL@@", repr(float(doc["roadm_model"]["insertion_loss_db"])))
        .replace("@@EMBEDDED@@", embedded)
    )


def generate(doc: dict, source_path: str | Path, out_dir: Path) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    py_path = out_dir / "reference-diamond-mn.py"
    json_path = out_dir / "reference-diamond-graph.json"
    py_path.write_text(render_script(doc, source_path), encoding="utf-8")
    # The graph JSON carries the same source identity block the script embeds.
    graph = build_expected_graph(doc)
    graph["source_topology"] = {
        "topology_id": doc["topology_id"],
        "schema_version": doc["schema_version"],
        "sha256": sha256_file(source_path),
    }
    json_path.write_text(json.dumps(graph, indent=2) + "\n", encoding="utf-8")
    return [py_path, json_path]
