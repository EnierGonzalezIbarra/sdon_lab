# LE-004 Evidence Report — Golden Scenarios, Wave 2 (Gate G4)

**Agent:** A5 (independent verification)
**Date (UTC):** 2026-12-21T15:33Z
**Task brief:** `.superpowers/sdd/AI_AGENT_PLAN_OPTICAL_LINK_ENGINEERING/task-le-004-brief.md`
**Status:** DONE — gate G4 PASS

## 1. Scope delivered

Wave 2 of TASK-LE-004: the wave-1 independently derived golden fixtures
(`engineering/tests/fixtures/golden/expected-values.json`, 11 scenario keys;
`DERIVATION.md` §0–§10, untouched history) are wired against A2's real landed
engine (TASK-LE-003) as a golden pytest suite, with the fixture→engine field
mapping decided from CONTRACTS §5 (A0-9/A0-10/A0-11) + plan §5 only.

Independence discipline (A5 rule, kept):

* Every expected value was re-derived BY HAND from plan §5/§8 + CONTRACTS §5
  BEFORE any engine call; no value was read from engine output,
  `result_to_dict` or calculator return values.
* Tolerances come FROM THE FIXTURE per value and were never widened
  (rel 1e-9 pure arithmetic; abs 0.0 exact counts; exact equality for
  bool/str/enum and for null-tolerance echo values such as the 135.9 dB
  course claim — the strictest assertion, not a relaxation).
* No implementation, CONTRACTS.md, scenario YAML, profile or other test
  directory was modified. Writable paths used: `engineering/tests/golden/`,
  the DERIVATION.md APPEND (§11–§13), this file, and the task report.
* `expected-values.json` was NOT extended: the single null-tolerance entry
  (`half_route_gain_requirement_db_course_claim`) is null by design (course
  CLAIM echo, not a derived value); the suite asserts it by exact equality.

### Files written (sha256, full)

| File | sha256 |
|---|---|
| `engineering/tests/golden/golden_support.py` | `b8793d724aa1b63758719c17fcc6438dc5186ba35d585dea5d0d0fb2bab0e61e` |
| `engineering/tests/golden/test_golden_t23.py` | `e78786f42497c5912667f8a394d604c2eed1238baea0f114f75fcdc7997f2cf3` |
| `engineering/tests/golden/test_golden_exams.py` | `f0313bae0f595f947bb5ae8501983c96abea826b5c65413aa443cb8c705fd2be` |
| `engineering/tests/golden/test_golden_semantics.py` | `60999d023d885e93ec09342ad81950fbff3f7ecb215e3b6e3198da3607ae9c64` |
| `engineering/tests/golden/test_golden_property_anchors.py` | `662ae67c7ae7bd108095aa75fc456b61549861c4493d63a069180d4449f2c106` |
| `engineering/tests/golden/test_golden_wavelength_resolution.py` | `ef9ce32b55e1db8ddb01c976d7255fe53ce4c7d38fff093913f6803c2c932bda` |
| `engineering/tests/fixtures/golden/DERIVATION.md` | APPEND ONLY (§11–§13 added; §0–§10 byte-identical) |

Suite composition: 67 tests — t23 20, exams 12, semantics 15, property
anchors 5, wavelength resolution 15. All scenarios are loaded through A1's
real `load_scenario` (catalogue-resolved edges); in-memory `dataclasses.replace`
variants (edge length, connector count, splice policy, 3R repeater) never
touch landed YAMLs.

## 2. Fixture → engine mapping (summary; full table in DERIVATION.md §11)

* **A0-9 (P2 bundled fiber loss 20.0 dB):** asserted as the SPLIT
  `fiber_loss_db` (17.5) + `fiber_aging_db` (2.5) AND their sum (20.0); the
  bundled figure is never an engine field. `total_allocated_db` 28.8,
  `residual_margin_db` 6.2 (= fixture `excess_margin_db`),
  `available_power_budget_db` 35.0.
