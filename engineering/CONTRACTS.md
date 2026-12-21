# CONTRACTS.md — Frozen interface contracts for the optical link-engineering subsystem

- **Status:** FROZEN (TASK-LE-001, gate G1). Binding on A1–A6. Change only via A0 ADR
  amendment; specialists report mismatches to A0, never patch another agent's contract.
- **Date:** 2026-12-21 · **Author:** A0 (lead architect/integrator)
- **Companion:** `docs/decisions/ADR-003-optical-engineering-domain.md` (domain decision),
  `engineering/ARCHITECTURE.md` (boundaries/data flow),
  `AI_AGENT_PLAN_OPTICAL_LINK_ENGINEERING.md` (spec authority, §3–§6).
- **Import root:** `engineering/optical_engineering/` (package name `optical_engineering`,
  importable as `engineering.optical_engineering` or via repo-root `sys.path` +
  `optical_engineering` — house convention: `topology/converters` style, tests insert repo
  root or package parent into `sys.path`).

---

## 1. Package map and ownership (matches ADR-003 §4)

| Module | Owner | Responsibility |
|---|---|---|
| `__init__.py` | A0 | `ENGINE_VERSION`, package docstring. NO other re-exports; NO heavy imports at package import time. |
| `errors.py` | A0 | Frozen exception taxonomy (§8). Specialists import, never edit. |
| `units.py` | A2 | Canonical units, conversions, numeric validation (§3). |
| `profile.py` | A1 | `load_fiber_profile`, `load_component_profile`, wavelength resolver (§6). |
| `catalog.py` | A1 | Profile directory discovery/loading, profile hashing, registry of loaded profiles. |
| `scenario.py` | A1 | Scenario schema validation, `validate_scenario`, route graph construction. |
| `graph.py` | A1 | Route graph primitives: nodes, directed edges, path enumeration (v1: simple enumerated paths only). |
| `provenance.py` | A1 | SHA-256 helpers, canonical JSON, `build_result_provenance` block (§7.3). |
| `results.py` | A2 | Result dataclasses + `result_to_dict` serialisation (§5 semantics). |
| `budget.py` | A2 | Power budget (§5.2). |
| `models/__init__.py` | A2 | Model registry (formula id → module); no physics here. |
| `models/interfaces.py` | A2 | Model interface protocol for future physics (plan §3.4). |
| `models/attenuation.py` | A2 | Fiber/connector/splice/splitter/passive loss accumulation. |
| `models/chromatic_dispersion.py` | A2 | Signed accumulation, course broadening, reach equations. |
| `models/pmd.py` | A2 | PMD delay, combination rules, threshold handling. |
| `reach.py` | A2 | Constraint comparison, limiting impairment (§5.6). |
| `compensation.py` | A2 | SMF/DCF signed compensation solving (§5.7). |
| `repeaters.py` | A2 | EDFA gain-budget + 3R placement planning (§5.8). |
| `cli.py` | A3 | `linkcalc` subcommands (validate/budget/reach/repeaters/compensate/all). |
| `report.py` | A3 | JSON + Markdown rendering of results (presentation rounding ONLY). |
| `adapters/` | A4 | GNPy + Mininet-Optical capability adapters (§9). |
| `schemas/` (JSON files) | A1 | `fiber-profile.schema.json`, `component-profile.schema.json`, `link-scenario.schema.json`. |
| `profiles/fibers/`, `profiles/components/` | A1 | Course/exam profile data (YAML). |
| `scenarios/` (YAML) | A1 | Course/exam scenario data (YAML). |
| `tests/` | split per ADR-003 §4 | A1 catalog+fixture-profile tests; A2 unit+math tests; A3 `tests/cli/`; A4 `tests/integration/adapters/`; A5 `tests/{golden,properties,scenarios}/` + `fixtures/golden/` + `run_all.sh`. |

**Forbidden everywhere (enforced by A5 tests):**
- No `import gnpy`, `import mnoptical`, `import mininet`, docker/subprocess-to-docker,
  or any ONOS dependency in `optical_engineering/` EXCEPT inside `adapters/` modules,
  and even there: optional imports guarded so module import of the package never pulls them.
- No fiber-variant `if/elif` branches on profile identity inside formulas
  (no `if fiber_type == "G652B"`). Formulas consume resolved numeric values only.
- No network access in tests. No new third-party dependencies (host has no pip; stdlib +
  PyYAML 6 only; `jsonschema` is NOT available — validation is hand-rolled, house style).

## 2. Versioning

- `ENGINE_VERSION = "1.0.0"` (`__init__.py`, A0-owned). Bump only via A0.
- Schema versions: `fiber_profile_schema_version: 1`, `component_profile_schema_version: 1`,
  `scenario_schema_version: 1`. Independent from `topology/SCHEMA.md` (schema_version 1).
