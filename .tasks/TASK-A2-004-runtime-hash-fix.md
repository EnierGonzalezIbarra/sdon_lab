# Task brief: TASK-A2-004 — Durable runtime source-hash check (Phase 4 follow-up, small)

**Task ID:** TASK-A2-004 (A0-assigned follow-up)
**Owner agent:** A2 (continuation), branch `a2-emulation` (already updated to current
`a0-orchestration` HEAD including the TASK-A2-003 merge).
**Why it is needed:** `emulation/diamond_runtime.py` pins `SOURCE_SHA256` as a hardcoded
evidence constant. It went stale on the TASK-A2-003 fixture change (A2 updated it
data-only). A hardcoded constant CAN go stale again on every future fixture change —
A0 ruling: make the check durable.

## Scope (exactly this)

1. Replace the hardcoded `SOURCE_SHA256` with a DERIVED check: at runtime, compute the
   live fixture's SHA-256 (`topology/reference-diamond.yaml`) and assert the loaded
   generated artifact(s) embed that SAME hash (sidecar/graph/inventory per artifact
   format). Semantics must remain meaningful: artifact-embedded hash == live fixture hash
   (NOT artifact-vs-itself, which would be vacuous).
2. Drift-guard test: mutate the fixture (e.g. change a comment-neutral field value in a
   temp copy) → the runtime check must FAIL with a clear message; restore → passes.
   Add to `topology-tests/` following existing conventions.
3. Keep behavior otherwise identical: no logic changes to the runtime; Phase 4 evidence
   remains valid (the check is evidence-integrity tooling).
4. Full `topology-tests/` green; one quick `evidence/phase4/smoke.sh`-style sanity is NOT
   required (static + drift tests suffice) — but run any existing runtime-import test.
5. Commit on `a2-emulation`. No merge/push.

## Owned paths

`emulation/diamond_runtime.py`, `topology-tests/`. READ-ONLY: everything else.

## Acceptance

- [ ] No hardcoded fixture hash remains in the runtime; check derives from live fixture
      vs artifact-embedded hash.
- [ ] Drift-guard test proves the check bites (mutation → FAIL).
- [ ] Full suite green (43+ tests expected).

## Handoff to A0

Report: what changed, test names, suite count.