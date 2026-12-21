# LE-006 — Simulator Capability Adapters: Evidence

**Task:** TASK-LE-006 (Agent A4, simulation-adapter specialist) · **Gate:** G6
**Date:** 2026-12-21 · **Suite:** `python3 -m pytest engineering/tests/integration/adapters -v` → **45 passed, exit 0** (full suite: **325 passed**, no regressions)

## 1. What this evidence is (and is not)

SIMULATOR **capability** evidence only: machine-readable answers to "can the
pinned GNPy 3.0.1 / Mininet-Optical 7ba048f target represent this delivered
scenario, with which fidelity?". It is a separate evidence class from
analytical engine results (plan §12.5): no report here contains analytical
result fields, no report claims a simulation was executed, and analytical
results never carry simulator labels. Machine artifact:
`engineering/evidence/implementation/simulator-capability-matrix.json`
(26 reports = 12 scenarios × referenced fiber profiles × 2 adapters;
deterministic, timestamp-free, frozen CONTRACTS §9 shape).

## 2. Capability matrix (four-level taxonomy, per A4 brief)

Frozen §9 verdict vocabulary mapping: `supported` → supported;
`approximate` → supported_with_limitations; `unsupported` → analytical_only
or unsupported (distinguished below by whether the analytical engine covers
the dimension).

| Dimension | GNPy 3.0.1 (pinned set) | Mininet-Optical 7ba048f | Basis (data-driven, from pinned files) |
|---|---|---|---|
| Model availability | `analytical_only` | `unsupported` | Only run path is the reference-diamond artifact; no scenario→simulator mapping is delivered for either target. `require_mapping` denies all 26 reports (`CapabilityDenied`). |
| Wavelength/frequency range | `supported_with_limitations` for C-band (191.325–196.100 THz windows, exact SI λ→f); `unsupported` for O-band (1260–1360 nm) | `unsupported` for everything except the C-band reference-diamond artifact scope (1530–1565 nm) | eqpt_config Transceiver windows `[191.325,196.100]` & `[191.350,195.100]` THz; artifact scope from delivered graph |
| Fiber parameters | `supported_with_limitations`: numeric dispersion match within 2 % rel. tol. is at best `approximate` (no provenance link); attenuation has **no** pinned field (`unsupported`); SSMF/NZDF/LOF never substituted for exam fibers on name similarity | `unsupported`: upstream-fixed SMF span model (D = 16.7 ps/(nm·km), hardcoded, not tunable per span); exact-or-unsupported only; delivered artifact carries no attenuation parameter | eqpt_config Fiber entries (dispersion/effective_area/pmd_coef only); to_mnoptical.py docstring + phase3 probe evidence |
| Equipment (transmitters/ROADM) | `supported_with_limitations`: coherent transceiver modes exist (QPSK/QAM16, OSNR-based) but are not calibrated to course components | `unsupported`: terminal `operation_power` (launch W) only | eqpt_config Transceiver section; emulator Transceiver API facts |
| Amplifier semantics | `supported_with_limitations` where declared gains fall inside pinned Edfa ranges (25–35 / 15–26 / 8–16 dB): approximate only — course EDFA is explicitly NOT vendor-calibrated, no NF/output power declared | `supported_with_limitations`: `OpticalLink` span amplifiers accept target_gain (probe-verified); fixed-gain semantics, unverified outside reference topology | eqpt_config Edfa section; to_mnoptical.py probe-verified API |
| Transceiver/receiver model | `unsupported` as a receiver model: coherent OSNR-based QoT only; **no APD/direct-detection receiver exists in the pinned set** — a coherent QoT figure is never described as an APD receiver simulation | `unsupported`: no sensitivity/BER/QoT model at all; emulator has no QoT engine | eqpt_config Transceiver modes (key scan for sensitivity fields: none); emulator API facts |
| Splitters/branching | `unsupported`: no Splitter section in eqpt_config; PON budgets stay analytical-only | `unsupported`: no splitter primitive in the delivered artifact; "Mininet-Optical does not validate the splitter budget" (plan §6.3) | eqpt_config sections; artifact link/node key probe |
| PMD | `supported_with_limitations`→`unsupported` in practice: profiles declare ps/√km; pinned set carries one fixed SI `pmd_coef` (1.265e-15) for every variety; no validated unit path → `dropped`, never coerced | `unsupported`: fixed upstream model, no PMD parameter | eqpt_config Fiber pmd_coef; profile resolver fields |
| 3R regeneration | `unsupported` as simulation: idealized `regenerator-3r-idealized` component is an analytical planning abstraction (plan §6.4); no Regenerator section in pinned set — `dropped`, never claimed | `unsupported`: emulator not assumed bit-accurate (plan §11) | eqpt_config sections; component profile |

