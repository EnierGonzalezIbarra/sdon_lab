# Task brief: TASK-A6-001 — Fault protocol, injection harness, measurement schema (Phase 8, part 1)

**Task ID:** TASK-A6-001
**Owner agent:** A6 (new agent — experiments/observability per plan §2.1)
**Why it is needed:** Plan Phase 8 / gate G8, part 1. Plan §2.4 dependency rule:
"A6 defines experiment IDs and event schemas before A5/A4 emit events." Your task
delivers the fault protocol + injection harness + measurement/event schema that
A5's restoration pipeline (TASK-A5-002, dispatched after yours merges) must emit.
Do NOT implement restoration logic — that is A5's.

## Dependencies / inputs (read first)

1. Plan file: "## Phase 8" (fault types 1-4, fault protocol fields, restoration
   sequence steps 1-11 — your schema must carry the measurement fields the sequence
   records, fault types, protocol fields, and measurements list). Gate G8.
2. A2's Phase 4 evidence + runtime (READ-ONLY reference): `emulation/diamond_runtime.py`,
   `evidence/phase4/02-faults/` (link down/up + EDFA −4 dB impairment were done there —
   the impairment numbers −32.451→−36.451→restored are your precedent), and the
   upstream-bug notes (REST /rules 500; mirror-rule sweep mutates switch_table; amp
   names get direction prefixes).
3. A3's adapter (READ-ONLY): `adapters/onos/README.md` + `adapters/onos/lab_adapter.py`
   — the TEST-ONLY `POST /faults {mode: none|timeout|sb_down|mid_fail}` surface is
   your control-channel-interruption injection (fault type 4) and its `events.jsonl`
   schema is your cross-reference basis. A5 proved it works (Phase 7 §06-rollback).
4. A5's orchestrator (READ-ONLY): `orchestrator/` — event format already implemented
   (`run_id, request_id, previous_state, new_state, reason, utc_timestamp,
   monotonic_timestamp, correlation_id` in `events`); your fault-event schema must
   CROSS-REFERENCE this (shared correlation ids / request ids), not fork it.
5. `topology/reference-diamond.yaml` (fixture `f639873f…`) + `topology/SCHEMA.md`:
   element/link ids for fault targets.
6. `docs/runbook.md` + `evidence/environment/codespaces-01/assessment.md` (host).

## Files owned

In YOUR worktree: `experiments/` (harness + protocol docs), `observability/`
(schema + validator), `evidence/phase8/`. READ-ONLY: everything else — especially
`orchestrator/`, `adapters/`, `qot/`, `emulation/`, `topology/`, `compose.yaml`,
`docs/runbook.md`, `scripts/labctl`. Report blockers to A0.

## Implementation steps

1. Baseline: `labctl up` + `labctl adapter up` (cp .env.example .env first); verify
   the diamond baseline (monitor shows expected gOSNR; emulator REST reachable via
   the container). Record version/metadata (plan evidence rules).
2. Fault protocol schema (`observability/fault_protocol.schema.json` or equivalent):
   EVERY field of the plan's fault protocol — fault ID + type; target resource ID
   (canonical topology element ids); injection method (named, reproducible command
   sequence); scheduled injection time or event trigger; hold duration; clear/
   recovery method; expected affected services; restoration enabled (bool);
   announcement mode (hidden-from-routing vs announced-immediately); expected
   metrics + pass/fail criteria. Validate with a small validator (stdlib jsonschema
   subset or hand-rolled — no new deps without justification).
3. Measurement/event schema (`observability/`): the plan's measurement list
   (`t_fault_injected, t_fault_detected, t_recompute_started, t_recompute_finished,
   t_provision_started, t_service_restored, t_fault_cleared`) + derived quantities
   (detection time, computation time, restoration provisioning time, total
   restoration time, service interruption duration via a DEFINED dataplane probe).
   Semantics: monotonic clock for intervals, UTC wall-clock for cross-component
   correlation (plan requirement — encode it in the schema, e.g. `*_mono_ns` +
   `*_utc` pairs). Fault event schema cross-references A5's existing event fields
   (correlation_id/request_id) — document the join.