- Every model module declares: `FORMULA_ID: str` (e.g. `"course-dispersion-reach-v1"`),
  `MODEL_VERSION: str` (e.g. `"1.0.0"`), `CONVENTIONS: dict` (documented constants incl.
  the 440 coefficient, the 2.35 Gaussian-width factor, unit assumptions). Results embed
  formula ids + model versions (plan §4.3).

## 3. Units (frozen canonical set)

Internal canonical units (all unit-bearing field names carry the unit suffix):

| Quantity | Canonical unit | Field suffix examples |
|---|---|---|
| Power (absolute) | dBm | `transmitter_power_dbm`, `received_power_dbm` |
| Power ratio / loss / gain | dB | `physical_loss_db`, `splice_loss_db`, `margin_db` |
| Attenuation | dB/km | `attenuation_db_per_km` |
| Length | km | `length_km`, `smf_length_km` |
| Wavelength | nm | `wavelength_nm` |
| Chromatic dispersion | ps/(nm·km) | `dispersion_ps_nm_km` (SIGNED) |
| PMD coefficient | ps/√km | `pmd_coefficient_ps_sqrt_km` |
| Bit rate | bit/s | `bit_rate_bps` (scenarios may give `bit_rate_gbps`; loader converts once via `gbps_to_bps`) |
| Time | ps | `pulse_broadening_ps`, `pmd_delay_ps`, `bit_period_ps` |
| Frequency | Hz | `frequency_hz` |
| Spectral width | nm | `spectral_width_nm` |

Rules (all enforced by `units.py`, tested by A2):
1. dBm ↔ dB are DIFFERENT quantities. No function adds a dBm and a dB; `dbm - db = dbm`
   only via explicit named operations.
2. Conversions (frozen names): `dbm_to_mw(dbm) -> mW`, `mw_to_dbm(mw) -> dBm`,
   `db_to_linear(db)`, `linear_to_db(x)`, `wavelength_nm_to_frequency_hz(nm)`,
   `frequency_hz_to_wavelength_nm(hz)` (c = 299792458.0 m/s exactly), `gbps_to_bps`,
   `mbps_to_bps`, `bps_to_gbps`, `km_to_m`, `m_to_km`, `hz_to_thz`.
3. Rejection (typed `UnitError`): NaN, ±inf, `bool` where a number is expected
   (`isinstance(v, bool)` check BEFORE int/float), negative physical lengths,
  negative absolute powers in mW, unknown unit strings. Attenuation ≥ 0 enforced at
  schema level for fibers (a negative attenuation is a schema error, not a UnitError).
4. Internal calculations keep full float precision; rounding happens ONLY in
   `report.py` presentation (documented per-field, e.g. 2 decimals dB, 1 decimal km).
5. Wavelength↔frequency: `f = c / λ`, λ in metres (nm/1e9). Round-trip tested.

## 4. Data model (frozen field names; A1 owns schema + validation)

### 4.1 Fiber profile YAML (`profiles/fibers/*.yaml`)

```yaml
fiber_profile_schema_version: 1
profile_id: course-g652b-1310            # ^[a-z0-9][a-z0-9-]*$, unique across profiles/
display_name: "Course G.652B @ 1310 nm (exam exercise values)"
standard:
  organization: ITU-T
  recommendation: G.652                  # nullable for non-standard product profiles
  variant: G.652B                        # explicit; NEVER inferred from family name
fiber_class: single-mode                 # single-mode|multimode-step|multimode-graded|specialty
wavelength_coverage_nm: [1280.0, 1340.0] # inclusive; resolution FAILS outside
spectral_properties:
  interpolation: linear                  # v1: only "linear" or null (null = points only)
  attenuation_db_per_km:                 # wavelength-indexed; ascending wavelength
    - {wavelength_nm: 1310.0, value: 0.4, basis: course_input, source: prov-exam-b}
  chromatic_dispersion_ps_nm_km:         # SIGNED values; ascending wavelength
    - {wavelength_nm: 1310.0, value: 2.0, basis: course_input, source: prov-exam-b}
pmd_coefficient:                         # optional
  value: 0.2
  unit: ps/sqrt-km
  basis: course_input                    # typical|maximum|minimum|range|measured|course_input
  source: prov-exam-b                    # provenance record id
effective_area_m2: null                  # optional
nonlinear_parameters: {}                 # optional, namespaced, values+units+provenance
validity_conditions:                     # stated measurement/design conditions
  - "course exercise values (exam B, 30 Nov 2026), not normative ITU-T limits"
provenance:                             # list of records (§4.4); ≥1 required per profile
  - {id: prov-exam-b, source_type: course_material, ...}
limitations:                            # explicit missing/assumed/unverified statements
  - "PMD acceptance threshold not given in exam; PMD feasibility not_evaluated"
extensions: {}                          # namespaced future metadata
```

Spectral points may carry an optional `source: <provenance-record-id>` linking that
point to its provenance record (A0 amendment A0-4, 2026-12-21): required when a profile
merges values from more than one source document (e.g. `course-g652` carries
D(1300)/D(1550) from T2.3 P1 and attenuation(1300) from the exam PON problem). The
loader validates that every `source` id resolves to a record in the same file.

