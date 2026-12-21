# Task brief: TASK-LE-003 — Phase 3: analytical calculation core (gate G3)

**Task ID:** TASK-LE-003-calculation-core
**Owner agent:** A2 (analytical-engine subagent). Independent verification: A5.
**Dependencies:** TASK-LE-001 (contracts), TASK-LE-002 (catalog/loader API available)
**Status:** PENDING

## Writable paths (exclusive)
- `engineering/optical_engineering/{units,results,budget,reach,compensation,repeaters}.py`
- `engineering/optical_engineering/models/` (__init__, attenuation, chromatic_dispersion, pmd, interfaces)
- `engineering/tests/unit/`

## Requirements
CONTRACTS.md §4 (units), §9 (result dataclasses), §10 (formulas/conventions); plan §5.1–§5.8.
Key rules: signed dispersion accumulation; course 440 formula only when policy declares it;
σ=|D|·Δλ/2.35; PMD RSS only when declared, not_evaluated without threshold;
splitter explicit loss replaces ideal; splice policies explicit_count/course_reel_rate/discrete_reel_count;
FEC coding_gain/penalty signed adjustment, missing treatment impossible post-validation;
reserves kept distinct (fiber aging / equipment aging / ISI / safety / FEC);
feasibility feasible|infeasible|indeterminate; full-precision internals, round only in presentation;
NO fiber-family branches; NO gnpy/mininet/docker imports anywhere in these files.

## Tests (plan §9.2)
dBm↔mW round trips; nm↔Hz; linear loss scaling; signed DCF cancellation; course broadening;
PMD √L; reach picks min EVALUATED constraint; unknown → not_evaluated; threshold boundaries;
repeater gain arithmetic; FEC gain vs penalty distinct outputs; NaN/inf/bool rejection.
Run: `python3 -m pytest engineering/tests/unit -q`.

## Acceptance (G3)
Unit tests green without Docker/GNPy; golden formula tests within documented tolerances;
units unambiguous; ambiguous FEC/PMD/splice produce explicit assumptions/warnings.
