# Task brief: TASK-A4-003 — QoT worker first-call 500 fix (Phase 6 follow-up, small)

**Task ID:** TASK-A4-003 (A0-assigned follow-up)
**Owner agent:** A4 (continuation), branch `a4-qot-production` (fast-forward to current
`a0-orchestration` HEAD by A0 before starting — includes G5+G7 merges; disjoint paths).
**Why it is needed:** A5's Phase 7 suite (real integration, evidence preserved) found a
runtime defect in the production worker: mode `sdon-lab-trx/QPSK-32GBd` (non-RX)
intermittently returns HTTP 500 — `'Transceiver' object has no attribute 'raw_snr_tot'`
— observed on the FIRST call after worker start. A5's pipeline degraded gracefully to
the next mode (recorded as a `qot_error` row, never silently retried), so G7 stood —
but the worker must not 500 on a valid OSNR-only request.

## Scope (exactly this)

1. Reproduce deterministically (fresh worker process, first request with
   `QPSK-32GBd`, OSNR-only mode → 500; A5's evidence shows it is start-order/state
   dependent, so find the exact trigger — likely a lazily-initialized attribute or a
   metric array set up on the detailed-RX path only).
2. Fix in `qot/worker.py` (your code): the attribute must exist/be computed on the
   OSNR-only path too, or the evaluation must not reference it there. Do NOT paper over
   with a broad try/except — fix the state setup.
3. Regression test: fresh-process first-call OSNR-only evaluation returns a valid
   typed result (never 500); add to `qot/tests/`. If the trigger is the reused-evaluator
   stale-state family (your §14.5 guard), extend that guard instead of duplicating logic.
4. Full `qot/tests/` suite green (22+ tests; use the repo `.venv`).
5. Verify against the FINAL canonical topology artifacts (current hashes: fixture
   `f639873f…`, eqpt `7b2b6ee2…`, network `29a0edd4…`) — manifest pin-drift check must
   stay green; do not regenerate models.
6. Commit on `a4-qot-production`. No merge/push.

## Owned paths

`qot/` only. READ-ONLY: everything else (models/gnpy/ unless a hash legitimately
changes — it should NOT; if it does, STOP and report).

## Acceptance

- [ ] Deterministic reproduction recorded (before-fix 500, after-fix valid result).
- [ ] Root cause fixed at the state-setup level; regression test added.
- [ ] Full suite green; manifest pin-drift check green.

## Handoff to A0

Report: root cause, reproduction steps, test name, suite count, before/after behavior.