**Amendment A0-11 (conflicting course sources stay separate, 2026-12-21):** when two
course documents state DIFFERENT values for the same fiber family at the same wavelength
(the plan's own sources do: T2.3 P4 / Exam V P2 give G.655@1550 = 0.35 dB/km while Exam B
P2 gives 0.3 dB/km), the catalogue carries TWO profiles, one per source document, each
with its own provenance — never one merged profile and never a silent "correction" toward
either value (plan §12.2/§12.4: preserve source facts). Scenario files reference the
profile of THEIR source exercise.

`basis` enum (frozen): `typical | maximum | minimum | range | measured | course_input`.
Course/exam numeric inputs MUST use `course_input` (plan §4.3, §12.2). A profile may carry
`range` values `{min, max}` — resolution picks `min` for budget-conservative use and the
loader records the basis; v1 formulas use single values only (range handling documented,
not silently reduced).

### 4.2 Component profile YAML (`profiles/components/*.yaml`)

```yaml
component_profile_schema_version: 1
component_id: connector-course          # unique
kind: connector                         # connector|splice|splitter|edfa|regenerator-3r|attenuator|filter
insertion_loss_db: 0.6                  # per mated connection (connector/splice/attenuator/filter)
# splitter:
#   split_ratio: 8                      # 1:N
#   insertion_loss_db_per_output: 9.0   # explicit measured/datasheet loss — USED AS-IS,
#                                       # ideal split loss NEVER added on top (plan §4.4)
# edfa:
#   operating_band: C                   # C|L|...; C-band-only check in adapters
#   gain_range_db: [10, 20]
#   target_gain_db: 15
#   noise_figure_db: 5
#   max_output_power_dbm: null          # optional constraint
# regenerator-3r:
#   resets_impairments: [chromatic_dispersion]   # explicit; nothing else is reset
#   supported_rates_gbps: [10]
#   supported_bands: [C]
#   idealized: true                     # MUST be true in v1 (plan §6.4)
provenance: [...]
limitations: [...]
```

### 4.3 Scenario YAML (`scenarios/**/*.yaml`)

```yaml
scenario_schema_version: 1
scenario_id: exam-b-pon-6km             # unique, ^[a-z0-9][a-z0-9-]*$
purpose: "Exam B Problem 1: 6 km PON access path power budget"
description: >-
  6 km G.652 @1310 nm ... (source citation: plan §8 Phase 4 / exam B)
provenance: [ ... records ... ]         # ≥1 required; scenario inputs are course_material
operating_point:
  transmitter_power_dbm: 0.0            # NULLABLE: null = source provides no power value
  wavelength_nm: 1300.0                 # a scenario operates at ONE declared wavelength
  spectral_width_nm: null               # null → dispersion broadening not_evaluated
  bit_rate_gbps: 0.155                  # converted to bit_rate_bps at load
  receiver_sensitivity_dbm: -30.0       # NULLABLE: null → power-margin outputs not_evaluated
  required_ber: null                    # informational in v1; never synthesized
route:
  source: TX                            # endpoint ids must exist in nodes
  destination: RX
  nodes: [{id: TX, kind: terminal}, {id: N1, kind: junction}, {id: S1, kind: splitter}, {id: RX, kind: terminal}]
  edges:                                # directed; graph.py validates connectivity
    - {id: span-1, from: TX, to: N1, fiber_profile_id: course-g652-1300, length_km: 6.0}
components:
  connectors:
    count: 7
    loss_db_each: 0.6
    component_profile_id: null          # optional reference; explicit values win
    assumed: false                      # true → warning emitted (e.g. exam connector count)
  splices:
    policy: explicit_count              # explicit_count | course_reel_rate | discrete_reel_count
    count: 6                            # explicit_count only
    loss_db_each: 0.2
    reel_length_km: null                # course_reel_rate / discrete_reel_count
  splitters:                            # optional list; selected outputs feed the budget
    - node: S1
      component_profile_id: splitter-1x8-course
      selected_outputs: [1]             # output port numbers whose loss enters the path
  other_passive: []                     # {name, loss_db} entries
reserves:
  fiber_aging_db_per_km: 0.0            # modeled extra coefficient OR course reserve (see policy)
  equipment_aging_db: 0.0               # system reserve (NOT fiber attenuation)
  isi_penalty_db: 0.0
  safety_margin_db: 0.0
fec:
  value_db: 2.0
  treatment: ambiguous                  # coding_gain | penalty | ambiguous (frozen below)
calculation_policy: course_compatible   # course_compatible | discrete_component
dispersion_budget:                      # all optional; absent → not_evaluated, never invented
  max_pulse_broadening_ps: null
  max_residual_dispersion_ps_nm: null
pmd:
  combination_rule: uniform             # uniform | rss_independent (mixed coefficients)
  allowable_delay_ps: null              # absent → PMD feasibility not_evaluated
repeaters: []                           # optional: [{kind: edfa|regenerator-3r, node, component_profile_id, ...}]
assumptions:                            # declared assumptions (strings); A1 keeps, A3 reports
  - "connector count 2 assumed (exam does not state it) — mirrors course two-terminal examples"
```

