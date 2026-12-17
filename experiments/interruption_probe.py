#!/usr/bin/env python3
"""interruption_probe.py — probe-icmp-echo-v1: the DEFINED dataplane probe for
"service interruption duration" (plan Phase 8 restoration measurements;
TASK-A6-001 step 6).

DEFINITION (declared for A5's restoration tests to invoke):
  * Path: ICMP echo H-R1 (10.0.0.1) -> H-R4 (10.0.0.4) across the reference
    lightpath dataplane (terminal eth port 1 of T-R1 / T-R4, the Phase 4
    packet-side scaffolding).
  * One probe = one `ping -c 1 -W <timeout_s> <dst>` with the send timestamp
    recorded as a DUAL pair (mono_ns for intervals + UTC for correlation)
    BEFORE the command runs; per-probe result (ok / rtt_ms).
  * Interruption START (first_loss): the first lost probe of the first
    QUALIFYING loss episode (>= loss_threshold consecutive losses).
    Sub-threshold blips are noise and excluded from both boundaries. If the
    very first probe is already lost, service_up_at_start=false and the
    episode starts at probe 1.
  * Interruption END (recovery): the first successful probe after
    >= loss_threshold (default 3) CONSECUTIVE losses — threshold suppresses
    single-packet loss from being misread as service recovery boundaries.
  * service_interruption_duration_ms = recovery_mono_ns - first_loss_mono_ns
    (monotonic only; UTC pair recorded for cross-component correlation).
  * No losses observed -> interruption_duration_ms = null (service up),
    service_up_at_start reported.
  * CADENCE (A0-RATIFIED deviation, recorded): the template defaults below
    (0.5 s interval / 1.0 s timeout) are the BASELINE cadence. Restoration
    runs use 0.1 s interval/timeout (A5 TASK-A5-002 driver default,
    A0-ratified at the TASK-A5-002 handoff): automated restoration recovers
    in ~1-2 s and a failed ping consumes its full -W timeout per probe — at
    1.0 s a sub-2 s outage can produce fewer losses than the qualification
    floor. The probe DEFINITION and the >=3-consecutive-losses qualification
    are UNCHANGED; every record declares the params actually used
    (probe.params + the run manifest measurement.probe_cadence_ruling).

WHY PING AND NOT IPERF (Phase 4 used both; the plan says choose one):
  per-probe timing without a server process, stdlib-parseable output, and the
  loss/recovery points ARE the interruption boundaries (iperf v2 gives
  aggregate throughput windows, coarser boundaries, and needs a daemon).
  A2's ping_wait already proved H-R1 -> H-R4 connectivity over the lightpath
  (evidence/phase4 lifecycle-monitor.ping_ok).

USAGE:
  # importable (the fault_inject.py harness and A5 pipelines call this):
  from interruption_probe import probe_net, summarize
  res = probe_net(net, count=30, interval_s=0.5)   # -> {"measurements": ..., "per_probe": [...]}

  # standalone (builds the harness-style mn net + lightpath; requires the
  # adapter DOWN — bridge namespace + `mn -c` would wipe adapter bridges):
  python3 interruption_probe.py --count 20 --interval 0.5

  # pure-logic self-check (no lab, stdlib only):
  python3 interruption_probe.py --selfcheck
"""

import json
import re
import sys
import time

DEFINITION = "probe-icmp-echo-v1"

RTT_RE = re.compile(r"time=([0-9.]+)\s*ms")


