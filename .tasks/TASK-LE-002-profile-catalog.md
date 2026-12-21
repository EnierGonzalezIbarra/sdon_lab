# Task brief: TASK-LE-002 — Phase 2: fiber/component catalogue + profile validation (gate G2)

**Task ID:** TASK-LE-002-profile-catalog
**Owner agent:** A1 (schema-catalogue subagent). Independent review: A5 (LE-004/LE-007).
**Dependencies:** TASK-LE-001 (frozen contracts)
**Status:** IN PROGRESS

## Writable paths (exclusive)
- `engineering/schemas/` (fiber-profile.schema.json, component-profile.schema.json, link-scenario.schema.json)
- `engineering/profiles/fibers/`, `engineering/profiles/components/`
- `engineering/optical_engineering/{catalog,profile,scenario,graph,provenance}.py`
- `engineering/tests/catalog/`, `engineering/tests/fixtures/profiles/`

## Requirements
CONTRACTS.md §5–§7 + plan §4.1–§4.4 (schema fields, basis semantics, provenance categories,
splitter explicit-vs-ideal rule, EDFA labelling). Initial profiles required (plan Phase 2 step 5):
course G.652 @1300nm (T2.3 P1), course G.652B @1310nm (exam B), course G.655 @1550nm (exam B/V, T2.3 P4),
course G.653 @1550nm (T2.3 P2), course SMF +17 and DCF -80 ps/(nm·km) (T2.3 P5),
components: connector 0.6/0.7 dB, splice 0.1 dB, splitter-1x8 course, edfa-course-example, regenerator-3r-idealized.
All course values MUST carry `provenance.source_type: course_material` — never normative ITU-T claims.

## Tests (plan §9.1 subset)
valid/invalid profiles; missing/duplicate ids; bad units; NaN/inf/bool; negative lengths;
impossible ranges; out-of-coverage resolution; non-monotonic samples; interpolation-not-declared;
no silent extrapolation; unknown profile/component; same-profile-twice identity + hash determinism.
Run: `python3 -m pytest engineering/tests/catalog -q` (stdlib+PyYAML only; no jsonschema dep).

## Acceptance (G2)
All profile/component files validate; resolver wavelength-aware, rejects extrapolation;
hashes+provenance deterministic; a new profile is addable with data only.