**Amendment A0-5 (nullable edge lengths, 2026-12-21):** `edges[].length_km` may be
`null`, meaning "length not specified by the source". Semantics: any calculation that
requires a length (accumulated dispersion over spans, path loss, PMD over the route)
reports `not_evaluated` for that quantity with the missing input named; length-free
outputs (per-km coefficients, reach limits, single-span dispersion reach, compensation
solves) still compute. Reach-oriented scenarios (Exam B 10 Gbps comparison) and
solver-driven scenarios (T2.3 P5) use this; nothing is invented (plan §9.8).

Scenario validation rules (A1, negative-tested): unique ids; every edge endpoint exists;
route connects source→destination (v1: exactly one simple path per enumerated route;
branches allowed via `splitters`; the destination may be a splitter node when
`components.splitters[].selected_outputs` declares the tapped outputs — their insertion
losses enter `physical_loss_db`); every referenced profile id exists in the catalogue;
`length_km > 0` OR null per Amendment A0-5; splice policy fields consistent with policy; `fec.treatment: ambiguous`
allowed but forces dual-interpretation results (§5.2); `assumed: true` connectors force a
warning; `calculation_policy` enum enforced.

**Amendment A0-1 (granularity, 2026-12-21):** one scenario per *exercise part ×
wavelength window* — never a combined file with hidden parameter overrides (plan §8
Phase 4). Consequences: T2.3 P1a becomes two scenarios (1300 nm window, 1550 nm
window); P1b (50 km max-bit-rate) is its own scenario with the 60 km-statement
discrepancy recorded in `assumptions`; the Exam B 10 Gbps G.652B-vs-G.655 comparison
is TWO scenario files (`exam-b-10g-g652b-1310.yaml`, `exam-b-10g-g655-1550.yaml`) —
the plan's illustrative `exam-b-10g-dual-fiber.yaml` name is superseded; comparison
reports are a reporting concern (A3/A5), not an engine feature. `transmitter_power_dbm`
/ `receiver_sensitivity_dbm` NULL: dispersion-only scenarios (T2.3 P1) provide no
power source values; power-budget outputs referencing them are then `not_evaluated`,
never invented (plan §9.8: no unrecorded default).

