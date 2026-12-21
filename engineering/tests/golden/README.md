# engineering/tests/golden/ — placeholder (WAVE 1)

Golden pytest suites are added in a later wave, once the analytical API is
runnable (TASK-LE-004 wave 2+ / TASK-LE-007).

The independently derived expected values they will assert against already
exist and are reviewed separately:

- `../fixtures/golden/expected-values.json` — machine-readable goldens
  (keyed by scenario part id; every entry carries value, unit, tolerance,
  derivation reference, source note and plan-stated comparison status).
- `../fixtures/golden/DERIVATION.md` — full arithmetic per exercise part,
  tolerance justification, the 135.9 dB reconciliation evidence, and the
  severity-ordered findings for A0.
- `../fixtures/golden/derive_golden.py` — stdlib-only re-derivation +
  fixture self-check (`python3 ../fixtures/golden/derive_golden.py`, exit 0
  = PASS).

Rules carried forward (CONTRACTS §11): golden fixtures are A5-owned, derived
from plan §8 Phase 4 + plan §5 formulas only — never copied from
implementation output; no tolerance may be widened to make a run green;
any expected-value change requires source citation, rationale and A0 approval.
