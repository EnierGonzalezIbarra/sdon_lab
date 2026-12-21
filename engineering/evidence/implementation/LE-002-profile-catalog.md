# LE-002 Implementation Evidence — Profile & Catalog Subsystem

- **Task:** TASK-LE-002 (agent A1) — domain schemas, catalog, wavelength resolver, scenario loader
- **Timestamp (UTC):** 2026-12-21T14:57:22Z
- **Branch:** `task-le-optical-link-engineering` (uncommitted; no commits/push/reset/clean per brief)
- **Environment:** Python 3.12.3, pytest 7.4.4, PyYAML 6.0.1. No pip, no jsonschema (hand-rolled
  validators, house style `topology/converters/canonical.py`). All tests offline.

## 1. Test result (the only gate that matters)

Command (run from repo root `/workspaces/sdon_lab`):

```
python3 -m pytest engineering/tests/catalog -v
```

- **41 passed, 0 failed, exit code 0** (`41 passed in 0.82s`).
- Coverage of the brief's required matrix (test spec lines 440–476): schema-version handling,
  missing/invalid fields, units, duplicate IDs, invalid ranges, source provenance,
  backward-compatible optional fields, exact wavelength lookup, interpolation, boundaries,
  rejected extrapolation, import independence, extensibility (data-only profile addition).

### Test files and per-file counts

| File | Tests |
|---|---|
| `tests/catalog/test_import_independence.py` | 2 |
| `tests/catalog/test_profile_loading.py` | 7 |
| `tests/catalog/test_wavelength_resolution.py` | 10 |
| `tests/catalog/test_provenance.py` | 5 |
| `tests/catalog/test_component_profiles.py` | 5 |
| `tests/catalog/test_scenario_validation.py` | 10 |
| `tests/catalog/test_extensibility.py` | 2 |
| **Total** | **41** |

## 2. Modules written (all under allowed paths)

| File | sha256 (first 16) | Role |
|---|---|---|
| `optical_engineering/provenance.py` | `ce3186e8c6e6557f…` | ProvenanceRecord parsing + citation rules |
| `optical_engineering/profile.py` | `bf8b5e4817e7b6be…` | Fiber/Component profiles, parser, resolver |
| `optical_engineering/catalog.py` | `f04bf99ba7ffe100…` | Catalog loader, dup-id, per-file sha256 |
| `optical_engineering/graph.py` | `01574a5a0722c970…` | Route graph, simple-path enumeration |
| `optical_engineering/scenario.py` | `84984a48210ddae8…` | Scenario §4.3 validation + load-time resolution |

Forbidden files **not** touched (A0/A2/A5-owned): `errors.py`, `__init__.py`, `units.py`
(absent — A2 has not landed it), everything under `topology/`, `tests/fixtures/golden/`,
`tests/golden/`, `.tasks/TASK-LE-004*`. `errors.py` mtime unchanged (2026-12-21 14:20:08Z,
pre-task). Golden fixtures present and untouched.

## 3. Schemas (documentation-grade — see deviation D1)

| File | sha256 (first 16) |
|---|---|
| `schemas/fiber-profile.schema.json` | `8c62c94e258229d1…` |
| `schemas/component-profile.schema.json` | `d908d32413ca18b7…` |
| `schemas/link-scenario.schema.json` | `7652abc1d674bdbf…` |

## 4. Seeded profile data (7 fibers, 5 components)

| File | sha256 (first 12) |
|---|---|
| `profiles/fibers/course-dcf-1550.yaml` | `8cf836cb6d5d…` |
| `profiles/fibers/course-g652.yaml` | `782cb7439e61…` |
| `profiles/fibers/course-g652b-1310.yaml` | `1f5aa5f44e08…` |
| `profiles/fibers/course-g653-1550.yaml` | `02b19ceaac40…` |
| `profiles/fibers/course-g655-1550-exam-b.yaml` | `d1ce796a4c8b…` |
| `profiles/fibers/course-g655-1550.yaml` | `708654b8b62f…` |
| `profiles/fibers/course-smf-1550.yaml` | `f280fcc6eb8c…` |
| `profiles/components/connector-course.yaml` | `58eace6a0480…` |
| `profiles/components/edfa-course-example.yaml` | `b644554d51de…` |
| `profiles/components/regenerator-3r-idealized.yaml` | `033200ae9045…` |
| `profiles/components/splice-course.yaml` | `ae16afae8aea…` |
| `profiles/components/splitter-1x8-course.yaml` | `6922f7950d62…` |

