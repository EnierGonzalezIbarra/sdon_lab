# evidence/phase4/COMMANDS.md — TASK-A2-002 reproduction commands

Branch `a2-emulation` (worktree `/workspaces/sdon_lab-wt/phase3-a2`), base:
`a0-orchestration` @ `66b6d28`. All commands run from the repo root unless
noted. Every command below was executed as-is; outputs are in the sibling
numbered directories.

## 0. Prerequisites / host environment

1. **Emulator image** (NEVER rebuilt in Phase 4 — identity pinned):
   `sdon-lab/optical-emulator:local`, image id `98a09763fdf1`
   (mininet 2.3.1b4 + mnoptical@7ba048f + iperf 2.1.9 + ping). Built by
   `./scripts/labctl build` (A1/A3-owned Dockerfile; no Phase 4 delta —
   see the iperf v2 note in §5).
2. **Host OVS daemons** — BOTH must run before any mn run:
   ```bash
   sudo service openvswitch-switch start
   ovs-vsctl show   # must not hang; if it does, vswitchd is down:
   sudo /usr/sbin/ovs-vswitchd unix:/var/run/openvswitch/db.sock --monitor \
     --no-chdir --log-file=/var/log/openvswitch/ovs-vswitchd.log \
     --pidfile=/var/run/openvswitch/ovs-vswitchd.pid --detach
   ```
   ENVIRONMENT QUIRK (verified 2026-12-16): after a devcontainer/VM restart,
   `service openvswitch-switch start` was observed to bring up ovsdb-server
   ONLY; the symptom is `ovs-vsctl` hanging mid-transaction inside a
   container. The runtime preflights this (`ovs_preflight`, exit 2 + hint).
3. **Clean baseline**: no lab OVS bridges / veths / netns / containers:
   ```bash
   sudo ovs-vsctl list-br                      # expect: no R*/T-* bridges
   ip -o link show type veth | grep -E ':(R[1-4]|T-R[1-4]|H-R[1-4])-(wdm|eth)' || true
   sudo ip netns list                          # expect empty in this env (§6.3)
   ```
   NOTE (host quirk, verified 2026-12-16): `ovs-vsctl del-br` DETACHES veth
   ports but does NOT delete them on this host, so `mn -c` alone leaks lab
   veths. The runtime + `labctl emulation down` sweep them explicitly
   (pattern `^(R[1-4]|T-R[1-4]|H-R[1-4])-(wdm|eth)\d+$`; docker's
   `veth<hash>` interfaces never match). Manual fallback:
   ```bash
   for v in $(ip -o link | awk -F': ' '$2 ~ /^(R[1-4]|T-R[1-4]|H-R[1-4])-(wdm|eth)/ {print $2}' | cut -d@ -f1); do sudo ip link del "$v"; done
   ```

## 1. One-command reproduction — `evidence/phase4/smoke.sh`

```bash
evidence/phase4/smoke.sh 2>&1 | tee evidence/phase4/smoke-run.log
```

Exits non-zero if ANY assertion fails. Phases: 0 preflight + baseline leak
capture; A `labctl emulation up` → live dumps → `labctl emulation down`
(self-verifying); B full one-shot validation (`diamond_runtime.py all`:
lifecycle + faults + packet, every assert must pass; JSON evidence blocks
extracted from the raw log into the numbered dirs); C post-run leak
verification (netns / lab veths / OVS bridges / containers) + `labctl down`
when `.env` exists. Budget: ~3-6 min on this host (measured 2026-12-16: a
full `all` run is ~1-2 min including mn build; earlier probing saw minutes-
long mn startups under load, so the runtime keeps a 900s timeout).

VERIFIED 2026-12-16 (smoke-run.log): SMOKE RESULT: PASS — 16/16 checks;
runtime `all`: PHASE4 RESULT: PASS — 21/21 asserts (01-lifecycle/summary.json).

## 2. labctl emulation group (additive; TASK-A2-002)

```bash
./scripts/labctl emulation up       # ad-hoc privileged container 'sdon-lab-emulation'
                                    # runs emulation/diamond_runtime.py serve;
                                    # waits for REST (bounded, 300s)
./scripts/labctl emulation status   # container + REST /nodes + mn surface summary
./scripts/labctl emulation dump <topology|ports|monitors|signal|rules|all>
./scripts/labctl emulation down     # SIGTERM -> clean stop -> mn -c + veth sweep
                                    # -> docker rm -> verifies no leftovers
```

Design: compose.yaml is NOT touched. The container is `--privileged
--network host` (A3-proven pattern) with the host OVS socket mounted; REST
binds localhost INSIDE the container (runbook §5) — no published ports.
One emulation stack at a time. `dump rules` reads the OVS flow tables
(REST `/rules` is upstream-broken, HTTP 500 — §7).

## 3. Direct runtime invocation (what smoke Phase B runs)

```bash
docker run --rm --name <n> --privileged --network host -e SHELL=/bin/bash \
  -v /var/run/openvswitch:/var/run/openvswitch \
  -v "$PWD/topology:/lab/topology:ro" -v "$PWD/emulation:/lab/emulation:ro" \
  --entrypoint bash sdon-lab/optical-emulator:local \
  -c 'timeout -k 15 900 python3 -u /lab/emulation/diamond_runtime.py all'
```

