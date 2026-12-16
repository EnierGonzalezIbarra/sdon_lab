#!/usr/bin/env python3
"""reference-diamond-mn.py — GENERATED Mininet-Optical topology (do not edit).

Generator: topology/converters/to_mnoptical.py (TASK-A2-001). Regenerate with:
    ./scripts/labctl topology generate --target mininet-optical
Source topology: diamond-v1 (schema 1, sha256 f639873f8662c982c07ea357632845e7585e09a69015f4e4f972dd4b5a9fdfae).
Target runtime: mininet-optical 7ba048f4b91413baf1e0e916fa4d2bc3d963bea7 inside sdon-lab/optical-emulator:local.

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

SOURCE_TOPOLOGY_ID = "diamond-v1"
SOURCE_SHA256 = "f639873f8662c982c07ea357632845e7585e09a69015f4e4f972dd4b5a9fdfae"

EMBEDDED_JSON = '''{
  "topology_id": "diamond-v1",
  "schema_version": 1,
  "nodes": [
    {
      "name": "R1",
      "class": "ROADM"
    },
    {
      "name": "R2",
      "class": "ROADM"
    },
    {
      "name": "R3",
      "class": "ROADM"
    },
    {
      "name": "R4",
      "class": "ROADM"
    }
  ],
  "links": [
    {
      "endpoints": [
        [
          "R1",
          1
        ],
        [
          "R2",
          1
        ]
      ],
      "span_km": 80.0,
      "amplifier": {
        "name": "A-R1-R2",
        "target_gain_db": 16.0,
        "edfa_variety": "std_medium_gain"
      }
    },
    {
      "endpoints": [
        [
          "R2",
          2
        ],
        [
          "R4",
          1
        ]
      ],
      "span_km": 80.0,
      "amplifier": {
        "name": "A-R2-R4",
        "target_gain_db": 16.0,
        "edfa_variety": "std_medium_gain"
      }
    },
    {
      "endpoints": [
        [
          "R1",
          2
        ],
        [
          "R3",
          1
        ]
      ],
      "span_km": 100.0,
      "amplifier": {
        "name": "A-R1-R3",
        "target_gain_db": 20.0,
        "edfa_variety": "std_medium_gain"
      }
    },
    {
      "endpoints": [
        [
          "R3",
          2
        ],
        [
          "R4",
          2
        ]
      ],
      "span_km": 100.0,
      "amplifier": {
        "name": "A-R3-R4",
        "target_gain_db": 20.0,
        "edfa_variety": "std_medium_gain"
      }
    },
    {
      "endpoints": [
        [
          "R2",
          3
        ],
        [
          "R3",
          3
        ]
      ],
      "span_km": 40.0,
      "amplifier": {
        "name": "A-R2-R3",
        "target_gain_db": 8.0,
        "edfa_variety": "std_low_gain"
      }
    }
  ],
  "terminals": [
    {
      "name": "T-R1",
      "roadm": "R1",
      "wdm_port": 2,
      "transceivers": [
        {
          "name": "XPN-R1-1",
          "power_dbm": 0.0,
          "band": "C"
        }
      ]
    },
    {
      "name": "T-R2",
      "roadm": "R2",
      "wdm_port": 2,
      "transceivers": [
        {
          "name": "XPN-R2-1",
          "power_dbm": 0.0,
          "band": "C"
        }
      ]
    },
    {
      "name": "T-R3",
      "roadm": "R3",
      "wdm_port": 2,
      "transceivers": [
        {
          "name": "XPN-R3-1",
          "power_dbm": 0.0,
          "band": "C"
        }
      ]
    },
    {
      "name": "T-R4",
      "roadm": "R4",
      "wdm_port": 2,
      "transceivers": [
        {
          "name": "XPN-R4-1",
          "power_dbm": 0.0,
          "band": "C"
        }
      ]
    }
  ],
  "attachments": [
    {
      "roadm": "R1",
      "roadm_port": 3,
      "terminal": "T-R1",
      "terminal_port": 2,
      "span_m": 1.0
    },
    {
      "roadm": "R2",
      "roadm_port": 4,
      "terminal": "T-R2",
      "terminal_port": 2,
      "span_m": 1.0
    },
    {
      "roadm": "R3",
      "roadm_port": 4,
      "terminal": "T-R3",
      "terminal_port": 2,
      "span_m": 1.0
    },
    {
      "roadm": "R4",
      "roadm_port": 3,
      "terminal": "T-R4",
      "terminal_port": 2,
      "span_m": 1.0
    }
  ]
}'''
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
            self.addSwitch(n["name"], cls=ROADM, insertion_loss_dB=0.0)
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
            error(f"SMOKE FAIL: {f}\n")
        print(f"MN SMOKE RESULT: FAIL ({len(failures)} mismatches)")
        return 1
    print(f"MN SMOKE RESULT: PASS ({len(dump['nodes'])} nodes, {len(dump['links'])} bidirectional OpticalLinks verified: ports, spans, gains, transceivers)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
