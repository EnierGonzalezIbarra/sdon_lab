# DERIVATION.md — Independent golden-value derivation (WAVE 1, TASK-LE-004-golden-scenarios)

- **Author:** A5 (independent verification). Not the implementation author; no implementation
  exists yet and nothing was derived from implementation output.
- **Date:** 2026-12-21
- **Sources used (only):**
  - `AI_AGENT_PLAN_OPTICAL_LINK_ENGINEERING.md` §5 (formula conventions), §8 Phase 4 (stated
    expected values — the course-material extract; original ppt/pdf NOT in workspace), §12.3–12.4
    (convention cautions, missing exam data), §15 (source material list).
  - `engineering/CONTRACTS.md` §3 (units), §5.2–5.8 (frozen formulas/policies), §9 (result
    semantics), §10 (invariants), §11 (golden tolerance defaults).
- **Companion files:** `derive_golden.py` (runnable re-derivation + fixture self-check),
  `expected-values.json` (machine-readable goldens), `../golden/README.md` (wave-2 placeholder).
- **Reproduce:** `python3 engineering/tests/fixtures/golden/derive_golden.py` (stdlib only,
  exit 0 = all derived values agree with the fixture within tolerance).

---

## 0. Formula conventions (frozen; quoted, not invented)

| Convention | Form | Source |
|---|---|---|
| Course dispersion reach | `Lmax_km = 440 / (bit_rate_gbps × Δλ_nm × |D_ps/(nm·km)|)` | plan §5.4, CONTRACTS §5.4; 440 embeds course unit conventions — NOT a universal constant (plan §12.3) |
| Inverse bit rate (A0-3) | `max_bit_rate_gbps = 440 / (L_km × Δλ_nm × |D|)` | CONTRACTS §5.4 Amendment A0-3 |
| Gaussian broadening | `σ_ps = |D_total_ps_nm| × Δλ_nm / 2.35` | plan §5.4, CONTRACTS §5.4 |
| Signed accumulation | `D_total = Σ(D_i × L_i)` BEFORE abs | plan §5.4, CONTRACTS §5.4 (per-segment abs forbidden) |
| PMD first order | `pmd_delay_ps = coeff_ps_√km × √L_km` | plan §5.5, CONTRACTS §5.5 |
| Attenuation reach | `available_db / total_coefficient_db_per_km`; `available = PT_dbm − sens_dbm`; total coefficient = α + fiber aging + splice-equivalent; fixed (connector + reserve) losses subtracted from available before division | plan §8 Phase 4 worked conventions (P2/P4/Exam-B-P2 stated values) |
| Splice policies | `explicit_count`; `course_reel_rate` (0.1/reel_km, continuous); `discrete_reel_count` (`ceil(L/reel)−1`) | CONTRACTS §5.3 |
| PMD feasibility | `not_evaluated` without `allowable_delay_ps`, never `pass` | CONTRACTS §5.5, §9 |
| FEC ambiguous | both interpretations computed, overall `indeterminate`, warning | CONTRACTS §5.2, plan §5.2 |

Tolerance policy (CONTRACTS §11 default + per-case justification below):
- **Pure arithmetic substitutions** (exact decimal inputs): fixture stores the full-precision
  derived value; tolerance `rel 1e-9` (float noise only). Any implementation rounding before
  comparison will fail — that is intended (plan Phase 3: round only in presentation).
- **Values the plan states with "≈" or 1–3 decimals**: the fixture stores the derived full
  precision; the plan's rounded figure is recorded in `plan_stated` with a rounding-mode note.
  MATCH is judged in this document, not by widening the fixture tolerance.
- No tolerance is ever widened to make a run green (A5 rule).

---

## 1. T2.3-P1 — 60 km G.652, 155 Mbps, Δλ = 3 nm (dispersion only)

Inputs (plan §8 Phase 4, T2.3 P1): D(1300) = 3, D(1550) = 20 ps/(nm·km); Δλ = 3 nm;
bit rate = 155 Mbps = 0.155 Gbps. No power values exist → per CONTRACTS A0-1, power-budget
outputs for these scenarios are `not_evaluated`, never invented. Per A0-1, P1a is TWO
scenarios (one per wavelength window).

### 1a. Dispersion reach, 1300 nm window, L = 60 km (statement length)
`Lmax = 440 / (0.155 × 3 × |3|) = 440 / 1.395 = 315.4121863799283 km`
Plan states ≈ 315 km → **MATCH** (integer rounding of 315.412).

### 1a'. Dispersion reach, 1550 nm window, L = 60 km
`Lmax = 440 / (0.155 × 3 × |20|) = 440 / 9.3 = 47.311827956989255 km`
Plan states ≈ 47 km → **MATCH** (integer rounding of 47.312).

