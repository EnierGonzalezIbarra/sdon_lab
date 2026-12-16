# Task brief: TASK-A2-002 — Mininet-Optical emulation + dataplane validation (Phase 4)

**Task ID:** TASK-A2-002 (A0-assigned; the plan's §8 has no packet for Phase 4 — the plan's
"## Phase 4" steps 1-8, its "Important limitations", and gate G4 are the binding spec)
**Owner agent:** A2 (continuation — you built the canonical model and generators; Phase 4
is "A2 with A3" per the plan, but every G4 criterion is emulator-side; A3's spike evidence
and `adapters/onos/README.md` are read-only references. Escalate to A0 only if you need
live ONOS interaction, which Phase 4 does not.)
**Why it is needed:** G4 proves the optical topology actually emulates: lightpaths can be
created, monitored, released, and recreated with zero leaks, and impairment/link-down
behaviour is verified independently of ONOS. Phases 5-8 all build on a verified dataplane.

## Dependencies / inputs

- Plan file: "## Phase 4" (steps 1-8 + Important limitations + gate G4) — read in full.
- Your Phase 3 output (merged): `topology/reference-diamond.yaml` (sha 99f43c45…),
  `topology/generated/mininet-optical/reference-diamond-mn.py` + graph JSON,
  `topology/SCHEMA.md`, `topology/converters/`, `topology-tests/` (34 tests), and your
  final-report notes: (a) mnoptical Span physics is upstream-fixed (SMF default) —
  per-span fibre-physics tuning is YOUR Phase 4 decision, document it; (b) packet-side
  hosts / ROADM connect rules / lightpath creation were deferred to you; the mn script's
  `--serve` flag is the REST hook; (c) the 40 km chord uses `std_low_gain` at its 8 dB
  minimum — if your emulation changes amplifier choices, update the provenance record.
- A1's foundation (read-only except where noted): `docs/runbook.md` (§9 ONOS/karaf
  semantics; §7 host-tools convention), `scripts/labctl` (additive topology group exists;
  you may ADD an `emulation` group — same conventions, +diff discipline), `compose.yaml`
  (emulator service: privileged, network_mode: host, `./topology:/lab/topology:ro`,
  OVS socket mount, `sleep infinity` command), emulator image `sdon-lab/optical-emulator:local`
  (built; mininet 2.3.1b4 + mnoptical@7ba048f + mn/ovs-vsctl proven).
- A3 evidence (read-only): `evidence/spikes/onos-mininet-optical/` (simplelink patterns,
  connectivity matrix, `smoke.sh`), `adapters/onos/README.md`.
- A4 (read-only): `qot/` worker + `models/gnpy/` — Phase 4 does NOT call QoT; G5/G7 do.
- Host: read `evidence/environment/codespaces-01/assessment.md`; OVS module check first
  (`lsmod | grep openvswitch` → else `scripts/host/load-ovs-kernel-modules.sh`).
  4 vCPU / 15.6 GiB; one emulator stack at a time; no heavy parallel builds.

## Files owned (Phase 4 scope)

