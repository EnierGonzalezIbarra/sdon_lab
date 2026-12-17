# Task brief: TASK-A5-001 — QoT-aware orchestration, routing, wavelength assignment (Phase 7)

**Task ID:** TASK-A5-001
**Owner agent:** A5 (new agent; A3/A4 provide interface support via their docs)
**Why it is needed:** Plan Phase 7 / gate G7. The system provisions an end-to-end
service through ONOS only after QoT AND spectrum checks; rejects QoT-infeasible
candidates; prevents double assignment under concurrency; cleans up failed
provisioning; restores coherent state after restart.

## Dependencies / inputs (read first, in this order)

1. Plan file: "## Phase 7" (§7.1 state machine, §7.2 admission algorithm steps 1-12,
   §7.3 algorithm set, §7.4 fixed-grid, §7.5 concurrency/consistency, §7.6 rollback +
   reconciliation, gate G7). Also §8 task-packet conventions.
2. `adapters/onos/README.md` (A3's northbound interface doc — your provisioning backend):
   - `http://127.0.0.1:8090/api/v1`: `POST /paths {correlation_id, source, destination,
     slot}` → 202; `GET /paths/<cid>`; `DELETE /paths/<cid>`; `GET /state`;
     `GET /events?limit=N`; `GET /health`; `POST /faults` (TEST-ONLY fault injection:
     none|timeout|sb_down|mid_fail — use it for your cleanup/rollback tests);
     `POST /shutdown`.
   - **QoT seam:** `Adapter.qot_gate(request)` is a passthrough today — YOU do not
     modify the adapter. Your orchestrator calls the QoT worker itself BEFORE
     `POST /paths`; the seam exists so admission policy stays out of adapter code.
   - **Ledger source:** adapter events JSONL (`runtime/emulator/events.jsonl` host-side):
     `{ts_utc, correlation_id, event, state, reason}` — cross-reference your events.
   - **State mechanism (ADR-001 A4, A0-ratified):** NO ONOS intents. Per-request state =
     adapter state machine + events; ONOS-native persistent state = 4 ROADM device
     registrations in netcfg `devices` class. "Reconcile with ONOS" (plan §7.6) means:
     reconcile with these device registrations + adapter `/state` + emulator dumps —
     not with intents.
   - **Single-lightpath serialization:** adapter route table T-R1↔T-R4 canonical diamond
     only; one lightpath at a time (mirror-sweep safety). Your orchestrator MUST
     serialize ONOS provisioning calls (queue them); see §Concurrency design below.
   - Startup: `./scripts/labctl up` (compose stack incl. OAR ensure), then
     `./scripts/labctl adapter up`. Teardown: `labctl adapter down` + `labctl down`.
3. `qot/` contract (A4): `qot/contract.py` + `evidence/phase6/ADR-002-amendment-1.md`
   (§14) — the §6.3 request contract: `request_id` (pattern-constrained), `topology_id`
   (`diamond-v1`), `topology_sha256`, `active_services_snapshot_sha256` (canonical
   serialisation semantics in §14.2 — sort by frequency, float-coerce, compact JSON;
   empty = `[]`), `source`/`destination`/`candidate_path` with EXACT topology uids
   (`"trx R1"`, `"fiber L-R1-R2 (R1->R2)"`), `spectrum{center_frequency_hz,
   slot_width_hz}`, `transceiver_mode` (`sdon-lab-trx/QPSK-32GBd` style),
   `directionality`. Response: feasible/rejection_reasons/nulls-semantic (never
   fabricate BER in OSNR-only modes). Modes: `evidence/phase6/MODES.md` (QPSK/QAM16
   families, RX vs OSNR-only variants).
   **Concurrency (ADR-002 §14.6):** evaluations SERIALISED by module lock, ~2-4 ms per
   unidirectional eval. Serialize your admission passes (one QoT worker process; batch
   evaluations inside your admission lock — fine at this scale).
4. `topology/SCHEMA.md` + `topology/reference-diamond.yaml` (fixture sha `f639873f…`):
   fixed grid 8 × 50 GHz slots, 191.35-191.70 THz (plan §6.3's 193.1 THz example is
   OUTSIDE the grid — **grid enforcement is YOUR admission layer's job**, per ADR-002
   §14.1). `topology/generated/onos/reference-diamond-inventory.json` (hash `c484360f…`)
   is the authoritative port/element reference.
5. `docs/runbook.md` (§9 karaf/ONOS restart semantics), `evidence/phase5/COMMANDS.md`
   (adapter ops), `evidence/phase6/COMMANDS.md` (worker ops),
   `evidence/environment/codespaces-01/assessment.md` (host: check OVS modules first —
   `scripts/host/load-ovs-kernel-modules.sh`; devcontainer restart kills OVS daemons).

## Files owned

In YOUR worktree: `orchestrator/` (implementation + tests), `evidence/phase7/`,
`scripts/labctl` (additive group ONLY, e.g. `orchestrate` — do not touch existing
subcommands), optional small additions under `docs/` for YOUR interface doc.
READ-ONLY: `qot/`, `adapters/`, `topology/`, `emulation/`, `infra/`, `compose.yaml`,
`docs/runbook.md`, `docs/decisions/`, `models/`, all `evidence/` (write only to
`evidence/phase7/`), plan, `.tasks/`. Report blockers to A0 instead of editing.

## Implementation steps (plan §7.1-7.6, expanded)

1. Baseline: `labctl doctor` PASS; OVS modules; `labctl up` + `labctl adapter up` +
   gnpy service healthy (`GET http://127.0.0.1:8077/health` — verify it reports the
   PRODUCTION model hashes: eqpt `7b2b6ee2…`, topology fixture `f639873f…` per
   ADR-002 §14.1 stale-worker detection; if the container still runs the spike set,
   rebuild: `docker compose build gnpy` then `docker compose up -d gnpy`, and report).
2. Persistence: SQLite schema for requests, reservations (unique constraint on
   (link, slot) — the double-assignment guard), services, run manifests. Algorithm
   version/config recorded in every run manifest (§7.3).
3. State machine (§7.1): the full state set + transitions; EVERY transition emits an
   event with `run_id, request_id, previous_state, new_state, reason, utc_timestamp,
   monotonic_timestamp, component correlation id` (use the adapter's correlation_id
   scheme so your events cross-reference the adapter's JSONL).
4. Admission pipeline (§7.2 steps 1-12), with:
   - validation (endpoints, bit rate, directionality, hold time, allowed modes —
     mode allowlist from MODES.md; grid enforcement: slot center must be on the
     fixture grid);
   - consistent snapshot read (topology + failed resources + active services +
     reservations) inside one transaction;
   - candidate paths: up to K loop-free (K=3 default, CONFIGURABLE, record value; the
     diamond has exactly 2 loop-free principal routes — K=min(3, available), documented);
   - QoT: call the worker per path/mode/slot with the current active-services snapshot
     (canonical hash semantics per §14.2 — your SQLite reservations ARE the
     authoritative live-channel list; pass snapshot CONTENT in `active_spectrum`);
   - policy rejection: declared OSNR/Q-margin/BER/receiver-power thresholds (declare
     them; respect nulls-semantic — OSNR-only modes have no BER, policy must not
     demand what the mode cannot produce);
   - route/slot policy (§7.3): baseline shortest-path + QoT-aware K-candidate with a
     DECLARED cost function (document the formula if you call anything
     "least-congested"); First-Fit slot allocation with continuity + explicit
     guard-band behavior (§7.4: fixed grid, one slot per connection);
   - transactional reservation BEFORE any ONOS call (unique constraint + lock);
   - provisioning: serialized queue → adapter `POST /paths` → bounded wait on
     `GET /paths/<cid>` until PROVISIONED/FAILED (never ACTIVE on HTTP 200 alone —
     plan ownership boundary; require adapter state + emulator verification via
     `labctl adapter dump`);
   - ACTIVE only after all checks; on ANY error: release reservation ONLY after
     cleanup result known (adapter cancel/rollback recorded), issue cleanup, record
     cleanup failures.
5. Concurrency test (§7.5): ≥2 simultaneous requests contending for the ONLY free
   slot; exactly one reserves/provisions; the other is rejected BLOCKED_SPECTRUM (or
   declared retry policy). Evidence: transaction/lock result + no duplicate active
   slot. NOTE: contention is at the RESERVATION layer (both requests must never
   reach ONOS for the same slot); provisioning calls themselves are serialized per
   the adapter's single-lightpath constraint. Design the test to prove the
   reservation race is closed, not to run two lightpaths concurrently.
6. Rollback (§7.6): failed provisioning → PROVISION_FAILED, query adapter state +
     emulator dumps, remove partial state via adapter (its rollback already does
     per-step cleanup — verify + record), release reservation after cleanup known or
     quarantine, record all actions/errors. Use adapter `POST /faults` (timeout,
     sb_down, mid_fail) to drive failure paths — real network failures, no mocks.
7. Restart reconciliation (§7.6): kill/restart the orchestrator with reservations in
   SQLite; on startup reconcile DB vs adapter `/state` + events + emulator dumps;
   do NOT trust stale SQLite blindly (a PROVISIONED service whose emulator path is
   gone must be marked/degraded, and its reservation reconciled). Test both
   directions: (a) DB says ACTIVE, emulator path exists → keep; (b) DB says ACTIVE,
   emulator path gone → reconcile to a recovery state + event.
8. Evidence under `evidence/phase7/`: run manifests (algorithm version/config), event
   streams, SQLite dumps, adapter cross-references, contention/rollback/restart
   transcripts, COMMANDS.md. Preserve failures.
9. Tests: re-runnable suite, one command, non-zero on failure (`labctl orchestrate
   test` or equivalent wrapper). Full green required.
10. Commit on your branch. No merge/push.

## Commands to execute (minimum)

- labctl doctor/up; adapter up; gnpy health (production hashes)
- happy path: request → QoT PASS → reserve → provision → ACTIVE (all events)
- QoT-infeasible: candidate rejected (e.g. mode with insufficient margin on a
  controlled degraded resource, or via adapter faults driving PROVISION_FAILED)
- contention: two simultaneous same-slot requests → one wins
- failure cleanup + restart reconciliation (faults + orchestrator restart)
- teardown: adapter down + labctl down; leak check (Phase 4/5 leak-surface pattern)

## Expected outputs

Working orchestrator: end-to-end service lifecycle over the G7 gate criteria; SQLite
reservation ledger; event stream; documented algorithms; evidence.

## Automated tests

One-command suite green; §7.5 contention test included; exit non-zero on failure.

## Acceptance criteria (plan G7 + this task's slice)

- [ ] End-to-end service provisioned through ONOS only after QoT AND spectrum checks
      (evidence shows QoT response + reservation committed BEFORE the adapter call).
- [ ] QoT-infeasible candidate rejected with recorded reason (no fabricated metrics;
      nulls semantic respected).
- [ ] Double-assignment impossible under concurrency (§7.5 test; unique constraint
      proven by contention evidence).
- [ ] Failed provisioning cleaned up (rollback recorded; emulator back to baseline;
      reservation released after cleanup known).
- [ ] Orchestrator restart reconciles DB vs adapter/emulator state coherently (both
      directions tested).
- [ ] Full §7.1 state machine with mandated event fields on every transition.
- [ ] Algorithms declared + versioned in run manifests; cost function documented.
- [ ] labctl additions additive-only; teardown leak-free; every claim backed by output.

## Evidence to retain

Manifests, event streams, DB dumps, transcripts, diffs. Preserve failures.

## Known risks / unresolved questions

- Single-lightpath adapter: do NOT attempt concurrent multi-lightpath provisioning;
  serialize. Multi-lightpath rework is a post-G7 concern (A0 ruling).
- The fixture has exactly 2 loop-free routes — K=3 cannot be filled; document K
  semantics (min of configured and available).
- QoT worker serialises evaluations; admission must hold its snapshot lock while
  evaluating K×modes×slots sequentially (~ms each — fine at this scale).
- `supported_modes` in the fixture lags the production mode set (A0 deferred ruling);
  mode allowlist comes from `evidence/phase6/MODES.md`, not the fixture field.
- Guard-band policy is yours to declare (plan §7.4: keep behavior explicit); with
  50 GHz slots and continuity, the simplest declared policy is: adjacent-slot
  usage on shared links allowed iff guard bands declared satisfied — declare ONE
  policy and implement it consistently.

## Commit / branch

New branch `a5-orchestrator` from `a0-orchestration` HEAD (post-G5 merge) in a NEW
worktree created by A0. A0 merges after review.

## Handoff notes to A0

Report: G7 criterion-by-criterion status + evidence paths; state-machine/event format
summary; algorithm declarations (routing policies, cost formula, slot policy, guard
bands); contention/rollback/restart test results; SQLite schema summary; labctl
additions; leaks verification; contradictions/decisions needed.