4. Injection harness (`experiments/fault_inject.py` or similar, stdlib + curl/REST):
   - **Type 1 fiber/span cut:** optical-level link removal via emulator/mn primitives
     (NOT L2 Intf down — A2 documented that L2 events do not reach optical reception;
     cite this). Target: a span of the diamond (e.g. L-R2-R4). Clear method restores
     it. Demonstrate: gOSNR monitor responds (precedent: Phase 4 numbers).
   - **Type 2 EDFA failure/impairment:** declared gain change via setgain (Phase 4
     precedent: −4 dB → −32.451→−36.451 → restored). Declare expected metric shift.
   - **Type 3 ROADM/terminal unavailability:** VERIFY whether the emulator supports
     it; if yes implement; if no, record the support finding with evidence (a
     documented NOT-SUPPORTED with the reason satisfies "if the emulator supports it").
   - **Type 4 control-channel interruption:** adapter `POST /faults {mode: sb_down}`
     (proven in Phase 5 §07) — kept SEPARATE from optical faults per plan; document
     the separation (optical propagation continues; control path only).
   - Each type: an instance of the protocol schema (fault IDs like `F-P8-001…`),
     injected + cleared at least once each with raw evidence (monitor dumps before/
     during/after, timestamps, injection commands verbatim).
5. Experiment IDs (`experiments/README.md`): declare the ID scheme (e.g. `EXP-P8-<n>`)
   and the run-directory convention stub — Phase 9 (A6, later) owns the full run
   directory; do not build it now, just reserve the ID space and document.
6. Interruption probe definition: declare the dataplane probe you will use for
   "service interruption duration" (e.g. ping interval/count or iperf flow with
   timestamps — Phase 4 used ping + iperf v2; choose one, define measurement points,
   make it scriptable for A5's restoration tests to invoke).
7. Evidence under `evidence/phase8/`: protocol + schema docs, all four fault-type
   injections (raw before/during/after captures), validator runs (positive + one
   negative: invalid protocol instance must FAIL validation), COMMANDS.md.
   Preserve failures.
8. Tests: validator + harness self-checks re-runnable (one command, non-zero on
   failure). Commit on your branch. No merge/push.

## Commands to execute (minimum)

- labctl up/status; baseline monitor dump
- each fault type: inject → capture → clear → capture (raw REST/monitor output)
- validator positive + negative runs

## Expected outputs

Fault protocol + measurement/event schemas (validated), working injection harness for
the four fault types (type 3 = implemented or documented-not-supported), experiment ID
scheme, interruption probe definition — everything A5 needs to build restoration.

## Automated tests

One documented command; validator negative case included.

## Acceptance criteria

- [ ] All four fault types defined per the plan's protocol fields; type 3 support
      question answered with evidence either way.
- [ ] Injection demonstrated for each type (raw evidence, monitor responses, clear
      methods verified — emulator back to baseline after each).
- [ ] Measurement schema carries all seven t_* fields + derived-quantity definitions +
      mono/UTC dual-timestamp semantics + join to A5's event fields.
- [ ] Validator: positive passes, invalid instance fails.
- [ ] Interruption probe declared + scriptable.
- [ ] Experiment ID scheme reserved; no Phase 9 scope creep.
- [ ] Teardown leak-free (Phase 4/5/7 leak-surface pattern).

## Evidence to retain

All raw captures + validator runs. Preserve failures.

## Known risks / notes

- Emulator REST binds loopback inside its container — inject from inside (the
  established pattern) or via the adapter's documented surfaces only.
- A2's upstream-bug list applies to your harness (amp name prefixes, /rules 500).
- Do NOT modify the adapter or orchestrator to make injection work — if a needed
  surface is missing, report to A0 (A5's route-table extension is A5's task).
- Type 4 uses the adapter's TEST-ONLY fault mode — that is its designed purpose
  (A3 built it for exactly this); no adapter change needed.

## Commit / branch

New branch `a6-fault-protocol` from current `a0-orchestration` HEAD in a NEW worktree
created by A0. A0 merges after review.

## Handoff notes to A0

Report: G8-part-1 criterion status + evidence paths; schema summaries (protocol +
measurement); type-3 support finding; injection results per type; probe definition;
experiment IDs; validator results; anything A5 must know (interface summary for the
TASK-A5-002 brief).