Provenance discipline: course values marked `course_material`, synthetic examples marked
`synthetic`, conflicting G.655@1550 sources kept separate per amendment A0-11
(`course-g655-1550` 0.35 dB/km no PMD; `course-g655-1550-exam-b` 0.3 dB/km + D 5 + pmd 0.1).
No normative ITU-T compliance claimed without a cited standard source.

## 5. Seeded scenario data (12 scenarios)

| File | sha256 (first 12) |
|---|---|
| `scenarios/course/t23-p1a-1300nm.yaml` | `2b38a632cc14…` |
| `scenarios/course/t23-p1a-1550nm.yaml` | `d59e6a26bf3d…` |
| `scenarios/course/t23-p1b-50km.yaml` | `a2d7228c9da1…` |
| `scenarios/course/t23-p2-g653-50km.yaml` | `daa1884f27a6…` |
| `scenarios/course/t23-p3-g653-2p5g.yaml` | `6423e4313354…` |
| `scenarios/course/t23-p4-g655-700km.yaml` | `f14ee288673d…` |
| `scenarios/course/t23-p5-smf-dcf.yaml` | `e815a73ed6d9…` |
| `scenarios/exams/exam-b-10g-g652b-1310.yaml` | `5f914f14a3fd…` |
| `scenarios/exams/exam-b-10g-g655-1550.yaml` | `59572a49f136…` |
| `scenarios/exams/exam-b-pon-6km.yaml` | `4dcf625ddd53…` |
| `scenarios/exams/exam-v-g655-700km.yaml` | `7ed9d10e2172…` |
| `scenarios/exams/exam-v-pon-6km.yaml` | `95e72f0a402d…` |

All 12 load; exactly 2 load-time warnings (`assumed_connector_count` on
`exam-b-10g-g652b-1310` and `exam-b-10g-g655-1550`). FEC ambiguity on PON scenarios is
encoded (`fec.treatment = ambiguous`), never warned.

## 6. Fixtures written (`tests/fixtures/profiles/`, 12 files)

Valid: `valid-fiber.yaml`, `valid-component.yaml`. One invalid file per rule class:
`unsupported-schema-version-fiber`, `non-monotonic-samples-fiber`, `duplicate-point-fiber`,
`missing-provenance-fiber`, `invalid-source-category-fiber`, `missing-citation-standard-fiber`,
`synthetic-without-note-fiber`, `unresolvable-source-fiber`, `interpolation-undeclared-fiber`,
`impossible-range-coverage-fiber`. Each verified to raise the expected frozen error class +
rule prefix before being wired into tests.

## 7. Superseded artifacts DELETED (recorded per brief)

Old test files (fail collection against the invalidated contract):
`tests/catalog/test_{catalog,profile,provenance,scenario_graph}.py`.
Old fixtures (superseded by the new per-rule-class set):
`tests/fixtures/profiles/{extension-fiber,malformed-fiber,valid-connector,valid-fiber,valid-scenario,valid-splice}.yaml`.
Confirmed no external references before deletion. `tests/fixtures/golden/` (A5) untouched.

## 8. Resolver semantics (per amendment A0-2)

- Absent property (empty points) → `ResolutionTrace(method="absent", value=None)`.
- Present property outside declared coverage → `WavelengthRangeError("wavelength_out_of_coverage")`.
- Bracketed pair with undeclared interpolation → `WavelengthRangeError("interpolation_undeclared")`.
- In-coverage, no exact point, no bracketing pair → falls through to `method="absent"`
  (NOT an error). Required so dispersion-only scenario `t23-p1a-1550nm` loads on
  `course-g652` (attenuation declared only at 1300 nm).
- Never extrapolates; never silently substitutes a different fiber. Source points and
  interpolation metadata preserved in every resolved trace.
