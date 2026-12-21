# LE-005 Implementation Evidence — CLI & Reporting (Gate G5)

- **Task:** TASK-LE-005 (agent A3, cli-reporting) — additive `linkcalc` command
  group in `scripts/labctl` backed by `engineering/optical_engineering/cli.py`
  + `report.py`
- **Timestamp (UTC):** 2026-12-21T15:45Z
- **Branch:** `task-le-optical-link-engineering` (uncommitted; no
  commits/push/reset/clean per brief)
- **Environment:** Python 3.12.3, pytest 7.4.4, PyYAML 6.0.1. All tests
  offline (subprocess invocations of the real CLI + real `scripts/labctl`;
  no Docker, no stack, no network).

## 1. Test result (the only gate that matters)

Command (run from repo root `/workspaces/sdon_lab`):

```
python3 -m pytest engineering/tests/cli -v
```

- **42 passed, 0 failed, exit code 0** (`42 passed in 5.89s`).
- Backward compatibility: full engineering suite `python3 -m pytest
  engineering/tests -q` → **280 passed, exit 0** (no pre-existing test
  touched or broken).
- Dispatcher regressions (real `scripts/labctl`):
  - `labctl linkcalc validate engineering/scenarios/exams/exam-b-pon-6km.yaml`
    → exit 0, `VALIDATE RESULT: PASS`
  - `labctl topology validate topology/reference-diamond.yaml` → exit 0,
    `VALIDATE RESULT: PASS`
  - `labctl help` → exit 0, lists linkcalc entries.

### Test files and per-file counts

| File | Tests | Coverage |
|---|---|---|
| `tests/cli/test_cli_validate.py` | 10 | valid/invalid scenarios (dangling node, unknown profile, bad schema, wavelength out of coverage, missing file) all exit 2 with rule-class prefixes; validate never computes; JSON schema; `--output`; `--help` lists all 8 subcommands |
| `tests/cli/test_cli_budget.py` | 6 | PON goldens (physical 25.8, received −25.8, available 30.0, ambiguous FEC BOTH residuals 0.2/4.2 + `fec_treatment_ambiguous`, status indeterminate, exit 0); P2/P4 splice-policy conventions; assumed-connector warning; canonical+byte-deterministic JSON |
| `tests/cli/test_cli_reach.py` | 4 | P4 indeterminate (never collapsed), full precision 63.555555555555564 vs display 63.6, PMD `not_evaluated` names missing input, never 0/pass; both exam-10G arms attenuation-limited |
| `tests/cli/test_cli_repeaters.py` | 3 | P4 135.9 dB rendered FLAGGED declared claim (R-LE004-1), engine requirement + proposed 135 + shortfall 0.9 + divergence, NEVER sufficient; PON absence ≠ validated pass |
| `tests/cli/test_cli_compensate.py` | 3 | P5 algebraic 17.3 (full 17.27941176470588) vs slide's 20 km kept DISTINCT+labelled; JSON full precision; no declared mode → exit 2 |
| `tests/cli/test_cli_all.py` | 7 | `all` envelope {scenario_id, engine_version, generated_utc, results}, frozen section order, NOT-COMPUTED section with rule-prefixed error (scenario still exit 0), determinism, dispersion P1b golden (0.978 Gbps display / 0.9777777777777777 stored), PMD never passes without threshold, `--catalog` missing root → exit 2, `--output` JSON |
| `tests/cli/test_cli_labctl_additive.py` | 6 | linkcalc via real dispatcher; topology regression; all 12 pre-existing command cases still present; help lists old+new; unknown/missing subcommand fail |
| `tests/cli/test_cli_no_forbidden.py` | 3 | no forbidden imports in cli.py/report.py; import succeeds with gnpy/mnoptical/mininet/docker/onos blocked; no simulator label in analytical JSON |
| `tests/cli/conftest.py` | — | shared subprocess helpers (not collected) |

