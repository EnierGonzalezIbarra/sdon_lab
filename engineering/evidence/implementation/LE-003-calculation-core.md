# LE-003 Evidence Report — Analytical Calculation Core (Gate G3)

**Agent:** A2 (analytical optical engineering specialist)
**Date (UTC):** 2026-12-21T15:21Z
**Task brief:** `.superpowers/sdd/AI_AGENT_PLAN_OPTICAL_LINK_ENGINEERING/task-le-003-brief.md`
**Status:** DONE

## 1. Scope delivered

Pure, deterministic analytical core only. No GNPy / ONOS / Mininet-Optical /
Docker imports anywhere in the engine (enforced by
`tests/unit/test_import_independence.py`). No fiber-variant branches: no
`profile_id ==` / `fiber_class ==` checks and no G.652/G.653/G.655 name
literals in any engine module (self-greped by the same test). A1's frozen
types and catalogue API are consumed as-is; no A0/A1 files were edited.

### Files written (sha256, full)

| File | sha256 |
|---|---|
| `engineering/optical_engineering/units.py` | `b0e6c6c4cc66f0b5f620580b9e0f18e9b16942b62bc098cd6840f57cf03771a5` |
| `engineering/optical_engineering/results.py` | `eb6c427b40c8edc4eeedfaf87ac95362b767fceafd1a687178f0c4a62eb7f2dc` |
| `engineering/optical_engineering/budget.py` | `7d86dc6e09de5eeb456a83cea84a3b2f5a320c5e64d88cb3f36c66a702d99a73` |
| `engineering/optical_engineering/reach.py` | `b784aa92b73752dcc28b1280822f127fc64691e994e1f3a35a02f0bf635e44ba` |
| `engineering/optical_engineering/compensation.py` | `3cf04ea9ca8e68378e7ac6af730e95ba45acd5fd0cf50e92d86d01707277c5f4` |
| `engineering/optical_engineering/repeaters.py` | `cf2edf3bcbaf9789a946bbc15d43ac9bc24e8f881e1dcaaa8da3a7d7c3dc6e91` |
| `engineering/optical_engineering/models/__init__.py` | `166d7fc4946733a6baca0cb66c69e4bf1b5ba2aaa8fae21ebc47517a7bd2e47e` |
| `engineering/optical_engineering/models/interfaces.py` | `f8148fcece38670b8423594840cf3374ed40c5b076bedef0ebacf54fc54a3d1d` |
| `engineering/optical_engineering/models/attenuation.py` | `b2f19a679c449d266927641dd0489b7160426532d7f7b4c1b9b6a888c206cc56` |
| `engineering/optical_engineering/models/chromatic_dispersion.py` | `36a4265558c8a265604ec3e1c903502f6816672d689d5a9ccb99b74fd4ecc91f` |
| `engineering/optical_engineering/models/pmd.py` | `332db668bb8463cd405c5ace690c30306c099eace4372b2e6ae1ffbefa64758d` |

Tests (all under `engineering/tests/unit/`):
`conftest.py`, `scenario_builders.py` (in-memory `ValidatedScenario` builders —
no YAML), `test_units.py`, `test_budget_pure.py`, `test_dispersion.py`,
`test_pmd.py`, `test_reach.py`, `test_compensation.py`, `test_repeaters.py`,
`test_results.py`, `test_import_independence.py`.

## 2. Test evidence

Command: `python3 -m pytest engineering/tests/unit -v`
Result: **130 passed, 0 failed, exit 0** (130 collected; runtime ≈0.15 s; fully
offline — no network, no YAML scenario loading in unit tests, real catalogue
fixture only for component/profile-hash lookups).

Golden tolerance: rel 1e-9, no rounding before compare (brief rule). All
golden literals are the brief's (derived from plan §5/§8), never from engine
output. Computed values match every golden within ≈2e-16 relative — the
residual differences are last-ULP only, caused by floating-point operation
order (e.g. `440/(0.155×3×3)` evaluates identically to the literal
315.4121863799283 on CPython 3.12; `63.555555555555564` vs the test literal
`63.55555555555556` differ by one ULP). Both forms are asserted at rel 1e-9.

## 3. Formula registry (id → version)

