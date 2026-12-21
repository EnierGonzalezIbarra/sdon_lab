# Task brief: TASK-LE-006 — Phase 6: simulation capability + adapters (gate G6)

**Task ID:** TASK-LE-006-simulator-capabilities
**Owner agent:** A4 (simulation-adapters subagent). Review: A0/A5.
**Dependencies:** TASK-LE-001 (contracts §11), TASK-LE-002 (profiles)
**Status:** PENDING

## Writable paths (exclusive)
- `engineering/optical_engineering/adapters/`
- `engineering/tests/integration/adapters/`
- `engineering/evidence/implementation/simulator-capability-matrix.json`

## Requirements
CONTRACTS.md §11; plan §6.1–§6.4. Inventory pinned GNPy 3.0.1 support (bands, fiber fields)
citing models/gnpy/MANIFEST.json + upstream model definitions. Capability report per profile/scenario/target.
Prototype G.655/C-band mapping ONLY if band+properties+amplifier data map correctly; G.652B@1310nm stays
analytical-only (unsupported report). Mininet-Optical: assess splitter/3R primitives; no quantitative PON claim
unless semantics testable. Adapters import gnpy/mininet ONLY inside function bodies.
Existing pinned models/reference-diamond NEVER edited.

## Acceptance (G6)
Machine-readable capability report for every adapter; ≥1 supported end-to-end path IF pinned simulator supports it
(otherwise documented BLOCKED with exact reason); unsupported bands/components rejected explicitly;
baselines unchanged (hash re-verified vs baseline-hashes.txt).
