# Task brief: TASK-LE-000 — Phase 0: repository audit + immutable baseline (gate G0)

**Task ID:** TASK-LE-000-baseline
**Owner agent:** A0 (lead architect/integrator), with A5/independent-verification recording
**Dependencies:** none (first task of the optical link-engineering plan)
**Status:** COMPLETE — evidence at `engineering/evidence/implementation/baseline.md` + `baseline-hashes.txt`

## Base

- Repository: `/workspaces/sdon_lab`, HEAD `416e0a4e316a7ad323a135a24d51f506f57196a0`
- Working tree clean at capture; Python 3.12.3; pytest 7.4.4; Docker available but unused;
  host has NO `gnpy` module (by design); PyYAML 6.0.1 present; `jsonschema` ABSENT.

## Deliverable

1. Baseline check results (PASS/FAIL/BLOCKED with exact commands + exit codes) — done.
2. SHA-256 hashes of protected artifacts (`topology/reference-diamond.yaml`, generated
   artifacts, `models/gnpy/MANIFEST.json`, pinned equipment files, QoT contract, labctl) — done.
3. Protected-file no-touch register — done (baseline.md §2).
4. A0 confirmation that no TASK-LE task requires changing topology-v1 semantics — done (baseline.md §3).

## Result summary

- PASS: `labctl topology validate` (0 errors), `topology-tests` (43 passed),
  `observability/tests.sh`, `experiments/tests.sh`, regeneration/determinism guards.
- BLOCKED: `qot/tests` (host lacks gnpy; suite runs in pinned image),
  `orchestrator/tests/test_integration.py` (8 setup errors: connection refused — needs live QoT worker).
- No files outside `engineering/evidence/implementation/` were touched by this task.

## Handoff

Next: TASK-LE-001 (architecture decision + interface freeze), owner A0, review A1/A2/A5.
