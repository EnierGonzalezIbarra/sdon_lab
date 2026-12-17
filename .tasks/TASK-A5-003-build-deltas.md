# Task brief: TASK-A5-003 — Build deltas BD-1 + BD-2 (Phase 10 prep, funded by USER)

**Task ID:** TASK-A5-003
**Owner agent:** A5 (continuation — you own the orchestrator)
**Why it is needed:** USER approved campaign-1 protocol Option B: build BD-1 and
BD-2 FIRST (with tests), then the campaign runs with the full E3 policy×spectrum
grid and live E1 routing comparison. Your orchestrator is the change site for both.
A6 is building the campaign scripts in parallel against the interface contract
below — DO NOT change the contract without reporting it in your handoff.

## The interface contract (A0-defined; A6 codes against it)

### BD-1 — least_loaded slot policy
- New policy name `least_loaded` added to the slot-policy allowlist
  (`orchestrator/.../config.py` `SLOT_POLICIES`, currently `(SLOT_FIRST_FIT,)` only).
- Selection rule: among candidate slots on the chosen path's links, pick the slot
  that MAXIMIZES the minimum free-slot count across those links; deterministic
  tie-break by link order (fixture order), then by slot frequency.
- Same input → same output, always (no RNG, no clock).

### BD-2 — route variant through normal admission
- Admission pipeline accepts an OPTIONAL route preference (`route: via-r2|via-r3|
  null`); `null` = today's behaviour EXACTLY (byte-identical decisions for existing
  callers — regression-tested).
- Policy `qot_aware_k` with route=null: evaluates BOTH declared candidate routes
  (via-r2, via-r3 — the topology's two loop-free routes), QoT-evaluates each
  through the existing worker seam, returns a RANKED list of feasible candidates
  (rank = existing policy ordering), so K_effective becomes real (2 when both
  feasible) instead of the pilot-ledger degeneracy (1).
- The adapter already accepts `route` on provisioning (your via-r3 amendment) —
  reuse it; do NOT touch the adapter.
- Policy `shortest_path`: unchanged semantics (candidate ranking irrelevant; it
  takes the structurally shortest path).

## Constraints

1. Single-lightpath serialization, BEGIN IMMEDIATE ledger, no-preemption restore,
   all prior rulings — UNTOUCHED.
2. DEFAULT behaviour unchanged: any existing test/script that does not pass `route`
   or a new policy must see identical decisions. Regression suite proves it.
3. Every new branch gets a unit test (slot selection math, ranking, tie-break,
   route=null passthrough). Your Phase 7/8 suites must stay green.
4. Docs: update the orchestrator README/policy docs where `first_fit` is declared
   the only policy; MODES.md untouched.
5. Evidence: test outputs + a focused demonstration log (e.g. one admission under
   each policy showing least_loaded picking differently, one dual-route ranking)
   under `evidence/phase10-prep/`. No campaign runs, no evidence/runs/ writes.
6. Lab NOT required: unit-level + existing in-process test seams suffice. Do not
   spin up Docker.

## Files owned

`orchestrator/` (config, policies, admission), its tests, `evidence/phase10-prep/`.
READ-ONLY: everything else (A6 owns experiments/campaign/ in a parallel worktree).

## Acceptance

- [ ] BD-1 + BD-2 implemented per contract; `SLOT_POLICIES` includes `least_loaded`.
- [ ] route=null default byte-identical (regression test asserts it).
- [ ] New unit tests for both deltas; ALL prior suites green (your Phase 7 + Phase 8
      + observability + experiments suites — run everything before committing).
- [ ] Docs updated; evidence/phase10-prep/ demonstration logs committed.

## Commit / branch

Branch `a5-build-deltas` from 0ee10b0 (already checked out in your worktree
/workspaces/sdon_lab-wt/phase7-a5). Commit there. No merge/push.

## Handoff to A0

Report: what changed (files + line counts), test results (all suites), the
demonstration evidence paths, any contract deviation (should be none — if forced,
explain and flag for A0 ruling before A6 integration), and confirmation that
route=null behaviour is regression-proven identical.