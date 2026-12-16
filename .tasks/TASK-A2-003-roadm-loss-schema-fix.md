# Task brief: TASK-A2-003 — Close the ROADM insertion-loss schema gap (Phase 3/4 follow-up)

**Task ID:** TASK-A2-003 (A0-assigned follow-up; small, focused)
**Owner agent:** A2 (continuation), branch `a2-emulation` (updated to current
`a0-orchestration` HEAD, which includes the merged Phase 4).
**Why it is needed:** Plan §3.2 requires the canonical schema to represent "ROADM
insertion loss/equalization assumptions". The fixture is currently silent on this and
`to_mnoptical.py` hardcodes 0.0 dB — a physical assumption hidden in generator code, which
violates the plan's "canonical model is the single source of truth" rule. A0 ruling:
represent it explicitly, keep the declared value at 0.0 dB (synthetic assumption — do NOT
change physical behavior; Phase 4 evidence stays valid).

## Scope (exactly this)

1. Add an explicit ROADM insertion-loss field (per-ROADM-site or per-device, your choice,
   documented in SCHEMA.md) with a §3.3-format provenance record: value 0.0 dB,
   source_type synthetic, uncertainty description, rationale (mnoptical default 17 dB
   kills the lightpath — see evidence/phase4/00-mode-declaration.md; 0.0 dB declared as a
   lab assumption). Equalization assumptions may stay implicit ONLY if SCHEMA.md says so
   explicitly; insertion loss must be an explicit field.
2. Update `topology/reference-diamond.yaml` (new fixture SHA-256 — record old→new).
3. `to_mnoptical.py` (and any other converter that needs it) reads the field from the
   fixture instead of hardcoding; generated artifacts regenerated (embedded source hashes
   update automatically — verify the sidecar/graph/inventory all carry the NEW fixture
   hash).
4. Validation: the field participates in the existing required-provenance checks; add one
   negative test (missing insertion-loss provenance must FAIL validation).
5. Regression: full `topology-tests/` green; re-run `evidence/phase4/smoke.sh` once after
   regeneration to prove NO behavioral change (lightpath lifecycle still passes; new
   smoke log under `evidence/phase4-addendum/` or appended per your convention — do not
   rewrite Phase 4 evidence in place).
6. Commit on `a2-emulation`. No merge/push.

## Owned paths

`topology/` (schema, fixture, converters, generated artifacts), `topology-tests/`,
`topology/SCHEMA.md`, small addendum under `evidence/`. READ-ONLY: everything else
(incl. `emulation/diamond_runtime.py` unless the field genuinely requires a runtime
change — if so, report to A0 before touching it).

## Acceptance

- [ ] Fixture carries explicit insertion loss + provenance; old/new SHA recorded.
- [ ] Generators read the field; all artifacts embed the new fixture hash.
- [ ] Negative test for missing provenance passes (fails on mutation).
- [ ] Full test suite green; phase-4 smoke re-run PASS (no behavioral change).
- [ ] SCHEMA.md documents the field + equalization assumption handling.

## Handoff to A0

Report: new fixture SHA-256, list of changed artifacts with new hashes, test + smoke
results, anything surprising.