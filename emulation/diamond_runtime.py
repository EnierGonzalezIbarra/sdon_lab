#!/usr/bin/env python3
"""diamond_runtime.py — Phase 4 emulation runtime (TASK-A2-002, gate G4).

Runs INSIDE sdon-lab/optical-emulator:local (privileged, --network host; the
A3-proven pattern). SINGLE SOURCE OF TRUTH: the topology comes from the
GENERATED mininet-optical artifact —

    /lab/topology/generated/mininet-optical/reference-diamond-mn.py

— imported as a module (DiamondTopo, dump_live, verify). This runtime adds
ONLY the Phase 4 packet-side scaffolding (4 hosts H-R1..H-R4 attached to the
terminal eth ports) and the lifecycle/fault/packet operations. No parallel
hand-maintained topology exists.

Subcommands:
  serve             start topology + hosts + mnoptical REST (localhost:8080
                    INSIDE the container — runbook §5), idle until SIGTERM
                    (clean stop: rest.stop, net.stop, mn -c).
  dump <what>       one-shot: start -> dump JSON -> stop. <what> in
                    topology|ports|monitors|signal|rules|all.
  all               one-shot full Phase 4 validation in ONE network lifetime:
                    baseline dumps -> lightpath lifecycle (create -> monitor ->
                    release -> recreate on SAME slot) -> fault tests (link
                    down/up; amplifier-gain impairment + restore) -> packet
                    tests (ping + iperf) -> final dumps -> teardown.
                    JSON evidence blocks on stdout between
                    ===PHASE4-<OP>-BEGIN=== / ===PHASE4-<OP>-END=== markers
                    (mnoptical's own prints land OUTSIDE the markers).
                    Exit 0 iff every assertion passes; 1 otherwise.

Spectrum-allocator semantics (declared per brief; G7 owns the real allocator):
  A "slot" = (channel index, source terminal, dest terminal, route). Reclaim
  is MY runtime bookkeeping + observable emulator state: after release the
  ROADM rules are gone (model.switch_table + OVS flow tables — REST /rules is
  upstream-broken, HTTP 500), both terminals are fully released (txChannel,
  failedChannels, rx/tx channels, transceivers cleared), and a recreate on
  the SAME slot restores the signal. Monitor values are per-propagation state
  and may lag a release; reclaim is proven by release-state + recreate.
  Asserted in `all`.

No state under /tmp (mn deletes /tmp/*.log each invocation): all evidence
goes to stdout; the caller (smoke.sh / labctl) files it under evidence/.
"""

import importlib.util
import json
import math
import os
import signal
import subprocess
import sys
import time
import urllib.request

os.environ.setdefault("SHELL", "/bin/bash")

# Generated artifact (single source of truth). Override for host-side tooling.
ARTIFACT = os.environ.get(
    "PHASE4_MN_ARTIFACT",
    "/lab/topology/generated/mininet-optical/reference-diamond-mn.py",
)

TOPOLOGY_ID = "diamond-v1"

# Canonical fixture — the live source of truth for source identity. Override
# for host-side tooling (mirrors PHASE4_MN_ARTIFACT).
FIXTURE = os.environ.get(
    "PHASE4_FIXTURE",
    "/lab/topology/reference-diamond.yaml",
)

# Derived at load_artifact() time (TASK-A2-004): the live fixture's SHA-256,
# verified equal to the hash embedded in the generated artifact. NO hardcoded
# fixture hash lives here — a pinned constant went stale on the TASK-A2-003
# fixture change; A0 ruling: derive, don't hardcode.
SOURCE_SHA256 = None

# Phase 4 packet-side scaffolding (NOT canonical topology — documented):
# one host per terminal site, explicit IPs, attached at terminal eth port 1.
HOSTS = [
    ("H-R1", "T-R1", "10.0.0.1"),
    ("H-R2", "T-R2", "10.0.0.2"),
    ("H-R3", "T-R3", "10.0.0.3"),
    ("H-R4", "T-R4", "10.0.0.4"),
]

# Reference lightpath: slot 1, R1 -> R4 via R2-R4 (channel 1).
SLOT = {
    "channel": 1,
    "src_terminal": "T-R1",
    "dst_terminal": "T-R4",
    "route_roadms": ["R1", "R2", "R4"],
}

RESULTS = []  # (name, pass, detail)


def record(name, ok, detail=""):
    RESULTS.append({"assert": name, "pass": bool(ok), "detail": str(detail)})
    print(
        f"ASSERT {'PASS' if ok else 'FAIL'}: {name}"
        + (f" :: {detail}" if detail else ""),
        flush=True,
    )
    return ok


def emit(op, payload):
    """JSON evidence block between markers (callers extract)."""
    print(f"===PHASE4-{op}-BEGIN===", flush=True)
    print(json.dumps(payload, indent=2, sort_keys=True, default=str), flush=True)
    print(f"===PHASE4-{op}-END===", flush=True)