**Amendment A0-2 (per-property resolution, 2026-12-21):** attenuation and dispersion
resolve INDEPENDENTLY. A profile may legitimately carry dispersion points but no
attenuation data (T2.3 P1's G.652 profile gives D(1300)/D(1550) but no attenuation) —
the absent property resolves to `not_evaluated` (ResolutionTrace.method = `absent`),
and only calculations that REQUIRE it report `indeterminate` with the missing input.
`WavelengthRangeError` fires only for a property that IS present outside coverage.
Course profiles declare exactly the exercise wavelengths (1300, 1550, 1310) as points;
no interpolation occurs between widely spaced course points because no scenario
requests an intermediate wavelength. Linear interpolation applies only when the
profile declares `interpolation: linear` AND the request is bracketed by declared
points (plan §4.2).

### 4.4 Provenance records (frozen shape; plan §4.3)

```yaml
- id: prov-exam-b                       # unique within file; referenced by basis `source`
  source_type: course_material          # standard|datasheet|paper|course_material|synthetic|measurement
  title: "Exam B (imprimir 7 copias), 30 Nov 2026, Problem 1"
  document_id: null                     # e.g. ITU-T G.652 (corrected version)
  revision: null                        # required for standard/datasheet/paper
  page_or_table: null                   # e.g. "slide 12" / "Table 3/G.652"
  url: null                             # required for standard/datasheet/paper
  extraction_note: "transcribed from plan §8 Phase 4 golden-check list"
  access_date: 2026-12-21
  sha256: null                          # SHA-256 of source artifact where applicable
```

Rules: non-`synthetic`/`course_material` records REQUIRE `revision` + `url` (house rule
from `canonical.py` REQUIRED_PROVENANCE, extended). `synthetic` values require an
`extraction_note` saying they are invented study values. `course_material` records cite
the course/exam document. **An ITU-T identifier never upgrades a course value to normative
status** — the `basis: course_input` + `source_type: course_material` combination is the
only legal representation of exam numbers (plan §12.2).

## 5. Result semantics (frozen; A2 produces, A3 renders, A5 verifies)

### 5.1 Statuses (plan §8 Phase 3 requirement)

- Overall result status: `feasible | infeasible | indeterminate`.
- Per-model/constraint status: `evaluated | not_evaluated | infeasible`. (`infeasible`
  added by amendment A0-6 for degenerate reach constraints — per-km ≤ 0 or available−fixed
  ≤ 0. The earlier draft's `assumption` value is NOT used by any v1 model; reserved.)
- `feasible=true` (status feasible) is NEVER returned when a required impairment was
  not evaluated — missing inputs yield `indeterminate` + the missing-input list.
- Nulls are semantic (house rule, `qot/contract.py`): null = "not produced / not
  applicable", never "unknown measurement".

### 5.2 Power budget (`budget.py`)

```
fiber_loss_db      = Σ(edge.length_km × resolved attenuation_db_per_km)
fiber_aging_db     = Σ(edge.length_km × reserves.fiber_aging_db_per_km)   # when policy models it
connector_loss_db  = Σ(connectors.count × loss_db_each)
splice_loss_db     = per policy (§5.3)
splitter_loss_db   = Σ(selected output insertion losses)  # explicit loss ONLY; ideal split
                     loss used only when profile lacks explicit loss, then with warning
other_passive_db   = Σ(other_passive losses)
physical_loss_db   = sum of the five above (NOT aging, NOT reserves)
available_power_budget_db = transmitter_power_dbm − receiver_sensitivity_dbm   # A0-10; null if either null
received_power_dbm = transmitter_power_dbm − (physical_loss_db + fiber_aging_db)   # A0-9
raw_margin_db      = received_power_dbm − receiver_sensitivity_dbm
total_allocated_db = physical_loss_db + fiber_aging_db + equipment_aging_db
                     + isi_penalty_db + safety_margin_db                        # A0-9
residual_margin_db = raw_margin_db − equipment_aging_db − isi_penalty_db
                     − safety_margin_db ± fec_effective_db
```

**Amendment A0-9 (fiber aging in the loss chain, 2026-12-21):** the course's allocated-loss
convention includes fiber aging BEFORE any margin is computed. Golden mappings (plan §8
Phase 4): T2.3 P2 "fiber loss 20.0 dB" = fiber_loss_db 17.5 + fiber_aging_db 2.5 (the
engine reports both separately and the sum; presentation may show the course's combined
figure); "total allocated loss/reserves 28.8 dB" = total_allocated_db (fiber 17.5 + aging
2.5 + connectors 1.4 + splices 2.4 + equipment 3 + ISI 1 + safety 1); "excess power margin
6.2 dB" = residual_margin_db. Exam B PON is unaffected (aging 0). The §5.2 formula block
above is the corrected canonical form; earlier text that omitted aging from
`received_power_dbm` is superseded.

**Amendment A0-10 (available power budget field, 2026-12-21):** `available_power_budget_db`
= transmitter_power_dbm − receiver_sensitivity_dbm — the plan's "raw power budget" (Exam B
PON golden: 30 dB) — is DISTINCT from `raw_margin_db` (which is AFTER physical loss: PON
raw margin 4.2 dB). Both fields are always reported (null when a power input is null).
`available_power_budget_db` is also the input to the A0-6 attenuation-reach computation
before reserves are subtracted; the two must not be conflated in reports (A3) or goldens
(A5).

FEC (frozen): `treatment: coding_gain` → `fec_effective_db = +value_db` (improves
sensitivity/effective margin); `penalty` → `fec_effective_db = −value_db`; `ambiguous` →
the engine computes BOTH interpretations, `fec_interpretations: [{treatment, fec_effective_db,
residual_margin_db}, ...]`, overall status `indeterminate`, warning
`fec_treatment_ambiguous` — the engine never picks one (plan §5.2, §12.4). A missing
source definition for a non-ambiguous value still emits warning `fec_source_unspecified`.

Reserve quantities stay distinct and separately reported: fiber aging, equipment aging,
ISI penalty, safety margin, FEC. No summing of reserves into "physical loss".

### 5.3 Splice policies (frozen; plan §5.3)

| policy | formula | notes |
|---|---|---|
| `explicit_count` | `splice_loss_db = count × loss_db_each` | scenario supplies integer count |
| `course_reel_rate` | `alpha_splice_db_per_km = loss_db_each / reel_length_km`; added to the per-km attenuation coefficient (continuous) | reproduces course average method (Exam B P2: 0.1/5 = 0.02 dB/km) |
| `discrete_reel_count` | `reels = ceil(L_km / reel_length_km)`; `splices = max(0, reels − 1)`; `splice_loss_db = splices × loss_db_each` | T2.3 P2 golden: 50/2−1 = 24 splices → 2.4 dB; piecewise reach reported |

The selected policy is echoed in the result; switching policies changes results and is
never silent. `course_compatible` calculation_policy uses `course_reel_rate` when the
scenario says so; the engine never switches policy on its own.

### 5.4 Chromatic dispersion (`models/chromatic_dispersion.py`)

```
D_total_ps_nm        = Σ(edge.D_ps_nm_km × edge.length_km)      # SIGNED accumulation
sigma_chromatic_ps   = |D_total_ps_nm| × spectral_width_nm / 2.35   # course Gaussian convention
Lmax_dispersion_km   = 440 / (bit_rate_gbps × spectral_width_nm × |D_ps_nm_km|)
```

- The 440 coefficient embeds the course's stated convention/units — documented in
  `CONVENTIONS`, tested, NEVER presented as a universal constant (plan §12.3).
- Signed accumulation BEFORE abs: SMF(+17) + DCF(−80) must be able to cancel
  (plan §5.4). Per-segment abs summation is forbidden.
- `spectral_width_nm: null` → broadening `not_evaluated` (no invented width).
- No `dispersion_budget` supplied → impairment value reported, feasibility
  `not_evaluated` (plan §5.4).
- The per-segment reach form above uses the span's own D and Δλ (single-fiber case);
  multi-fiber reach uses the accumulated D_total form with the same constant, documented.
- **Amendment A0-3 (inverse bit-rate output, 2026-12-21):** `DispersionResult` also
  exposes `max_bit_rate_gbps = 440 / (length_km × spectral_width_nm × |D_ps_nm_km|)`
  (inverse of the course reach equation; same convention constant) when length, Δλ
  and D are all known, else null. Goldens: T2.3 P1b → 0.977 Gbps at 50 km/3 nm/|D|=3
  (and 0.815 Gbps at the statement's 60 km — recorded as the discrepancy variant).

### 5.5 PMD (`models/pmd.py`)

```
pmd_delay_ps = pmd_coefficient_ps_sqrt_km × sqrt(length_km)        # single coefficient
mixed spans: combination_rule required in scenario:
  uniform (all edges share one coefficient) → D × sqrt(L_total)
  rss_independent (declared) → sqrt(Σ(D_i² × L_i))                 # declared approximation
  mixed WITHOUT declaration → status not_evaluated + reason
```

Arithmetic sum of coefficients is forbidden (plan §5.5). Feasibility `not_evaluated`
without `allowable_delay_ps` — never `pass` (plan §5.5, §12.4: exam gives coefficients
but no threshold).

### 5.6 Reach (`reach.py`)

Constraints computed independently: `attenuation`, `chromatic_dispersion`, `pmd`
(only when threshold + valid model supplied), future models via registry.
`max_unregenerated_reach_km = min(evaluated constraint values)`; `limiting_impairment`
= the argmin; unevaluated constraints listed with the missing input. Zero evaluated
constraints → `indeterminate`. 3R/amplifier segments truncate unregenerated
reach (repeaters.py owns placement; reach.py computes the per-segment reach).

**Amendment A0-6 (attenuation-reach formula, 2026-12-21; formula id
`course-atten-reach-v1`):**

```
available_db = (transmitter_power_dbm − receiver_sensitivity_dbm)
               − equipment_aging_db − isi_penalty_db − safety_margin_db
               (fec_effective_db applied exactly as in §5.2)
fixed_db     = connector + splitter + other_passive losses (+ explicit_count splice
               loss — length-independent)          # length-independent terms
per_km_db    = fiber attenuation + fiber_aging_db_per_km
               (+ loss_db_each/reel_length_km when splices.policy = course_reel_rate)
L_atten_km   = (available_db − fixed_db) / per_km_db
```

Rules: power inputs null → `not_evaluated` (never invented); `per_km_db ≤ 0` or
`available_db − fixed_db ≤ 0` → `infeasible` with reason;
`splices.policy = discrete_reel_count` → attenuation reach `not_evaluated` (the
discrete splice count makes reach piecewise; a continuous reach requires
`course_reel_rate` — reason stated in the result). Golden anchor: T2.3 P4 →
available 30 dB, fixed 1.4 dB, per_km 0.45 → 63.56 km (plan's ≈63.5).

### 5.7 Compensation (`compensation.py`, T2.3 P5 mode)

Modes: `solve_dcf_length` (given SMF length → DCF length for zero residual signed
dispersion: `L_dcf = −D_smf × L_smf / D_dcf`), `solve_smf_length` (given pulse budget →
max SMF length), `residual_target` (given target residual), and
`solve_smf_then_dcf_zero_residual` (amendment A0-8, 2026-12-21 — T2.3 P5's exact mode:
solve max SMF length from the pulse budget, then the zero-residual DCF length for it).
Results carry
`bit_period_ps`, `permitted_broadening_ps`, `residual_dispersion_ps_nm`,
`residual_broadening_ps`, feasibility + the algebraic-vs-rounded-design distinction is
a REPORT concern (A3 keeps 17.3 km algebraic and the slide's 20 km suggestion separate —
plan §8 Phase 4 T2.3 P5).

### 5.8 Repeater planning (`repeaters.py`)

- Optical amplifier plan: per-segment loss, required gain = segment loss (+ connector
  losses in segment), selected EDFA profile, gain-range/band/output checks, margin.
  Output labelled `evidence_class: "gain_budget_estimate"` — NEVER a validated QoT
  result (plan §5.8). Amplifier constraints violated → listed violations, status
  infeasible for that segment.
- Aggregate check (amendment A0-7, dual reporting): scenario may list
  `repeaters[].proposed_gain_db` (the slide's proposed amplifier set) and
  `repeaters[].course_required_gain_db` (the course's own computed requirement,
  declared with provenance). `RepeaterPlan` reports BOTH `engine_required_gain_db`
  (engine-computed from the frozen per-segment loss formulas) and the declared
  `course_required_gain_db`; the shortfall check evaluates Σ(proposed) against BOTH
  and flags any divergence between the two requirements explicitly. T2.3 P4 golden:
  proposed Σ = 135 dB vs course-declared 135.9 dB → `shortfall_db: 0.9`, status
  infeasible — the engine must never mark the proposed combination sufficient, and
  must never silently replace the course arithmetic with its own (plan §8 Phase 4,
  §12.4: the 0.9 dB discrepancy is a source fact to preserve and flag).
- 3R placement: resets ONLY `resets_impairments` declared by its profile
  (v1: `[chromatic_dispersion]`); re-transmits at declared power. Explicitly NOT a
  vendor-calibrated or bit-accurate model (plan §6.4). EDFA does NOT reset dispersion
  (plan §5.8).

### 5.9 Result envelope (every result, frozen)

Every result object carries a `provenance` block (built by `provenance.py`):

```json
{
  "engine_version": "1.0.0",
  "scenario_id": "...", "scenario_sha256": "...",
  "profile_ids": [...], "profile_sha256": {...},
  "component_profile_ids": [...], "component_profile_sha256": {...},
  "models": [{"formula_id": "...", "model_version": "..."}],
  "resolved_inputs": [...],            // resolved spectral values + interpolation metadata
  "assumptions": [...], "warnings": [...],
  "timestamp_utc": "...",              // ONLY non-reproducible field; excluded from
                                       // byte-identity reproducibility tests
  "units": {...}                       // canonical unit map for the result's numeric fields
}
```

Canonical serialisation (house rule): `json.dumps(obj, sort_keys=True,
separators=(",", ":"), ensure_ascii=True)`. Reproducibility: same inputs+models ⇒
byte-identical canonical JSON excluding `timestamp_utc` (plan §9.8).

## 6. Wavelength resolution (frozen; A1 implements in `profile.py`)

```python
resolve_fiber_properties(profile: FiberProfile, wavelength_nm: float) -> ResolvedFiberProperties
```

`ResolvedFiberProperties` fields: `wavelength_nm`, `attenuation_db_per_km`,
`chromatic_dispersion_ps_nm_km` (signed), `pmd_coefficient_ps_sqrt_km | None`,
`resolution: {attenuation: ResolutionTrace, dispersion: ResolutionTrace, pmd: ...}`.
`ResolutionTrace`: `{method: exact|interval|linear_interpolation|constant,
contributing_points: [...], source_value: ..., basis: ...}`.

Rules (plan §4.2): exact point → use; declared interval constant → only inside;
bracketing points + declared `interpolation: linear` → interpolate; outside
`wavelength_coverage_nm` → `WavelengthRangeError`; NEVER extrapolate; NEVER substitute
another fiber/window; non-monotonic samples → schema error at load; multiple points at
one wavelength → schema error (duplicate). Resolution is pure and deterministic.

## 7. Public API (frozen signatures; plan §8 Phase 1)

```python
# profile.py (A1)
load_fiber_profile(profile_id: str, catalog_root: Path | None = None) -> FiberProfile
load_component_profile(component_id: str, catalog_root: Path | None = None) -> ComponentProfile
resolve_fiber_properties(profile: FiberProfile, wavelength_nm: float) -> ResolvedFiberProperties

# catalog.py (A1)
load_catalog(catalog_root: Path | None = None) -> Catalog   # discovery + all profiles/components

# scenario.py (A1)
validate_scenario(document: dict) -> ValidatedScenario      # raises ScenarioSchemaError/RouteError
load_scenario(path: Path) -> ValidatedScenario              # file → dict → validate

# budget.py (A2)
calculate_power_budget(scenario: ValidatedScenario, catalog: Catalog) -> PowerBudgetResult

# models/chromatic_dispersion.py (A2)
calculate_dispersion(scenario: ValidatedScenario, catalog: Catalog) -> DispersionResult

# models/pmd.py (A2)
calculate_pmd(scenario: ValidatedScenario, catalog: Catalog) -> PMDResult

# reach.py (A2)
calculate_reach(scenario: ValidatedScenario, catalog: Catalog) -> ReachResult

# compensation.py (A2)
calculate_compensation(scenario: ValidatedScenario, catalog: Catalog) -> CompensationResult

# repeaters.py (A2)
calculate_repeater_plan(scenario: ValidatedScenario, catalog: Catalog) -> RepeaterPlan

# results.py (A2)
result_to_dict(result) -> dict                              # canonical-JSON-safe
```

Signatures may add keyword-only options but NEVER remove/rename frozen params. The
`catalog` argument is threaded through so every calculation can embed profile hashes
(plan §4.3). `ValidatedScenario` already carries resolved edge properties per its
declared wavelength (resolved at load via §6) — calculation modules consume resolved
values and NEVER re-resolve or branch on profile identity.

## 8. Error taxonomy (frozen; `errors.py` is A0-owned)

```
OpticalEngineeringError              (base; every message prefixed with a rule class)
├── ProfileError
│   ├── ProfileNotFoundError         ("profile_not_found: ...")
│   ├── ProfileSchemaError           ("bad_units: ...", "impossible_range: ...", ...)
│   ├── ProvenanceError              ("missing_source: ...", "invalid_source_category: ...")
│   └── WavelengthRangeError         ("wavelength_out_of_coverage: ...")
├── ScenarioError
│   ├── ScenarioSchemaError          ("unsupported_schema_version: ...", ...)
│   ├── RouteError                   ("dangling_node: ...", "duplicate_edge: ...", ...)
│   └── UnknownProfileReferenceError ("unknown_fiber_profile: ...", "unknown_component_profile: ...")
├── UnitError                        ("nan_value: ...", "bool_as_number: ...", "negative_length: ...")
└── CalculationError                 ("missing_required_input: ...", ...)
```

Rule-class prefixes follow `topology/converters/canonical.py` house style so negative
tests assert the class that fired. CLI (A3) maps: schema/route/unit/profile errors AND
CalculationError (invalid calculation REQUEST, e.g. `missing_required_input:` — a
structurally incomplete request, not an engineering outcome) → exit 2; `indeterminate`
engineering outcomes → exit 0 with status in output (computation error ≠ engineering
infeasibility, plan Phase 5); unexpected internal errors → exit 1.

## 9. Capability report shape (frozen; A4 implements, A3 may render)

```python
# adapters/interfaces.py (A4)
class CapabilityReport:  # dataclass, JSON-serialisable
    adapter: str                 # "gnpy" | "mininet-optical"
    adapter_version: str         # pinned: gnpy "3.0.1"; mnoptical "7ba048f"
    scenario_id: str
    profile_id: str | None
    verdict: str                 # "supported" | "unsupported" | "approximate"
    band_supported: bool | None
    checks: list[dict]           # {field, required, available, fidelity: exact|approximate|dropped|unsupported, note}
    reasons: list[str]           # human-readable, non-empty when unsupported/approximate
    suitability: str             # "quantitative" | "qualitative" | "neither"
    evidence: dict               # manifest hashes, model file paths, version pins
```

Fail-closed rule: any material mismatch (band, fiber properties, component fidelity) ⇒
`verdict != supported`; the adapter raises `CapabilityDenied` (defined in
`adapters/interfaces.py`, A4-owned) rather than coercing. G.652B@1310 → GNPy
`unsupported` until an O-band path is proven (plan §6.2, §11). Analytical results never
gain simulator labels and vice versa (plan §12.5).

## 10. Invariants (A5 enforces; reviewers check)

1. Package imports: `python3 -c "import sys; sys.modules['gnpy']=None; ..."` style test
   proves `import optical_engineering` (+ every non-adapter module) succeeds with gnpy/
   mnoptical/mininet/docker unavailable, and that no adapter import happens at package
   import time.
2. Determinism: repeated identical runs ⇒ byte-identical canonical JSON minus
   `timestamp_utc`; same profile loaded twice ⇒ identical resolved values + hashes.
3. No fiber-specific branches in formulas (A5 greps for variant-name literals in
   `budget.py`, `reach.py`, `compensation.py`, `repeaters.py`, `models/*`).
4. Protected files unchanged (baseline no-touch register,
   `engineering/evidence/implementation/baseline.md` §2 + hashes).
5. Every result embeds provenance (§5.9); no unrecorded default anywhere
   (plan §9.8): any default the engine applies must appear in `assumptions`.
6. Existing lab behaviour unchanged: `labctl topology validate/generate`, topology-tests,
   observability/experiments suites stay green (regression gate).

## 11. Test conventions

- pytest, house style: one suite dir per concern under `engineering/tests/`,
  `conftest.py` inserts repo root into `sys.path`; NO Docker required for any test
  except A4's declared integration tests (which must skip-with-reason, never fail
  silently, when the pinned image is absent).
- Negative tests assert the error CLASS + rule-class prefix (§8).
- Golden fixtures: A5-owned under `engineering/tests/fixtures/golden/`, derived
  independently from plan §8 Phase 4 text + plan §5 formulas — never copied from
  implementation output. Tolerances documented per golden (default: rel 1e-9 for
  pure arithmetic, 0.05 for ≈-marked course roundings, stated per case).
- One-command runner: `engineering/tests/run_all.sh` (A5) — offline, no stack.