* **A0-10 (PON):** `raw_power_budget_available_db` 30.0 =
  `available_power_budget_db` (PT−sens); `raw_receiver_margin_db` 4.2 =
  `raw_margin_db` (received−sens). Both present, neither null, asserted
  distinct. Exam-b arms: `available_budget_db` 22.0 =
  `available_power_budget_db`; `usable_for_fiber_db` 15.6 =
  `attenuation_detail.available_db − fixed_db` (A0-6 form available_db 17.0).
* **A0-11 (conflicting G.655@1550 sources):** exam-b arm resolves
  `course-g655-1550-exam-b` (0.3 dB/km → 42.162 km); t23-p4/exam-v use
  `course-g655-1550` (0.35 → 63.556 km). Profile identity, resolved values
  and catalogue coexistence all asserted; conflation impossible.
* **Phase-4 reach status:** every Phase-4 scenario declares
  `pmd.allowable_delay_ps: null`, so `ReachResult.status == "indeterminate"`
  is the correct conservative result — asserted as such (NOT feasible), with
  per-constraint value/status pinned separately.

## 3. Coverage against the brief's verification list

| Requirement | Where | Outcome |
|---|---|---|
| All five T2.3 worked examples | `test_golden_t23.py` (P1a both windows, P1b, P2, P3, P4, P5) | PASS |
| Both uploaded exam variants | `test_golden_exams.py` (Exam B/V P1 PON mirrors, Exam B P2 both arms) + Exam V P2 mirror in t23 file | PASS |
| Documented ambiguities | 60-vs-50 km P1b discrepancy preserved in assumptions + both variants asserted; 135.9 dB UNRECONCILABLE recorded as flagged claim (F-A5-1), shortfall 0.9 asserted ONLY vs the stated claim, proposed set never sufficient; ambiguous FEC dual interpretation 4.2/0.2 + indeterminate; A0-11 profile separation | PASS |
| Attenuation / chromatic / PMD constraints separated | per-constraint `ReachConstraint` assertions in every reach test; PMD not_evaluated without threshold everywhere | PASS |
| Unit correctness, round trips, dimensional/error boundaries, float tolerance | `test_golden_semantics.py` (dBm↔mW, nm↔Hz exact c, Gbps↔bps, km↔m, load-time bit-rate conversion once; bool/NaN/zero/negative → frozen UnitError prefixes `bool_as_number:`/`nan_value:`/`negative_length:`/`non_physical_value:`); tolerances verbatim from fixture | PASS |
| Wavelength resolution; rejected out-of-range/interpolated cases | `test_golden_wavelength_resolution.py`: exact-point for all 12 landed scenarios; out-of-coverage REJECTED (`wavelength_out_of_coverage:`, probe built from the real landed YAML, tmp_path only); interpolation only when declared AND bracketed; in-coverage-unsupported → 'absent' never silent carry-over | PASS |
| Property/sensitivity invariants | `test_golden_property_anchors.py`: higher loss → shorter power reach (33.19 < 42.16); bit rate ↑ → chromatic reach ↓ (117.90 → 29.33); \|D\| ↑ → ↓ (220 → 88); Δλ ↑ → ↓ (352 → 176); connector sweep 0/2/4 strictly monotone; signed DCF cancels (abs-per-segment artifact 587.5 asserted as the forbidden value) | PASS |
| Continuous vs discrete splice policy | P2 pins `discrete_reel_count` (24 splices → 2.4 dB; 28.8/6.2 reproducible only under it); continuous 0.45 dB/km coefficient asserted for P4; in-memory policy-swap contrast test (2.5 ≠ 2.4) proves the engine never switches silently | PASS |
| Splitter cascades / multiple fibers / connector+splice inventories | PON: splitter-1x8 with `selected_outputs [1,2]` → 2×9.0 dB used AS-IS (ideal 10·log10(8) NEVER added, no fallback warning); P5 two-fiber signed chain; connector/splice inventories asserted per scenario; null-length (A0-5) semantic-null behaviour asserted for exam-b arms | PASS |
| EDFA vs 3R semantics, gain saturation/limits, unreachable designs | `test_golden_semantics.py`: EDFA "does NOT reset dispersion" assumption pinned; 3R resets ONLY profile-declared `[chromatic_dispersion]`, never a gain element (requirement/shortfall null, indeterminate); EDFA gain range [5,30] check machinery exercised via unanchored P4 plan; unamplified 700 km infeasible (−286.4 dB) and every Phase-4 reach indeterminate — never feasible | PASS |
| Unsupported GNPy/Mininet-Optical mappings | qot/tests BLOCKED offline (no `gnpy` module) — pre-existing environment limit, recorded; v1 engine has zero simulator imports (A2's import-independence test still green) | BLOCKED (environment, pre-existing) |
| Existing SDON regression + protected hashes | engineering 238 passed; topology-tests 43 passed; orchestrator 44 passed + 8 BLOCKED (live-adapter integration, environment); baseline-hashes 20/20 OK; labctl validate PASS | PASS (with recorded BLOCKEDs) |

## 4. Commands and outcomes (exact, 2026-12-21 UTC)

```text
$ python3 -m pytest engineering/tests/golden -q
  67 passed in 0.58s                                        exit 0

$ python3 -m pytest engineering/tests -q
  238 passed in 1.43s  (171 pre-existing + 67 golden)       exit 0

$ python3 -m pytest topology-tests -q
  43 passed in 0.32s                                        exit 0

$ python3 -m pytest orchestrator/tests -q
  44 passed, 8 errors                                       exit ≠ 0
  — the 8 errors are test_integration.py requiring a LIVE adapter
    (http://127.0.0.1:8090; './scripts/labctl up' + adapter up): BLOCKED,
    pre-existing environment limit, unrelated to wave 2.

$ python3 -m pytest qot/tests -q
  collection ERROR: ModuleNotFoundError: No module named 'gnpy'
  BLOCKED (environment, pre-existing).

$ python3 engineering/tests/fixtures/golden/derive_golden.py
  exit 0 — "RESULT: PASS — fixture agrees with independent re-derivation"

$ sha256sum -c engineering/evidence/implementation/baseline-hashes.txt
  20/20 OK                                                  exit 0

$ ./scripts/labctl topology validate topology/reference-diamond.yaml
  VALIDATE RESULT: PASS (0 errors)                          exit 0
```

## 5. Findings (severity order)

New in wave 2:

| ID | Severity | Finding | Owner |
|---|---|---|---|
| F-A5-7 | LOW | `engineering/scenarios/exams/exam-b-10g-g655-1550.yaml` description prose labels the A0-6 reach budget (17.0 dB = PT−sens−reserves) "available_power_budget_db"; per A0-10 that field name is frozen to PT−sens (22.0). Engine behaviour is CORRECT (both values golden-asserted separately: `available_power_budget_db` 22.0 and `attenuation_detail.available_db` 17.0); prose-only inconsistency, zero computational impact. Do not change the engine; relabel the prose in a future wave. | A1/A3 (description), A0 ruling |
| obs-1 | INFO | Pre-existing multi-tree pytest `conftest` module-name collision (topology-tests `from conftest import REPO_ROOT` shadowed when several trees collected in one invocation). Each suite passes standalone. Harness owner. | harness owner |
| obs-2 | INFO | qot/tests (no gnpy) and orchestrator integration tests (no live adapter) BLOCKED by environment, pre-existing. | A0/A6 |

Wave-1 findings F-A5-1 (HIGH, 135.9 dB UNRECONCILABLE — open pending A0
ruling) … F-A5-6 stand unchanged in DERIVATION.md §9. The golden suite
implements the recommended golden behaviour for F-A5-1/F-A5-2 (claim flagged,
shortfall vs stated value only, proposed set never sufficient).

**No FAIL-level formula/unit/provenance/simulator-conversion issue was found;
no acceptance blocker identified in wave 2.**

## 6. Assumptions

1. A2's landed API matches the brief (verified module-by-module before
   wiring; `calculate_repeater_plan` is the landed name for the brief's
   repeater planner, matching CONTRACTS §7 intent).
2. The 60 km P1b variant is an in-memory calculation variant (A0-1: one
   scenario per exercise part), not a second YAML.
3. Null-tolerance fixture entries are exact-echo values (exact equality is
   the strictest assertion).
4. Standalone suite invocation is the house regression mode (obs-1).