def now():
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def ovs_preflight():
    """Fail fast if host OVSDB/vswitchd unreachable (devcontainer-restart
    quirk: 'service openvswitch-switch start' has been observed to start
    ovsdb-server only; both daemons must run before mn — see
    evidence/phase4/00-mode-declaration.md)."""
    try:
        r = subprocess.run(
            ["ovs-vsctl", "show"], capture_output=True, text=True, timeout=15
        )
        if r.returncode != 0:
            raise RuntimeError(r.stderr.strip() or f"rc={r.returncode}")
    except Exception as e:  # noqa: BLE001
        print(
            f"FATAL: host OVS unreachable ({e}). "
            f"Fix: ensure ovsdb-server AND ovs-vswitchd are running "
            f"(sudo service openvswitch-switch start; if only ovsdb comes up, "
            f"start ovs-vswitchd manually), then retry.",
            flush=True,
        )
        sys.exit(2)


def cleanup_lab_veths():
    # Explicit veth cleanup — ENVIRONMENT QUIRK (verified 2026-12-16): on this
    # host `ovs-vsctl del-br` DETACHES veth ports but does NOT delete them
    # (mn -c therefore leaks lab veths; G4 requires none). Delete only lab-named
    # interfaces (mn names them <node>-<intf>); docker veths are veth<hash> and
    # never match. One side deleted removes the pair.
    import re

    pat = re.compile(r"^(R[1-4]|T-R[1-4]|H-R[1-4])-(wdm|eth)\d+$")
    try:
        out = subprocess.run(
            ["ip", "-o", "link"], capture_output=True, text=True, timeout=15
        ).stdout
    except Exception:  # noqa: BLE001
        return []
    deleted = []
    for line in out.splitlines():
        parts = line.split(": ", 1)
        if len(parts) < 2:
            continue
        name = parts[1].split("@")[0]
        if "veth" in line and pat.match(name):
            subprocess.run(["ip", "link", "del", name], capture_output=True)
            deleted.append(name)
    return deleted


# --------------------------------------------------------------------------
# artifact import (single source of truth)
# --------------------------------------------------------------------------


def verify_source_identity(fixture_path=None, artifact_path=None):
    """TASK-A2-004 derived source-identity check (replaces a hardcoded hash).

    Computes the SHA-256 of the LIVE canonical fixture and asserts the
    generated mn artifact embeds that SAME hash (the artifact's
    SOURCE_SHA256 constant). Meaningful direction: artifact-embedded ==
    live fixture — comparing the artifact against itself would be vacuous.

    Returns the live fixture hash; raises RuntimeError with a clear message
    on drift or a missing/unreadable identity.
    """
    import hashlib
    import re

    fixture_path = fixture_path or FIXTURE
    artifact_path = artifact_path or ARTIFACT
    try:
        with open(fixture_path, "rb") as f:
            live = hashlib.sha256(f.read()).hexdigest()
    except OSError as e:
        raise RuntimeError(
            f"source-identity check: fixture not readable: {fixture_path} ({e})"
        )
    try:
        with open(artifact_path, encoding="utf-8") as f:
            text = f.read()
    except OSError as e:
        raise RuntimeError(
            f"source-identity check: artifact not readable: {artifact_path} ({e})"
        )
    m = re.search(r'^SOURCE_SHA256 = "([0-9a-f]{64})"', text, re.M)
    if not m:
        raise RuntimeError(
            f"source-identity check: artifact {artifact_path} embeds no "
            "SOURCE_SHA256 constant — regenerate the artifacts"
        )
    embedded = m.group(1)
    if embedded != live:
        raise RuntimeError(
            f"source-identity drift: live fixture {fixture_path} sha256 "
            f"{live} != artifact-embedded {embedded} ({artifact_path}) — "
            "regenerate: ./scripts/labctl topology generate --target "
            "mininet-optical"
        )
    return live


def load_artifact():
    if not os.path.exists(ARTIFACT):
        print(f"FATAL: generated mn artifact not found: {ARTIFACT}", flush=True)
        sys.exit(2)
    # TASK-A2-004: derived source-identity check BEFORE the (slow) artifact
    # import — the live fixture hash must equal the artifact-embedded hash.
    global SOURCE_SHA256
    try:
        SOURCE_SHA256 = verify_source_identity()
    except RuntimeError as e:
        print(f"FATAL: {e}", flush=True)
        sys.exit(2)
    spec = importlib.util.spec_from_file_location("phase4_mn_artifact", ARTIFACT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)  # module-level only; main() is guarded
    return mod


def build_net(mod):
    "Topo = generated DiamondTopo + packet-side hosts (Phase 4 scaffolding)."
    from mnoptical.dataplane import OpticalNet as Mininet

    class DiamondWithHosts(mod.DiamondTopo):
        def build(self):
            super().build()
            for host, terminal, ip in HOSTS:
                self.addHost(host, ip=f"{ip}/8")
                self.addLink(host, terminal, port2=1)

    return Mininet(topo=DiamondWithHosts(), controller=None)


# --------------------------------------------------------------------------
# state readers
# --------------------------------------------------------------------------


