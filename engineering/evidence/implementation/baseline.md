# Phase 0 baseline — SDON lab + optical link-engineering plan

- **Task:** TASK-LE-000-baseline (gate G0)
- **Captured:** 2026-12-21T14:11:52Z (UTC)
- **Repository:** /workspaces/sdon_lab
- **HEAD:** `416e0a4e316a7ad323a135a24d51f506f57196a0` (branch state at capture; prior HEAD `b6c5bc3` differed only by an `opencode.json` harness-config commit — no lab-code change)
- **Working tree at capture:** clean (`git status --porcelain` empty before this evidence was created)
- **Python:** 3.12.3 · **OS:** Ubuntu (codespaces, kernel 6.8.0-1073-azure x86_64)
- **Docker:** available (`docker info` OK) — but NO analytical test may require it
- **GNPy on host:** NOT installed (`import gnpy` fails — by design it runs only inside the pinned `sdon-lab/gnpy:local` image)
- **PyYAML:** 6.0.1 available · **jsonschema:** NOT installed (loader must not require it)
- **pytest:** 7.4.4

## 1. Baseline check results (all commands run from repo root)

| # | Command | Result | Exit | Notes |
|---|---------|--------|------|-------|
| 1 | `./scripts/labctl topology validate topology/reference-diamond.yaml` | **PASS** | 0 | schema_version 1, topology_id diamond-v1, sha256 `f639873f…`, 0 errors |
| 2 | `python3 -m pytest topology-tests/ -q` | **PASS** | 0 | 43 passed in 0.74s (incl. regeneration drift + source-identity guards) |
| 3 | `./observability/tests.sh` | **PASS** | 0 | PHASE9 TESTS: PASS (offline, synthetic data) |
| 4 | `./experiments/tests.sh` | **PASS** | 0 | TESTS: PASS (offline) |
| 5 | `python3 -m pytest orchestrator/tests -q` | **PARTIAL** | 0* | 44 passed; 8 errors in `test_integration.py` — all `[Errno 111] Connection refused` (require a running QoT worker / lab stack) → **BLOCKED**, not a failure of unit logic |
| 6 | `python3 -m pytest qot/tests -q` | **BLOCKED** | n/a | conftest imports `qot.worker` → `from gnpy.core import elements` → `ModuleNotFoundError: No module named 'gnpy'`. Host has no GNPy by design; suite runs inside the pinned Docker image. |
| 7 | Regeneration determinism | **PASS** | 0 | covered by `topology-tests/test_regeneration.py` + `test_phase4_runtime.py` drift guards (run in #2) |

\* pytest exits 0 despite setup errors only because of the `timeout` wrapper reporting; the suite itself reports 8 setup ERRORs. Recorded honestly as PARTIAL/BLOCKED-integration.

**No test was edited, skipped or weakened to produce these results.**

## 2. Protected files — no-touch register

Any change to a file below requires an ADR + A0 approval + before/after evidence. The
optical-engineering work (§3) must NOT modify any of them.

| Path | Why protected |
|---|---|
| `topology/SCHEMA.md` | canonical SDON topology schema v1 contract |
| `topology/reference-diamond.yaml` | reference fixture; must stay byte-identical (`f639873f…`) |
| `topology/provenance-baseline.json`, `topology/validate_gnpy_load.py` | pinned-baseline citations |
| `topology/converters/canonical.py` | pinned SSMF/EDFA/C-band compatibility checks — must not be weakened |
| `topology/converters/to_gnpy.py`, `to_mnoptical.py`, `to_onos.py`, `validate_onos_inventory.py`, `cli.py` | converter behaviour must stay stable |
| `topology/generated/**` | generated artifacts; drift is caught by tests |
| `models/gnpy/**` | pinned GNPy 3.0.1 model set + manifest (incl. spike files cited by provenance) |
| `qot/worker.py`, `qot/contract.py`, `qot/qot_result_schema.json` | QoT contract; must not carry textbook budget/APD logic |
| `emulation/diamond_runtime.py`, `adapters/onos/**` | emulation + ONOS behaviour |
| `orchestrator/**` | QoT-aware orchestration; not an engineering-calc owner |
| `observability/**` | event/manifest contracts; analytical results stay out of them |
| `.tasks/TASK-A*.md`, `evidence/**` (historical) | history preserved; never deleted/edited |
| `docs/decisions/ADR-001*`, `ADR-002*` | existing ADRs preserved (new ADRs appended, not edited) |
| `scripts/labctl` | **behaviour-preserving**: additive `linkcalc` group only (A3); existing subcommands identical |

Baseline hashes of all protected artifacts: see `baseline-hashes.txt` (same directory).

## 3. G0 confirmation

- Existing behaviour + hashes recorded above. ✔
- Test results recorded as PASS / FAIL / BLOCKED with exact commands. ✔ (no FAIL observed; 2 BLOCKED suites with exact reasons)
- Protected-file no-touch register established. ✔
- **A0 confirms: no proposed TASK-LE task requires changing existing topology-v1 semantics.** The engineering subsystem is a separate domain (`engineering/`); simulators are reached only through additive capability adapters. ✔

## 4. Environment limitations carried forward

1. Host Python lacks `gnpy` → simulator integration tests must run inside the pinned image or be declared BLOCKED; analytical tests must never import it.
2. Host Python lacks `jsonschema` → profile/scenario validation must be stdlib+PyYAML only (no new dependency without ADR).
3. No lab stack running → orchestrator integration + QoT suites stay BLOCKED for this workstream; they are regression-only and unaffected by additive `engineering/` code.

---

## Addendum A0-1 — independent re-verification of this baseline (2026-12-21T14:20Z)

The original capture above was made by an earlier A0 session that ended before handoff. The
current A0 session re-ran every claimed check from a clean tree at the same HEAD
(`416e0a4…`, branch `task-le-optical-link-engineering`) and confirms all results. Original
text preserved verbatim above; this addendum records the verification evidence.

| # | Command (re-run 2026-12-21 ~14:14–14:20Z) | Verified result | Exit | Log |
|---|---|---|---|---|
| 1 | `./scripts/labctl topology validate topology/reference-diamond.yaml` | PASS, 0 errors (9 rule classes checked) | 0 | `logs-baseline/01-topology-validate.txt` |
| 2 | `python3 -m pytest topology-tests/ -q` | 43 passed (incl. `test_regeneration.py` drift guards) | 0 | `logs-baseline/02-topology-tests.txt` |
| 3 | SHA-256 recompute of all 20 artifacts in `baseline-hashes.txt` | 20/20 `OK` — no drift | 0 | `logs-baseline/03-hash-verify.txt` |
| 4 | `./observability/tests.sh` | PHASE9 TESTS: PASS | 0 | `logs-baseline/04-observability-tests.txt` |
| 5 | `./experiments/tests.sh` | TESTS: PASS | 0 | `logs-baseline/05-experiments-tests.txt` |
| 6 | `python3 -m pytest orchestrator/tests -q` | 44 passed, 8 setup ERRORs in `test_integration.py` (`[Errno 111] Connection refused` — adapter/stack not up) → unit logic PASS, integration BLOCKED | 1 | `logs-baseline/06-orchestrator-qot.txt` |
| 7 | `python3 -m pytest qot/tests -q` | BLOCKED at conftest import: `ModuleNotFoundError: No module named 'gnpy'` (host has no GNPy by design; suite runs in pinned `sdon-lab/gnpy:local`) | 4 | `logs-baseline/06-orchestrator-qot.txt` |

Corrections/clarifications to the original capture (addendum-style, originals stand):

1. Original footnote: pytest "exits 0 despite setup errors only because of the `timeout`
   wrapper". Re-run shows plain `pytest orchestrator/tests -q` exits **1** with the 8 setup
   errors. Classification unchanged (PARTIAL: 44 unit tests pass; integration BLOCKED on the
   missing live stack).
2. Stack-dependent suites not covered by the original table — recorded here as **BLOCKED**
   with exact reasons (compose stack down; bringing it up is out of scope for the offline
   engineering subsystem and was not attempted):
   - `adapters/onos/phase5_suite.sh` (`labctl adapter test`): precondition = full stack +
     OARs + adapter up.
   - `orchestrator/tests/phase7_suite.sh` (`labctl orchestrate test`): precondition = stack +
     adapter + QoT worker healthy.
   - emulation smoke / `labctl up|validate|status`: stack lifecycle, not test suites.
   - `labctl doctor`: NOT run — host qualification (preflight-ubuntu.sh, may apt-install);
     completed in the prior plan (`evidence/environment/`); irrelevant to the offline
     engineering subsystem.
3. Environment confirmations added by re-verification: no `pip`/`python3 -m pip` on host
   (so no new PyPI dependency is installable — engineering validation must be stdlib +
   PyYAML); Docker 29.10.2 + compose 2.40.3 available; images `sdon-lab/gnpy:local`
   (`0fd483473bbd`) and `sdon-lab/optical-emulator:local` (`98a09763fdf1`) present;
   0 containers running.

**G0 status after re-verification: PASS.** Existing behavior and hashes recorded and
confirmed; PASS/FAIL/BLOCKED recorded with commands; no-touch register stands; A0 confirms
again that no TASK-LE task requires changing existing topology-v1 semantics.