In YOUR worktree: `topology/` (extensions + generated mn artifacts you author),
`infra/mininet-optical/` (OWNED THIS PHASE — if emulation needs image changes, e.g.
packet-side tooling, you may edit its Dockerfile; rebuild sequentially, record the new
image identity, and update any reference per repo convention), `scripts/labctl` (additive
`emulation` group ONLY), `emulation/` or equivalent for your mn topology/runtime scripts
(your choice; document), `topology-tests/` (extensions), `evidence/phase4/`.
READ-ONLY: `qot/`, `adapters/`, `compose.yaml` (if you truly need a compose change, stop
and report to A0), `docs/runbook.md` (cite; A0 will ask A1-successor to update),
`scripts/preflight-ubuntu.sh`, `scripts/host/`, `evidence/spikes/`, `evidence/phase2/`,
`evidence/phase3/` (read, don't edit), plan, `.tasks/`.

## Emulation-mode declaration (do this FIRST)

The plan distinguishes pure simulation from full emulation (Linux veths/namespaces, root
privileges). Declare which mode you implement and why, per the plan's limitations section.
G4's leak criteria (no leaked netns/veth/bridges/processes after `labctl down`) imply full
emulation for the dataplane tests — if you choose otherwise for any test, justify it
explicitly in the evidence.

## Implementation steps (plan Phase 4 steps 1-8, expanded)

1. Topology runtime: a script (under your owned paths) that starts the four ROADM sites,
   optical terminals, fiber links, amplifiers, and — per your declared emulation mode —
   the packet-side hosts/switches. It must consume YOUR generated mn artifacts
   (`reference-diamond-mn.py`/graph) or extend the generator so the canonical model remains
   the single source of truth (no hand-maintained parallel topology).
2. REST endpoint: the emulator REST agent (`mnoptical/rest.py` / your `--serve` hook) must
   be reachable for lab control. It binds loopback inside the container (A3 fact) — run
   control commands from inside the emulator container (shared-netns pattern) or document
   the access path. Lab-network-only: no published ports (A0 ruling stands).
3. Dump commands under `labctl emulation` (additive): live topology, node/port map,
   signal state, available optical monitoring values. Each dump written as machine-readable
   JSON under your evidence/run paths.
4. Single lightpath: create one R1→R4 lightpath on a declared slot; validate source-to-
   destination SIGNAL CONTINUITY (monitor values, not just REST 200 — A3's lesson: verify
   emulator state changed). Capture before/during/after REST traces + dumps.
5. Packet-side: if your emulation mode includes packet forwarding, configure a test path
   and verify `ping` + `iperf3` (tooling may require your owned Dockerfile change). If you
   scope packet-side OUT, that is a documented A0-reportable decision with evidence of
   why (G4 says "if packet forwarding is in scope" — but the plan's step 1 says hosts are
   "required by the chosen emulation mode", so a silent skip is not acceptable).
6. Release: releasing the lightpath removes its forwarding/cross-connect state AND returns
   its spectrum resource to the allocator. Prove both: post-release dumps show the state
   gone, and a subsequent re-create on the SAME slot succeeds (or the allocator state is
   otherwise observably reclaimed).
7. Fault tests independent of ONOS: (a) link down/up on one span — verify monitoring/
   state reaction and recovery; (b) one equipment impairment change (e.g. amplifier gain
   or a span attenuation within the emulator's capabilities) — verify the effect is
   observable and reversible. No ONOS involvement in either test.
8. Lightpath lifecycle per G4: create → monitor → release → RECREATE (fresh cycle), all
   from inside the emulator container, cleanly repeatable.
9. Leak verification (G4 core): after your runtime stops AND `labctl down` (and a final
   `labctl reset` if you extended it): `sudo ip netns list` empty, no lab veth pairs
   (check `ip link` for lab prefixes), `sudo ovs-vsctl list-br` empty of lab bridges
   (if mn names bridges outside the `lab-*` pattern, extend `labctl reset`'s cleanup
   pattern — additive, owned), no emulator processes. Capture ALL of it.
10. Evidence under `evidence/phase4/`: mode declaration, runtime scripts, every REST
    request/response trace, every dump (JSON), lifecycle logs, fault-test before/after,
    leak verification, image identity if rebuilt, COMMANDS.md. Preserve failures.
11. Tests: extend `topology-tests/` (or your test dir) so the lifecycle + leak checks are
    re-runnable (a smoke script with non-zero exit on failure, following A3's smoke.sh
    pattern is acceptable). Document the one-command reproduction.
12. Commit on your branch. Do NOT merge/push.

## Commands to execute (minimum)

- emulator container start/stop cycles; mn runtime from inside it
- REST curls (inside container) for connect/rules/monitor/reset + your dumps
- ping/iperf3 if packet-side in scope; link-down/impairment injections
- `labctl down` + leak verification commands

## Expected outputs

Working emulation runtime for the canonical topology; labctl emulation dumps; verified
lightpath lifecycle (create/monitor/release/recreate); fault tests; leak-free teardown;
evidence bundle; tests.

## Automated tests

Re-runnable lifecycle + leak smoke (non-zero on failure). Existing 34 topology tests must
still pass (`python3 -m pytest topology-tests/ -q`).

## Acceptance criteria (plan G4 + this task's slice)

- [ ] Optical topology starts and resets cleanly from inside the Mininet-Optical container.
- [ ] Test lightpath created, monitored (signal continuity at emulator level), released,
      and recreated — spectrum reclaimed observably.
- [ ] Host shows NO leaked namespaces, veth pairs, OVS bridges, or emulator processes after
      `labctl down` (captured).
- [ ] Packet path verified IF packet forwarding in scope; scope decision declared + justified.
- [ ] Link down/up + one impairment change verified independently of ONOS.
- [ ] Topology + port mapping preserved as machine-readable evidence.
- [ ] Canonical model remains single source of truth (generated artifacts, not hand twins).
- [ ] labctl additions are additive-only; existing tests green; cleanup verified; every
      claim backed by captured output.

## Evidence to retain

All traces/dumps/logs/hashes. Preserve failures.

## Known risks / unresolved questions

- mnoptical bidirectional-link + port-mapping semantics are error-prone (plan says so
  explicitly): test, don't assume; the A3 spike hit a 6653 collision once already.
- mn deletes /tmp/*.log on every invocation — no state under /tmp in mn containers.
- Emulator image rebuilds change the local image identity; record old→new and note any
  G2 inventory impact (image is `build:`-based, so compose is unaffected, but the runbook
  digest table should get an addendum — cite it for A0, don't edit the runbook).
- Spectrum "allocator" in pure mn may be your own bookkeeping (mnoptical has no RWA
  controller); that's fine for G4 — declare what "returned to the allocator" means in
  your implementation (G7 owns the real allocator).

## Commit / branch

New branch `a2-emulation` from current `a0-orchestration` HEAD (includes the post-G3 CLI
fix 2d153be) in your existing worktree. A0 merges after review.

## Handoff notes to A0

Report: emulation-mode declaration, G4 criterion-by-criterion status + evidence paths,
lightpath lifecycle result (incl. spectrum-reclaim semantics), fault-test results, leak
verification, packet-side scope decision, labctl additions, image identity changes, test
summary, anything contradicting the plan or needing an A0 decision.