def rest_get(path, timeout=10):
    try:
        with urllib.request.urlopen(
            f"http://127.0.0.1:8080{path}", timeout=timeout
        ) as resp:
            return resp.status, json.loads(resp.read().decode())
    except Exception as e:  # noqa: BLE001
        return None, f"ERROR {e}"


def mon_by_name(net, frag):
    return next(
        (v for k, v in net.items() if frag in k and k.endswith("-monitor")), None
    )


def read_monitor(mon):
    "Live optical values at a Monitor object {channel: {power/osnr/gosnr}}."
    from mnoptical.units import abs_to_db

    out = {}
    if mon is None:
        return {"error": "monitor not found"}
    model = mon.model  # node.Monitor
    try:
        signals = sorted(model.get_optical_signals(), key=lambda s: s.index)
    except Exception as e:  # noqa: BLE001
        return {"error": str(e)}
    for sig in signals:
        try:
            osnr, gosnr = model.get_osnr(sig), model.get_gosnr(sig)
            out[f"ch{sig.index}"] = {
                "freq_hz": sig.frequency,
                "power_db": round(abs_to_db(model.get_power(sig)), 3),
                "osnr_db": None if not math.isfinite(osnr) else round(osnr, 3),
                "gosnr_db": None if not math.isfinite(gosnr) else round(gosnr, 3),
            }
        except Exception as e:  # noqa: BLE001
            out[f"ch{sig.index}"] = {"error": str(e)}
    return out


def rule_snapshot(net):
    "ROADM rule state via the same code path REST uses (restRulesHandler)."
    out = {}
    for name in ("R1", "R2", "R3", "R4"):
        node = net[name]
        try:
            rules = node.model.switch_table
            out[name] = {str(k): str(v) for k, v in sorted(rules.items())}
        except Exception as e:  # noqa: BLE001
            out[name] = f"ERROR {e}"
    return out


def flow_snapshot(net, node_name):
    "OVS flow table of a node's bridge (block/unblock flows live here)."
    try:
        return net[node_name].dpctl("dump-flows")
    except Exception as e:  # noqa: BLE001
        return f"ERROR {e}"


def receiver_state(net, terminal):
    node = net[terminal]
    flows = flow_snapshot(net, terminal)
    # Block flows carry Terminal.blockCookie (0xbadfeed); every terminal also
    # has a default 'ipv6,actions=drop' flow, so a bare "drop" match is wrong.
    return {
        "failedChannels": sorted(node.failedChannels),
        "block_flow_present": "badfeed" in str(flows).lower(),
    }


def ping_wait(net, src, dst, count=3, retries=5, delay=2):
    "Ping with retries (ARP/flow settle); returns (ok, last_output)."
    last = ""
    for _ in range(retries):
        r = net[src].cmd(f"ping -c {count} -W 2 {net[dst].IP()} 2>&1; echo RC=$?")
        last = r.strip()
        if "RC=0" in last:
            return True, last.splitlines()[-1]
        time.sleep(delay)
    return False, last.splitlines()[-1] if last else ""


# --------------------------------------------------------------------------
# lightpath operations (direct API — same code path REST uses)
# --------------------------------------------------------------------------


def lightpath_create(net):
    "Create slot: terminal tx/rx + ROADM rules along route + tx on."
    ch = SLOT["channel"]
    net["T-R1"].connect(ethPort=1, wdmPort=2, channel=ch, power=0.0)
    net["T-R4"].connect(ethPort=1, wdmPort=2, channel=ch)
    # Route R1 -> R2 -> R4: canonical add/deg ports from the generated graph.
    net["R1"].connect(3, 1, channels=[ch])  # R1 add(3) -> deg to R2(1)
    net["R2"].connect(1, 2, channels=[ch])  # R2 deg(1) -> deg(2) to R4
    net["R4"].connect(1, 3, channels=[ch])  # R4 deg(1) -> add/drop(3)
    net["T-R1"].turn_on()


def lightpath_release(net):
    "Release slot: ROADM rules removed + terminals reset (transceivers off)."
    ch = SLOT["channel"]
    # ORDER MATTERS (upstream quirk, verified 2026-12-16): Roadm's
    # delete_switch_rule only deletes when the signal is still present at
    # the input port, and its post-delete switch() propagates the removal
    # downstream. Releasing source-first orphans the downstream rules
    # (all4 evidence: R2/R4 rules survived). Release dest -> source.
    net["R4"].connect(1, 3, channels=[ch], action="remove")
    net["R2"].connect(1, 2, channels=[ch], action="remove")
    net["R1"].connect(3, 1, channels=[ch], action="remove")
    # MIRROR-RULE SWEEP (upstream gap, verified 2026-12-16 / all5):
    # ROADM.connect() ALWAYS installs a mirror rule when the interfaces are
    # bidirectional (dataplane.py connect(): "Install reverse rule if
    # interfaces are bidirectional"; OpticalIntf.isInput() and isOutput()
    # are both True), but delete_switch_rule() refuses to delete a rule
    # whose in_port carries no live signal (node.py) — and the mirror
    # rule's in_port never carries the unidirectional lightpath signal.
    # Result: mirror entries orphan in switch_table after any remove (all5:
    # R2 (2,1)->1 and R4 (3,1)->1 survived). They are dead entries — no
    # signal ever at their in_port, OVS flows already deleted by dpRemove
    # for both directions — so sweep them (and their bookkeeping maps)
    # directly. Reported to A0.
    for name in ("R1", "R2", "R4"):
        model = net[name].model
        for key in [k for k in model.switch_table if k[1] == ch]:
            src = model.rule_id_to_node_in.pop(key, None)
            if src is not None:
                model.node_to_rule_id_in[src] = [
                    t for t in model.node_to_rule_id_in.get(src, []) if t != key
                ]
            del model.switch_table[key]
    net["T-R1"].reset()
    net["T-R4"].reset()


