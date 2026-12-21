# Task brief: TASK-LE-009 — Phase 9: final acceptance (gate G9 / plan §14)

**Task ID:** TASK-LE-009-final-independent-review
**Owner agents:** A0 (acceptance) + A5/independent-verification (adversarial review).
**Dependencies:** TASK-LE-008
**Status:** PENDING

## Deliverables
- A5 adversarial review: independently re-derive golden values; check no implementation-copied expectations;
  check protected hashes unchanged vs baseline-hashes.txt; check no fiber-family branches in formulas;
  check no simulator import at analytical import time; check FEC/splice/PMD ambiguity handling.
- A0: final acceptance matrix (plan §14) in `engineering/evidence/implementation/final-acceptance-matrix.md`;
  statement of what works analytically / simulator-backed / idealized / unsupported / blocked.

## Acceptance
No critical/high findings open; matrix complete; no self-certified unrun or blocked tests.
