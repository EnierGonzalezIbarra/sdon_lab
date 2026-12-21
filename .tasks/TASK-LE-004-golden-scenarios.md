# Task brief: TASK-LE-004 — Phase 4: golden course/exam scenarios (gate G4)

**Task ID:** TASK-LE-004-golden-scenarios
**Owner agents:** A5 creates expected values + scenario-level tests; A1 creates scenario data files
(disjoint paths: A5 = `engineering/tests/{golden,scenarios,fixtures/golden}/`; A1 = `engineering/scenarios/`).
**Dependencies:** TASK-LE-002 (profiles), TASK-LE-003 (API) for executable tests;
golden DERIVATION starts immediately from plan §Phase-4 inputs (no code dependency).
**Status:** WAVE 1 (independent golden derivation) COMPLETE 2026-12-21 —
`engineering/tests/fixtures/golden/{DERIVATION.md,expected-values.json,derive_golden.py}` (fixture self-check PASS exit 0).
All plan-stated values MATCH except T2.3-P4 "350 km gain = 135.9 dB" → UNRECONCILABLE (A0 ruling R-LE004-1 below).
WAVE 2 (pytest authoring against live API) PENDING — after LE-003.

## A0 rulings (2026-12-21, on A5 wave-1 findings)
- **R-LE004-1 (F-A5-1, HIGH):** RATIFIED. 135.9 dB is recorded as a flagged course claim with A5's candidate list; never a derived result. The 0.9 dB shortfall is asserted ONLY against that stated claim (plan §12.4 requires exactly this flag). Engine computes required gain from the declared policy; the scenario note + report warning carry the claim-vs-computation gap.
- **R-LE004-2 (F-A5-2):** CONFIRMED as stated in R-LE004-1: shortfall flag is claim-scoped. Reports must state the convention dependency (under discrete-splice reconciliation the proposed 135 dB would EXCEED requirement; the flag does not assert physical insufficiency under all conventions).
- **R-LE004-3 (F-A5-3):** CONFIRMED — engine honors the per-scenario pinned splice policy (P2 = discrete_reel_count, P4 = course_reel_rate) and NEVER switches silently (CONTRACTS §10; plan §5.3). Fixture pins per scenario.
- F-A5-4/5/6: recorded as INFO; no action (available-budget vs margin distinction already frozen in CONTRACTS §9 `available_power_budget_db`).

## Required scenarios (plan Phase 4) — one machine-readable file per exercise part
- T2.3 P1: 60km G.652 155Mbps (1300nm reach ≈315km, 1550nm ≈47km; 50km@1300 → 0.977 Gbps;
  60km@1300 → 0.815 Gbps; PRESERVE 60-vs-50km discrepancy in scenario notes)
- T2.3 P2: 50km G.653 STM-4 (24 splices discrete; fiber 20.0dB incl aging; allocated 28.8; margin 6.2; dispersion reach ≈117.9km)
- T2.3 P3: 2.5Gbps raise (≈29.3km; 50km infeasible on dispersion; alternatives: 3R or <1nm laser — do not claim sufficiency)
- T2.3 P4 / Exam V P2: 700km G.655 (eq splice 0.05 dB/km; total 0.45; att reach ≈63.5km; dispersion 352km; limiting=attenuation; 350km gain 135.9dB; FLAG 135 vs 135.9 = 0.9dB shortfall)
- T2.3 P5: SMF+DCF (100ps bit; 25ps budget; SMF ≈17.3km vs slide 20km; DCF ≈3.7km)
- Exam B/V P1: 6km PON (physical 25.8dB; rx -25.8dBm; raw 30dB; FEC penalty → 0.2dB; FEC gain → 4.2dB; BOTH scenarios; ambiguity flagged)
- Exam B P2: 10G G.652B vs G.655 (connector count 2 ASSUMED + noted; sensitivity 0/4 via A5 property sweep; PMD reported not pass/fail)

## Acceptance (G4)
Fixtures + golden tests + human-readable reports + source/assumption notes; A5 recomputes
expected values INDEPENDENTLY (from plan inputs + formulas, never from implementation output);
source discrepancies preserved and flagged, never silently corrected.