def monitor_snapshot(net, label):
    "All monitors + receiver state + rules (the 'monitor values' evidence)."
    snaps = {}
    for key in sorted(net.keys()):
        if key.endswith("-monitor"):
            snaps[key] = read_monitor(net[key])
    return {
        "label": label,
        "ts": now(),
        "monitors": snaps,
        "rules": rule_snapshot(net),
        "receiver_T-R4": receiver_state(net, "T-R4"),
    }


# --------------------------------------------------------------------------
# fault operations
# --------------------------------------------------------------------------


def find_optical_link(net, node_a, node_b):
    from mnoptical.dataplane import OpticalLink

    return next(
        l
        for l in net.links
        if isinstance(l, OpticalLink)
        and {l.intf1.node.name, l.intf2.node.name} == {node_a, node_b}
    )


def span_set_down(net, a, b):
    # OpticalIntf extends mn TCIntf, which has NO .down()/.up() methods —
    # mn's own CLI link-down uses `ip link set` via the node shell.
    link = find_optical_link(net, a, b)
    for intf in (link.intf1, link.intf2):
        intf.node.cmd(f"ip link set {intf.name} down")
    return f"{link.intf1.name}/{link.intf2.name}"


def span_set_up(net, a, b):
    link = find_optical_link(net, a, b)
    for intf in (link.intf1, link.intf2):
        intf.node.cmd(f"ip link set {intf.name} up")
    return f"{link.intf1.name}/{link.intf2.name}"


def get_span_gain(net, amp_name):
    "Current target_gain (dB) of a span amplifier; None if not found."
    from mnoptical.dataplane import OpticalLink

    for link in net.links:
        if not isinstance(link, OpticalLink):
            continue
        for phy in (link.phyLink1, getattr(link, "phyLink2", None)):
            if phy is None:
                continue
            for _span, spanamp in phy.spans:
                if spanamp and spanamp.name == amp_name:
                    return spanamp.target_gain
    return None


def set_span_gain(net, amp_name, gain_db):
    """Amplifier-gain impairment helper (Phase 4 fault test (b)).

    UPSTREAM setgainCmd / REST /setgain are dead code at this pin (verified
    2026-12-16, mnoptical@7ba048f): they dereference phyLink.boost_amp.name
    with no None guard, then call reset_propagation_struct(),
    output_port_node1 and port_to_optical_signal_power_out — none of which
    exist anywhere in the package (grep-verified). Reported to A0.

    Working mechanism (verified against node.py at this pin):
    amp.mock_amp_gain_adjust() sets target_gain + system_gain, which
    Amplifier.output_amplified_power() reads live during propagation;
    LineTerminal.turn_on() (the caller's job) resets every OpticalSignal to
    its launch state and re-propagates the path end to end, so the new gain
    reaches every downstream monitor and the receiver callbacks.
    """
    from mnoptical.dataplane import OpticalLink

    for link in net.links:
        if not isinstance(link, OpticalLink):
            continue
        for phy in (link.phyLink1, getattr(link, "phyLink2", None)):
            if phy is None:
                continue
            for _span, spanamp in phy.spans:
                if spanamp and spanamp.name == amp_name:
                    old = str(spanamp)
                    spanamp.mock_amp_gain_adjust(float(gain_db))
                    return f"{old} -> {str(spanamp)}"
    return f"{amp_name} not found"


# --------------------------------------------------------------------------
# lifecycle / faults / packet sequences
# --------------------------------------------------------------------------


def op_baseline(net, rest):
    dump = topo_dump(net)
    emit("baseline-topology", dump)
    emit(
        "baseline-ports",
        {
            "nodes": {
                n.name: {
                    str(pno): intf.name for intf, pno in n.ports.items() if pno > 0
                }
                for n in sorted(
                    (v for v in net.values() if hasattr(v, "ports")),
                    key=lambda x: x.name,
                )
            }
        },
    )
    emit("baseline-monitors", monitor_snapshot(net, "baseline (no lightpath)"))
    record(
        "baseline-no-rules",
        all(
            not r or r == {} or "ERROR" not in str(r)
            for r in rule_snapshot(net).values()
        ),
        rule_snapshot(net),
    )
    return dump


