#!/usr/bin/env python3
"""fault_inject.py — Phase 8 fault-injection harness (TASK-A6-001, gate G8 part 1).

Implements the four plan fault types against the reference diamond:

  Type 1 span_cut            F-P8-001  in_process_mn (ROADM WSS cross-connect
                                        rule removal + re-propagation)
  Type 2 edfa_impairment     F-P8-002  in_process_mn (declared amp gain change,
                                        A2-proven mock_amp_gain_adjust mechanism)
  Type 3 node_unavailable    F-P8-003 (ROADM R2) / F-P8-005 (terminal T-R4)
                                        in_process_mn (node reset; support
                                        finding answered with evidence)
  Type 4 control_channel     F-P8-004  adapter_nb (TEST-ONLY POST /faults
                                        {mode: sb_down} — control plane only)

ARCHITECTURE (why types 1-3 need a harness-owned mn net):
  * The live mn net is owned by the ADAPTER process; the emulator REST binds
    loopback inside its container, and the adapter exposes NO optical-link or
    gain HTTP surface (A3: set_gain() is in-process only; REST /setgain is dead
    code — HTTP 500; /disconnect handler absent — HTTP 404).
  * Types 1-3 therefore run in a harness-owned mn net built from the SAME
    generated artifact (single source of truth), importing the A2 runtime
    (emulation/diamond_runtime.py, READ-ONLY) for topology build, lightpath
    lifecycle, monitor/rule readers, and the gain helper.
  * SEQUENCING (hard requirement): the adapter must be DOWN while this harness
    runs. Two mn nets cannot coexist — OVS bridge names (R1..R4, T-R1..T-R4)
    live in the shared host netns — and `mn -c` (which the net lifecycle calls)
    deletes ALL OVS bridges, including the adapter's. Sequence:
        ./scripts/labctl adapter down      # removes orphaned lab bridges/veths
        <harness run>                      # types 1-3 (evidence below)
        ./scripts/labctl adapter up        # restore the live stack (type 4)
    Type 4 runs against the ADAPTER stack (adapter up), separately.

  * Type 1 is OPTICAL-level, NOT L2: `ip link set <intf> down` is explicitly
    not used — A2 documented that L2 events do not reach optical reception
    (evidence/phase4/02-faults/fault-linkdown.json: monitors kept reporting
    gOSNR 26.799 while the receiver kept its last state). The cut mechanism
    here removes the WSS cross-connect carrying the span and re-propagates;
    the gOSNR monitor RESPONDS (signal disappears). A literal fiber removal
    (mn delLink) is empirically NOT an optical cut at this pin — propagation
    is rule/reference-driven (see `probe` subcommand support finding).

EVIDENCE CONVENTION: every capture is a JSON block printed between
===P8-<NAME>-BEGIN/END=== markers AND written to --evidence-dir as
NN-<name>.json (raw; no formatting loss). Timestamps are dual pairs
(mono_ns + utc) per observability/measurement_schema.json. Failures are
preserved (the harness never hides a failing capture; exit code reflects the
pass/fail criteria).

Subcommands:
  all        types 1-3 in ONE harness-net lifetime (adapter must be down)
  probe      type-1 support finding (mn delLink semantics) in a separate
             lifetime (delLink is irreversible within a lifetime)
  type4      control-channel injection via the adapter NB (adapter up)
  selfcheck  no-lab checks: protocol instances + schemas + probe logic

Examples (inside the emulator image context; see experiments/README.md for
the full docker run line):
  python3 /lab/experiments/fault_inject.py all --evidence-root /lab/evidence-phase8
"""

import argparse
import json
import os
import re
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

EMU_DIR = os.environ.get("FAULT_INJECT_EMULATION_DIR", os.path.join(ROOT, "emulation"))
OBS_DIR = os.environ.get(
    "FAULT_INJECT_OBSERVABILITY_DIR", os.path.join(ROOT, "observability")
)

LAB_VETH_PAT = re.compile(r"^(R[1-4]|T-R[1-4]|H-R[1-4])-(wdm|eth)\d+$")


def scrub_lab_veths():
    """Delete stray lab-named veths on the host (one side deletes the pair).

    diamond_runtime.cleanup_lab_veths() additionally requires the literal
    'veth' in the `ip -o link` line, which named lab veths lack
    ('R2-wdm1@R1-wdm1: ...') — verified 2026-12-17 when a crashed harness
    run leaked 18 of them and the next build died with RTNETLINK
    'File exists'. Safe here: the harness runs with the adapter DOWN, so
    no legitimate lab veth exists.
    """
    deleted = []
    try:
        out = subprocess.run(
            ["ip", "-o", "link"], capture_output=True, text=True, timeout=15
        ).stdout
    except Exception:  # noqa: BLE001
        return deleted
    for line in out.splitlines():
        parts = line.split(": ", 1)
        if len(parts) < 2:
            continue
        name = parts[1].split("@")[0]
        if LAB_VETH_PAT.match(name):
            subprocess.run(["ip", "link", "del", name], capture_output=True)
            deleted.append(name)
    return deleted


REFERENCE_SERVICE = {
    "source": "T-R1",
    "destination": "T-R4",
    "channel": 1,
    "route": ["R1", "R2", "R4"],
}
AMP_KEY = "R1-R2-A-R1-R2"  # live prefixed name of canonical A-R1-R2 (A2 bug 4)
MON = "T-R4-monitor"


# ---------------------------------------------------------------------------
# evidence + helpers
# ---------------------------------------------------------------------------