Subcommands: `serve` (idle stack + REST for `labctl emulation up`),
`dump <what>` (one-shot JSON), `all` (full validation). Single source of
truth: the runtime importlib-loads the GENERATED mn artifact
(`topology/generated/mininet-optical/reference-diamond-mn.py`) and verifies
the live topology against its embedded `EXPECTED` graph; it adds ONLY the
Phase 4 packet-side hosts (H-R1..H-R4 on the terminal eth ports). No
hand-maintained parallel topology. All evidence goes to stdout between
`===PHASE4-<OP>-BEGIN/END===` markers (no /tmp state — mn deletes
/tmp/*.log).

## 4. Test suite

```bash
python3 -m pytest topology-tests/ -q    # 41 passed (34 Phase 3 + 7 Phase 4 static)
```

Phase 4 static tests (`topology-tests/test_phase4_runtime.py`, host-only, no
docker): runtime compiles; runtime consumes the generated artifact (no
parallel topology); the lab-veth cleanup pattern matches mn names and never
docker's `veth<hash>`; no published ports + loopback REST; labctl emulation
group is additive + syntax-clean; smoke.sh contract (PASS/FAIL markers,
non-zero exit, all G4 leak surfaces captured); mode declaration is FULL
EMULATION.

## 5. Packet-side scope decision (reported to A0)

IN SCOPE, implemented: ping (lifecycle monitor window + fault recovery +
recreate) and iperf throughput through the lightpath. DEVIATION: **iperf v2
(`iperf -c/-s`), not iperf3** — iperf3 is absent from the pinned image
`98a09763fdf1` and the brief forbids rebuilding it for tooling convenience.
iperf 2.1.9 is functionally equivalent for the G4 criterion (throughput
observable through the emulated dataplane: 11.8-14.6 Gbits/sec across runs;
final smoke 11.8 Gbits/sec, 03-packet/packet-iperf.json). If
A0 wants iperf3, the Dockerfile delta is `apt install iperf3` in the
emulator stage — a rebuild decision, A0's call.

## 6. Leak verification (G4) — captured by smoke Phase C

Surfaces checked AFTER runtime stop AND `labctl down` (when `.env` exists):
`sudo ip netns list` (empty), `ip -o link show type veth` (no lab-named
veths), `sudo ovs-vsctl list-br` (no lab bridges), `docker ps -a` (no
emulation containers). Captures: `04-leak/00-baseline.txt`,
`04-leak/10-after-runtime-stop.txt`, `04-leak/20-after-labctl-down.txt`.

### 6.3 Note: netns surfaces in this environment

mn nodes run WITHOUT named network namespaces here (`/var/run/netns` empty,
`ip netns list` empty inside the container and on the devcontainer, while
bridges/veths exist). The G4 netns criterion is therefore trivially
satisfied; the REAL leak surfaces on this host are veths + bridges +
processes — all three are captured. (Verified 2026-12-16.)

## 7. Upstream bugs hit (mnoptical@7ba048f — read-only; worked around, reported to A0)

1. REST `/rules?node=X` → HTTP 500 (`restRulesHandler` TypeError,
   dataplane.py:503). Rule state read from `model.switch_table`; forwarding
   state from the OVS flow tables.
2. `OpticalNet.setgainCmd` / REST `/setgain` are dead code at this pin:
   unguarded `phyLink.boost_amp.name` dereference (dataplane.py:150) PLUS
   calls to `reset_propagation_struct()`, `output_port_node1`,
   `port_to_optical_signal_power_out` — none exist anywhere in the package
   (grep-verified). Phase 4 fault test (b) uses `emulation/diamond_runtime.py:
   set_span_gain`: `Amplifier.mock_amp_gain_adjust()` (live-read by
   `output_amplified_power`) + `LineTerminal.turn_on()` (resets signal state,
   re-propagates end to end).
3. Layer separation: `link.py` contains NO intf-state logic — signal
   propagation ignores `Intf.up/down`. An L2 link-down does not reach the
   optical receiver; fault test (a) asserts the packet-side reaction and
   documents the decoupling (`linkdown.optical_layer_decoupled`).

4. `ROADM.connect()` always installs a MIRROR rule for bidirectional
    interfaces, but `delete_switch_rule()` refuses to delete a rule whose
    in_port carries no live signal — the mirror of a unidirectional
    lightpath can never be removed through the API (all5 evidence).
    `lightpath_release` sweeps the dead entries directly (mode
    declaration finding 7).
5. `OpticalLink` renames span amps with a direction prefix
    (`'%s-%s-' % (src, dst)`): canonical id `A-R1-R2` exists live only as
    `R1-R2-A-R1-R2` / `R2-R1-A-R1-R2` (mode declaration finding 8).

## 8. Evidence layout

```
evidence/phase4/
  00-mode-declaration.md      emulation mode + justification + env findings
  smoke.sh                    one-command reproduction (§1)
  smoke-run.log               the verified final smoke run (2026-12-16)
  01-lifecycle/               labctl up/status/down logs, all-run.raw.log,
                              lifecycle snapshots (create/monitor/release/
                              recreate), extracted JSON blocks, summary
  02-faults/                  fault-linkdown/up, fault-impairment(+restored)
  03-packet/                  packet-iperf.json
  04-leak/                    baseline / after-runtime-stop / after-labctl-down
  05-topology/                labctl emulation dump-* outputs
```