**Naming deviation (forced):** the brief names the files `cli_*.py`; pytest
only collects `test_*.py`, so the suite uses `test_cli_*.py` basenames
(unique across all engineering suites). This is the one naming deviation
from the brief; it is required for the suite to run at all.

## 2. Changed paths (exact) and sha256

New files (A3-owned, per the brief's writable-path list):

| Path | sha256 |
|---|---|
| `engineering/optical_engineering/cli.py` | `9ca12715002fbd95ee773e08e5fd8a06180b33735e010e91643aa8cdd8a334b6` |
| `engineering/optical_engineering/report.py` | `6f9462c94109e065eb4338d0f692b6e98b3e8300ed9cb89db847f481f81b54d3` |
| `engineering/tests/cli/conftest.py` | `80fba328b6935376e31a9ce99956cb0dbfc428071334252c5ae995ef34c21297` |
| `engineering/tests/cli/test_cli_validate.py` | `a8b9b20cf481dd6d50f625460ab0f81b402939b35c78fcae126725a2fee5a3fb` |
| `engineering/tests/cli/test_cli_budget.py` | `1233bf05b813fec32f20464ebb9a01152233b4614756ea73b06dcb80ec740325` |
| `engineering/tests/cli/test_cli_reach.py` | `34979fdd0b97eca0c2cdbb406a356a75de031788b4141d27fe1710f131cc972d` |
| `engineering/tests/cli/test_cli_repeaters.py` | `818022489996324b9ba36218b6383d4226d1c3241d2ce25ac1e09620e4579da0` |
| `engineering/tests/cli/test_cli_compensate.py` | `a0bafd266204a78896e81fdff277b46c1855e42c4cfd3122e8d1dcb51f4ae2ad` |
| `engineering/tests/cli/test_cli_all.py` | `fa804b1c7b1b21fdbef978b72b6cbcfcbd5663579d46494655a44d4709a91637` |
| `engineering/tests/cli/test_cli_labctl_additive.py` | `a602cb258976fdf4b3af27864a768caadeddc85addce9c20a75a79d6bcd31a90` |
| `engineering/tests/cli/test_cli_no_forbidden.py` | `3fdc7f5f4d3cf7577e14f89dd80f57e9ed6a442b8d66beb84879317561bc9cd4` |
| `engineering/evidence/implementation/LE-005-cli-reporting.md` | (this file) |

Modified file (hash-protected, purely additive):

| Path | sha256 after | diff |
|---|---|---|
| `scripts/labctl` | `0af55345e4a3d72a47ec89e27db865fb909b0a87d7c2ca3764f216005f5e6364` | **47 insertions, 0 deletions** (`git diff --stat scripts/labctl`); three sites only: `cmd_linkcalc()` after `cmd_topology()`, one `linkcalc) cmd_linkcalc "$@" ;;` case after `topology)`, usage-text block after the topology entries. File header comment untouched. |

NOT touched (verified): `__init__.py`, `errors.py`, all A1/A2 modules
(`results.py`, `budget.py`, `reach.py`, `repeaters.py`, `compensation.py`,
`models/`, `scenario.py`, `catalog.py`, `provenance.py`), `adapters/`
(nonexistent), other test dirs, fixtures, schemas/, profiles/, scenarios/.

### Exact additive labctl diff (the three hunks)

```diff
@@ -623,6 +623,25 @@ cmd_topology() {
   esac
 }
 
+# ------------------------------------------------------------- linkcalc ----
+# TASK-LE-005 (Phase 5 / G5): additive group — analytical optical link
+# engineering via engineering/optical_engineering/cli.py. No Docker, no
+# stack, no .env: stdlib + PyYAML only. Exit codes (CONTRACTS §8): 2 invalid
+# input (scenario/schema/route/unit/profile); 0 engineering outcomes
+# (feasible/infeasible/indeterminate — status is in the output); 1 unexpected
+# internal error.
+cmd_linkcalc() {
+  local sub="${1:-}"
+  [[ -n "$sub" ]] || die "usage: labctl linkcalc <validate|budget|dispersion|pmd|reach|compensate|repeaters|all> <scenario.yaml> [--format json|md] [--catalog <root>] [--output <path>]"
+  shift || true
+  case "$sub" in
+    validate|budget|dispersion|pmd|reach|compensate|repeaters|all)
+      exec python3 "$REPO_ROOT/engineering/optical_engineering/cli.py" "$sub" "$@" ;;
+    *)
+      die "unknown linkcalc subcommand: $sub (expected validate|budget|dispersion|pmd|reach|compensate|repeaters|all)" ;;
+  esac
+}
+
@@ -1056,6 +1075,33 @@ Usage: scripts/labctl <command> [--quick]
                    topology (validates first; refuses invalid sources)
+  linkcalc validate <scenario.yaml>
+                   validate an optical-engineering scenario (TASK-LE-005;
+                   schema/route/profile-reference checks ONLY — no
+                   computation; exit 2 on any invalid input)
+  linkcalc budget <scenario.yaml>
+                   power budget (ambiguous FEC -> BOTH interpretations)
+  linkcalc dispersion <scenario.yaml>
+                   chromatic dispersion + reach + inverse bit rate
+  linkcalc pmd <scenario.yaml>
+                   PMD delay + feasibility status (never pass without a
+                   stated threshold)
+  linkcalc reach <scenario.yaml>
+                   all constraints + limiting impairment
+  linkcalc compensate <scenario.yaml>
+                   SMF/DCF compensation solve (algebraic vs rounded design
+                   kept distinct)
+  linkcalc repeaters <scenario.yaml>
+                   gain-budget plan + shortfall (declared course claims
+                   flagged, never marked sufficient)
+  linkcalc all <scenario.yaml>
+                   every calculation above in one ordered report
+                   (one envelope)
+                   common options for linkcalc: [--format json|md]
+                   [--catalog <root>] [--output <path>]; exit codes:
+                   2 invalid input, 0 engineering outcomes (status in
+                   output), 1 unexpected internal error; no Docker/stack
+                   needed for analytical commands
@@ -1133,6 +1179,7 @@ main() {
     topology) cmd_topology "$@" ;;
+    linkcalc) cmd_linkcalc "$@" ;;
     emulation) cmd_emulation "$@" ;;
```

## 3. CLI surface implemented (frozen, plan §7.2)

`labctl linkcalc <validate|budget|dispersion|pmd|reach|compensate|repeaters|all>
<scenario.yaml> [--format json|md] [--catalog <root>] [--output <path>]`

- default format `md`; `json` is the house canonical serialisation
  (`sort_keys`, tight separators, ensure_ascii — CONTRACTS §5.9).
- Exit codes (CONTRACTS §8): **2** invalid input (scenario/schema/route/unit/
  profile errors, missing file, structurally invalid calculation request);
  **0** every engineering outcome (feasible/infeasible/indeterminate — the
  status is IN the output); **1** unexpected internal error (traceback, never
  a fake engineering verdict).
- `all` renders one ordered envelope
  `{scenario_id, engine_version, generated_utc, results:[...]}`; a section
  that does not apply (e.g. `compensate` without a declared mode) is a
  NOT-COMPUTED entry `{section, computed:false, error}` with the
  rule-class-prefixed message, and the command still exits 0 because the
  scenario itself is valid.

## 4. Report content guarantees (brief rule set)

Every Markdown report shows: input + resolved wavelength per edge with
resolution traces, profile ids + file sha256 + scenario sha256 (§5.9
envelope), engine_version, model formula_id@model_version per result, loss
breakdown (A0-9 split preserved), power margins (A0-10 dual fields),
impairment limits with named missing inputs, limiting factor, repeater
placement, assumptions/warnings verbatim, display-rounding label.

Ambiguity surfaces (mandatory per plan §12.4):

- Ambiguous FEC → BOTH interpretations (coding_gain 4.2 / penalty 0.2) +
  `fec_treatment_ambiguous` warning + indeterminate status; top-level
  residual is null and rendered "not evaluated", never a picked number.
- P4 135.9 dB → rendered as **FLAGGED declared course claim** (ruling
  R-LE004-1) with the scenario's provenance note echoed verbatim, alongside
  engine requirement (not evaluated — unsegmentable repeater), proposed sum
  135.0, claim-scoped shortfall 0.9 (R-LE004-2) and divergence; never
  marked sufficient.
- Splice policy echoed verbatim + policy-keyed course-convention note
  (discrete_reel_count → 24 splices; course_reel_rate → 0.05 dB/km;
  explicit_count → count × loss).
- P5 algebraic L_smf 17.3 km (full 17.27941176470588) and the slide's
  rounded design suggestion 20 km rendered as DISTINCT labelled values.
- Rounding is display-only (dB 2 dp, km 1 dp, ps 2 dp, dBm 2 dp, Gbps 3 dp)
  and labelled; headline numbers additionally show the stored full-precision
  value inline. Full precision is always in JSON.
- No simulator labels anywhere in analytical output (tested).

## 5. Assumptions & deviations

1. **Test naming** `test_cli_*.py` instead of the brief's `cli_*.py`
   (pytest collection requires `test_*.py`; `cli_*.py` would never run).
2. **CalculationError → exit 2**: a structurally invalid calculation request
   (e.g. `compensate` on a scenario without `compensation.mode`, or any
   missing required input) is treated as invalid INPUT for that scenario,
   not as an internal error. Rationale: CONTRACTS §8 ties exit 2 to the
   typed `OpticalEngineeringError` taxonomy, and `CalculationError` is a
   member; faking an engineering verdict for an unsolvable request would
   violate §8's "computation error ≠ engineering infeasibility" boundary in
   the other direction. Flagged for A0 ratification.
3. **P5 "20 km" extraction**: the slide's rounded design suggestion is
   course text in the scenario assumptions (CompensationResult has no such
   field; fixtures are A5-owned). report.py extracts it with an anchored
   regex (`rounded design suggestion <N> km`, marked `shortcut:`) and simply
   omits the line if the wording ever changes — never hardcoded, never
   invented.
4. **Simulator-capability section deferred**: A4's `adapters/` does not
   exist yet, so no capability report exists to render. report.py has no
   hook for it and never mixes simulator labels into analytical output;
   when A4 lands, the capability section belongs to the adapters layer, not
   here. Noted per the brief's "unsupported simulator capabilities" rule.
5. **Engine API name**: the landed repeater entry point is
   `calculate_repeater_plan` (CONTRACTS §7 wrote `plan_repeaters`); brief +
   A5 goldens confirm the landed name. No interface mismatch to report.
6. **`all` + CalculationError sections exit 0**: the scenario loaded and is
   valid; per-section NOT-COMPUTED is a rendering fact, not invalid input.
   Deterministic modulo the declared `generated_utc` field (tested).

## 6. Verified engine values anchoring the tests (empirical, pre-test)

- PON budget: status indeterminate; physical 25.8; received −25.8;
  available 30.0; raw margin 4.2; FEC interpretations 4.2/0.2; warning
  `fec_treatment_ambiguous`.
- P2 budget: feasible; allocated 28.8; residual 6.2; policy
  discrete_reel_count (24 splices).
- P4 reach: indeterminate; max 63.555555555555564 (attenuation), dispersion
  352.0, pmd not_evaluated (`pmd.allowable_delay_ps (no stated threshold)`).
- P4 repeaters: infeasible; evidence_class gain_budget_estimate; engine
  required None; course 135.9; proposed 135.0; shortfall ≈0.9; divergence
  None.
- P5 compensate: feasible; L_smf 17.27941176470588; L_dcf 3.671874999999999;
  zero residual both metrics.
- P1b dispersion: max_bit_rate 0.9777777777777777 Gbps; Lmax 315.412…;
  sigma 191.489…; D_total 150.0.
- Exam 10G arms: reach 33.191489361702125 (g652b-1310) / 42.16216216216216
  (g655-1550), both attenuation-limited, both carry
  `assumed_connector_count`.