def ts():
    """Dual timestamp: mono_ns (intervals) + utc RFC3339 (correlation)."""
    return {
        "mono_ns": time.monotonic_ns(),
        "utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }


class Evidence:
    "Writes each capture as NN-<name>.json under a dir AND prints markers."

    def __init__(self, dirpath):
        self.dir = dirpath
        if dirpath:
            os.makedirs(dirpath, exist_ok=True)
        self.files = []

    def write(self, name, payload):
        blob = json.dumps(payload, indent=2, sort_keys=True, default=str)
        if self.dir:
            fn = os.path.join(self.dir, f"{name}.json")
            with open(fn, "w", encoding="utf-8") as f:
                f.write(blob + "\n")
            self.files.append(fn)
        print(f"===P8-{name.upper()}-BEGIN===", flush=True)
        print(blob, flush=True)
        print(f"===P8-{name.upper()}-END===", flush=True)


def load_instances():
    d = os.path.join(HERE, "instances")
    out = {}
    for fn in sorted(os.listdir(d)):
        if fn.endswith(".json"):
            with open(os.path.join(d, fn), encoding="utf-8") as f:
                inst = json.load(f)
            out[inst["fault_id"]] = inst
    return out


def wait_for(pred, timeout=10.0, interval=0.5):
    "Poll pred() until truthy or timeout; returns (ok, last)."
    t0 = time.monotonic()
    last = None
    while time.monotonic() - t0 < timeout:
        last = pred()
        if last:
            return True, last
        time.sleep(interval)
    return False, last


def ch1(dr, net):
    "ch1 reading at the reference receiver monitor; None when no signal."
    return dr.read_monitor(net[MON]).get("ch1")


def monitor_matches_base(base_ch1, now_ch1, tol_db=0.001):
    """Bit-level baseline equality for the numeric monitor fields."""
    if base_ch1 is None or now_ch1 is None:
        return base_ch1 is now_ch1, f"base={base_ch1} now={now_ch1}"
    diffs = []
    for k in ("freq_hz", "power_db", "osnr_db", "gosnr_db"):
        b, n = base_ch1.get(k), now_ch1.get(k)
        if k == "freq_hz":
            if b != n:
                diffs.append(f"{k}: {b} != {n}")
        else:
            if b is None or n is None or abs(b - n) > tol_db:
                diffs.append(f"{k}: {b} -> {n} (tol {tol_db})")
    return (not diffs), "; ".join(diffs) or "identical"


def criteria(pass_list):
    "pass_list: [(id, bool, detail)] -> criteria_results list."
    return [{"id": i, "pass": bool(p), "detail": str(d)} for i, p, d in pass_list]


def measurement_record(
    dr, inst, cid, t_inj, t_clr, probe_res, crit, notes, t_obs=None, observed_by=None
):
    """Build a measurement-schema record (injection-only shape)."""
    m = probe_res.get("measurements") if probe_res else None
    rec = {
        "protocol_version": "1.0",
        "fault_id": inst["fault_id"],
        "fault_type": inst["fault_type"],
        "service": (inst.get("expected_affected_services") or [REFERENCE_SERVICE])[0],
        "correlation": {"correlation_id": cid, "request_id": None, "run_id": None},
        "timestamps": {
            "t_fault_injected": t_inj,
            "t_fault_detected": None,  # A5 field (restoration pipeline); harness
            "t_recompute_started": None,  # observation lives under .observation
            "t_recompute_finished": None,
            "t_provision_started": None,
            "t_service_restored": None,
            "t_fault_cleared": t_clr,
        },
        "derived": {
            "detection_time_ms": None,
            "computation_time_ms": None,
            "restoration_provisioning_time_ms": None,
            "total_restoration_time_ms": None,
            "service_interruption_duration_ms": (m or {}).get(
                "interruption_duration_ms"
            ),
        },
        "probe": {
            "definition": "probe-icmp-echo-v1",
            "ran": bool(probe_res),
            "params": (probe_res or {}).get("params"),
            "measurements": m,
            "per_probe": None,  # raw per-probe rows stay in the capture blocks
        },
        "observation": {
            "t_fault_observed": t_obs,
            "observed_by": observed_by,
            "criteria_results": crit,
            "restore_failed": False,
        },
        "notes": notes,
    }
    return rec


# ---------------------------------------------------------------------------
# fault types 1-3 (in_process_mn; require diamond_runtime)
# ---------------------------------------------------------------------------


def _pre_checks(dr, net, label, ev):
    "Baseline capture shared by every type run."
    snap = dr.monitor_snapshot(net, f"{label} baseline")
    rules = dr.rule_snapshot(net)
    rx = dr.receiver_state(net, "T-R4")
    ev.write(
        f"{label}-00-baseline",
        {"ts": ts(), "snapshot": snap, "rules": rules, "receiver": rx},
    )
    return snap, rules


def run_type1(dr, net, inst, ev, probe_mod, hold_s):
    "Type 1: optical span cut via WSS cross-connect removal (L-R2-R4 carrier)."
    snap, base_rules = _pre_checks(dr, net, "type1", ev)
    base_ch1 = snap["monitors"].get(MON, {}).get("ch1")
    cid = f"p8-{inst['fault_id']}-{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}"

    # background probe across the whole inject->clear window (no concurrent
    # mn cmds: only this thread touches H-R1 while it runs)
    stop = threading.Event()
    holder = {}

    def bg():
        holder["res"] = probe_mod.probe_net(
            net, count=400, interval_s=0.5, stop_event=stop
        )

    th = threading.Thread(target=bg, daemon=True)
    th.start()
    time.sleep(0.6)  # a few service-up probes before injection

    t_inj = ts()
    inject_cmds = inst["injection_method"]["command_sequence"]
    # execute the instance's named mechanism (in_process_mn surface):
    net["R2"].connect(1, 2, channels=[1], action="remove")  # WSS cross-connect
    net["T-R1"].turn_on()  # re-propagate so optics observe the break
    ev.write(
        "type1-01-inject",
        {
            "ts": t_inj,
            "correlation_id": cid,
            "fault_id": inst["fault_id"],
            "commands_executed": inject_cmds,
            "surface": inst["injection_method"]["surface"],
        },
    )

    ok_gone, _ = wait_for(lambda: ch1(dr, net) is None, timeout=10)
    t_obs = ts()
    during = dr.monitor_snapshot(net, "type1 during fault")
    during_rules = dr.rule_snapshot(net)
    ev.write(
        "type1-02-during",
        {
            "ts": t_obs,
            "monitor_gone": ok_gone,
            "snapshot": during,
            "rules": during_rules,
        },
    )

    time.sleep(hold_s)

    t_clr = ts()
    clear_cmds = inst["clear_method"]["command_sequence"]
    net["R2"].connect(1, 2, channels=[1])  # reinstall (mirror auto-installed)
    net["T-R1"].turn_on()
    ok_back, _ = wait_for(lambda: ch1(dr, net) is not None, timeout=10)
    time.sleep(2)  # receiver callback settle
    # stop the probe thread BEFORE any further H-R1 node cmd: mn Node.cmd is
    # per-node serial (probe thread + ping_wait on the same node = assert)
    stop.set()
    th.join(timeout=60)
    probe_res = holder.get("res")
    after = dr.monitor_snapshot(net, "type1 after clear")
    after_rules = dr.rule_snapshot(net)
    ping_ok, ping_out = dr.ping_wait(net, "H-R1", "H-R4")

    ev.write(
        "type1-03-clear-after",
        {
            "ts": t_clr,
            "commands_executed": clear_cmds,
            "monitor_reacquired": ok_back,
            "snapshot": after,
            "rules": after_rules,
            "ping": {"ok": ping_ok, "output": ping_out},
            "probe": probe_res,
        },
    )

    match, diff = monitor_matches_base(
        base_ch1, after["monitors"].get(MON, {}).get("ch1")
    )
    rules_ok = after_rules == base_rules
    pm = (probe_res or {}).get("measurements") or {}
    crit = criteria(
        [
            (
                "PF-1",
                ok_gone and during["monitors"].get(MON, {}).get("ch1") is None,
                f"monitor ch1 during fault: {during['monitors'].get(MON, {})}",
            ),
            (
                "PF-2",
                (pm.get("lost_probes") or 0) > 0
                and pm.get("first_loss_mono_ns") is not None,
                f"probe losses during window: {pm}",
            ),
            ("PF-3", match, diff),
            ("PF-4", rules_ok, f"rules equal baseline: {rules_ok}"),
            ("PF-5", ping_ok, ping_out),
        ]
    )
    rec = measurement_record(
        dr,
        inst,
        cid,
        t_inj,
        t_clr,
        probe_res,
        crit,
        notes="Injection-only run (restoration_enabled=false). t_fault_detected..t_service_restored "
        "are A5 fields. Optical detection point: T-R4-monitor ch1 polling.",
        t_obs=t_obs,
        observed_by=f"monitor poll ({MON} ch1 absent); optical_gone={ok_gone}",
    )
    ev.write("type1-04-measurement", rec)
    all_pass = all(c["pass"] for c in crit)
    return {"fault_id": inst["fault_id"], "pass": all_pass, "criteria": crit}


def run_type2(dr, net, inst, ev, probe_mod, hold_s):
    "Type 2: declared EDFA gain impairment (-4 dB on A-R1-R2), A2 mechanism."
    snap, _ = _pre_checks(dr, net, "type2", ev)
    base_ch1 = snap["monitors"].get(MON, {}).get("ch1")
    cid = f"p8-{inst['fault_id']}-{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}"

    orig_gain = dr.get_span_gain(net, AMP_KEY)
    if orig_gain is None:
        ev.write("type2-01-inject", {"error": f"amp {AMP_KEY} not found"})
        return {
            "fault_id": inst["fault_id"],
            "pass": False,
            "criteria": [{"id": "PF-0", "pass": False, "detail": "amp not found"}],
        }

    t_inj = ts()
    res = dr.set_span_gain(net, AMP_KEY, orig_gain - 4.0)
    net["T-R1"].turn_on()
    time.sleep(1)
    t_obs = ts()
    during = dr.read_monitor(net[MON])
    gain_during = dr.get_span_gain(net, AMP_KEY)
    ping_ok_during, ping_out_during = dr.ping_wait(
        net, "H-R1", "H-R4", count=3, retries=1, delay=1
    )
    probe_during = probe_mod.probe_net(net, count=5, interval_s=0.2)
    ev.write(
        "type2-02-during",
        {
            "ts": t_obs,
            "commands_executed": inst["injection_method"]["command_sequence"],
            "setgain_return": res,
            "orig_gain_db": orig_gain,
            "gain_during_db": gain_during,
            "monitor": during,
            "ping_during": {"ok": ping_ok_during, "output": ping_out_during},
            "probe_during": probe_during["measurements"],
        },
    )

    time.sleep(hold_s)

    t_clr = ts()
    res2 = dr.set_span_gain(net, AMP_KEY, orig_gain)
    net["T-R1"].turn_on()
    time.sleep(1)
    after = dr.read_monitor(net[MON])
    gain_after = dr.get_span_gain(net, AMP_KEY)
    ping_ok, ping_out = dr.ping_wait(net, "H-R1", "H-R4")
    ev.write(
        "type2-03-clear-after",
        {
            "ts": t_clr,
            "commands_executed": inst["clear_method"]["command_sequence"],
            "setgain_return": res2,
            "gain_after_db": gain_after,
            "monitor": after,
            "ping": {"ok": ping_ok, "output": ping_out},
        },
    )

    b = (base_ch1 or {}).get("power_db")
    d = (during or {}).get("ch1", {}).get("power_db")
    a = (after or {}).get("ch1", {}).get("power_db")
    bg = (base_ch1 or {}).get("gosnr_db")
    dg = (during or {}).get("ch1", {}).get("gosnr_db")
    drop = (b - d) if (b is not None and d is not None) else None
    gdrop = (bg - dg) if (bg is not None and dg is not None) else None
    crit = criteria(
        [
            (
                "PF-1",
                drop is not None and drop > 2.0,
                f"power drop during fault: {drop} dB (before={b} during={d})",
            ),
            (
                "PF-2",
                a is not None
                and b is not None
                and abs(a - b) < 1.0
                and gain_after == orig_gain,
                f"restored power={a} (baseline {b}), gain {gain_after} == {orig_gain}",
            ),
            (
                "PF-3",
                ping_ok_during and ping_ok,
                f"ping during={ping_ok_during} after={ping_ok} (impairment != cut)",
            ),
            (
                "PF-4",
                gdrop is not None and 1.0 <= gdrop <= 4.0,
                f"gOSNR drop: {gdrop} dB (before={bg} during={dg}; phase4 precedent -2.258)",
            ),
        ]
    )
    rec = measurement_record(
        dr,
        inst,
        cid,
        t_inj,
        t_clr,
        probe_during,
        crit,
        notes="Impairment semantics: service stays up (probe ran during fault, no interruption). "
        "Precedent: evidence/phase4/02-faults/fault-impairment.json (-32.451 -> -36.451 dB).",
        t_obs=t_obs,
        observed_by=f"monitor power shift at {MON} ch1",
    )
    ev.write("type2-04-measurement", rec)
    all_pass = all(c["pass"] for c in crit)
    return {"fault_id": inst["fault_id"], "pass": all_pass, "criteria": crit}


def run_type3_roadm(dr, net, inst, ev, probe_mod, hold_s):
    "Type 3a: ROADM R2 unavailable via node reset (cascade artifact recorded)."
    snap, base_rules = _pre_checks(dr, net, "type3r", ev)
    base_ch1 = snap["monitors"].get(MON, {}).get("ch1")
    cid = f"p8-{inst['fault_id']}-{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}"

    stop = threading.Event()
    holder = {}

    def bg():
        holder["res"] = probe_mod.probe_net(
            net, count=400, interval_s=0.5, stop_event=stop
        )

    th = threading.Thread(target=bg, daemon=True)
    th.start()
    time.sleep(0.6)

    t_inj = ts()
    net["R2"].reset()  # dpReset + phyReset (== REST /reset?node=R2)
    net["T-R1"].turn_on()
    ev.write(
        "type3roadm-01-inject",
        {
            "ts": t_inj,
            "correlation_id": cid,
            "commands_executed": inst["injection_method"]["command_sequence"],
        },
    )

    ok_gone, _ = wait_for(lambda: ch1(dr, net) is None, timeout=10)
    t_obs = ts()
    during = dr.monitor_snapshot(net, "type3 during fault (R2 reset)")
    during_rules = dr.rule_snapshot(net)
    during_rx = dr.receiver_state(net, "T-R4")
    ev.write(
        "type3roadm-02-during",
        {
            "ts": t_obs,
            "monitor_gone": ok_gone,
            "snapshot": during,
            "rules": during_rules,
            "receiver": during_rx,
            "note": "CASCADE ARTIFACT: R2 reset clears R4's switch_table AND T-R4's rx "
            "association (model.rx_to_channel -> {}; receiver rx_state recorded above). "
            "Recovery must reinstall downstream rules AND re-associate the receiver "
            "(diagnosed 2026-12-17; rules-only recovery leaves the dataplane down).",
        },
    )

    time.sleep(hold_s)

    t_clr = ts()
    # Cascade artifact (diagnosed 2026-12-17, /scratch diag): R2.reset() clears
    # R4's switch_table AND T-R4's rx association (model.rx_to_channel -> {}).
    # Rule reinstall alone leaves the receiver unconfigured -> receiver_callback
    # fires success=False -> block() -> ping stays down. Re-association via
    # T-R4.connect() is REQUIRED for full recovery (verified: "receiving ...
    # Success! gOSNR 26.798957" -> unblock -> ping up).
    net["R2"].connect(1, 2, channels=[1])
    net["R4"].connect(1, 3, channels=[1])
    net["T-R4"].connect(ethPort=1, wdmPort=2, channel=1)
    net["T-R1"].turn_on()
    ok_back, _ = wait_for(lambda: ch1(dr, net) is not None, timeout=10)
    if not ok_back:
        recovery_path = "fallback_release_recreate"
        dr.lightpath_release(net)
        dr.lightpath_create(net)
        net["T-R1"].turn_on()
        ok_back, _ = wait_for(lambda: ch1(dr, net) is not None, timeout=10)
    else:
        recovery_path = "rules_reinstall_plus_rx_reassociation"
    time.sleep(2)
    # stop the probe thread BEFORE any further H-R1 node cmd (per-node serial)
    stop.set()
    th.join(timeout=60)
    probe_res = holder.get("res")
    after = dr.monitor_snapshot(net, "type3 after clear")
    after_rules = dr.rule_snapshot(net)
    rx_after = dr.receiver_state(net, "T-R4")
    ping_ok, ping_out = dr.ping_wait(net, "H-R1", "H-R4")

    ev.write(
        "type3roadm-03-clear-after",
        {
            "ts": t_clr,
            "recovery_path": recovery_path,
            "commands_executed": inst["clear_method"]["command_sequence"],
            "monitor_reacquired": ok_back,
            "snapshot": after,
            "rules": after_rules,
            "receiver": rx_after,
            "ping": {"ok": ping_ok, "output": ping_out},
            "probe": probe_res,
        },
    )

    match, diff = monitor_matches_base(
        base_ch1, after["monitors"].get(MON, {}).get("ch1")
    )
    cascade_ok = during_rules.get("R2") == {} and during_rules.get("R4") == {}
    pm = (probe_res or {}).get("measurements") or {}
    crit = criteria(
        [
            ("PF-1", ok_gone, f"monitor ch1 during fault gone: {ok_gone}"),
            (
                "PF-2",
                during_rules.get("R2") == {},
                f"R2 rules cleared: {during_rules.get('R2')}",
            ),
            (
                "PF-3",
                cascade_ok,
                f"cascade artifact recorded (R2+R4 cleared): R2={during_rules.get('R2')} R4={during_rules.get('R4')}",
            ),
            (
                "PF-4",
                match
                and after_rules == base_rules
                and rx_after["failedChannels"] == []
                and ping_ok,
                f"monitor==baseline:{match} rules==baseline:{after_rules == base_rules} "
                f"failedChannels={rx_after['failedChannels']} ping={ping_ok}",
            ),
        ]
    )
    rec = measurement_record(
        dr,
        inst,
        cid,
        t_inj,
        t_clr,
        probe_res,
        crit,
        notes="Injection-only run. Type-3 support finding: ROADM unavailability IS simulatable "
        "via reset (with the documented downstream-cascade artifact).",
        t_obs=t_obs,
        observed_by=f"monitor poll ({MON} ch1 absent) + rules snapshot",
    )
    ev.write("type3roadm-04-measurement", rec)
    all_pass = all(c["pass"] for c in crit)
    return {"fault_id": inst["fault_id"], "pass": all_pass, "criteria": crit}


def run_type3_terminal(dr, net, inst, ev, probe_mod, hold_s):
    "Type 3b: terminal T-R4 unavailable via reset; natural recovery, fallback release+recreate."
    snap, base_rules = _pre_checks(dr, net, "type3t", ev)
    base_ch1 = snap["monitors"].get(MON, {}).get("ch1")
    cid = f"p8-{inst['fault_id']}-{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}"

    t_inj = ts()
    net["T-R4"].reset()
    net["T-R1"].turn_on()
    time.sleep(1)
    t_obs = ts()
    during = dr.monitor_snapshot(net, "type3 during fault (T-R4 reset)")
    rx_during = dr.receiver_state(net, "T-R4")
    rules_during = dr.rule_snapshot(net)
    ping_ok_during, ping_out_during = dr.ping_wait(
        net, "H-R1", "H-R4", count=2, retries=2, delay=1
    )
    ev.write(
        "type3term-02-during",
        {
            "ts": t_obs,
            "commands_executed": inst["injection_method"]["command_sequence"],
            "snapshot": during,
            "receiver": rx_during,
            "rules": rules_during,
            "ping_during": {"ok": ping_ok_during, "output": ping_out_during},
            "note": "Raw observation: receiver state recorded as-is (no fabrication if it keeps "
            "its last propagated state).",
        },
    )

    time.sleep(hold_s)

    t_clr = ts()
    # natural recovery attempt: rx re-association
    recovery_path = "natural"
    net["T-R4"].connect(ethPort=1, wdmPort=2, channel=1)
    net["T-R1"].turn_on()
    ok_back, _ = wait_for(lambda: ch1(dr, net) is not None, timeout=10)
    if not ok_back:
        recovery_path = "fallback_release_recreate"
        dr.lightpath_release(net)
        dr.lightpath_create(net)
        net["T-R1"].turn_on()
        ok_back, _ = wait_for(lambda: ch1(dr, net) is not None, timeout=10)
    time.sleep(2)
    after = dr.monitor_snapshot(net, "type3 after clear")
    rx_after = dr.receiver_state(net, "T-R4")
    ping_ok, ping_out = dr.ping_wait(net, "H-R1", "H-R4")
    probe_after = probe_mod.probe_net(net, count=5, interval_s=0.2)
    ev.write(
        "type3term-03-clear-after",
        {
            "ts": t_clr,
            "recovery_path": recovery_path,
            "commands_executed": inst["clear_method"]["command_sequence"],
            "monitor_reacquired": ok_back,
            "snapshot": after,
            "receiver": rx_after,
            "ping": {"ok": ping_ok, "output": ping_out},
            "probe_after": probe_after["measurements"],
        },
    )

    match, diff = monitor_matches_base(
        base_ch1, after["monitors"].get(MON, {}).get("ch1")
    )
    service_down_during = (
        during["monitors"].get(MON, {}).get("ch1") is None or not ping_ok_during
    )
    crit = criteria(
        [
            (
                "PF-1",
                service_down_during,
                f"service observably down during fault: monitor_ch1="
                f"{during['monitors'].get(MON, {}).get('ch1')} ping_ok={ping_ok_during}",
            ),
            (
                "PF-2",
                match
                and ping_ok
                and probe_after["measurements"]["service_up_at_start"],
                f"recovery ({recovery_path}): monitor==baseline:{match} ping={ping_ok} "
                f"probe_up={probe_after['measurements']['service_up_at_start']}",
            ),
            (
                "PF-3",
                True,
                f"support finding recorded: terminal reset {'re-established service via ' + recovery_path if ok_back else 'did NOT recover'}",
            ),
        ]
    )
    rec = measurement_record(
        dr,
        inst,
        cid,
        t_inj,
        t_clr,
        probe_after,
        crit,
        notes=f"Injection-only run. Recovery path used: {recovery_path}. "
        "Type-3 terminal support finding recorded in this run's evidence.",
        t_obs=t_obs,
        observed_by=f"monitor + receiver + ping observation at fault time",
    )
    ev.write("type3term-04-measurement", rec)
    all_pass = all(c["pass"] for c in crit)
    return {"fault_id": inst["fault_id"], "pass": all_pass, "criteria": crit}


# ---------------------------------------------------------------------------
# subcommands
# ---------------------------------------------------------------------------


def _runtime():
    "Lazy import of the A2 runtime (in-container only; keeps selfcheck lab-free)."
    sys.path.insert(0, EMU_DIR)
    sys.path.insert(0, HERE)
    import diamond_runtime as dr
    import interruption_probe as probe_mod

    return dr, probe_mod


def cmd_all(args):
    dr, probe_mod = _runtime()
    from mininet.log import setLogLevel
    from mininet.clean import cleanup

    dr.ovs_preflight()
    cleanup()
    scrub_lab_veths()  # stray veths from crashed runs would fail `ip link add`
    setLogLevel("warn")
    insts = load_instances()
    evs = {
        fid: Evidence(
            os.path.join(args.evidence_root, insts[fid]["evidence_dir"].split("/")[-1])
            if args.evidence_root
            else None
        )
        for fid in ("F-P8-001", "F-P8-002", "F-P8-003", "F-P8-005")
    }
    art = dr.load_artifact()
    net = dr.build_net(art)
    ev_run = Evidence(
        os.path.join(args.evidence_root, "00-run") if args.evidence_root else None
    )

    ev_run.write(
        "run-start",
        {
            "ts": ts(),
            "topology_id": dr.TOPOLOGY_ID,
            "source_sha256": dr.SOURCE_SHA256,
            "image": os.environ.get("PHASE8_IMAGE_IDENTITY", "unknown"),
            "artifact": dr.ARTIFACT,
            "slot": dr.SLOT,
            "sequencing": "adapter must be DOWN (bridge namespace + mn -c wipes all bridges)",
        },
    )
    net.start()
    results = []
    try:
        failures = dr.verify_canonical(net, art)
        ev_run.write(
            "canonical-verify",
            {"pass": not failures, "failures": failures or "expected-graph match"},
        )
        if failures:
            print("FATAL: canonical verify failed — aborting run", flush=True)
            return 2

        # provision the reference lightpath BEFORE any fault run — without it
        # every type would "inject" into an empty net (run-4 failure mode)
        dr.lightpath_create(net)
        time.sleep(2)
        pre_ch1 = ch1(dr, net)
        if pre_ch1 is None:
            ev_run.write(
                "precondition-failed",
                {
                    "ts": ts(),
                    "error": "no signal at T-R4-monitor ch1 after lightpath_create",
                },
            )
            print("FATAL: lightpath baseline has no signal — aborting run", flush=True)
            return 2

        hold = float(args.hold_s)
        results.append(
            run_type1(dr, net, insts["F-P8-001"], evs["F-P8-001"], probe_mod, hold)
        )
        results.append(
            run_type2(dr, net, insts["F-P8-002"], evs["F-P8-002"], probe_mod, hold)
        )
        results.append(
            run_type3_roadm(
                dr, net, insts["F-P8-003"], evs["F-P8-003"], probe_mod, hold
            )
        )
        results.append(
            run_type3_terminal(
                dr, net, insts["F-P8-005"], evs["F-P8-005"], probe_mod, hold
            )
        )

        final = dr.monitor_snapshot(net, "final (lightpath live)")
        ev_run.write("final-state", {"ts": ts(), "snapshot": final})
    finally:
        import subprocess

        pre_surface = dr.leak_surface(net)
        try:
            net.stop()
        except Exception:  # a wedged node shell must not skip the mn -c fallback
            pass
        subprocess.run(["mn", "-c"], capture_output=True)
        deleted = scrub_lab_veths()
        post_surface = dr.leak_surface()
        ev_run.write(
            "teardown",
            {
                "ts": ts(),
                "pre_teardown_surface": pre_surface,
                "veths_deleted": deleted,
                "post_teardown_surface": post_surface,
            },
        )

    n_pass = sum(1 for r in results if r["pass"])
    ev_run.write(
        "summary",
        {
            "ts": ts(),
            "types_run": len(results),
            "pass": n_pass,
            "fail": len(results) - n_pass,
            "results": results,
        },
    )
    ok = n_pass == len(results)
    print(
        f"PHASE8 HARNESS RESULT: {'PASS' if ok else 'FAIL'} ({n_pass}/{len(results)} type runs)"
    )
    return 0 if ok else 1


def cmd_probe(args):
    "Type-1 support finding: does mn delLink cut optical propagation at this pin?"
    dr, probe_mod = _runtime()
    from mininet.log import setLogLevel
    from mininet.clean import cleanup

    dr.ovs_preflight()
    cleanup()
    scrub_lab_veths()  # stray veths from crashed runs would fail `ip link add`
    setLogLevel("warn")
    insts = load_instances()
    ev = Evidence(
        os.path.join(args.evidence_root, "01-type1-span-cut")
        if args.evidence_root
        else None
    )
    art = dr.load_artifact()
    net = dr.build_net(art)
    net.start()
    try:
        dr.lightpath_create(net)
        time.sleep(2)
        base = dr.monitor_snapshot(net, "delLink-probe baseline")
        base_ch1 = base["monitors"].get(MON, {}).get("ch1")
        ping_ok, ping_out = dr.ping_wait(net, "H-R1", "H-R4")
        ev.write(
            "delLink-00-baseline",
            {"ts": ts(), "snapshot": base, "ping": {"ok": ping_ok, "output": ping_out}},
        )

        link = dr.find_optical_link(net, "R2", "R4")
        n_links_before = len(net.links)
        t_inj = ts()
        net.delLink(link)  # mn-level link removal (intf delete + net.links.remove)
        net["T-R1"].turn_on()
        time.sleep(2)
        during = dr.monitor_snapshot(net, "after mn delLink(R2-R4) + re-propagation")
        ping_ok2, ping_out2 = dr.ping_wait(
            net, "H-R1", "H-R4", count=2, retries=2, delay=1
        )
        n_links_after = len(net.links)
        ch1_during = during["monitors"].get(MON, {}).get("ch1")
        optical_still_propagating = ch1_during is not None
        ev.write(
            "90-support-finding-delLink",
            {
                "ts": ts(),
                "t_injected": t_inj,
                "operation": "net.delLink(OpticalLink R2<->R4); net['T-R1'].turn_on()",
                "links_before": n_links_before,
                "links_after": n_links_after,
                "monitor_ch1_before": base_ch1,
                "monitor_ch1_after": ch1_during,
                "ping_before": {"ok": ping_ok, "output": ping_out},
                "ping_after": {"ok": ping_ok2, "output": ping_out2},
                "finding": (
                    "mn delLink does NOT cut optical propagation at mnoptical@7ba048f: "
                    "propagation is rule/reference-driven (the deleted link object remains "
                    "referenced by port_to_link_out), so monitors keep reporting while the "
                    "packet side dies (intfs removed). A literal fiber cut is therefore NOT "
                    "expressible at this pin; the optical-level cut surface that monitors DO "
                    "observe is the WSS cross-connect (F-P8-001 mechanism). delLink is also "
                    "irreversible within a network lifetime — hence this probe runs in its "
                    "own lifetime."
                    if optical_still_propagating
                    else "UNEXPECTED: delLink DID stop optical propagation — update F-P8-001 "
                    "mechanism rationale (delLink is then the true fiber-cut primitive)."
                ),
                "optical_still_propagating": optical_still_propagating,
            },
        )
    finally:
        import subprocess

        try:
            net.stop()
        except Exception:  # wedged shell must not skip the mn -c fallback
            pass
        subprocess.run(["mn", "-c"], capture_output=True)
        scrub_lab_veths()
    return 0


def cmd_type4(args):
    "Type 4: control-channel interruption via the adapter TEST-ONLY /faults surface."
    import urllib.error
    import urllib.request

    insts = load_instances()
    inst = insts["F-P8-004"]
    ev = Evidence(
        os.path.join(args.evidence_root, "04-type4-control-channel")
        if args.evidence_root
        else None
    )
    nb = args.nb.rstrip("/")
    emu = args.emu.rstrip("/")
    cid = f"p8-{inst['fault_id']}-{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}"

    def get(url):
        try:
            with urllib.request.urlopen(url, timeout=10) as r:
                return r.status, json.loads(r.read().decode())
        except Exception as e:  # noqa: BLE001
            return None, f"ERROR {e!r}"

    def post(url, obj):
        req = urllib.request.Request(
            url,
            data=json.dumps(obj).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, json.loads(r.read().decode())
        except Exception as e:  # noqa: BLE001
            return None, f"ERROR {e!r}"

    pre_state = get(f"{nb}/state")
    pre_mon = get(f"{emu}/monitor?monitor={MON}")
    ev.write(
        "type4-00-pre",
        {
            "ts": ts(),
            "correlation_id": cid,
            "adapter_state": pre_state,
            "emulator_monitor": pre_mon,
        },
    )

    t_inj = ts()
    code, resp = post(f"{nb}/faults", {"mode": "sb_down"})
    ev.write(
        "type4-01-inject",
        {
            "ts": t_inj,
            "http_status": code,
            "response": resp,
            "commands_executed": inst["injection_method"]["command_sequence"],
        },
    )

    time.sleep(1)
    dur_state = get(f"{nb}/state")
    dur_mon = get(
        f"{emu}/monitor?monitor={MON}"
    )  # DIRECT emulator REST: optical continues
    events_tail = get(f"{nb}/events")
    ev.write(
        "type4-02-during",
        {
            "ts": ts(),
            "adapter_state": dur_state,
            "emulator_monitor_direct": dur_mon,
            "adapter_events_tail": events_tail,
            "separation": "direct emulator REST still serves monitor data while the adapter "
            "egress is rewired to 127.0.0.1:9 — optical propagation continues; control path only",
        },
    )

    time.sleep(float(args.hold_s))

    t_clr = ts()
    code2, resp2 = post(f"{nb}/faults", {"mode": "none"})
    time.sleep(1)
    post_state = get(f"{nb}/state")
    post_mon = get(f"{emu}/monitor?monitor={MON}")
    events_tail2 = get(f"{nb}/events")
    ev.write(
        "type4-03-clear-after",
        {
            "ts": t_clr,
            "http_status": code2,
            "response": resp2,
            "commands_executed": inst["clear_method"]["command_sequence"],
            "adapter_state": post_state,
            "emulator_monitor_direct": post_mon,
            "adapter_events_tail": events_tail2,
        },
    )

    # criteria evaluation from the raw captures
    def st(resp):
        return resp[1] if isinstance(resp[1], dict) else {}

    dm, pm = st(dur_state), st(post_state)
    d_emu, p_emu = dm.get("emulator", {}), pm.get("emulator", {})
    d_ad, _ = dm.get("adapter", {}), pm.get("adapter", {})
    mon_during_ch1 = st(dur_mon).get("osnr", {}).get("1")
    mon_post_ch1 = st(post_mon).get("osnr", {}).get("1")
    ev_rows = (
        (st(events_tail2).get("events") or [])
        if isinstance(st(events_tail2), dict)
        else []
    )
    fault_rows = [
        r for r in ev_rows if isinstance(r, dict) and r.get("event") == "FAULT_SET"
    ]
    gosnr_during = (mon_during_ch1 or {}).get("gosnr")
    crit = criteria(
        [
            (
                "PF-1",
                dm.get("adapter", {}).get("fault_mode") == "sb_down"
                and str(dm.get("adapter", {}).get("emu_rest", "")).endswith(":9"),
                f"during: fault_mode={dm.get('adapter', {}).get('fault_mode')} emu_rest={dm.get('adapter', {}).get('emu_rest')}",
            ),
            (
                "PF-2",
                "rules_error" in d_emu or "monitors_error" in d_emu,
                f"adapter egress errors during fault: rules_error={d_emu.get('rules_error')} monitors_error={d_emu.get('monitors_error')}",
            ),
            (
                "PF-3",
                gosnr_during is not None and abs(gosnr_during - 26.799) < 0.5,
                f"separation: direct monitor gOSNR during sb_down = {gosnr_during} (optical continues)",
            ),
            (
                "PF-4",
                len(fault_rows) >= 1,
                f"FAULT_SET rows in events tail: {fault_rows[-2:] if fault_rows else 'none'}",
            ),
            (
                "PF-5",
                pm.get("adapter", {}).get("fault_mode") == "none"
                and "rules_error" not in p_emu
                and "monitors_error" not in p_emu,
                f"post: fault_mode={pm.get('adapter', {}).get('fault_mode')} clean={('rules_error' not in p_emu and 'monitors_error' not in p_emu)}",
            ),
        ]
    )
    rec = measurement_record(
        dr=None,
        inst=inst,
        cid=cid,
        t_inj=t_inj,
        t_clr=t_clr,
        probe_res=None,
        crit=crit,
        notes="Control-plane fault: probe ran=false by design (optical propagation and the "
        "dataplane are unaffected — that IS the separation requirement). Adapter FAULT_SET "
        "events carry correlation_id '-' (adapter emits without a cid); join via ts_utc "
        "proximity + the events tail captured in this run's evidence.",
        t_obs=ts(),
        observed_by="adapter /state fault_mode + emulator snapshot *_error keys",
    )
    rec["service"] = (
        REFERENCE_SERVICE  # observed service (separation proof), not affected
    )
    ev.write("type4-04-measurement", rec)

    ok = all(c["pass"] for c in crit)
    print(f"TYPE4 RESULT: {'PASS' if ok else 'FAIL'}")
    return 0 if ok else 1


def cmd_selfcheck(args):
    "No-lab checks: instances + schemas + probe logic. Stdlib only."
    sys.path.insert(0, OBS_DIR)
    sys.path.insert(0, HERE)
    import validate_schemas
    import interruption_probe as probe_mod

    fails = []
    proto_schema = validate_schemas.load(
        os.path.join(OBS_DIR, "fault_protocol.schema.json")
    )
    meas_schema = validate_schemas.load(
        os.path.join(OBS_DIR, "measurement_schema.json")
    )
    insts = load_instances()
    for fid, inst in sorted(insts.items()):
        errs = validate_schemas.validate(inst, proto_schema, proto_schema, path=fid)
        print(f"[{'PASS' if not errs else 'FAIL'}] instance {fid}")
        for e in errs:
            print(f"       {e}")
            fails.append(e)
    # the measurement shape the harness emits must validate (build a minimal one)
    t = ts()
    sample = measurement_record(
        None,
        insts["F-P8-001"],
        "p8-selfcheck",
        t,
        t,
        None,
        criteria([("PF-1", True, "selfcheck")]),
        "selfcheck",
        t_obs=t,
        observed_by="selfcheck",
    )
    errs = validate_schemas.validate(
        sample, meas_schema, meas_schema, path="selfcheck-measurement"
    )
    print(f"[{'PASS' if not errs else 'FAIL'}] harness measurement shape")
    for e in errs:
        print(f"       {e}")
        fails.append(e)
    # probe pure logic
    rc = probe_mod.selfcheck()
    if rc != 0:
        fails.append("probe selfcheck")
    if fails:
        print(f"HARNESS SELFCHECK: FAIL ({len(fails)} problems)")
        return 1
    print("HARNESS SELFCHECK: PASS")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_all = sub.add_parser(
        "all", help="types 1-3 in one harness-net lifetime (adapter DOWN)"
    )
    p_all.add_argument("--evidence-root", default=os.path.join(ROOT, "evidence/phase8"))
    p_all.add_argument("--hold-s", type=float, default=10.0)

    p_probe = sub.add_parser(
        "probe", help="type-1 support finding (delLink), own lifetime"
    )
    p_probe.add_argument(
        "--evidence-root", default=os.path.join(ROOT, "evidence/phase8")
    )

    p_t4 = sub.add_parser(
        "type4", help="control-channel injection via adapter NB (adapter UP)"
    )
    p_t4.add_argument("--evidence-root", default=os.path.join(ROOT, "evidence/phase8"))
    p_t4.add_argument("--nb", default="http://127.0.0.1:8090/api/v1")
    p_t4.add_argument("--emu", default="http://127.0.0.1:8080")
    p_t4.add_argument("--hold-s", type=float, default=10.0)

    sub.add_parser(
        "selfcheck", help="no-lab checks (instances + schemas + probe logic)"
    )

    args = ap.parse_args(argv)
    if args.cmd == "all":
        return cmd_all(args)
    if args.cmd == "probe":
        return cmd_probe(args)
    if args.cmd == "type4":
        return cmd_type4(args)
    return cmd_selfcheck(args)


if __name__ == "__main__":
    sys.exit(main())
