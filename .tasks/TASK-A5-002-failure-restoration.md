# Task brief: TASK-A5-002 — Failure detection + restoration (Phase 8, part 2)

**Task ID:** TASK-A5-002
**Owner agent:** A5 (continuation — you own `orchestrator/` AND `adapters/` per plan
§2.1; your Phase 7 state machine already declares RESTORING/RESTORED/RESTORE_FAILED).
**Why it is needed:** Plan Phase 8 / gate G8, part 2. A6 delivered the fault protocol +
injection harness + measurement schema (merged). You implement the restoration
sequence (plan steps 1-11) against a LIVE ACTIVE service: detect → recompute →
QoT-evaluate alternate → reserve → provision → verify → switch → release → measure.

## Dependencies / inputs (read first)

1. Plan file: "## Phase 8" (restoration sequence steps 1-11, restoration measurements,
   gate G8) — and your Phase 7 brief rulings in `.superpowers` ledger context: K=1
   ruling noted Phase 8 NEEDS the alternate route (this task extends it).
2. A6's deliverables (merged — consume, do not modify):
   - `observability/measurement_schema.json` + `observability/README.md` — field
     ownership: A6 fills injected/cleared/probe/observation; **YOU fill
     `t_fault_detected..t_service_restored` + `correlation.request_id/run_id`**.
     Join: reuse the harness `correlation_id` (`p8-<fault_id>-<runstamp>`), never fork
     it; your orchestrator `monotonic_timestamp` (seconds) × 1e9 == `mono_ns` (same
     clock source); adapter FAULT_SET rows carry `correlation_id: "-"` (join via
     `ts_utc` proximity). Validate your emitted records with
     `observability/validate_schemas.py`.
   - `experiments/fault_inject.py` + `experiments/instances/F-P8-00*.json` — the
     injection primitives (type 1 span cut via WSS cross-connect removal — NOT L2 and
     NOT `mn delLink` (proven no-op for propagation); type 2 EDFA −4 dB setgain;
     type 3 ROADM reset via node reset).
   - `experiments/interruption_probe.py` — `probe-icmp-echo-v1`: `probe_net` +
     `summarize` (background-thread pattern across inject→clear). **Caveat:** probe
     hosts (H-R1 10.0.0.1 → H-R4 10.0.0.4) exist in harness-style nets only — the
     adapter's stack has none. You must solve the probing surface for YOUR experiment
     topology (see Design freedom below) — measure interruption with this probe (the
     plan requires a dataplane probe/traffic test, not timestamp arithmetic alone).
   - `evidence/phase8/COMMANDS.md` — harness sequencing constraint AS BUILT: adapter
     DOWN during harness types 1-3 (bridge namespace + `mn -c` collisions), adapter UP
     for type 4. Your recovery experiments must work around this (see below).
   - Upstream dead surfaces (never build on): REST `/setgain` via that path (500 — use
     the working mn-level setgain the harness uses), `/disconnect` (404), `/rules?node=`
     (500). All captured in `evidence/phase8/00-environment/upstream-surface-probes/`.
3. Your Phase 7 code (yours): `orchestrator/` — state machine (RESTORING/RESTORED/
   RESTORE_FAILED already exist), admission pipeline, reconcile module, SQLite store,
   `AdapterClient`. `adapters/onos/lab_adapter.py` — the route table currently
   provisions ONLY via R2 (T-R1↔T-R4 canonical diamond); failover needs R3.

## Files owned