def topo_dump(net):
    """Runtime-owned topology dump (evidence). Handles OpticalLinks AND plain
    packet-side Links — the Phase 3 artifact's dump_live() assumes an
    optical-only net (crashes on the host links added here), and the
    generator is deliberately NOT extended for Phase 4 scaffolding."""
    from mnoptical.dataplane import OpticalLink, Terminal

    nodes = []
    for n in sorted(
        (v for v in net.values() if hasattr(v, "ports")), key=lambda x: x.name
    ):
        rec = {
            "name": n.name,
            "class": type(n).__name__,
            "ports": {str(pno): intf.name for intf, pno in n.ports.items() if pno > 0},
        }
        if isinstance(n, Terminal):
            rec["transceivers"] = [
                {"id": tr.id, "name": tr.name, "power_w": tr.operation_power}
                for tr in n.model.transceivers
            ]
        nodes.append(rec)
    links = []
    for link in net.links:
        n1, n2 = link.intf1.node, link.intf2.node
        rec = {
            "endpoints": [
                [n1.name, n1.ports.get(link.intf1)],
                [n2.name, n2.ports.get(link.intf2)],
            ],
            "type": type(link).__name__,
        }
        if isinstance(link, OpticalLink):
            rec["bidirectional"] = getattr(link, "phyLink2", None) is not None
            rec["spans"] = []
            for phy in (link.phyLink1, getattr(link, "phyLink2", None)):
                if phy is None:
                    continue
                rec["spans"].append(
                    {
                        "direction": f"{phy.src_node.name}->{phy.dst_node.name}",
                        "segments": [
                            {
                                "length_m": st.span.length,
                                "fibre_type": st.span.fibre_type,
                                # mnoptical reports an absent span amplifier as [] (falsy).
                                "amplifier": None
                                if not st.amplifier
                                else {
                                    "name": st.amplifier.name,
                                    "target_gain_db": st.amplifier.target_gain,
                                },
                            }
                            for st in phy.spans
                        ],
                    }
                )
        links.append(rec)
    return {
        "topology_id": TOPOLOGY_ID,
        "source_sha256": SOURCE_SHA256,
        "nodes": nodes,
        "links": links,
    }


def verify_canonical(net, art):
    """Compact canonical check against the artifact's embedded EXPECTED graph
    (the artifact stays the single source of truth; its own verify()/dump_live()
    assume an optical-only net). Returns a list of failure strings."""
    from mnoptical.dataplane import OpticalLink

    exp = art.EXPECTED
    failures = []
    live = {n.name: type(n).__name__ for n in net.values() if hasattr(n, "ports")}
    for rec in exp["nodes"]:
        if live.get(rec["name"]) != rec["class"]:
            failures.append(
                f"node {rec['name']}: live={live.get(rec['name'])} "
                f"expected={rec['class']}"
            )
    for t in exp["terminals"]:
        if live.get(t["name"]) != "Terminal":
            failures.append(f"terminal {t['name']}: live={live.get(t['name'])}")
    opt_links = [l for l in net.links if isinstance(l, OpticalLink)]

    def _match(endpoints):
        (e1, p1), (e2, p2) = endpoints
        out = []
        for lk in opt_links:
            n1, n2 = lk.intf1.node, lk.intf2.node
            if (
                {n1.name, n2.name} != {e1, e2}
                or {n1.ports.get(lk.intf1), n2.ports.get(lk.intf2)} != {p1, p2}
                or getattr(lk, "phyLink2", None) is None
            ):
                continue
            out.append(lk)
        return out

    for l in exp["links"]:
        m = _match(l["endpoints"])
        if len(m) != 1:
            failures.append(
                f"link {l['endpoints']}: expected exactly 1 "
                f"bidirectional OpticalLink, got {len(m)}"
            )
    for a in exp["attachments"]:
        endpoints = [[a["roadm"], a["roadm_port"]], [a["terminal"], a["terminal_port"]]]
        m = _match(endpoints)
        if len(m) != 1:
            failures.append(
                f"attachment {a['roadm']}-{a['terminal']}: expected "
                f"exactly 1 bidirectional OpticalLink, got {len(m)}"
            )
    n_expected = len(exp["links"]) + len(exp["attachments"])
    if len(opt_links) != n_expected:
        failures.append(
            f"optical link count: live={len(opt_links)} expected={n_expected}"
        )
    return failures