### 1b. Max bit rate at 50 km, 1300 nm (worked-solution length)
`B_max = 440 / (50 × 3 × 3) = 440 / 450 = 0.9777777777777777 Gbps`
Plan states 0.977 Gbps → **MATCH** (truncation to 3 decimals; standard rounding gives 0.978 —
recorded, not a mismatch of the derived value).

### 1b-variant. Max bit rate at 60 km (statement length)
`B_max = 440 / (60 × 3 × 3) = 440 / 540 = 0.8148148148148148 Gbps`
Plan states ≈ 0.815 Gbps → **MATCH** (3-decimal rounding of 0.81481).

**SOURCE DISCREPANCY (preserve, plan §8 P1, §12.4):** the exercise statement says 60 km but the
part-b worked solution uses 50 km. Both are stored as separate scenario variants
(`t23-p1b-50km`, `t23-p1b-60km-variant`); the discrepancy is recorded in the fixture's
`source_note` and must appear in scenario `assumptions`. Do not silently correct the slides.

---

## 2. T2.3-P2 — 50 km G.653, STM-4 622 Mbps

Inputs (plan §8 Phase 4, T2.3 P2): PT = −3 dBm; sensitivity = −38 dBm; α = 0.35 dB/km;
fiber aging 0.05 dB/km; D = 3 ps/(nm·km); Δλ = 2 nm; B = 622 Mbps = 0.622 Gbps;
2 km reels, 0.1 dB/splice; 2 connectors × 0.7 dB; equipment aging 3 dB; ISI 1 dB; safety 1 dB.

- **Splice count (course convention):** `50/2 − 1 = 24` → splice loss `24 × 0.1 = 2.4 dB`.
  Plan states 24 / 2.4 dB → **MATCH** (exact).
  **POLICY FINDING (F-A5-3):** the continuous `course_reel_rate` would give
  `(0.1/2) × 50 = 2.5 dB`, NOT 2.4. The course's stated 28.8 dB total is reproducible ONLY
  under `discrete_reel_count` (or `explicit_count: 24`) at exactly 50 km. The golden fixture
  pins the policy per scenario; the engine must not switch silently (CONTRACTS §5.3).
- **Fiber loss:** `(0.35 + 0.05) × 50 = 20.0 dB` → **MATCH** with plan's 20.0 dB. Confirmed:
  the course's 20.0 dB bundles fiber aging into the fiber term (α_fiber alone would be 17.5 dB;
  aging alone 2.5 dB; both decompositions sum to the same 20.0). The fixture records both the
  bundled 20.0 and the split 17.5 + 2.5 so the engine's decomposition choice is testable.
- **Connector loss:** `2 × 0.7 = 1.4 dB` → **MATCH**.
- **Total allocated:** `20.0 + 2.4 + 1.4 + (3 + 1 + 1) = 28.8 dB` → **MATCH** (exact).
  Note: reserves (equipment aging 3, ISI 1, safety 1) are included in "allocated", while fiber
  aging is already inside the 20.0 — no double count, no omission.
- **Excess margin:** `available = −3 − (−38) = 35 dB`; `35 − 28.8 = 6.2 dB` → **MATCH**.
- **Dispersion reach:** `440 / (0.622 × 2 × 3) = 440 / 3.732 = 117.89924973204715 km`
  Plan states ≈ 117.9 km → **MATCH** (1-decimal rounding).

---

## 3. T2.3-P3 — same link raised to 2.5 Gbps

- **Dispersion reach:** `440 / (2.5 × 2 × 3) = 440 / 15 = 29.333333333333332 km`
  Plan states ≈ 29.3 km → **MATCH**.
- **50 km feasibility:** `29.333 < 50` → the 50 km segment is **infeasible on dispersion** →
  **MATCH** with plan's claim.
- **Narrower-laser alternative, recalculated (plan forbids asserting sufficiency without it):**
  Δλ needed for exactly 50 km: `Δλ_max = 440 / (50 × 2.5 × 3) = 440 / 375 = 1.1733333333333333 nm`.
  At Δλ = 1 nm: reach `= 440 / (2.5 × 1 × 3) = 58.66666666666667 km ≥ 50 km`.
  Verdict: the slides' "<1 nm" recommendation IS sufficient (conservative — anything ≤ 1.173 nm
  works), but the fixture records the recalculation so the tool never asserts it from the slide
  text alone. Intermediate 3R regenerator remains the other course alternative (plan §8 P3).

---

## 4. T2.3-P4 / Exam-V-P2 — 700 km G.655 backbone, 2.5 Gbps, Δλ = 0.1 nm