def ts():
    """Dual timestamp: mono_ns (intervals) + utc RFC3339 (correlation)."""
    return {
        "mono_ns": time.monotonic_ns(),
        "utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }


def summarize(per_probe, loss_threshold=3):
    """Compute the interruption window from per-probe results.

    Returns the probe.measurements dict of the measurement schema (plus
    service_up_at_start). Never fabricates: nulls where no loss/recovery
    observed.
    """
    if not per_probe:
        return {
            "service_up_at_start": None,
            "first_loss_mono_ns": None,
            "first_loss_utc": None,
            "last_loss_mono_ns": None,
            "last_loss_utc": None,
            "recovery_mono_ns": None,
            "recovery_utc": None,
            "lost_probes": None,
            "total_probes": 0,
            "interruption_duration_ms": None,
        }

    up0 = per_probe[0]["ok"]
    out = {
        "service_up_at_start": up0,
        "first_loss_mono_ns": None,
        "first_loss_utc": None,
        "last_loss_mono_ns": None,
        "last_loss_utc": None,
        "recovery_mono_ns": None,
        "recovery_utc": None,
        "lost_probes": sum(1 for p in per_probe if not p["ok"]),
        "total_probes": len(per_probe),
        "interruption_duration_ms": None,
    }

    # Episodes of consecutive losses. A qualifying episode has >=
    # loss_threshold consecutive losses; the interruption window is the FIRST
    # qualifying episode (sub-threshold blips are noise and are excluded from
    # both boundaries — documented in the module docstring). Recovery = the
    # first successful probe after the qualifying episode (null if the probe
    # window ended before recovery).
    episodes = []  # (start_idx, last_loss_idx) inclusive
    i = 0
    while i < len(per_probe):
        if not per_probe[i]["ok"]:
            j = i
            while j < len(per_probe) and not per_probe[j]["ok"]:
                j += 1
            episodes.append((i, j - 1))
            i = j
        else:
            i += 1
    qualifying = [(s, e) for s, e in episodes if (e - s + 1) >= loss_threshold]
    if not qualifying:
        return out  # no qualifying loss episode -> no interruption measured

    start, last_loss = qualifying[0]
    recovery = last_loss + 1 if last_loss + 1 < len(per_probe) else None
    out["first_loss_mono_ns"] = per_probe[start]["t_mono_ns"]
    out["first_loss_utc"] = per_probe[start]["t_utc"]
    out["last_loss_mono_ns"] = per_probe[last_loss]["t_mono_ns"]
    out["last_loss_utc"] = per_probe[last_loss]["t_utc"]
    if recovery is not None:
        out["recovery_mono_ns"] = per_probe[recovery]["t_mono_ns"]
        out["recovery_utc"] = per_probe[recovery]["t_utc"]
        out["interruption_duration_ms"] = round(
            (per_probe[recovery]["t_mono_ns"] - per_probe[start]["t_mono_ns"]) / 1e6, 3
        )
    return out


def probe_net(
    net,
    src_host="H-R1",
    dst_ip="10.0.0.4",
    count=20,
    interval_s=0.5,
    timeout_s=1.0,
    loss_threshold=3,
    stop_event=None,
):
    """Run the probe against a live mn net. Returns
    {"definition", "params", "measurements", "per_probe"}.

    stop_event (threading.Event) allows a caller to end the loop early (the
    harness runs this in a background thread across the inject->clear window).
    """
    per_probe = []
    seq = 0
    while stop_event is None or not stop_event.is_set():
        if count is not None and seq >= count:
            break
        t = ts()
        r = net[src_host].cmd(f"ping -c 1 -W {timeout_s} {dst_ip} 2>&1; echo RC=$?")
        out = (r or "").strip()
        ok = "RC=0" in out
        m = RTT_RE.search(out)
        per_probe.append(
            {
                "seq": seq,
                "t_mono_ns": t["mono_ns"],
                "t_utc": t["utc"],
                "ok": ok,
                "rtt_ms": float(m.group(1)) if m else None,
            }
        )
        seq += 1
        # keep the probe cadence
        elapsed = (time.monotonic_ns() - t["mono_ns"]) / 1e9
        if elapsed < interval_s:
            time.sleep(interval_s - elapsed)
    return {
        "definition": DEFINITION,
        "params": {
            "count": count,
            "interval_s": interval_s,
            "timeout_s": timeout_s,
            "loss_threshold": loss_threshold,
            "src_host": src_host,
            "dst_ip": dst_ip,
        },
        "measurements": summarize(per_probe, loss_threshold),
        "per_probe": per_probe,
    }


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def selfcheck():
    """Pure-logic check of summarize() on synthetic probe data (no lab)."""
    import copy

    def mk(pattern):
        base = 1_000_000_000
        return [
            {
                "seq": i,
                "t_mono_ns": base + i * 500_000_000,
                "t_utc": "2026-12-17T00:00:00Z",
                "ok": ok,
                "rtt_ms": 1.0 if ok else None,
            }
            for i, ok in enumerate(pattern)
        ]

    fails = []

    # case 1: no losses -> null interruption
    m = summarize(mk([True] * 5))
    if m["interruption_duration_ms"] is not None or not m["service_up_at_start"]:
        fails.append(f"case1 (no losses): {m}")

    # case 2: loss episode with threshold-3 recovery:
    # up, loss x4, up -> first_loss=probe1, recovery=probe5,
    # duration = 4 * 500ms = 2000ms
    m = summarize(mk([True, False, False, False, False, True]))
    if m["first_loss_mono_ns"] != 1_000_000_000 + 500_000_000:
        fails.append(f"case2 first_loss: {m}")
    if m["recovery_mono_ns"] != 1_000_000_000 + 5 * 500_000_000:
        fails.append(f"case2 recovery: {m}")
    if m["interruption_duration_ms"] != 2000.0:
        fails.append(f"case2 duration: {m}")
    if m["lost_probes"] != 4:
        fails.append(f"case2 lost: {m}")

    # case 3: single loss blip below threshold, then up, then real episode
    # up, loss, up, loss x3, up -> episode starts at probe 3; recovery probe 6;
    # duration 3*500 = 1500ms
    m = summarize(mk([True, False, True, False, False, False, True]))
    if m["first_loss_mono_ns"] != 1_000_000_000 + 3 * 500_000_000:
        fails.append(f"case3 first_loss: {m}")
    if m["interruption_duration_ms"] != 1500.0:
        fails.append(f"case3 duration: {m}")

    # case 4: service never up (first probe lost)
    m = summarize(mk([False, False, False, False, True]))
    if m["service_up_at_start"] is not False:
        fails.append(f"case4 up0: {m}")
    if m["interruption_duration_ms"] != 2000.0:
        fails.append(f"case4 duration: {m}")

    # case 5: empty
    m = summarize([])
    if m["total_probes"] != 0 or m["interruption_duration_ms"] is not None:
        fails.append(f"case5 empty: {m}")

    if fails:
        print("PROBE SELFCHECK: FAIL")
        for f in fails:
            print(f"  {f}")
        return 1
    print("PROBE SELFCHECK: PASS (5 synthetic cases)")
    return 0


def cmd_build_and_probe(args):
    """Standalone: build the harness-style mn net + lightpath, run the probe."""
    import os

    os.environ.setdefault("SHELL", "/bin/bash")
    sys.path.insert(0, os.environ.get("FAULT_INJECT_EMULATION_DIR", "/lab/emulation"))
    import diamond_runtime as dr

    dr.ovs_preflight()
    from mininet.log import setLogLevel
    from mininet.clean import cleanup

    cleanup()
    setLogLevel("warn")
    art = dr.load_artifact()
    net = dr.build_net(art)
    net.start()
    try:
        dr.lightpath_create(net)
        time.sleep(2)
        res = probe_net(
            net,
            count=args.count,
            interval_s=args.interval,
            loss_threshold=args.loss_threshold,
        )
        print("===P8-PROBE-BEGIN===")
        print(json.dumps(res, indent=2, default=str))
        print("===P8-PROBE-END===")
        m = res["measurements"]
        ok = m["service_up_at_start"] is True and m["interruption_duration_ms"] is None
        print(
            f"PROBE RESULT: {'SERVICE UP (no interruption)' if ok else 'CHECK MEASUREMENTS'}"
        )
        return 0
    finally:
        net.stop()
        import subprocess

        subprocess.run(["mn", "-c"], capture_output=True)
        dr.cleanup_lab_veths()


def main(argv):
    if "--selfcheck" in argv:
        return selfcheck()
    import argparse

    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--count", type=int, default=20)
    ap.add_argument("--interval", type=float, default=0.5)
    ap.add_argument("--timeout", type=float, default=1.0)
    ap.add_argument("--loss-threshold", type=int, default=3)
    args = ap.parse_args(argv)
    return cmd_build_and_probe(args)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
