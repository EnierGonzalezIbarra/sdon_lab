# Task brief: TASK-A3-002 — ONOS controller integration + southbound adapter (Phase 5)

**Task ID:** TASK-A3-002
**Owner agent:** A3 (continuation — you ran the ONOS spike, built both OARs, and drafted
ADR-001 + the adapter sketch; Phase 5 is "Owner: A3" per the plan)
**Why it is needed:** Plan Phase 5 / gate G5. A test request through the documented
controller interface must produce a matching ONOS intent/state AND an emulator optical
path; failures/timeouts must produce clean rollback + an auditable failure event. G1's
condition applies: build the thin translation adapter — do NOT rely on restsb polling the
emulator.

## Dependencies / inputs

- Plan file: "## Phase 5" (steps 1-8, the ONOS ownership boundary paragraph, gate G5).
  Read the ownership boundary twice: ONOS owns installed intent + device-facing control
  result; the orchestrator (Phase 5's consumer, A5) owns admission/QoT/ledger; NEVER mark
  a service ACTIVE on HTTP 200 alone — require ONOS intent/device state AND emulator-level
  verification.
- Your spike output (merged): `docs/decisions/ADR-001-onos-version.md`,
  `adapters/onos/README.md` (your interface sketch), `evidence/spikes/onos-mininet-optical/`
  (OAR artifacts, oe-config transcripts, connectivity matrix, smoke.sh).
- A2's final topology (merged): `topology/reference-diamond.yaml` +
  `topology/generated/onos/reference-diamond-inventory.json` (NOTE: a schema-fix task
  changes the fixture hash and regenerates this inventory — use the CURRENT committed
  version at your branch point; do not regenerate yourself), `topology/SCHEMA.md`.
- A2's Phase 4 runtime (read-only reference): `emulation/diamond_runtime.py`,
  `evidence/phase4/` (lifecycle patterns, REST traces, the upstream bug list below),
  `scripts/labctl` emulation group (dump commands you can reuse for verification).
- A1's foundation (read-only): `compose.yaml` (onos + emulator shared-netns pattern),
  `docs/runbook.md` (§9 karaf/ONOS restart semantics — `down` = REST-uninstall + cache
  purge, `up` = idempotent OAR ensure; §7 host-tools convention), `scripts/labctl`.
- A4 (read-only): `qot/` — Phase 5 does NOT call QoT (G6/G7 do), but your northbound
  surface must leave a clean seam for the A5 orchestrator to insert QoT gating later.

## Known constraints (from A2 Phase 4 + A3 spike — all captured in evidence)

- Upstream mnoptical bugs (worked around, documented): REST `/rules` can 500; `setgainCmd`
  dead code; `connect()` mirror-rule cannot be removed via API (sweep required); amplifier
  names get direction prefixes (`A-R1-R2` → `R1-R2-A-R1-R2`). Your adapter must handle
  these explicitly (name mapping table or equivalent) — do not rediscover them.
- Layer separation: mnoptical optical propagation ignores Intf up/down — L2 events do not
  reach optical receivers. Do not design fault reactions that assume otherwise.
- Emulator REST binds loopback inside its container; control from inside the container
  (shared-netns pattern). No published ports. 6653 not published.
- ONOS 2.7 API: app install = `POST /onos/v1/applications` JSON body (1.x `?url=` → 405).
  Karaf state semantics per runbook §9 (never trust persisted app state across recreation).
- mn deletes /tmp/*.log on every invocation — no /tmp state.
- Host: OVS module check first (`lsmod | grep openvswitch` → else
  `scripts/host/load-ovs-kernel-modules.sh`); devcontainer restart kills OVS daemons.

## Files owned

In YOUR worktree: `adapters/onos/` (production implementation — you own it now),
`onos/` (any config/scripts needed), `scripts/labctl` (additive group ONLY, e.g. `onos`
or `adapter` — your choice, documented; do not touch existing subcommands),
`evidence/phase5/`, `docs/decisions/ADR-001` updates (mark adopted status + amendments),
tests under your owned paths.
READ-ONLY: `qot/`, `topology/` (consume artifacts; report if one is insufficient),
`infra/`, `compose.yaml`, `docs/runbook.md`, `emulation/`, `scripts/preflight-ubuntu.sh`,
`scripts/host/`, `evidence/spikes/`, `evidence/phase2/`, `evidence/phase3/`,
`evidence/phase4/`, plan, `.tasks/`. Report blockers to A0 instead of editing.

## Implementation steps (plan Phase 5 steps 1-8, expanded)

1. Baseline: `labctl doctor` PASS; note current ONOS image identity (digest-pinned).
   Start the stack (`labctl up`) or the ONOS container per your documented pattern;
   record full version/build metadata (REST + Karaf console).
2. App inventory: record ALL app ids/states; identify the minimal required set (your two
   lab OARs + the cascaded required apps restsb/optical-model/drivers.optical). Document
   which are ACTIVE and why; deactivate/disable nothing you did not install (plan step 3:
   "activate only the required apps" — interpret as: the lab adds only these; record the
   base-set state as-is).
3. Adapter implementation (per your ADR-001 + sketch, amended as evidence dictates):
   - `EmulatorClient`: proven calls (`/connect`, `/setgain`, `/monitor`, `/turn_on`,
     `/reset`, terminal ops) with the upstream-bug workarounds encoded (name mapping,
     mirror-rule sweep, /rules 500 handling).
   - `OnosSync`: emulator nodes/links → ONOS devices/links (your historical-driver port
     model basis); registration verified via REST AND CLI (oe-config or Karaf), not just
     one surface.
   - Northbound provisioning surface: the "documented controller interface" G5 tests
     against — a request in (source/dest/slot-or-route), an observable state out
     (PENDING/PROVISIONED/FAILED + correlation ids), designed so A5 can insert QoT gating
     and its ledger around it without reworking your code. Document the interface
     (README or ADR amendment) with request/response examples.
4. Integration test (plan step 6): submit a path request → await completion → verify the
   EMULATOR cross-connect/signal state changed (rules/monitor/dumps — Phase 4 patterns),
   AND the ONOS-side state matches. Capture REST request/response logs, event timestamps,
   app states, topology snapshots, and your state transitions (plan step 8).
5. Robustness suite (plan step 7), each with captured evidence:
   - idempotent re-submission (same request twice → no duplicate state);
   - cancellation (provisioned request cancelled → emulator state cleared, ONOS state
     consistent);
   - timeout (inject a slow/failing emulator call → bounded wait, FAILED state, NO partial
     state left behind);
   - southbound disconnect (emulator REST unreachable mid-provision → clean failure +
     rollback, no zombie ONOS state);
   - controller restart (ONOS container restart → adapter reconciles: re-sync or documented
     recovery; runbook §9 semantics respected).
   Failed/timed-out provisioning MUST produce clean rollback + an auditable failure event
   (G5) — define the event record (JSON line or log entry with correlation id + reason +
   UTC timestamp) and show it.
6. Rollback correctness: after each failure test, prove the emulator is back to baseline
   (dumps diff) and ONOS inventory consistent (REST diff).
7. Cleanup: tear down per `labctl down` + your runtime's stop; verify no leaks (containers,
   netns, lab bridges, emulator processes — Phase 4 leak-surface pattern).
8. Evidence under `evidence/phase5/`: all logs/traces/snapshots/event records, adapter
   interface doc, ADR-001 amendment, COMMANDS.md. Preserve failures.
9. Tests: your robustness suite re-runnable (one command, non-zero on failure — smoke.sh
   pattern). Commit on your branch. No merge/push.

## Commands to execute (minimum)

- labctl up/status; ONOS REST + Karaf CLI captures
- adapter northbound curls/CLI + emulator REST traces (inside containers)
- restart/disconnect injection + rollback verification commands

## Expected outputs

Production adapter + registered topology + G5 evidence: one request → matching ONOS state
+ emulator optical path; five robustness scenarios with clean rollback + auditable events;
documented controller interface for A5.

## Automated tests

Re-runnable integration + robustness suite (non-zero on failure); documented one-command
reproduction.

## Acceptance criteria (plan G5 + this task's slice)

- [ ] A test request through the documented controller interface produces matching ONOS
      intent/state AND emulator optical path (both verified, not assumed from HTTP 200).
- [ ] Failed/timed-out provisioning produces clean rollback + auditable failure event.
- [ ] Idempotent re-submission, cancellation, timeout, southbound disconnect, controller
      restart — all tested with captured evidence.
- [ ] Device/link registration verified via REST AND CLI.
- [ ] Minimal required app set documented (ids + states); base set recorded as-is.
- [ ] Upstream-bug workarounds + name mapping explicit in code/docs.
- [ ] Northbound interface documented for A5 (QoT-gating seam + correlation ids).
- [ ] labctl additions additive-only; cleanup leak-free; every claim backed by output.

## Evidence to retain

All REST traces, timestamps, snapshots, event records, dumps, diffs. Preserve failures.

## Known risks / unresolved questions

- ONOS intent framework vs your adapter's provisioning state: the plan says "path intent
  OR the chosen ONOS provisioning operation" — if you do NOT use ONOS intents, document
  why and what your state machine substitutes (G5 says "matching ONOS intent/state").
- Mirror-rule sweep mutates upstream switch_table directly (A2's note) — safe for single
  lightpath; if your adapter needs multi-lightpath, revisit before G7.
- ONOS restart reconciliation may need the karaf cache-purge semantics (runbook §9) —
  test the real path, don't assume.

## Commit / branch

New branch `a3-onos-integration` from current `a0-orchestration` HEAD (post schema-fix)
in a NEW worktree created by A0. A0 merges after review.

## Handoff notes to A0

Report: G5 criterion-by-criterion status + evidence paths, controller interface summary
(for A5 brief), app set + ids, robustness results (5 scenarios), rollback/event-record
format, labctl additions, leaks verification, contradictions/decisions needed.