**Headline ruling (frozen, verbatim):** G.652B@1310 nm (O-band) → GNPy
`unsupported`, reason `"no proven O-band model path in the pinned GNPy 3.0.1
set"`. The 1310 nm scenarios (exam-b-10g-g652b-1310, exam-b-pon-6km,
exam-v-pon-6km, t23-p1a-1300nm, t23-p1b-50km) are `analytical_only`.
No O-band wavelength is ever mapped to a C-band EDFA or transceiver; all
5 O-band reports carry `band_supported: false` and the verbatim reason.

## 3. Per-scenario verdicts (machine artifact `reports[]`)

All 26 reports: `verdict: unsupported`, `suitability: neither` — no delivered
scenario has a demonstrated simulator mapping. Distribution:

| Scenario | Profile(s) | GNPy verdict / band | mnoptical verdict / band |
|---|---|---|---|
| exam-b-10g-g652b-1310 | course-g652b-1310 | unsupported / false (O-band ruling) | unsupported / false |
| exam-b-10g-g655-1550 | course-g655-1550-exam-b | unsupported / true | unsupported / true |
| exam-b-pon-6km | course-g652 | unsupported / false (splitter) | unsupported / false (splitter) |
| exam-v-g655-700km | course-g655-1550 | unsupported / true | unsupported / true |
| exam-v-pon-6km | course-g652 | unsupported / false (splitter) | unsupported / false (splitter) |
| t23-p1a-1300nm | course-g652 | unsupported / false | unsupported / false |
| t23-p1a-1550nm | course-g652 | unsupported / true | unsupported / true |
| t23-p1b-50km | course-g652 | unsupported / false | unsupported / false |
| t23-p2-g653-50km | course-g653-1550 | unsupported / true | unsupported / true |
| t23-p3-g653-2p5g | course-g653-1550 | unsupported / true | unsupported / true |
| t23-p4-g655-700km | course-g655-1550 | unsupported / true | unsupported / true |
| t23-p5-smf-dcf | course-smf-1550 + course-dcf-1550 | unsupported / true (×2) | unsupported / true (×2) |

Material mismatches driving denials (identical for both adapters): route not
representable in the only delivered artifact (13/13); receiver model absent
(13/13); declared fiber properties do not map (13/13 — attenuation field
absent from both pinned model sets). Non-material limitations: PMD dropped
(GNPy), 3R dropped, amplifier approximate-at-best.

## 4. Adapter design

```
optical_engineering/adapters/
├── __init__.py           # registry + get_adapter(); NO simulator imports anywhere
├── interfaces.py         # FROZEN: CapabilityReport, CapabilityDenied, pins, vocabularies
├── gnpy.py               # GNPyAdapter — data-driven off models/gnpy/* (read-only)
├── mininet_optical.py    # MininetOpticalAdapter — data-driven off delivered artifacts
└── matrix.py             # build_capability_matrix / write_capability_matrix (+ shape guard)
```

* **Fail-closed:** `assess()` never raises on mismatch — the mismatch IS the
  report. `require_mapping()` raises `CapabilityDenied` (carrying the report)
  whenever verdict ≠ supported. No coercion path exists.
* **Data-driven, not name-driven:** all checks consume resolved profile
  NUMBERS and pinned-set DATA; zero fiber-identity literal branches (AST/text
  guard test). A new profile using already-supported physical models needs
  only a validated profile + tests — no adapter change (extensibility test:
  identical numbers ⇒ identical verdicts under different profile ids).
* **Import discipline:** no module in the subtree imports gnpy/mnoptical/
  mininet/docker/onos at load time (AST guard test); `import
  optical_engineering` alone does not pull the adapters subtree (fresh-
  interpreter subprocess test). Future execution paths must lazy-import
  inside a function behind `require_mapping`.
* **Suitability honesty:** emulator adapter has a hard ceiling
  (`quantitative_allowed=False`): no QoT engine ⇒ never quantitative
  (plan §12.5). Unsupported ⇒ `neither`; approximate ⇒ `qualitative`.
* **Verdict aggregation (frozen helper, unit-tested):** any required check
  with fidelity `unsupported` ⇒ unsupported; else any required check with
  `approximate`/`dropped` ⇒ approximate; else supported. Not-required checks
  neither deny nor cap.

## 5. Model/data provenance

| Source | Role | sha256 |
|---|---|---|
| `models/gnpy/MANIFEST.json` | version pins + file hashes (READ-ONLY) | `a87cadede0ae6ad4a6af86a7731ad1535792b451d092144079ced619db45af63` (= baseline) |
| `models/gnpy/eqpt_config.json` | pinned equipment/fiber model set (READ-ONLY) | `7b2b6ee29b70c9820905becd732440d2a69fd3f0788775e31c6a34c01ff8d217` (= baseline; = MANIFEST internal declaration) |
| `topology/reference-diamond.yaml` | canonical topology (READ-ONLY) | `f639873f8662c982c07ea357632845e7585e09a69015f4e4f972dd4b5a9fdfae` (= baseline) |
| `topology/generated/gnpy/reference-diamond.network.json` | only pinned GNPy run-path artifact | `29a0edd4…` (baseline) |
| `topology/generated/mininet-optical/reference-diamond-graph.json` | only delivered emulator artifact | `15c8572a…` (baseline) |
| `.env.example` `MININET_OPTICAL_COMMIT` | mnoptical git pin source | `7ba048f4b91413baf1e0e916fa4d2bc3d963bea7` |

