# Phase 4 — Emulation mode declaration (TASK-A2-002, gate G4)

Date: 2026-12-16 · Branch: `a2-emulation` · Declared BEFORE any Phase 4 runtime code, per brief.

## Declaration: FULL EMULATION

The Phase 4 runtime runs the canonical diamond topology in Mininet-Optical
**full emulation mode**, not pure simulation mode.

Definitions (mnoptical tutorial, `/opt/mininet-optical/docs/source/tutorial.md`
inside `sdon-lab/optical-emulator:local`, verified 2026-12-16):

- **Simulation mode** — optical transmissions are computed only; no Linux
  dataplane, no packet devices, no external control plane. No root needed.
- **Full emulation mode** — "supports sending data through the emulated
  network", models packet devices, supports an external SDN control plane.
  Requires root/privileged (creates Linux netns, veths, OVS bridges).

## Justification (why full emulation is required here)

1. **G4 leak criteria are dataplane criteria.** The gate demands verification
   after runtime stop + `labctl down`: `sudo ip netns list` empty, no lab veth
   pairs (`ip link`), no lab OVS bridges (`ovs-vsctl list-br`), no emulator
   processes. Those surfaces only exist if the runtime creates real Linux
   netns/veth/OVS bridges — i.e. full emulation. In simulation mode there is
   nothing to leak and the criteria would be vacuous.
2. **Packet-side scope is in scope for this phase.** G4: "packet path works if
   in scope". Full emulation is the only mode where `ping`/`iperf` can traverse
   the emulated network (mnoptical tutorial: emulation mode "supports sending
   data through the emulated network"). The declared packet-side scope is
   **ping + iperf** (see evidence/phase4/03-packet/).
3. **Signal-continuity monitoring must be real.** G4 lifecycle demands monitor
   values (OSNR/gOSNR/power), not just REST 200s. Full emulation computes the
   optical PHY per signal across real spans/amps and drives receiver callbacks
   (block/unblock) — verified live in the Phase 4 probe (T-R4 receiver
   callback: "Success! gOSNR 26.8 dB" on lightpath create).
4. **Consistency with the rest of the lab.** The compose `optical-emulator`
   service is `privileged: true` with the host OVS socket mounted (A3-proven
   shared-netns pattern); the A3 spike and Phase 3 smoke already ran mn in this
   mode. The Phase 4 runtime uses the same proven container pattern.

## What "full emulation" concretely means here

- mn nodes (ROADMs, Terminals, hosts) are real Linux processes in per-node
  network namespaces; inter-node links are real veth pairs attached to real
  OVS bridges (created via the host ovsdb socket).
- The optical layer (spans, EDFAs, WSS switching, receiver sensitivity) is
  mnoptical's computed PHY on top of that packet dataplane (GN-model span
  physics; upstream-fixed SMF fibre default — see topology/converters/to_mnoptical.py
  docstring and evidence/phase4/00-mode-declaration.md "Physics tuning").
- Containers run `--privileged --network host` (shared devcontainer netns;
  A3-proven, compose.yaml header). No published ports; the mnoptical REST
  agent binds `localhost:8080` INSIDE the container (runbook §5).

## Physics tuning decision (per-span fibre physics)

mnoptical `Span` physics is upstream-fixed: SMF default fibre parameters for
every span (no per-span fibre-type selection in the mn API at pin 7ba048f).
Decision: **accept the upstream default; no per-span tuning.** Span length and
EDFA target gain (span-loss compensation) come from the canonical model, so
per-span loss/gain realism is preserved; only the fibre dispersion/nonlinearity
coefficients are uniform. Recorded here; no code impact.

## Image identity

No emulator image rebuild for Phase 4 (packet-side tooling `ping` + `iperf` v2
already present in `sdon-lab/optical-emulator:local`; verified 2026-12-16).
Image under test: `sdon-lab/optical-emulator:local`, id `98a09763fdf1`,
built 2026-12-16T03:39:15Z (mininet 2.3.1b4 + mnoptical@7ba048f).

## Leak-surface inventory (what G4 checks, captured in evidence/phase4/04-leak/)

| Surface | Command | Expected after teardown |
|---|---|---|
| network namespaces | `sudo ip netns list` (devcontainer) + `docker exec <c> ip netns list` | empty |
| veth pairs | `ip link show type veth` | no lab veths |
| OVS bridges | `sudo ovs-vsctl list-br` | no lab bridges (R*, T-*, ovsbr* mn names) |
| processes | `docker ps -a` + `pgrep -f 'mn\|ovs'` in container | no emulation container/processes |

## Environment findings (2026-12-16, verified empirically — affect reproduction)

1. **OVS daemons after devcontainer restart.** `sudo service openvswitch-switch
   start` was observed to bring up `ovsdb-server` ONLY (stale pidfile from the
   dead `ovs-vswitchd` blocks it); `ovs-vswitchd` had to be started manually
   (`sudo /usr/sbin/ovs-vswitchd unix:/var/run/openvswitch/db.sock --monitor
   --no-chdir --log-file=... --pidfile=... --detach`). Symptom without it:
   `ovs-vsctl` from inside a container hangs mid-transaction. Both daemons must
   run before any mn run. The runtime preflights this (`ovs_preflight`,
   exit 2 with a fix hint); `labctl doctor` checks the kernel module only
   (A1-owned, not extended per the additive-only rule).