Inputs (plan §8 Phase 4; exam V variant identical): PT = 0 dBm; sensitivity = −35 dBm;
α = 0.35 dB/km; fiber aging 0.05 dB/km; D = 5; 2 km reels, 0.1 dB/splice; 2 connectors × 0.7;
equipment aging 3, ISI 1, safety 1 dB.

- **Equivalent splice attenuation (course rate):** `0.1 / 2 = 0.05 dB/km` → **MATCH**.
- **Total coefficient:** `0.35 + 0.05 + 0.05 = 0.45 dB/km` → **MATCH**.
- **Attenuation-limited reach:** `available = 0 − (−35) = 35 dB`;
  `usable = 35 − (2×0.7) − (3+1+1) = 35 − 1.4 − 5 = 28.6 dB`;
  `L_att = 28.6 / 0.45 = 63.55555555555556 km`.
  Plan states ≈ 63.5 km → **MATCH with caveat (F-A5-1):** standard rounding of 63.556 is 63.6;
  63.5 is truncation. Low severity; fixture stores the derived 63.5556.
- **Chromatic-dispersion reach:** `440 / (2.5 × 0.1 × 5) = 440 / 1.25 = 352.0 km` → **MATCH** (exact).
- **Limiting impairment:** `63.556 < 352` → **attenuation** → **MATCH**.

### 4a. The "350 km half-route gain = 135.9 dB" claim — reconciliation evidence

Task requirement: attempt reconciliation under every plausible convention. Method: exhaustive
enumeration (script in `derive_golden.py`, §CANDIDATES) over fiber coefficients {0.35, 0.40,
0.45} × splice conventions {rate-in-coefficient, discrete 174×0.1, discrete 175×0.1, rate
0.05×350} × connector counts 0–8 × reserve subsets of {equipment aging 3, ISI 1, safety 1},
both subtractive (`350·α − splices − connectors − reserves`) and additive conventions.

Results:

| Convention | Required gain | vs 135.9 |
|---|---|---|
| Plan's own stated convention: continuous 0.45 dB/km, 2 connectors, reserves 5 → `157.5 − 1.4 − 5` | **151.1 dB** | −15.2 (MISMATCH) |
| Discrete splices (174), 0.40 fiber+aging, 2 conn, reserves 5 → `140 − 17.4 − 1.4 − 5` | **116.2 dB** | +19.7 (MISMATCH) |
| 0.40, no splice term, 2 conn, equip-aging only → `140 − 1.4 − 3` | 135.6 dB | −0.3 (A0's near-candidate) |
| 0.40, no splice term, 0 conn, aging+ISI → `140 − 3 − 1` | 136.0 dB | −0.1 |
| **Exact hit 1:** 0.40, no splice term, **3** connectors, ISI+safety only (drops BOTH aging terms) → `140 − 2.1 − 2` | 135.9 dB | exact — but contradicts the problem's own 2-connector statement and the 0.45 coefficient used everywhere else in the same problem |
| **Exact hits 2–4:** 0.45 with splice loss subtracted AGAIN (discrete 174/175 or rate×350), i.e. **double-counted splices**, with 3 or 6 connectors | 135.9 dB | exact — arithmetically, but double-counting splices is not a plausible engineering convention |

Additional observation: `135.9 / 0.45 = 302.0 km` exactly — the stated figure is consistent with
a 302 km effective length at the problem's own coefficient, which does not correspond to any
stated length in the exercise. This suggests the slide number was produced by an undocumented
intermediate (possibly a typo or a different slide version).

**VERDICT: UNRECONCILABLE** under every plausible convention from the stated inputs. The only
exact reproductions require double-counting splices or silently changing the connector count /
dropping stated reserves. This CONFIRMS and extends A0's pre-check (A0 found ≈135.5–135.6
near-misses; the near-misses are reproduced above, and the exact decompositions are documented
here as implausible). Status recorded in the fixture as `UNRECONCILABLE` with the full candidate
list; the tool must report the course-stated 135.9 dB as a *course claim*, flagged, never as a
derived result. **Severity: HIGH (provenance) — needs A0 ruling** (see §9).

### 4b. Amplifier shortfall check (plan §8 P4, §12.4)

Proposed set: `2×30 + 3×25 = 135 dB`.
- vs course-STATED requirement 135.9 dB: shortfall **0.9 dB** → **MATCH** with plan's claim;
  the tool must flag this and must NOT mark the set sufficient.
- vs plan's own stated convention (151.1 dB): shortfall 16.1 dB — still short.
- vs discrete-splice convention (116.2 dB): proposed 135 dB EXCEEDS the requirement by 18.8 dB.