`orchestrator/`, `adapters/onos/` (EXTENSION ONLY — see constraints), `evidence/phase8b/`
(your evidence directory; do not write into A6's `evidence/phase8/`), additive test
scripts. READ-ONLY: `experiments/`, `observability/` (consume; if a primitive is
insufficient, report to A0 or extend via a NEW file you own — do not edit A6's),
`qot/`, `topology/`, `emulation/`, `compose.yaml`, `docs/runbook.md`, `scripts/labctl`.

## Constraints on adapters/ extension (you own it, but A3's contract rules)

- Northbound API (`/paths`, `/state`, `/events`, `/faults`, …) stays BACKWARD-COMPATIBLE
  (A5's own Phase 7 + any consumer depends on it; A3's README is the contract —
  update the README when you extend, mark the amendment).
- Route-table extension R2→R3 (alternate path T-R1→R3→R4) is REQUIRED for failover.
  Keep the single-lightpath serialization + mirror-sweep safety semantics. Document
  the extension in `adapters/onos/README.md` (amendment section).
- Anything beyond route-table + what failover verification needs → report to A0 first.

## Design freedom (investigate, decide, document in handoff)

The harness needed the adapter DOWN because of `mn -c`/bridge-namespace collisions.
Your recovery experiment needs a LIVE ACTIVE service under fault. Options (pick the
smallest that works; document the choice + why):
(a) run your experiment on the harness-style net (hosts exist → probe works) with your
    orchestrator+adapter pointed at that emulator instance (check what the adapter's
    emulator endpoint config allows);
(b) extend your experiment topology with the two probe hosts so the adapter stack
    itself carries the dataplane (bigger change — justify);
(c) request an A6 primitive change via A0.
Whatever you pick: the service under test must be provisioned through YOUR admission
pipeline (QoT-gated, reserved, ACTIVE per Phase 7 rules) before the fault lands.

## Implementation steps (plan steps 1-11, expanded)

1. Baseline: stack per your chosen design; submit a service through the full Phase 7
   pipeline → ACTIVE; probe baseline captured (interruption probe running or scripted
   around the fault window).
2. Fault injection: type 1 span cut on the ACTIVE path's span (F-P8-001-style
   primitive), protocol instance recorded per A6's schema; `t_fault_injected` filled
   by the injection (reuse A6's filling convention).
3. Detection: your declared mechanism (A6's recommendation: T-R4-monitor ch1 polling;
   or equivalent) → `t_fault_detected`; record `fault_detected` event (your event
   format + A6's measurement schema).
4. Canonical runtime state: mark the resource unavailable (your SQLite + any adapter
   view); update the GNPy input view (failed-resources list is already an admission
   input per your Phase 7 §7.2 step 2 — feed it).
5. Recompute candidates for the affected service (exclude the failed resource);
   record `t_recompute_started/finished`.
6. QoT the alternate path with current spectrum occupancy (real worker evaluation;
   nulls-semantic; if QoT-infeasible → RESTORE_FAILED with recorded reason, no
   fabrication).
7. Reserve alternate resources transactionally; provision via the extended adapter
   (R3 route); `t_provision_started`; await adapter PROVISIONED + emulator
   verification (your Phase 7 rule: never ACTIVE on HTTP 200 alone); verify dataplane
   (probe recovery edge — the plan's interruption duration comes from HERE); switch
   service state to RESTORED; `t_service_restored`.
8. Release failed-path reservations only after the alternate is active AND cleanup
   policy allows (your Phase 7 release machinery; record the policy decision).
9. Fault clear: restore the cut span (A6's clear primitive); record
   `t_fault_cleared`; automatic reversion policy: DECLARED — do NOT silently preempt
   the active restored path (plan §11); the original path stays standby unless an
   explicit re-optimization is declared (keep it simple: no preemption; document).
10. Restore-failure path: demonstrate at least one RESTORE_FAILED case (e.g. fault
    the alternate path's span too, or inject a QoT-infeasible alternate) with clean
    recorded state (no zombie reservations, service state honest).
11. Measurements: all seven t_* + derived quantities per A6's schema, validated by
    `observability/validate_schemas.py`; interruption duration from the probe.
12. Evidence under `evidence/phase8b/`: full event streams, measurement records +
    validator output, probe raw data, adapter/emulator dumps before/during/after,
    restore-failure case, COMMANDS.md. Preserve failures (A6's runs 1-5 precedent).
13. Tests: re-runnable suite (one command, non-zero on failure) covering: happy
    restoration, restore-failure, no-preemption-after-clear, measurement schema
    validity. Commit on your branch. No merge/push.

## Acceptance criteria (plan G8 + this task's slice)

- [ ] Link-failure scenario produces an auditable event sequence (your events + A6's
      measurements, joined by correlation_id) and a MEASURED restoration result.
- [ ] Service not labelled RESTORED until ONOS/emulator state AND service verification
      (probe) pass — evidence shows the verification, not just state transitions.
- [ ] All seven t_* fields + derived quantities present, schema-valid, mono/UTC pairs.
- [ ] Interruption duration measured by the declared dataplane probe (not arithmetic
      on control-plane timestamps).
- [ ] Alternate path provisioned through the FULL pipeline (QoT-gated, transactionally
      reserved, adapter-verified) — not a bypass.
- [ ] Failed-path reservations released per declared policy AFTER alternate active.
- [ ] Fault cleared without preemption; reversion policy declared.
- [ ] RESTORE_FAILED path demonstrated with clean state.
- [ ] Adapter route-table extension documented (README amendment); northbound API
      backward-compatible (your Phase 7 suite still passes unmodified — re-run it).
- [ ] Teardown leak-free.

## Known risks / notes

- Type-3 cascade artifact (A6): ROADM reset clears downstream switch_table AND the
  terminal's rx association; recovery needs rule reinstall + `T-R4.connect(...)`.
  Relevant if your restore-failure or clear sequence touches a reset node.
- Type-2 impairment keeps the service up (probe shows no interruption) — do not treat
  it as a cut in your scenarios.
- Single-lightpath serialization still holds: your failover must not attempt two
  concurrent adapter operations.
- The mirror-sweep mutates switch_table directly (A2's upstream note) — your R3
  provisioning inherits this; keep the sweep semantics.

## Commit / branch

Continue on `a5-orchestrator` (synced to current `a0-orchestration` HEAD by A0 before
dispatch). A0 merges after review.

## Handoff notes to A0

Report: G8-part-2 criterion status + evidence paths; design choice for the experiment
topology + why; detection mechanism + measured detection time; restoration timing
table (all t_* + derived); probe results (interruption duration); route-table
extension summary + README amendment; restore-failure case; reversion policy;
Phase 7 suite re-run result (backward compat); leaks; contradictions/decisions needed.