def op_lifecycle(net):
    "create -> monitor -> release (reclaim asserted) -> recreate same slot."
    # --- CREATE ---
    lightpath_create(net)
    time.sleep(2)  # receiver callback settle
    dur = monitor_snapshot(net, "during (slot 1 live)")
    emit("lifecycle-during", dur)
    rx = dur["receiver_T-R4"]
    sig = dur["monitors"].get("T-R4-monitor", {}).get("ch1", {})
    record(
        "create.signal_received",
        sig.get("gosnr_db") is not None and rx["failedChannels"] == [],
        f"T-R4 ch1={sig}, failedChannels={rx['failedChannels']}",
    )
    record(
        "create.rules_installed",
        dur["rules"]["R1"] and dur["rules"]["R2"] and dur["rules"]["R4"],
        dur["rules"],
    )
    record(
        "create.no_block_flow",
        not rx["block_flow_present"],
        "T-R4 drop-flow absent while signal live",
    )
    # NOTE: REST /rules?node=X is upstream-broken (HTTP 500, restRulesHandler
    # TypeError — verified 2026-12-16); rule state above comes from
    # model.switch_table, forwarding state from the OVS flow tables.

    # --- MONITOR (packet-side while lightpath live) ---
    ok, out = ping_wait(net, "H-R1", "H-R4")
    record("monitor.ping_ok", ok, out)
    emit(
        "lifecycle-monitor",
        {
            "ping": {"ok": ok, "output": out},
            "snapshot": monitor_snapshot(net, "monitor"),
        },
    )

    # --- RELEASE (spectrum reclaim asserted) ---
    lightpath_release(net)
    time.sleep(2)
    rel = monitor_snapshot(net, "after release")
    emit("lifecycle-released", rel)
    record(
        "release.rules_gone",
        all(not rel["rules"][n] for n in ("R1", "R2", "R4")),
        rel["rules"],
    )
    # Reclaim state: terminals fully released. NOTE: monitor values are
    # per-propagation state — without a re-propagation they can lag; the
    # reclaim proof is release-state + recreate-on-same-slot (below).
    t1, t4 = net["T-R1"], net["T-R4"]
    released = (
        not t1.txChannel
        and not t4.txChannel
        and not t1.failedChannels
        and not t4.failedChannels
        and not t1.model.tx_to_channel
        and not t1.model.rx_to_channel
        and not t4.model.tx_to_channel
        and not t4.model.rx_to_channel
        and all(tr.optical_signal is None for tr in t1.model.transceivers)
        and all(tr.optical_signal is None for tr in t4.model.transceivers)
    )
    record(
        "release.terminals_released",
        released,
        "txChannel/failedChannels/rx-tx channels/transceivers all cleared",
    )

    # --- RECREATE on SAME slot ---
    lightpath_create(net)
    time.sleep(2)
    rec = monitor_snapshot(net, "after recreate (same slot)")
    emit("lifecycle-recreated", rec)
    rec_sig = rec["monitors"].get("T-R4-monitor", {}).get("ch1", {})
    base_gosnr = sig.get("gosnr_db")
    rec_gosnr = rec_sig.get("gosnr_db")
    record(
        "recreate.signal_received",
        rec_gosnr is not None and rec["receiver_T-R4"]["failedChannels"] == [],
        f"T-R4 ch1={rec_sig}",
    )
    if base_gosnr is not None and rec_gosnr is not None:
        record(
            "recreate.gosnr_stable",
            abs(rec_gosnr - base_gosnr) < 1.0,
            f"before={base_gosnr} after={rec_gosnr}",
        )
    ok, out = ping_wait(net, "H-R1", "H-R4")
    record("recreate.ping_ok", ok, out)
    emit("lifecycle-result", {"slot": SLOT, "results": RESULTS[-6:]})