**FINDING (F-A5-2, MEDIUM):** the plan/task statement "must flag the shortfall under ANY
reconciled convention" is only satisfiable relative to the course-stated 135.9 dB. Under a
discrete-splice reconciliation the proposal would be sufficient, so the shortfall direction is
convention-dependent. Golden behavior (recommended): flag shortfall against the course-stated
135.9 dB with an explicit warning that 135.9 is unreconciled, and report candidate-convention
shortfalls separately. A0 to ratify.

---

## 5. T2.3-P5 — SMF + DCF compensation, 10 Gbps, Δλ = 0.2 nm, budget = 1/4 bit period

Inputs: D_SMF = +17, D_DCF = −80 ps/(nm·km); max broadening = T_b/4.

- **Bit period:** `T_b = 1000 ps / 10 Gbps = 100 ps` → **MATCH**.
- **Permitted broadening:** `100 / 4 = 25 ps` → **MATCH**.
- **SMF length (algebraic):** solve `|D_SMF| × L × Δλ / 2.35 = 25`:
  `L = 25 × 2.35 / (17 × 0.2) = 58.75 / 3.4 = 17.27941176470588 km`
  Plan states ≈ 17.3 km → **MATCH** (1-decimal rounding).
- **DCF length (zero residual, signed):** `L_DCF = −D_SMF × L_SMF / D_DCF = 17 × 17.27941176470588 / 80 = 3.671875 km`
  Plan states ≈ 3.7 km → **MATCH**. Signed residual check:
  `17 × 17.27941176470588 + (−80) × 3.671875 = 293.75 − 293.75 = 0.0 ps·nm/km` → **MATCH**
  (exact cancellation; this is the property anchor for "signed DCF reduces residual", plan §9.4).
- **Slide's rounded design (20 km SMF):** must stay visibly distinct from the algebraic result
  (plan §8 P5, CONTRACTS §5.7). Note for the report: at 20 km uncompensated SMF the broadening
  would be `17 × 20 × 0.2 / 2.35 = 28.94 ps > 25 ps`; with DCF = `17×20/80 = 4.25 km` it cancels
  again. The 20 km figure is a design rounding suggestion, not an algebraic solution.

---

## 6. Exam-B/V-P1 — 6 km PON, G.652 @1300 nm

Inputs (plan §8 Phase 4): α = 0.4 dB/km; PT = 0 dBm; sensitivity = −30 dBm; 7 connectors × 0.6;
6 splices × 0.2 (explicit count); 2 splitter outputs × 9 dB explicit insertion loss each (used
AS-IS; ideal split loss NEVER added on top — plan §4.4, CONTRACTS §5.2); system margin 2 dB;
FEC 2 dB, treatment AMBIGUOUS.

- Fiber: `6 × 0.4 = 2.4 dB` → **MATCH**.
- Connectors: `7 × 0.6 = 4.2 dB` → **MATCH**.
- Splices: `6 × 0.2 = 1.2 dB` → **MATCH**.
- Splitters: `2 × 9 = 18.0 dB` → **MATCH**.
- Physical total: `2.4 + 4.2 + 1.2 + 18.0 = 25.8 dB` → **MATCH**.
- Received power: `0 − 25.8 = −25.8 dBm` → **MATCH**.
- **Raw power budget vs raw margin (task requirement: record distinctly):**
  - available/raw power budget `= PT − sensitivity = 0 − (−30) = 30.0 dB` → **MATCH** with the
    plan's "raw power budget = 30 dB".
  - raw receiver margin `= received − sensitivity = −25.8 − (−30) = 4.2 dB`.
  The plan's "raw power budget = 30 dB" is the available budget, NOT the margin; the fixture
  stores both with distinct field names (CONTRACTS §5.2 keeps these separate).
- **FEC dual interpretation (ambiguous → `indeterminate` + warning, never silently picked):**
  - penalty: `30 − 25.8 − 2 (margin) − 2 (FEC penalty) = 0.2 dB` residual → **MATCH**.
  - coding gain: `30 − 25.8 − 2 (margin) + 2 (FEC gain) = 4.2 dB` residual → **MATCH**.
  Overall scenario status: `indeterminate` with warning `fec_treatment_ambiguous` (CONTRACTS §5.2).

---

## 7. Exam-B-P2 — 10 Gbps, Δλ = 0.1 nm, G.652B@1310 vs G.655@1550

Inputs (plan §8 Phase 4): PT = −3 dBm; sensitivity = −25 dBm; fiber aging 0.05 dB/km;
5 km reels, 0.1 dB/splice; **2 connectors × 0.7 ASSUMED** (exam silent — declared assumption,
`assumed: true` + warning required, plan §12.4); equipment aging 3, ISI 1, safety 1 dB.