2. **`ovs-vsctl del-br` does NOT delete veth ports on this host** (verified
   2026-12-16 with a controlled experiment: bridge+port created, `del-br`,
   port detached but both veth ends persisted; repeated after minutes).
   Consequence: `mn -c` / `net.stop()` leak lab veths here. Mitigation (owned
   code): explicit lab-named veth sweep in the runtime teardown
   (`cleanup_lab_veths`) and in `labctl emulation down`; smoke.sh verifies the
   veth surface after every run.
3. **mn nodes run WITHOUT named netns in this environment** (`/var/run/netns`
   empty, `ip netns list` empty inside container and on the devcontainer,
   while bridges/veths/node shells all exist). The G4 `ip netns list` check is
   therefore trivially satisfied; the REAL leak surface here is veths +
   bridges + processes — all three are captured.
4. **Upstream mnoptical@7ba048f bugs hit by Phase 4 (worked around, reported
   to A0; not fixed — qot/adapters/mnoptical are read-only):**
   - REST `/rules?node=X` → HTTP 500 (`restRulesHandler` TypeError,
     dataplane.py:503). Rule state read from `model.switch_table` instead;
     forwarding state from OVS flow tables.
   - `OpticalNet.setgainCmd` / REST `/setgain` are DEAD CODE at this pin
     (grep-verified): besides the unguarded `phyLink.boost_amp.name`
     dereference (dataplane.py:150), they call `reset_propagation_struct()`,
     `output_port_node1` and `port_to_optical_signal_power_out`, which exist
     nowhere in the package. Phase 4 fault test (b) uses a guarded helper
     (`emulation/diamond_runtime.py: set_span_gain`) on the verified-working
     mechanism: `Amplifier.mock_amp_gain_adjust()` (sets target_gain +
     system_gain, read live by `output_amplified_power`) followed by
     `LineTerminal.turn_on()` (resets signal state to launch, re-propagates
     end to end). Whether the monitor values actually move is empirical;
     the fault test asserts it (power delta + reversibility).
    - `Roadm.delete_switch_rule` deletes a rule ONLY while the signal is
      still present at the input port, and its post-delete `switch()`
      propagates the removal downstream — so releasing a lightpath
      source-first silently orphans the downstream ROADM rules (all4
      evidence: R2/R4 rules survived a source-first release). The runtime
      releases dest→source (`lightpath_release`).
    - `OpticalIntf` (mn TCIntf subclass) has NO `.down()`/`.up()` methods —
      span down/up uses mn's own CLI mechanism (`ip link set <intf>
      down|up` via the node shell).
5. **ROADM insertion loss — canonical-schema gap (decision reported to
   A0).** Plan §3.2 requires the schema to carry "ROADM insertion
   loss/equalization assumptions", but the canonical fixture declares
   none, and mnoptical's `Roadm` default is 17 dB — which puts the
   reference lightpath OUT of budget (all4: gOSNR 10.5 dB < 20 dB rx
   threshold, receiver blocks, packet path dead). Phase 4 extends the
   GENERATOR (brief-allowed) to set `insertion_loss_dB=0.0` explicitly —
   consistent with the canonical design rule (amp target_gain = span
   loss) — and regenerates the mn artifact (fixture sha unchanged; drift
   test green). Empirical baseline with 0 dB: gOSNR ~26.8 dB at T-R4
   (probe v4 + all5). If A0 wants a non-zero ROADM loss modelled, that
   is a canonical-fixture addition (schema change), not a Phase 4 edit.
6. **Host/session restarts leave orphan lab OVS bridges.** A mid-run
   server restart (2026-12-16) was followed by 8 lab bridges (R1-R4,
   T-R1-T-R4) with dangling port refs and 0 veths/netns — `mn -c` inside
   the dead container never ran. smoke.sh Phase 0 FAILS on a dirty
   baseline with a cleanup hint; `labctl emulation down` sweeps what it
   knows about. Full manual recovery: del-br each lab bridge + the veth
   sweep in COMMANDS.md §0.
7. **ROADM.connect() always installs a MIRROR rule; remove cannot delete
   it.** For bidirectional `OpticalIntf`s (`isInput()` and `isOutput()`
   both True), `ROADM.connect(port1, port2, ...)` installs BOTH
   `(port1→port2)` and `(port2→port1)` rules (dataplane.py: "Install
   reverse rule if interfaces are bidirectional"). But
   `delete_switch_rule(in_port, ...)` only deletes when a live signal is
   present at `in_port` (node.py) — the mirror rule's in_port never
   carries the unidirectional lightpath signal, so it can NEVER be removed
   through the API (all5 evidence: R2 `(2,1)→1` and R4 `(3,1)→1` survived
   a dest→source release). The residual entries are dead (no signal at
   in_port; OVS flows already deleted for both directions by dpRemove),
   so `lightpath_release` sweeps them + their bookkeeping maps directly.
   Reported to A0 (upstream API gap, not fixed — read-only).
8. **OpticalLink renames span amps with a direction prefix.** The
   `component()` helper prefixes every span amp name with
   `'%s-%s-' % (src, dst)` per direction (dataplane.py), so the canonical
   amp id `A-R1-R2` exists live as `R1-R2-A-R1-R2` (phyLink1, R1→R2) and
   `R2-R1-A-R1-R2` (phyLink2). Fault test (b) targets the lightpath-
   direction amp (`R1-R2-A-R1-R2`; the R1-R2 link is created
   `addLink(R1, R2)`, so phyLink1 = the lightpath direction). The
   canonical id itself never appears in the live net (all5: lookup by
   `A-R1-R2` returned None).