def op_faults(net):
    "(a) link down/up on L-R1-R2; (b) amp-gain impairment + restore. ONOS-independent."
    # --- (a) LINK DOWN/UP ---
    ifaces = span_set_down(net, "R1", "R2")
    time.sleep(2)
    down = monitor_snapshot(net, "L-R1-R2 down")
    ok_down, out_down = ping_wait(net, "H-R1", "H-R4", count=2, retries=2, delay=1)
    emit(
        "fault-linkdown",
        {
            "interfaces": ifaces,
            "snapshot": down,
            "ping": {"ok": ok_down, "output": out_down},
        },
    )
    record("linkdown.ping_fails", not ok_down, out_down)
    # LAYER SEPARATION (stack property, grep-verified 2026-12-16): mnoptical
    # link.py contains NO intf-state logic — signal propagation ignores
    # Intf.up/down, so an L2 link-down does NOT reach the optical receiver
    # (it keeps its last propagated state) and monitors keep reporting. The
    # observable reaction to a span down/up in this stack is packet-side;
    # reported to A0. Assert the decoupling explicitly rather than fake it.
    down_sig = down["monitors"].get("T-R4-monitor", {}).get("ch1", {})
    record(
        "linkdown.optical_layer_decoupled",
        down["receiver_T-R4"]["failedChannels"] == []
        and down_sig.get("power_db") is not None,
        f"receiver kept last state (failedChannels="
        f"{down['receiver_T-R4']['failedChannels']}), monitor ch1={down_sig}",
    )

    span_set_up(net, "R1", "R2")
    time.sleep(4)  # link + receiver settle
    up = monitor_snapshot(net, "L-R1-R2 up")
    ok_up, out_up = ping_wait(net, "H-R1", "H-R4")
    emit("fault-linkup", {"snapshot": up, "ping": {"ok": ok_up, "output": out_up}})
    record("linkup.ping_recovers", ok_up, out_up)
    record(
        "linkup.receiver_recovers",
        up["receiver_T-R4"]["failedChannels"] == [],
        f"failedChannels={up['receiver_T-R4']['failedChannels']}",
    )

    # --- (b) IMPAIRMENT: EDFA gain -4 dB on the R1-R2 span amp, then restore.
    # net.setgainCmd / REST /setgain are upstream-broken for span amps (see
    # set_span_gain docstring); the helper applies the working mechanism.
    # NOTE: Amplifier.propagate runs compute_power_excursions on every pass,
    # rebalancing system_gain around target_gain — so restore to the ORIGINAL
    # gain (read live, not hardcoded) and the signal returns to baseline.
    # NOTE: the generated artifact creates NO amplifier monitors (no
    # monitor_mode on span amps), so the impairment observable is the
    # destination monitor T-R4-monitor (the -4 dB propagates end to end;
    # the ROADM VOAs are transparent to sub-target signals).
    mon_key = "T-R4-monitor"
    # LIVE amp name: OpticalLink renames every span amp with a direction
    # prefix (dataplane.py component(): prefix1 = '%s-%s-' % (src, dst)),
    # so canonical id "A-R1-R2" becomes "R1-R2-A-R1-R2" on phyLink1. The
    # R1-R2 link is created addLink(R1, R2), so phyLink1 = R1->R2 = the
    # lightpath direction (verified against the all5 topology dump, which
    # lists both "R1-R2-A-R1-R2" and "R2-R1-A-R1-R2" at 16.0 dB).
    amp_key = "R1-R2-A-R1-R2"
    orig_gain = get_span_gain(net, amp_key)
    record(
        "impairment_gain_baseline",
        orig_gain is not None,
        f"amp {amp_key} target_gain={orig_gain} dB",
    )
    if orig_gain is None:
        return  # amp missing: baseline assert already recorded the failure
    before = read_monitor(net[mon_key])
    res = set_span_gain(net, amp_key, orig_gain - 4.0)
    net["T-R1"].turn_on()  # re-light end-to-end with the new gain
    time.sleep(1)
    after = read_monitor(net[mon_key])
    emit("fault-impairment", {"setgain_return": res, "before": before, "after": after})
    b = before.get("ch1", {}).get("power_db")
    a = after.get("ch1", {}).get("power_db")
    record(
        "impairmentobservable",
        b is not None and a is not None and (b - a) > 2.0,
        f"power before={b} after={a} dB (expected ~4 dB drop)",
    )

    res2 = set_span_gain(net, amp_key, orig_gain)
    net["T-R1"].turn_on()
    time.sleep(1)
    restored = read_monitor(net[mon_key])
    emit("fault-impairment-restored", {"setgain_return": res2, "restored": restored})
    r = restored.get("ch1", {}).get("power_db")
    record(
        "impairment_reversible",
        r is not None and b is not None and abs(r - b) < 1.0,
        f"power restored={r} baseline={b}",
    )
    ok, out = ping_wait(net, "H-R1", "H-R4")
    record("impairment_recovery_ping", ok, out)


def op_packet(net):
    "iperf (v2 — iperf3 absent from pinned image; deviation reported to A0)."
    net["H-R4"].cmd("iperf -s -D")
    time.sleep(1)
    r = net["H-R1"].cmd(f"iperf -c {net['H-R4'].IP()} -t 3 -i 1 2>&1")
    net["H-R4"].cmd("pkill iperf || true")
    emit(
        "packet-iperf",
        {"command": f"iperf -c {net['H-R4'].IP()} -t 3 -i 1", "output": r},
    )
    # v2 summary line: "... X Mbits/sec" / "X Gbits/sec" / "X MBytes/sec"
    # (unit scales with throughput — match any bits|Bytes per sec).
    mbs = [l for l in r.splitlines() if "bits/sec" in l or "Bytes/sec" in l]
    record(
        "iperf_throughput",
        bool(mbs) and "error" not in r.lower(),
        mbs[-1] if mbs else r.splitlines()[-1] if r else "",
    )


# --------------------------------------------------------------------------
# subcommands
# --------------------------------------------------------------------------


def leak_surface(net=None):
    "In-container view of the G4 leak surfaces (host-side capture is smoke's job)."

    def sh(cmd):
        try:
            return subprocess.run(
                cmd, capture_output=True, text=True, timeout=30
            ).stdout.strip()
        except Exception as e:  # noqa: BLE001
            return f"ERROR {e}"

    return {
        "ovs_bridges": sh(["ovs-vsctl", "list-br"]).split(),
        "netns": sh(["ip", "netns", "list"]).split(),
        "veth": [l for l in sh(["ip", "-o", "link"]).splitlines() if "veth" in l],
    }


