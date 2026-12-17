# Task brief: TASK-A6-004 — Campaign build: protocol-owned scripts + Option-B revision

**Task ID:** TASK-A6-004
**Owner agent:** A6 (continuation — your design was approved by A0 + USER, Option B)
**Why it is needed:** USER approved campaign 1 with **Option B**: BD-1 (least_loaded
policy) + BD-2 (route variant through admission) are being built NOW by A5 in a
parallel worktree. Your job: (a) revise the protocol to Option B scope, (b) build
the protocol-owned scripts you designed, coding against the A0 interface contract
below. NO campaign execution — A0 verifies everything first, then dispatches runs.

## A0 interface contract (A5 implements; you code against it)

- BD-1: slot policy `least_loaded` in the allowlist — maximize min-free-slots over
  path links, deterministic tie-break (link order, then frequency).
- BD-2: admission accepts optional `route` (via-r2|via-r3|null); null = today's
  behaviour byte-identical; `qot_aware_k` with route=null evaluates BOTH declared
  candidate routes and returns a ranked feasible list (K_effective becomes real).
- If A5 reports a contract deviation in its handoff, A0 will relay it; code to the
  contract as written above.

## Deliverables

### 1. Protocol revision (Option B) — experiments/campaign/PROTOCOL.md + CATALOG.yaml
- E1: promote from Simplified to FULL live policy comparison (qot_aware_k ranked
  dual-route vs shortest_path) — keep the offline sweep layers that survive; the
  E1/SIMPLIFIED redesign rationale (W1) is superseded by BD-2, note that.
- E3: promote from Option A to Option B — full routing×spectrum grid. YOUR DESIGN
  said ~6 h (2 levels + control) or ~12 h (4 levels) for the full phase; decide the
  level set (recommendation: {6, 9} Erlangs + control cell, ~6 h, keeps campaign 1
  inside an overnight+morning window) and justify.
- Keep Option A text as a documented FALLBACK (if A5's BDs fail A0 verification,
  campaign 1 reverts to Option A without redesign).
- Update CATALOG.yaml accordingly (seeds, run counts, capability deps C-refs:
  least_loaded now EXISTS post-BD-1; route threading post-BD-2).

### 2. Protocol-owned scripts — experiments/campaign/ (you own this dir)
Build (no execution):
- `run_campaign.py` — single-command start per catalog ID + seed (G10 requirement):
  run-store create → workload generation → requests → collection → manifest →
  finalize; FAILED keeps everything + reason.
- Traffic generator — seeded Poisson arrivals + exponential holding (mean 60 s,
  driver-enforced release per your design), `random.Random(seed)` stdlib only;
  writes `inputs/traffic-workload.yaml` into the run dir; offered load in Erlangs
  per DATA_DICTIONARY §2.1.
- Workload sampler for the E3 sweep (load levels × policies × seeds) + the
  blocking-category counting rule you fixed (pipeline terminal state = first and
  only cause).
- Analysis scripts (versioned, deterministic): request-results rollup, blocking
  curves, restoration distribution (E4), QoT sweep tables (E1), cross-model
  comparison (E6) — each emitting CSV/JSON + provenance sidecars via the existing
  reanalysis pattern; every metric bound to its DATA_DICTIONARY §2 definition.
- A7-reproduction story wiring: `run_campaign.py --catalog EXP-P10-000 --seed 1`
  must be the documented single command (your design's choice).
- Tests for generator determinism (same seed → identical arrival/holding sequence),
  sampler counts, analysis scripts on synthetic fixtures. Keep ALL suites green
  (observability/tests.sh, experiments/tests.sh — extend the latter).

### 3. Honest-empty Prometheus — keep as designed (honest empty exports); BD-4 not funded.

## Constraints

1. NO campaign execution; NO evidence/runs/ writes (unit-test tmpdirs only).
2. A5 is changing orchestrator/ in parallel — code against the contract; do NOT
   edit orchestrator/ (read-only for you).
3. Run-store API unchanged (your own subsystem — use as documented).
4. Single-lightpath serialization holds: your generator must not assume concurrent
   provisioning; model the serialized admission queue honestly in the workload model
   (your design already flagged setup-latency queueing as a lab property).

## Files owned

`experiments/campaign/` (all), small `experiments/README.md` updates.
READ-ONLY: everything else.

## Acceptance

- [ ] PROTOCOL.md + CATALOG.yaml revised to Option B with Option-A fallback text.
- [ ] Scripts built + unit-tested; same-seed determinism proven; suites green.
- [ ] Single-command A7 reproduction path documented and code-wired (not executed).
- [ ] No execution artifacts; no orchestrator edits.

## Commit / branch

Branch `a6-campaign-build` from 0ee10b0 (already checked out in your worktree
/workspaces/sdon_lab-wt/phase9-a6). Commit there. No merge/push.

## Handoff to A0

Report: Option-B scope deltas (E1/E3 level decisions), scripts built + test results,
determinism proof, A7-reproduction command, any contract friction with A5's work
(flag for A0), estimated campaign wall-time under Option B. Then STOP.