GNPy pin: version 3.0.1, tag v3.0.1, commit fd32bf544310ac76172224bf2c2054a7d4e6d87a
(MANIFEST). Runtime cross-check (Docker probe test, executed — environment
present): `sdon-lab/gnpy:local` reports gnpy **3.0.1** = contract pin.
Emulator image probe: mnoptical/mininet import OK; runtime metadata
`mininet_optical 0.0.0` does NOT encode the git pin (git-installed) — hence
the pin source is `.env.example` + contract, never runtime-derived.
Unit conventions documented in evidence: dispersion s/m² → ps/(nm·km) factor
1e6 (house source `topology/converters/canonical.py` BASELINE_SSMF); O-band
1260–1360 nm (ITU-T table); exact SI c for λ→f.

## 6. Tests (45, all offline-capable; `test_adapter_*.py` naming per A0 correction)

| File | Count | Covers |
|---|---|---|
| `test_adapter_import_independence.py` | 4 | no simulator imports at load (AST + fresh-interpreter subprocess + sys.modules probe); degrade-to-reports |
| `test_adapter_gnpy_capability.py` | 13 | O-band verbatim ruling; `CapabilityDenied` on forced mapping (incl. every delivered GNPy report); C-band never silently supported; evidence hashes vs MANIFEST; two-tier verdict aggregation; invalid-fidelity rejection; data-driven extensibility; wavelength conversion; no identity-literal branches |
| `test_adapter_mnoptical_capability.py` | 6 | version pin vs `.env.example`; PON splitter ruling; exam fibers unsupported; suitability never quantitative; `CapabilityDenied`; evidence hashes |
| `test_adapter_matrix.py` | 12 | frozen shape on written file; reasons-nonempty contract; determinism + no timestamps; rebuild==artifact; 12-scenario coverage; multi-fiber profile granularity; summary consistency; evidence-class separation; no execution claims |
| `test_adapter_pinned_baseline.py` | 8 | re-hash of every A4-protected baseline file (models/gnpy/, topology/); frozen baseline constants; MANIFEST internal self-consistency; adapter evidence == baseline |
| `test_adapter_docker_probe.py` | 2 | optional: gnpy runtime == 3.0.1 pin; emulator importable + pin not runtime-derivable. Skip-with-precise-reason when docker/absent (never a silent pass; executed here) |

Negative tests prove unsupported mappings fail clearly rather than coercing:
`require_mapping` raises `CapabilityDenied` for all 26 delivered reports;
`assess` rejects a profile not referenced by the scenario (`ValueError`);
`make_check` rejects invalid fidelity; no report can reach the artifact with
drifted shape (build-time guard + written-file guard).

## 7. Limitations & findings for A0

1. **No delivered scenario is simulator-supported.** That is the honest,
   data-driven result: attenuation has no field in either pinned model set,
   no scenario route is representable in the only delivered artifacts, and
   receiver semantics (APD/direct-detection) exist in neither pinned set.
   A future `supported` verdict requires a separately reviewed model-set
   extension (plan §6.2) — not adapter code.
2. **`scripts/labctl` baseline drift (NOT A4):** `scripts/labctl` carries
   +47 uncommitted lines vs `baseline-hashes.txt`. Outside TASK-LE-006's
   protected scope; flagged for A0 to route to its owning task. All A4-
   protected hashes (models/gnpy/, topology/) match baseline exactly.
3. **Numeric fiber match is approximate-at-best** (2 % rel. tolerance,
   documented in evidence): a fixed single-point pinned model coinciding
   numerically with a course profile proves nothing about spectral behaviour
   or provenance — fidelity is capped at `approximate`, never `exact`.
4. **Multi-fiber granularity decision:** one report per (scenario, fiber
   profile, adapter) — t23-p5-smf-dcf yields 2 reports (course-smf-1550,
   course-dcf-1550). Route-level checks (band, topology, receiver) are
   repeated per profile report by design; the subject profile is named in
   `profile_id`.
5. **Emulator suitability ceiling is structural** (`quantitative_allowed=
   False`): even a future supported mapping stays `qualitative` until a QoT
   path is separately reviewed.
6. **O-band is analytical-only** for both targets; the verbatim ruling reason
   is asserted in tests, so it cannot drift silently.