Reach arithmetic convention (task-specified, matches plan's stated table):
`available = −3 − (−25) = 22 dB`; fixed `= 2×0.7 + (3+1+1) = 6.4 dB`;
`usable = 22 − 6.4 = 15.6 dB`; splice-equivalent `= 0.1/5 = 0.02 dB/km` (both fibers).

### G.652B @ 1310 nm (α = 0.4, D = 2, PMD 0.2 ps/√km)
- Total coefficient: `0.4 + 0.05 + 0.02 = 0.47 dB/km` → **MATCH**.
- Attenuation reach: `15.6 / 0.47 = 33.191489361702125 km` → plan ≈ 33.2 → **MATCH**.
- Dispersion reach: `440 / (10 × 0.1 × 2) = 220.0 km` → **MATCH** (exact).
- Limiting: `33.19 < 220` → **attenuation** → **MATCH**.
- PMD delay at attenuation reach: `0.2 × √33.191489 = 1.1522411095200888 ps` — informational;
  feasibility **`not_evaluated`** (no allowable-PMD threshold in the exam; CONTRACTS §5.5).

### G.655 @ 1550 nm (α = 0.3, D = 5, PMD 0.1 ps/√km)
- Total coefficient: `0.3 + 0.05 + 0.02 = 0.37 dB/km` → **MATCH**.
- Attenuation reach: `15.6 / 0.37 = 42.16216216216216 km` → plan ≈ 42.2 → **MATCH**.
- Dispersion reach: `440 / (10 × 0.1 × 5) = 88.0 km` → **MATCH** (exact).
- Limiting: **attenuation** → **MATCH**.
- PMD delay at attenuation reach: `0.1 × √42.162162 = 0.6493239727760108 ps` — informational,
  **`not_evaluated`** for feasibility.

### Connector-count sensitivity (plan §8 P2 requirement; property anchors)
Attenuation reach at connector counts 0 / 2 (assumed) / 4:

| Connectors | usable dB | G.652B reach km | G.655 reach km |
|---|---|---|---|
| 0 | 17.0 | 36.170212765957444 | 45.945945945945944 |
| 2 | 15.6 | 33.191489361702125 | 42.16216216216216 |
| 4 | 14.2 | 30.212765957446805 | 38.37837837837838 |

Monotonicity check: reach strictly decreases with connector count under both fibers — anchor for
the §9.4 property "increasing passive loss cannot increase reach". Under all three counts the
limiting impairment remains attenuation for both fibers (dispersion reaches 220/88 km are far
above) — anchor for "changing a non-limiting parameter must not change the limiting impairment".

---

## 8. Property-invariant anchors established by this derivation (for wave-2 property tests)

1. Higher α (0.47 vs 0.37 coefficient) → shorter attenuation reach (33.19 < 42.16 at identical
   power budget): "higher loss cannot increase power-limited reach".
2. Dispersion reach ∝ 1/(B × Δλ × |D|): raising bit rate 0.622→2.5 Gbps at fixed Δλ, D dropped
   reach 117.90 → 29.33 km (P2→P3); raising |D| 2→5 dropped it 220→88 km at 10 Gbps. Anchors
   for "increased dispersion/spectral width/bit rate cannot improve chromatic reach".
3. Signed cancellation: P5 residual = 0.0 exactly; per-segment abs would give
   `|293.75| + |−293.75| = 587.5` ≠ 0 — detects the forbidden abs-per-segment implementation.
4. Splice policy sensitivity at L = 50 km, 2 km reels: discrete 2.4 dB vs continuous 2.5 dB —
   anchors for "continuous course approximation vs discrete reel policy" (they are NOT equal at
   non-multiple-of-reel boundaries in general; here the 0.1 dB gap is the observable).
5. Connector sweep (0/2/4) monotone decrease + unchanged limiting impairment.

Wave-2 items NOT derivable from arithmetic alone (deferred, anchors defined above): splitter
cascade/branching graph edge cases, EDFA-vs-3R reset semantics, GNPy/Mininet-Optical unsupported
mapping rejection, unit round-trips (dBm↔mW, λ↔f), wavelength-range rejection, float boundary
cases. These belong to the pytest wave; this wave fixes the numeric anchors they must use.

---

## 9. Findings for A0 (severity order)

| ID | Severity | Finding | Action needed |
|---|---|---|---|
| F-A5-1 (4a) | **HIGH — blocks acceptance until ruled** | Course-stated "350 km gain = 135.9 dB" is UNRECONCILABLE under plausible conventions; plan's own stated convention gives 151.1 dB; exact hits require double-counted splices or changed connector counts. `135.9/0.45 = 302.0 km` exactly suggests an undocumented slide intermediate. | Rule: golden records 135.9 as a flagged course CLAIM (not a derived value) + candidate list; confirm shortfall (0.9 dB) is asserted only against the stated value. |
| F-A5-2 (4b) | MEDIUM | "Flag shortfall under ANY reconciled convention" is unsatisfiable: under discrete-splice reconciliation (116.2 dB) the proposed 135 dB EXCEEDS the requirement. | Ratify the recommended golden behavior (flag vs stated 135.9 with unreconciled warning). |
| F-A5-3 (2) | MEDIUM | P2's 2.4 dB splice loss reproduces ONLY under discrete/explicit policy; continuous `course_reel_rate` gives 2.5 dB and would break the 28.8/6.2 goldens. P4 by contrast uses the continuous 0.45 coefficient. The course is internally policy-inconsistent across problems. | Confirm per-scenario policy pinning (fixture already pins: P2 discrete, P4 continuous). |
| F-A5-4 (6) | LOW | "Raw power budget = 30 dB" is the available budget (PT−sens), not the raw margin (4.2 dB). Both now stored under distinct names. | None — recorded. |
| F-A5-5 (1b, 4) | LOW | Stated roundings are truncations in places: 0.977 (derived 0.9778), 63.5 (derived 63.556). Derived full precision stored; no tolerance widened. | None — recorded. |
| F-A5-6 (3) | INFO | The "<1 nm laser" alternative IS sufficient on recalculation (Δλ_max = 1.173 nm; at 1 nm reach = 58.67 km ≥ 50 km) — but the fixture records the recalculation so the tool never asserts it from slide text alone, per plan §8 P3. | None. |

No FAIL-level formula/unit errors were found in the plan's arithmetic; every stated value that
is arithmetically checkable MATCHED except the two documented source discrepancies (60/50 km —
already planned for; 135.9 dB — escalated above).

---

## 10. Commands executed for this derivation (evidence)

```text
$ sha256sum -c engineering/evidence/implementation/baseline-hashes.txt
  (all 20 protected artifacts OK, exit 0 — reference diamond, GNPy manifest/equipment,
   generated topology artifacts, qot contract, labctl all unchanged)

$ ./scripts/labctl topology validate topology/reference-diamond.yaml
  VALIDATE RESULT: PASS (0 errors), exit 0

$ python3 engineering/tests/fixtures/golden/derive_golden.py
  (recomputes every value in this document, compares against expected-values.json;
   exit 0 = fixture agrees with independent re-derivation)
```

Protected-artifact and regression verification at wave 1: **PASS**. Full regression suite
(topology-tests, QoT, orchestrator) remains a later-wave A5 campaign item; the baseline
hash register above is the protected-reference evidence for this wave.

---

# WAVE 2 — Fixture→engine wiring, golden pytest against the landed engine, regression (2026-12-21)

Wave 2 appends to (never rewrites) the wave-1 derivation above. All wave-1 values,
tolerances and findings §0–§10 remain authoritative and unchanged; no expected value
was altered and no tolerance was widened in wave 2.

## 11. Fixture → engine field mapping (decisions, A5 wave 2)

The landed engine (A2, TASK-LE-003) exposes frozen result dataclasses
(`engineering/optical_engineering/results.py`). The fixture's exercise-level names
map onto engine fields as follows; every mapping decision is an A5 derivation from
CONTRACTS §5 (amendments A0-9/A0-10/A0-11) + plan §5, NOT from engine output:

| Fixture value (name) | Engine field | Mapping decision / source |
|---|---|---|
| `dispersion_reach_km` | `DispersionResult.Lmax_dispersion_km` == `ReachResult.constraints[chromatic_dispersion].value_km` | plan §5.4 course form 440/(B·Δλ·\|D\|); CONTRACTS §5.4 |
| `max_bit_rate_gbps` | `DispersionResult.max_bit_rate_gbps` | A0-3 inverse form 440/(L·Δλ·\|D\|) |
| `attenuation_reach_km` | `ReachResult.constraints[attenuation].value_km` | A0-6: (available_db − fixed_db)/per_km_db |
| `total_allocated_db` | `PowerBudgetResult.total_allocated_db` | A0-9: physical + fiber aging + equip + ISI + safety |
| `excess_margin_db` | `PowerBudgetResult.residual_margin_db` | CONTRACTS §5.2 residual form |
| `fiber_loss_db` (bundled 20.0, P2) | `fiber_loss_db` + `fiber_aging_db` (SUM) | **A0-9 split**: engine never carries the bundled figure as one field; golden asserts decomposition (17.5 + 2.5) AND sum (20.0) |
| `available_budget_db` (22.0 exam-b, 35.0 P4) | `PowerBudgetResult.available_power_budget_db` | **A0-10**: PT − sensitivity; distinct from raw margin |
| `raw_power_budget_available_db` (PON 30.0) | `available_power_budget_db` | A0-10 (plan's "raw power budget" = PT−sens, F-A5-4) |
| `raw_receiver_margin_db` (PON 4.2) | `raw_margin_db` | received − sensitivity; never conflated with the row above |
| `usable_for_fiber_db` (15.6 / 28.6) | `ReachResult.attenuation_detail.available_db − fixed_db` | A0-6 intermediate: `available_db` is the reserve-deducted form (17.0 / 30.0); fixture `usable_for_fiber_db` = available_db − fixed_db (15.6 / 28.6). Both forms asserted separately |
| `splice_equivalent_attenuation_db_per_km` | `models.attenuation.splice_rate_db_per_km(loss, reel)` | pure core; 0.1/2 = 0.05 (P4), 0.1/5 = 0.02 (exam-b) |
| `total_attenuation_coefficient_db_per_km` | `ReachResult.attenuation_detail.per_km_db` | α + aging + splice-rate |
| `pmd_delay_ps` / `pmd_feasibility` | `PMDResult.pmd_delay_ps` / `.feasibility` | no declared threshold anywhere → not_evaluated (plan §12.4) |
| `half_route_gain_requirement_db_course_claim` (135.9) | `RepeaterPlan.course_required_gain_db` | A0-7 dual reporting; fixture tolerance null by design (course CLAIM echo, exact float equality — F-A5-1 UNRECONCILABLE) |
| `shortfall_vs_course_claim_db` (0.9) | `RepeaterPlan.shortfall_db` | max(0, 135.9 − 135.0); asserted ONLY vs the stated claim |
| `gain_candidate_continuous_db` / `gain_candidate_discrete_db` | fixture-only arithmetic records (151.1 / 116.2) | §4a/§4b derivations; engine reports candidates as course material, never as engine requirements |

Naming nuance (recorded for A0/A3): the exam-b-10g-g655-1550.yaml DESCRIPTION prose
says "available_power_budget_db 17.0", but per A0-10 that field name is frozen to
PT − sensitivity = 22.0; 17.0 is the A0-6 reach form (reported by the engine as
`attenuation_detail.available_db`). Engine behavior is correct and golden-asserted
(both values pinned separately); the prose label is inconsistent — see F-A5-7.

Scenario-file mapping (A0-1 granularity): 11 fixture keys ↔ 12 landed YAMLs.
`t23-p4-exam-v-p2` covers BOTH `course/t23-p4-g655-700km.yaml` and
`exams/exam-v-g655-700km.yaml` (mirror); `exam-b-v-p1-pon-6km` covers BOTH
`exams/exam-b-pon-6km.yaml` and `exams/exam-v-pon-6km.yaml` (mirror);
`t23-p1b-60km-variant` has NO file (A0-1: the 60 km statement length is exercised
as an in-memory edge-length variant of `t23-p1b-50km.yaml`, YAML never edited).
The mapping is asserted complete by `test_fixture_scenario_inventory_is_complete`.

## 12. Wave-2 golden pytest suite (commands and outcomes, 2026-12-21)

Suite location: `engineering/tests/golden/` (A5-owned):

| File | Coverage |
|---|---|
| `golden_support.py` | fixture loader + tolerance-verbatim assertion helper (never widened); scenario/cache helpers; in-memory variant helpers (edge length, connectors, splice policy — YAMLs never edited) |
| `test_golden_t23.py` | all five T2.3 worked examples: P1a (both windows), P1b (50 km + 60 km variant, discrepancy preserved), P2 (A0-9 decomposition, discrete-vs-continuous policy discrimination, 28.8/6.2), P3 (29.333 infeasible + Δλ recalculation), P4/Exam-V-P2 (both mirrors: 63.556/352, −286.4 unamplified infeasible, 135.9 flagged claim + 0.9 shortfall never sufficient, A0-11 profile separation), P5 (signed cancellation, 17.279/3.672, slide-20 km contrast) |
| `test_golden_exams.py` | Exam B/V P1 PON (both mirrors: 25.8 chain, A0-10 dual fields, ambiguous-FEC dual interpretation 4.2/0.2, indeterminate); Exam B P2 both arms (A0-11 profile resolution, 33.191/42.162 + 220/88, connector sweep 0/2/4 monotone, null-length A0-5, informational PMD delay at reach) |
| `test_golden_semantics.py` | EDFA-vs-3R semantics (3R resets ONLY profile-declared impairments; never a gain element), A0-6 degenerate reach boundaries (per_km ≤ 0, available−fixed ≤ 0 → infeasible reasons, never silent infinity), dimensional boundaries (bool/NaN/zero/negative → frozen UnitError prefixes), unit conversion round trips (dBm↔mW, nm↔Hz, Gbps↔bps, km↔m, load-time bit-rate conversion), unreachable designs never feasible |
| `test_golden_property_anchors.py` | §8 anchors: higher loss cannot increase power-limited reach (0.47→33.19 < 0.37→42.16); bit-rate increase cannot improve chromatic reach (117.90→29.33); dispersion increase cannot improve chromatic reach (220→88); spectral-width increase cannot improve chromatic reach (352→176); signed DCF cancels where per-segment abs would give 587.5 |
| `test_golden_wavelength_resolution.py` | exact-point resolution for all 12 landed scenarios (no interpolation anywhere in the landed set); out-of-coverage request REJECTED (WavelengthRangeError, probe built from the real landed YAML with only the wavelength changed, written to tmp_path); interpolation only when declared AND bracketed; in-coverage-unsupported resolves 'absent' (never silent carry-over); single-point profile exact/absent/out-of-coverage anchors |

Commands (exact, 2026-12-21):

```text
$ python3 -m pytest engineering/tests/golden -q
  67 passed in 0.58s   (exit 0)

$ python3 -m pytest engineering/tests -q          # catalog + unit + golden
  238 passed in 1.43s   (exit 0; 171 pre-existing + 67 new golden)

$ python3 -m pytest topology-tests -q
  43 passed in 0.32s   (exit 0)

$ python3 -m pytest orchestrator/tests -q
  44 passed, 8 errors  — the 8 errors are test_integration.py requiring a LIVE
  adapter (http://127.0.0.1:8090, './scripts/labctl up' + adapter up): BLOCKED
  by environment, pre-existing, unrelated to wave 2. Unit tests all pass.

$ python3 -m pytest qot/tests -q
  BLOCKED: collection fails — 'gnpy' not installed in this environment.
  Pre-existing; QoT/GNPy mapping is out of v1 scope anyway (plan §12).

$ python3 engineering/tests/fixtures/golden/derive_golden.py
  exit 0 — "RESULT: PASS — fixture agrees with independent re-derivation"

$ sha256sum -c engineering/evidence/implementation/baseline-hashes.txt
  20/20 OK (exit 0) — all protected reference artifacts unchanged

$ ./scripts/labctl topology validate topology/reference-diamond.yaml
  VALIDATE RESULT: PASS (0 errors), exit 0
```

Note on multi-tree collection: running `pytest engineering/tests topology-tests
orchestrator/tests` in ONE invocation fails collection with a pre-existing
`conftest` module-name collision (topology-tests does `from conftest import
REPO_ROOT`; prepend-import mode lets `engineering/tests/unit/conftest.py`
shadow it). Each suite passes standalone (the house invocation style); the
collision predates wave 2 and is recorded as an observation for the harness
owner, not an A5 finding against the engine.

## 13. Wave-2 re-verification outcome and new findings

Every wave-1 fixture value was independently re-derived by hand from plan §5/§8
+ CONTRACTS §5 BEFORE the suite was run, then asserted against A2's real landed
engine at fixture tolerances (rel 1e-9 pure arithmetic; exact equality for
bool/str/enum and for null-tolerance echoes such as the 135.9 dB claim).
Result: **all fixture values MATCH the engine**; no FAIL-level formula/unit/
provenance discrepancy found.

| ID | Severity | Finding | Owner | Action |
|---|---|---|---|---|
| F-A5-7 (§11) | LOW | exam-b-10g-g655-1550.yaml DESCRIPTION prose labels the A0-6 reach budget (17.0 dB = PT−sens−reserves) "available_power_budget_db"; per A0-10 that field name is frozen to PT−sens (22.0). Engine behavior correct (both values golden-asserted separately); prose-only inconsistency, no computational impact. | A1/A3 (scenario description), A0 ruling | Relabel prose to "attenuation reach budget (A0-6 available_db) 17.0" in a future wave; do NOT change the engine |
| obs-1 (§12) | INFO | Pre-existing multi-tree pytest `conftest` collision; suites pass standalone. | harness owner | Split-suite invocation is the documented mode |
| obs-2 (§12) | INFO | qot/tests BLOCKED (no gnpy module offline); orchestrator integration BLOCKED (no live adapter). Both pre-existing environment limits, not code defects. | A0/A6 | QoT campaign remains a later-wave item per plan |

Wave-2 acceptance gate G4 status: **PASS** (67/67 golden tests; 238/238
engineering suite; protected hashes 20/20; derive_golden exit 0; labctl validate
PASS). Wave-1 findings F-A5-1..F-A5-6 stand unchanged (F-A5-1 HIGH remains
open pending A0 ruling on the 135.9 dB claim; the golden suite records the
claim as UNRECONCILABLE and never marks the proposed amplifier set sufficient).