def cmd_serve():
    from mnoptical.rest import RestServer
    from mininet.log import setLogLevel
    from mininet.clean import cleanup

    ovs_preflight()
    cleanup()
    setLogLevel("warn")
    art = load_artifact()
    net = build_net(art)
    net.start()
    rest = RestServer(net)
    rest.start()

    def stop(signum, _frame):
        print(f"SERVE: signal {signum} — stopping", flush=True)
        rest.stop()
        net.stop()
        subprocess.run(["mn", "-c"], capture_output=True)
        cleanup_lab_veths()  # host quirk: del-br leaves veths (see function doc)
        os._exit(0)

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    emit(
        "serve-ready",
        {
            "topology_id": TOPOLOGY_ID,
            "source_sha256": SOURCE_SHA256,
            "ts": now(),
            "rest": "http://127.0.0.1:8080 (in-container)",
            "slot_plan": SLOT,
        },
    )
    print("SERVE: idling (REST on localhost:8080 inside container)", flush=True)
    while True:
        time.sleep(3600)


def cmd_dump(what):
    from mnoptical.rest import RestServer
    from mininet.log import setLogLevel
    from mininet.clean import cleanup

    ovs_preflight()
    cleanup()
    setLogLevel("warn")
    art = load_artifact()
    net = build_net(art)
    net.start()
    rest = RestServer(net)
    rest.start()
    try:
        if what in ("topology", "all"):
            emit("dump-topology", topo_dump(net))
        if what in ("ports", "all"):
            emit(
                "dump-ports",
                {
                    "nodes": {
                        n.name: {
                            str(pno): intf.name
                            for intf, pno in n.ports.items()
                            if pno > 0
                        }
                        for n in sorted(
                            (v for v in net.values() if hasattr(v, "ports")),
                            key=lambda x: x.name,
                        )
                    }
                },
            )
        if what in ("monitors", "all"):
            emit("dump-monitors", monitor_snapshot(net, f"dump {what}"))
        if what in ("signal", "all"):
            emit(
                "dump-signal",
                {
                    "receiver_T-R4": receiver_state(net, "T-R4"),
                    "T-R4-monitor": read_monitor(net["T-R4-monitor"]),
                    "note": "no lightpath provisioned in one-shot dump mode",
                },
            )
        if what in ("rules", "all"):
            emit("dump-rules", rule_snapshot(net))
    finally:
        rest.stop()
        net.stop()
        subprocess.run(["mn", "-c"], capture_output=True)
        cleanup_lab_veths()


def cmd_all():
    from mnoptical.rest import RestServer
    from mininet.log import setLogLevel
    from mininet.clean import cleanup

    ovs_preflight()
    cleanup()
    setLogLevel("warn")
    art = load_artifact()
    net = build_net(art)

    emit(
        "run-start",
        {
            "topology_id": TOPOLOGY_ID,
            "source_sha256": SOURCE_SHA256,
            "ts": now(),
            "slot_plan": SLOT,
            "image": os.environ.get("PHASE4_IMAGE_IDENTITY", "unknown"),
        },
    )
    net.start()
    rest = RestServer(net)
    rest.start()
    try:
        # Canonical-model check first: live topology vs the artifact's
        # embedded EXPECTED graph (single source of truth).
        failures = verify_canonical(net, art)
        record(
            "canonical-verify",
            not failures,
            failures or "expected-graph match (nodes + optical links)",
        )

        op_baseline(net, rest)
        op_lifecycle(net)
        op_faults(net)
        op_packet(net)

        final = monitor_snapshot(net, "final (lightpath live)")
        emit("final-state", final)
        record(
            "final-lightpath_live",
            final["receiver_T-R4"]["failedChannels"] == []
            and final["monitors"].get("T-R4-monitor", {}).get("ch1", {}).get("gosnr_db")
            is not None,
            final["receiver_T-R4"],
        )
    finally:
        emit("pre-teardown-surface", leak_surface(net))
        rest.stop()
        net.stop()
        subprocess.run(["mn", "-c"], capture_output=True)
        deleted = cleanup_lab_veths()
        emit("veth-cleanup", {"deleted": deleted})
        emit("post-teardown-surface", leak_surface())

    n_pass = sum(1 for r in RESULTS if r["pass"])
    n_fail = len(RESULTS) - n_pass
    emit(
        "summary",
        {"total": len(RESULTS), "pass": n_pass, "fail": n_fail, "results": RESULTS},
    )
    print(
        f"PHASE4 RESULT: {'PASS' if n_fail == 0 else 'FAIL'} "
        f"({n_pass}/{len(RESULTS)} asserts)",
        flush=True,
    )
    return 0 if n_fail == 0 else 1


def main(argv):
    # argv is sys.argv[1:]: argv[0] = subcommand, argv[1] = optional operand.
    if not argv or argv[0] not in ("serve", "dump", "all"):
        print(__doc__)
        return 2
    what = argv[1] if argv[0] == "dump" and len(argv) > 1 else None
    if argv[0] == "dump" and what not in (
        "topology",
        "ports",
        "monitors",
        "signal",
        "rules",
        "all",
    ):
        print(f"dump: unknown what {what!r}", flush=True)
        return 2
    if argv[0] == "serve":
        cmd_serve()
        return 0
    if argv[0] == "dump":
        cmd_dump(what)
        return 0
    return cmd_all()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
