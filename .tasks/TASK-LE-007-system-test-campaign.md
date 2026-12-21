# Task brief: TASK-LE-007 — Phase 7: system-level test campaign (gate G7)

**Task ID:** TASK-LE-007-system-test-campaign
**Owner agent:** A5 (independent-verification subagent). Execution support: A2/A3/A4. Approval: A0.
**Dependencies:** TASK-LE-003..006
**Status:** PENDING

## Writable paths (exclusive)
- `engineering/tests/{golden,properties,scenarios}/`, `engineering/tests/fixtures/golden/`
- `engineering/tests/run_all.sh`
- verification reports under `engineering/evidence/implementation/`

## Requirements
Plan §9 matrix: schema/catalog (A1 dir), math units (A2 dir), golden (independent fixtures),
property/sensitivity sweeps (attenuation↑ ⇒ reach↓; connector/splice/splitter loss↑ ⇒ margin↓;
tx power↑ ⇒ margin↑; Δλ↑ ⇒ dispersion reach↓; |D|↑ ⇒ reach↓; DCF reduces residual; profile change
only via properties; loss-order invariance; 3R resets only declared types; non-limiting params don't flip limiter),
scenario/graph tests (series splitters, alt paths, mixed fibers, invalid graphs),
regression (§9.6: topology validate, topology-tests, regeneration drift, protected hashes vs baseline,
qot/orchestrator suites re-run + BLOCKED reasons), reproducibility (§9.8 byte-identical JSON excl timestamp),
simulator tests ONLY for declared-supported combos (§9.7).
Analytical suite MUST run with Docker stopped / gnpy unavailable.

## Acceptance (G7)
All mandatory tests pass; blocked simulator tests carry exact environment limitation (never "pass");
no critical/high open defect in formulas, units, provenance or mapping. Signed-off evidence report.