`models/__init__.py` `FORMULA_REGISTRY` (all versions 1.0.0, engine
`ENGINE_VERSION = "1.0.0"` from A0's `__init__.py`):

| formula_id | module |
|---|---|
| `course-passive-loss-accumulation-v1` | models.attenuation |
| `course-dispersion-reach-v1` | models.chromatic_dispersion |
| `course-gaussian-broadening-v1` | models.chromatic_dispersion |
| `course-signed-dispersion-accumulation-v1` | models.chromatic_dispersion |
| `course-pmd-sqrt-law-v1` | models.pmd |
| `course-pmd-rss-combination-v1` | models.pmd |

## 4. Documented model conventions (named, not magic constants)

* `COURSE_REACH_COEFFICIENT = 440.0` — the **course unit convention** for
  dispersion-limited reach (Δf·B·L·D ≤ 440 ps·nm style bookkeeping used in
  the course material). Explicitly documented in
  `chromatic_dispersion.CONVENTIONS` as **not a universal constant**.
* `GAUSSIAN_FWHM_TO_SIGMA = 2.35` — the course's Gaussian FWHM→σ conversion
  factor (σ = FWHM/2.35), documented the same way.
* `SPEED_OF_LIGHT_M_PER_S = 299792458.0` — exact by definition (SI).
* Compensation role convention: edge[0] = SMF, edge[1] = DCF (recorded as a
  scenario assumption in every `CompensationResult`).
* Repeater `evidence_class` is the constant `"gain_budget_estimate"` (v1).

## 5. Explicit assumptions preserved in results

* Null = not provided, never zero (amendment A0-5): missing inputs propagate
  as `None` fields plus `missing_input:` status reasons; `feasible` is never
  returned while any required impairment is unevaluated (→ `indeterminate`).
* Ambiguous FEC → BOTH `FecInterpretation` entries (coding_gain and penalty),
  `fec_effective_db`/`residual_margin_db` null, warning + reason
  `fec_treatment_ambiguous`, status `indeterminate` (A0-10).
* PMD: feasibility is evaluated ONLY with an explicit `allowable_delay_ps`;
  without a threshold the delay value is reported but feasibility stays
  `not_evaluated` — never pass/fail (plan §12.4). All 12 landed scenarios
  carry `allowable_delay_ps: null`, so every Phase-4 reach result is
  `indeterminate` with PMD unevaluated — this is correct behaviour, not a bug.
* Signed dispersion accumulates BEFORE `abs` (per-segment abs summation is
  forbidden); EDFA never resets dispersion; the 3R element resets ONLY
  profile-declared `resets_impairments` (course profile declares
  `chromatic_dispersion` only).
* Splitter: explicit `insertion_loss_db_per_output` used AS-IS per selected
  output; ideal `10·log10(split_ratio)` only when explicit is missing, with
  warning `splitter_ideal_loss_used`.
* Reserves/aging are never inside `physical_loss_db`; they appear in
  `total_allocated_db` separately.

## 6. Deviations / flags for A0 (no contract files edited)

1. **`ReachConstraint.status` three-state** — `evaluated | not_evaluated |
   infeasible`. The brief's field comment listed two values, but amendment
   A0-6 (CONTRACTS.md line 418) requires "infeasible + reason" for
   per_km ≤ 0 and available − fixed ≤ 0. Implemented three-state per A0-6.
2. **`FecInterpretation.residual_margin_db` widened to `float | None`** —
   frozen field NAMES unchanged; the type was widened so a null raw margin is
   a semantic null (A0-5), never NaN or 0.0.
3. **Zero declared repeaters → status `indeterminate`** (conservative: absence
   of repeaters is not a validated pass), with reason `missing_input: no
   repeaters declared`.
4. **Repeater v1 limitations** — `required_gain` is segment fiber loss only
   (per-segment connector attribution unsupported); `band_ok` and
   `output_power_ok` are always `None` (no band-boundary data; no
   per-segment input-power model); unanchored repeater entries (node null,
   e.g. T2.3 P4) yield `engine_required_gain_db = None` + reason, and the
   A0-7 shortfall evaluates against the course-declared claim.
5. **Attenuation reach with `discrete_reel_count` splices → `not_evaluated`**
   (discrete splice counts make the loss/length relation piecewise; reason
   recorded). `course_reel_rate` and `explicit_count` remain evaluable.
6. **Ambiguous FEC → attenuation reach `not_evaluated`** — the engine never
   picks an interpretation to feed a reach number.

## 7. Scenario smoke verification (all 12 landed scenarios, in-memory + YAML)

Verified via a throwaway smoke script (not part of the test suite):

* T2.3 P1a: Lmax 315.4121863799283 (1300 window) / 47.311827956989255
  (1550 window) — exact.
* T2.3 P1b: max_bit_rate 0.9777… Gbps (inverse form).
* T2.3 P2: budget feasible — fiber 17.5, allocated 28.8, received −26.8,
  residual 6.2, 24 discrete splices; dispersion Lmax 117.899…; attenuation
  reach not_evaluated (discrete policy), as designed.
* T2.3 P3: dispersion Lmax 29.333…; budget feasible.
* T2.3 P4: dispersion Lmax 352.0 exact; reach 63.555… limiting=attenuation;
  unamplified 700 km budget infeasible (residual −286.4 dB — correct: the
  route needs the repeater plan); repeaters: engine None + reason, course
  135.9, proposed 135.0, shortfall 0.9, status infeasible (A0-7 dual
  reporting, never silently adopts the slide arithmetic).
* T2.3 P5: compensation feasible — L_smf 17.279411764705884 km, L_dcf
  3.671875 km, bit period 100 ps, permitted 25 ps, signed residual 0.0.
* Exam B 10G: G.652B attenuation reach 33.19…/dispersion 220; G.655
  42.16…/88; limiting impairment = attenuation in both.
* Exam PON (B and V variants): physical loss 25.8, received −25.8, available
  30.0, raw margin 4.2; FEC ambiguous → both interpretations (residuals 0.2
  and 4.2) + `fec_treatment_ambiguous` + indeterminate.

Every result carries the §5.9 provenance envelope
(`build_result_provenance`), and `result_to_dict` output is byte-identical
between identical computations except `provenance.timestamp_utc`
(asserted in `test_results.py::test_determinism_except_timestamp`).

## 8. Known limits

* No per-segment connector attribution in repeater gain requirements (§6.4).
* No OSNR/amber-band model: `band_ok`/`output_power_ok` stay null by design.
* Course conventions (440, 2.35) are model choices, not physics; real-system
  design needs vendor data and a validated link model.
* PMD reach uses the declared independent-span RSS approximation only; mixed
  coefficients without a declared rule are null + reason (never summed).
* Golden literals vs computed values may differ in the last ULP (operation
  order); all comparisons use the frozen rel-1e-9 tolerance.