# PROTOCOL.md — Phase 10 experimental campaign protocol

**REVISION 2 (TASK-A6-004): Option B scope.** A0/USER approved the
campaign-1 protocol Option B; A5 is building BD-1 (`least_loaded`) + BD-2
(route threading through admission) in parallel (contract `TASK-A5-003`,
branch `a5-build-deltas`). E1 gains the full live policy comparison; E3
runs the full routing × spectrum grid. **Option A text is kept below as a
documented fallback** (marked throughout). The catalog
(`CATALOG.yaml`, catalog_version 2) is authoritative for IDs, levels,
seeds, run counts; this file explains.

Owner: A6. Branch: `a6-campaign-build`. Status: **BUILD COMPLETE —
protocol-owned scripts + unit tests; NO EXECUTION under TASK-A6-004**
(execution is a separate dispatch; the runner preflights the BD-1/BD-2
surfaces and fails hard if they are absent).

Revision log:

| Rev | Task | Changes |
|---|---|---|
| 1 | TASK-A6-003 (design, approved e0e5dd6) | E0-E7 selection; Option A E3; capability baseline C1-C16; W1-W5 |
| 2 | TASK-A6-004 (this) | E1 → full live policy comparison (layers a/b1/b2/d; layer c retired); E3 → Option B full grid, levels {6, 9}, E[hold] 60→15 s (measured justification §3.4), warm-up 20 + measured 50, pilot 3 seeds × 5 arms, equivalence-control cell retired; CATALOG v2 (seeds/run counts/capability deps); execution wiring + tests built (no runs) |

Plan source: `sdon_ai_agent_handoff_plan.md` §Phase 10 (E0-E7, §10.1
replication/statistics, §10.2 protocol files, gate G10). Plan guidance honored
verbatim: *"The first scientific campaign should focus on a small number of
well-controlled questions rather than many loosely specified demonstrations."*

---

## 1. Capability baseline (the crux — every claim below cites code/evidence)

Every protocol claim maps to what the lab ACTUALLY does. Verified 2026-12-17
against `e46287d`; REVISION-2 updates marked:

| # | Capability | Status | Evidence |
|---|---|---|---|
| C1 | Topology: diamond R1-R2-R3-R4, 4 loop-free R1↔R4 paths (2 two-span: via-r2 `R1-R2-R4`, via-r3 `R1-R3-R4`; 2 three-span), 8 × 50 GHz slots 191.35-191.70 THz, 1 slot/lightpath, guard-band `contiguous_raster_no_extra_guard_band` | EXISTS | `orchestrator/config.py` (grid block); `orchestrator/topology_model.py candidate_paths()` (enumeration verified live: 4 paths, hops 2/2/3/3) |
| C2 | Adapter route table: **only T-R1↔T-R4** (both directions); via-r3 reachable ONLY as an explicit route variant | EXISTS (limitation) | `config.ADAPTER_ROUTES` (4 keys); `adapters/onos/lab_adapter.py ROUTES` |
| C3 | **Normal-admission provisionability: via-r2 ONLY** (pre-BD-2). `is_provisionable()` (no variant) matches canonical keys only → K_config=3 yields K_effective=1; both routing policies select via-r2 identically in normal admission | VERIFIED (limitation) — **RESOLVED by BD-2 (A5 building, contract TASK-A5-003)** | `topology_model.is_provisionable()`; pilot run ledger row `CANDIDATES_COMPUTED K_config=3 loop_free=4 provisionable=1 K_effective=1` (`evidence/runs/p9-pilot-20261217T113130Z`) |
| C4 | Adapter: single-lightpath serialization (one provisioning at a time, `serialized_provisioning()` lock); fault modes `none/sb_down/timeout/mid_fail` (TEST-ONLY POST /faults); POST /paths accepts optional `route` variant suffix | EXISTS | `adapters/onos/lab_adapter.py` (fault modes + ROUTES + route param); `admission.py` step 9 |
| C5 | QoT worker: serialised (~2-4 ms/eval, lock enforced), loads topology via CLI `--topology` (variant artifacts loadable without code change), identity gate compares worker-declared hashes vs `config.EXPECTED_*` | EXISTS (variant seam) | `qot/worker_http.py` docstring + `--topology` arg; `config.py` identity constants; `admission.py` stale-worker gate |
| C6 | Routing policies: BOTH `shortest_path` + `qot_aware_k` implemented; declared cost formula `hop_count + w_occ×occupancy_fraction + margin_term` (nulls-semantic); constants recorded in every run manifest (`algorithms.algorithm_config`) | EXISTS | `routing.py select()/cost()`; `config.algorithm_config()` |
| C7 | Slot policies: **`first_fit` ONLY** pre-BD-1 (`SLOT_POLICIES = (SLOT_FIRST_FIT,)`) | MISSING → **BD-1 (A5 building)** | `config.py` lines 32-35; `routing.first_fit_slot()` |
| C8 | Modes: 5 declared (`QPSK-32GBd`, `QPSK-32GBd-RX`, `QPSK-32GBd-RX-HS`, `QAM16-32GBd`, `QAM16-32GBd-RX`), first-feasible admission order = MODE_ORDER; per-request fixed mode supported | EXISTS | `config.MODE_ORDER/MODE_ALLOWLIST`; `evidence/phase6/MODES.md`; `admission.py _select()` + `ServiceRequest.mode` |
| C9 | Admission policy thresholds (declared, per-request override mechanism): min_q_margin 0.0 dB, max_pre_fec_ber 0.068, min_osnr 11.0 dB, rx window −35..+5 dBm | EXISTS | `config.POLICY`; `ServiceRequest.policy` → effective policy recorded per request |
| C10 | Fault primitives: type 1 span cut (WSS cross-connect removal, L-R2-R4 = F-P8-001), type 2 EDFA impairment (mock_amp_gain_adjust), type 3 node reset, type 4 control-channel (adapter NB). Types 1-3 need the harness-owned mn net (adapter DOWN — OVS bridge namespaces); type 4 runs against the live adapter | EXISTS | `experiments/fault_inject.py` (architecture docstring); `experiments/instances/F-P8-001..005.json` |
| C11 | Restoration: A5 pipeline — detect (0.5 s × 2 confirm), QoT-evaluated via-r3 alternate, transactional reservation, probe-verified recovery edge, no-preemption; 7-point t_* measurement timeline | EXISTS (proven) | `orchestrator/restoration.py`; `evidence/phase8b/20261217T031735Z`; Phase 9 pilot (reproduced: detection 500.29 vs 500.299 ms) |
| C12 | Hold time: `hold_time_s` declared + validated (≥1 s) but **NO automatic tear-down** — releases must be driven explicitly | MISSING (driver-enforced) | `config.py` lines 163-169; `orchestrator/cli.py release` |
| C13 | Blocking classification: pipeline terminal states BLOCKED_NO_ROUTE / BLOCKED_QOT / BLOCKED_SPECTRUM / BLOCKED_INVALID / PROVISION_FAILED with honest labels (e.g. spectrum exhaustion vs QoT never asked) | EXISTS | `admission.py _select()` + step 8 |
| C14 | Evidence subsystem: run-store (immutable dirs, auto-manifests, SHA256SUMS, seal), canonical events + 4 normalizers, sanitization, versioned reanalysis, DATA_DICTIONARY §2 campaign metric definitions | EXISTS (Phase 9, merged; G9 closed) | `observability/`; `evidence/phase9/` |
| C15 | Cross-model material: GNPy pinned 3.0.1 worker (identity-verified); mnoptical monitors report osnr + gosnr per channel; A4 spike already produced sensitivity + dynamic-state raw evidence | EXISTS | `qot/`; `emulation/diamond_runtime.py`; `evidence/spikes/gnpy-v3/{sensitivity,dynamic-state}/` |
| C16 | Manifest traffic fields: `generation_model`, `arrival_process`, `holding_time_distribution`, `demand_size_distribution`, `offered_load` = explicit nulls awaiting Phase 10 | NULLS → **filled by §5 workload model (built)** | Phase 9 manifest (`traffic.*` nulls); runner patches `manifest["traffic"]` post-build (pilot precedent of manifest dict patching) |
| C17 | **REVISION 2:** measured admission timing: RECEIVED→ACTIVE ≈ 1.1 s wall (adapter leg ≈ 1.03 s, serialized) — p9 pilot ledger | MEASURED | `runtime/orchestrator/orchestrator.db` events, `p9p-happy-20261217T113130Z` (basis of the E[hold]=15 s revision, §3.4) |

**Consequences the design must respect (evidence-based, not assumed):**

- **W1 — policy degeneracy (C3), pre-BD-2:** in normal admission,
  `shortest_path` and `qot_aware_k` are behaviorally identical (one
  provisionable candidate). **REVISION 2:** BD-2 makes the policies
  non-degenerate (dual-route ranked list); the Option-A equivalence-control
  cell is retired because it would measure nothing. Until BD-2 merges, the
  runner refuses route/policy cells (fail hard).
- **W2 — single demand pair (C2):** no demand source/destination distribution
  factor exists. E3's "demand distribution" factor is OUT (declared).
- **W3 — capacity ceiling (C1):** 8 slots = max 8 concurrent services on the
  via-r2 links. Carried load cannot exceed that (declared in the workload
  model). Levels {6, 9} straddle the ceiling.
- **W4 — serialization (C4+C5):** provisioning is serial; setup latency
  includes queueing behind in-flight provisioning. Declared as a lab
  property, never hidden. **The traffic generator does NOT assume concurrent
  provisioning**: arrivals are scheduled by the Poisson process but submitted
  sequentially (dispatch constraint 4); the serialized admission queue is
  modeled honestly — scheduled vs actual submit times are recorded per
  request and pacing delays are never hidden.
- **W5 — no auto-teardown (C12):** holding-time expiry must be enforced by the
  campaign driver (explicit releases). A crashed driver leaks reservations —
  run-end leak check mandatory (A5 suite step-07-leak precedent).
- **W6 — REVISION 2: DB append-only.** The orchestrator ledger is never
  wiped; a "reset" between replications = release all live services + clear
  failed-resource marks (A5 `cmd_reset` semantics, reimplemented runner-side
  against the documented store API — no reset subcommand exists in
  `orchestrator/cli.py`).

---

## 2. Experiment selection + justification (plan guidance: small, well-controlled)

Catalog IDs `EXP-P10-<nn>` map 1:1 to plan experiments E0-E7 (nn = plan number;
registered in `experiments/README.md`). Full detail in `CATALOG.yaml`.

| Catalog ID | Plan exp | Decision | Question (plan) | One-line justification |
|---|---|---|---|---|
| `EXP-P10-000` | E0 | **IN** | Stable, known service setup + consistent QoT? | Cheapest way to prove lab repeatability; doubles as the G10/A7-reproduction vehicle; every step exists (C5, C8, C11-adjacent). E0 steps 4-5 (cross-model) delegated to EXP-P10-006, declared. |
| `EXP-P10-001` | E1 | **IN (Option B)** | Does QoT-aware routing avoid physically-infeasible paths, and do the declared policies diverge where physics allows? | REVISION 2: BD-2 (A5 building) removes the W1 degeneracy — offline sweep (a) + live BLOCKED_QOT via declared policy override (b1) + variant-worker live check (b2) + live routing-policy comparison (d). Option-A fallback (layers a+b only) kept below. |
| `EXP-P10-002` | E2 | **IN** | How does adaptive mode selection affect reach + spectral efficiency? | 5 modes + first-feasible order exist (C8); feasibility boundary via the SAME impairment-sweep seam as E1 (no new deltas). The "blocking" leg of E2's question is E3 territory — declared out here. |
| `EXP-P10-003` | E3 | **IN (Option B — full grid)** | How does blocking scale with offered traffic, and how do routing × spectrum policies interact at/over capacity? | REVISION 2: BD-1+BD-2 make the full grid real. Levels {6, 9} Erlangs; A=6 = declared-default reference arm; A=9 = full 4-cell grid (paired seeds). E[hold]=15 s revision measured-justified (§3.4). Option-A fallback kept below. |
| `EXP-P10-004` | E4 | **IN** | How quickly/reliably are services restored after a fiber cut? | Single cut link (L-R2-R4, F-P8-001) + single affected service + 5 independent physical runs: zero build deltas (A5 driver + phase8b stack + pilot precedent, all proven). Multi-service / multi-link = BD-3 (campaign 2). |
| `EXP-P10-005` | E5 | **OUT** | Can QoT workflow reject/reroute after amplifier degradation? | The impairment surface does not exist end-to-end: type-2 setgain lives only in the harness-owned mn net (adapter DOWN — two nets cannot coexist, C10); the QoT model is a static artifact; the adapter exposes NO gain HTTP surface (A3 finding: REST /setgain dead code). E1's sweep answers the QoT-side question cheaper. Revisit if a setgain HTTP surface or model-refresh mechanism lands. |
| `EXP-P10-006` | E6 | **IN** | How closely do GNPy and mnoptical agree; sensitivity to physical assumptions? | Offline-capable (C15): both models derive from the SAME canonical fixture via the converters; A4 spike priors exist. Cheap, scientifically valuable, and it is the honest place for the cross-model comparison E0 steps 4-5 hand off. |
| `EXP-P10-007` | E7 | **OUT** | Scale-out (topology size / request rate) | Topology is the fixed diamond-v1 fixture behind an identity-hash chain (C5). Scale-out = new fixture + full re-derivation (A2 topology work), not a campaign run. Plan itself: "optional after core results". |

**Core set = 6 experiment groups (E0, E1, E2, E3, E4, E6), 5 IN + 2 declared
OUT (E5, E7).** Deliberately small: every question maps to verified (or
A5-contracted) capabilities; every gap is an explicit build delta, never a
phantom capability.

---

## 3. Per-experiment protocols

Common to ALL experiments: single-command start (§7); run-store lifecycle
(create → collect → derived analysis pre-seal → manifest → finalize; FAILED
preserved with reason); every metric bound to a DATA_DICTIONARY definition;
seeds declared per catalog entry; sanitization at finalize; provenance
sidecars for every derived artifact (§9.4); OVS-module check FIRST in the
precondition battery (host hard rule — devcontainer restarts kill OVS
daemons).

### 3.1 EXP-P10-000 (E0) — Baseline & repeatability

- **Inputs (fixed):** demand T-R1→T-R4, directionality bidirectional, mode
  `QPSK-32GBd-RX` (detailed_rx — produces q_margin + pre_fec_ber, the richest
  metric set), slot 1 explicit, K=3, hold_time 3600 s (released at run end;
  the hold never elapses — declared deviation recorded).
- **Procedure per seed:** precondition battery → reset (release all live
  services + clear failed marks; W6) → submit fixed demand → record (route,
  mode, slot, QoT metrics, setup latency = RECEIVED→ACTIVE from the
  authoritative event log) → ONOS topology/intent + emulator dataplane
  snapshots → release → finalize. 3 seeds = 3 independent repetitions (fresh
  run each; the system is deterministic, so repetition tests LAB-STATE
  repeatability, not RNG).
- **Metrics (dictionary-bound):** QoT metrics osnr_db (§1.1), gsnr_db (§1.2),
  pre_fec_ber (§1.3), q_margin_db (§1.4), received_power_dbm (MODES.md
  window); setup latency (§2.4); repeatability = exact-equality report across
  seeds (all recorded fields — a mismatch is a FINDING).
- **Pass/fail per run:** integrity (checksums, schema validation) PASS/FAILED;
  scientific criterion: all 3 seeds identical on (route, mode, slot, QoT
  metrics) — a mismatch is a FINDING (recorded, run not relabeled).
- **Evidence:** run dir per seed; `raw/e0-submit.json` + adapter/emulator
  snapshots + ledger rows; `derived/repeatability-report.json` (versioned
  analysis script `experiments/campaign/analysis/e0_repeatability.py`).
- **Build deltas:** none. **Footprint:** ~3 min/seed.

### 3.2 EXP-P10-001 (E1) — Impairment-aware routing (Option B: full live policy comparison)

Four layers, each mapped to real capability (REVISION 2; the design's Option-A
layers a+b are kept as the fallback — marked):

- **Layer (a) — offline QoT feasibility sweep (core; both options).** Variant
  topology artifacts: canonical fixture → declared impairment deltas on span
  L-R2-R4 (the via-r2 carrier span; **BOTH direction fibers mutated — cut
  semantics**): `fiber_loss_coef delta +0.0/+2.0/+4.0/+6.0/+8.0 dB`
  (declared increments; A4 spike precedent used +0.1 dB/km and EDFA NF +2 dB).
  Generator `experiments/campaign/make_variant_model.py` emits variant
  `network.json` + delta record (field, before/after, span uid, sha256 pair).
  **EDFA-NF knob REJECTED on the diamond fixture** (the fixture's Edfa objects
  carry no nf1/nf2 fields — declared limitation; fiber-loss + receiver-SNR
  refs only). Evaluation through the REAL pinned worker:
  **REVISION-2 recorded deviation** — the design phrased this as
  `qot.worker_http --topology <variant>` per level; the built executor runs
  instead inside the pinned gnpy image (`docker compose run` + bind mounts)
  via `experiments/campaign/e1_sweep_executor.py`, calling the SAME
  `build_evaluator(eqpt, topology)` constructor the live worker uses — same
  image digest, same code path, identity preserved; gnpy is not importable
  on the host, so in-host evaluation is impossible. For each level: evaluate
  via-r2 AND via-r3 (production-shaped requests:
  `QoTClient.build_request` + `CandidatePath.qot_candidate_path()` uids) ×
  both routing policies scored against the declared cost function (C6 —
  constants read from the RUN MANIFEST's `algorithm_config`, so the declared
  cost travels with the run: sealed-dir-alone) → route-choice table,
  feasibility boundary (q_margin < 0 crossing, linear interpolation between
  the last feasible and first infeasible level), QoT-blocking prediction.
- **Layer (b1) — live admission BLOCKED_QOT via the DECLARED policy override
  (both options).** Per-request policy tightening
  (`ServiceRequest.policy`: `min_q_margin_db=99`) through the REAL pipeline:
  every candidate fails the QoT policy → terminal BLOCKED_QOT. Zero identity
  deviation (the worker, topology and model are untouched — only the declared
  per-request thresholds, a first-class mechanism, C9). Verify the rejected
  path is ABSENT from ONOS intents (plan E1 step 6 — snapshot recorded).
- **Layer (b2) — variant-worker live check (Option B; BD-2 gate).** The
  most-degraded level's variant model runs as a worker on a scratch port
  (plain `docker run`, same pinned image, identity sha-verified against the
  delta record before any request). Then, through the real pipeline:
  `route=via-r2` → expect BLOCKED_QOT (the carrier span is impaired);
  `route=via-r3` → expect ACTIVE (the QoT-aware fallback works).
  **Declared deviation (recorded per manifest):** the pipeline's `QoTClient`
  instance is swapped to the variant worker and `EXPECTED_TOPOLOGY_SHA256`
  is patched in-process (A5/pilot in-process precedent; no production file
  modified; both restored afterwards).
- **Layer (d) — live routing-policy comparison (Option B; BD-2 gate).**
  `route=null` under both declared routing policies: `qot_aware_k` (BD-2
  dual-route ranked list — K_effective becomes real) vs `shortest_path`
  (QoT-blind structural choice: fewest spans, tie → fixture order) →
  selection divergence observation at the degraded level.
- **Layer (c) — RESTORED under Option B:** the design's optional restoration-side
  check (impaired-via-r3 worker + F-P8-001 → RESTORE_FAILED) is **RETIRED**:
  E4 covers the restoration context with the proven A5 driver, and the
  `run-restore-failed` primitive stays available for campaign 2 if wanted.
- **Option-A fallback (kept, documented):** layers (a)+(b1) only — no BD
  dependency; the W1 degeneracy is reported as a MEASURED property instead.
- **Metrics:** feasibility per (route, level) (§1.4 q_margin sign — the
  WORKER's physics verdict; admission-level policy thresholds are a separate
  layer, declared); route-choice table (cost components); QoT blocking rate
  (§2.2 fixed rule); path stretch (§2.3); setup latency (§2.4, live subset).
- **Pass/fail:** run integrity PASS/FAILED; prediction-vs-pipeline mismatches
  recorded as findings (honest, never relabeled).
- **Evidence:** variant artifacts + delta records in `inputs/model-variants/`;
  per-level evaluation JSONs in `raw/qot-sweep/` (+ `mode-evals/` for E2);
  `raw/b1-blocked-qot.json`, `raw/b2-*.json`, `raw/d-*.json`; analysis
  `experiments/campaign/analysis/e1_sweep.py` → `derived/route-choice-table.csv`
  + `derived/feasibility-boundary.json` + `derived/qot-blocking-prediction.json`.
- **Build deltas:** (a)+(b1): none. (b2)+(d): BD-2 (A5 building — the runner
  preflights the `ServiceRequest.route` field and fails hard if absent).
  **Footprint:** ~40 min.

### 3.3 EXP-P10-002 (E2) — Modulation adaptation

- **Inputs:** the 5 declared modes (C8). Fixed-mode runs: one submission per
  declared mode; adaptive run: `mode=None` (first-feasible over MODE_ORDER —
  the lab's declared adaptive semantics). Paths: via-r2 live (baseline);
  via-r3 via the offline evaluation seam (declaring: via-r3 is NOT
  provisionable in normal admission pre-BD-2, C3).
- **Procedure:** offline: for each (mode, path, impairment level): QoT
  evaluation through the E1 in-container executor (`--mode-set`) → record
  feasibility + metrics vs declared POLICY thresholds (C9: min_q_margin 0.0,
  max_pre_fec_ber 0.068, min_osnr 11.0, rx window −35..+5). Live: fixed-mode
  submissions (each released) + the adaptive run; cross-check the selected
  mode equals the first feasible in MODE_ORDER (mismatch = finding).
- **Metrics:** mode feasibility table (reach-vs-mode); spectral efficiency =
  bit rate per slot (64 Gb/s QPSK / 128 Gb/s QAM16 per 50 GHz slot — declared
  arithmetic, MODES.md; resource consumption = 1 slot/service always, C1);
  q_margin/osnr/pre_fec_ber (§1.1-§1.4); setup latency (§2.4) for the live
  subset.
- **Out (declared):** the "blocking" leg of E2's question (needs contention →
  E3); fixed-vs-adaptive comparison across LOAD levels.
- **Pass/fail:** integrity; adaptive selection must match the first-feasible
  prediction (mismatch = finding).
- **Build deltas:** none (shares E1's seam). **Footprint:** ~40 min.

### 3.4 EXP-P10-003 (E3) — Contention & blocking (Option B: full grid)

- **Question (REVISION 2, full):** how does blocking scale with offered
  traffic, and how do the declared routing (shortest_path vs qot_aware_k)
  and spectrum (first_fit vs least_loaded) policies interact at and beyond
  the 8-slot capacity ceiling?
- **Level set (dispatch recommendation {6, 9} + control ≈ 6 h, A0 brief;
  measured refinement below):** {6, 9} Erlangs straddle the capacity ceiling
  (W3). **A=6 arm = the declared default cell only**
  (qot_aware_k × first_fit, 30 seeds — the scaling reference); **A=9 = the
  FULL 4-cell grid** (2 routing × 2 spectrum, 30 seeds, paired seeds).
  5 arms total; 150 full runs.
- **E[hold] revision 60 s → 15 s (measured, declared; C17):** pilot-ledger
  admission wall time ≈ 1.1 s (RECEIVED→ACTIVE ≈ 1104 ms; adapter leg
  ≈ 1031 ms, serialized — W4). At E[h]=60 s the {6,9}-Erlang cells need
  λ = {0.10, 0.15}/s → a 30-seed cell costs ~21 h / ~14 h PER ARM
  (infeasible for campaign 1). At E[h]=15 s: λ = {0.4, 0.6}/s → inter-arrival
  2.5 / 1.67 s > 1.1 s admission wall = clean Poisson pacing with the
  serialized queue absorbed. **Erlang invariance:** blocking depends on
  A = λ·E[h] (§2.1); the E[h] split is a lab-feasibility choice, declared —
  results are Erlang-load results, not hold-time results. E[h]=60 s remains
  the Option-A fallback value.
- **Workload (REVISION 2):** §5 model — seeded Poisson arrivals + exponential
  holding (mean 15 s, truncated at 1 s, integer-second granularity = CLI
  semantics), warm-up = first 20 arrivals (excluded from measurement;
  occupancy still builds), measured = 50 requests per seed per cell.
  **Sequential pacing (dispatch constraint 4):** the generator does NOT
  assume concurrent provisioning — the serialized admission queue is modeled
  honestly: arrivals are scheduled by the Poisson process, submitted one at
  a time, and scheduled-vs-actual times + pacing delays are recorded per
  request (W4 honesty; `raw/outcomes.csv`).
- **Per-cell procedure:** preconditions → reset (release-all + clear marks;
  W6 — the DB is append-only and NEVER wiped; no reset subcommand exists) →
  driver-enforced holding expiry via explicit releases (W5) → run-end leak
  check (zero live reservations — A5 step-07 precedent) → release all →
  derived analysis (pre-seal) → finalize.
- **Cell policy variation (declared deviation, recorded per manifest):**
  routing/spectrum cells patch `config.DEFAULT_ROUTING_POLICY` /
  `config.DEFAULT_SLOT_POLICY` in-driver (the admission pipeline reads them
  at call time — `admission.py:469`); the run manifest's `algorithm_config`
  is collected AFTER the patch, so recorded config = used config. The runner
  PREFLIGHTS the BD surfaces (`config.SLOT_POLICIES` contains `least_loaded`;
  `ServiceRequest` has a `route` field) and fails hard on missing deltas —
  it never runs a cell against a policy that does not exist.
- **Blocking counting rule (FIXED; refines DATA_DICTIONARY §2.2):** the
  pipeline gives each request exactly ONE terminal state (C13), so categories
  are mutually exclusive by construction: category = terminal state
  (BLOCKED_QOT / BLOCKED_SPECTRUM / BLOCKED_NO_ROUTE / BLOCKED_INVALID /
  PROVISION_FAILED); total blocking = blocked/offered; sum of categories =
  total blocking (the §2.2 "sum can exceed total" case cannot arise in this
  lab — declared, with the reason). Warm-up rows are EXCLUDED from measured
  statistics but KEPT in the rollup (honest recording).
- **Metrics (all dictionary-bound):** total / QoT / spectrum / no-route /
  invalid blocking probability + provisioning failure rate (§2.2, rule
  above); setup latency mean/median/p95/p99 (§2.4 + §10.1 percentile rule —
  includes serialization queueing, W4, declared); time-weighted slot
  utilization (reserved slots / 8 over the measured window — declared
  sampling rule: active→expiry intervals); carried load in Erlangs (§2.1:
  carried = admitted_fraction × offered Erlangs); pacing delays (W4).
- **Replication/statistics (§10.1):** pilot first — 3 seeds (1001-1003) ×
  5 arms (15 pilot runs) → variance review → A0/user decides the full cell
  count; full phase floor = 30 independent seeds (1001-1030) per cell.
  Paired-seed mechanism declared (same seed = same underlying exponential
  draws; the arrival schedule scales as 1/lambda across levels and holding
  samples are level-independent — common random numbers). Each RUN is the
  independent unit (requests within a run are
  never treated as independent); Wilson intervals for run-level proportions
  (labeled pooled where request counts are pooled); exclusion criteria
  predeclared: (i) run-dir integrity failure, (ii) driver crash mid-window
  (FAILED runs preserved, excluded from statistics WITH reason, never
  deleted).
- **Pass/fail per run:** integrity + warm-up recorded + leak check clean.
- **Evidence:** `raw/workload.json` (seeded, replayable), `raw/outcomes.csv`
  (terminal state + reason + pacing per request), `raw/release-log.csv`,
  `raw/cell.json`, `raw/reset-state.json`, `raw/leak-check.json`, ledger
  rows; analysis `experiments/campaign/analysis/e3_blocking.py` →
  `derived/request-results-rollup.csv` + `derived/blocking-breakdown.csv` +
  `derived/blocking-curves.json` + `derived/latency-percentiles.json` +
  `derived/utilization.json`.
- **Build deltas:** BD-1 + BD-2 (A5 building, contract TASK-A5-003).
- **Option-A fallback (kept, documented; RETIRED cells marked):** offered-load
  sweep under declared defaults only (qot_aware_k × first_fit), levels
  {3, 6, 9, 12} at E[h]=60 s, warm-up 50 + measured 250 requests, with a
  `shortest_path` equivalence-control cell at one level (predicted
  behaviorally identical under K_effective=1/W1 — the equivalence itself was
  the measured finding). **Under Option B the control cell is retired:**
  BD-2 makes the policies non-degenerate, so it would measure nothing; the
  A=9 grid cells replace it with a real comparison.

### 3.5 EXP-P10-004 (E4) — Fiber cut & restoration

- **Inputs:** single cut link L-R2-R4 (F-P8-001 — the proven primitive,
  C10/C11); single affected service (A5 driver baseline case,
  driver-declared config); phase8b stack (A5 TASK-A5-002 precedent) + A5
  driver in-process (Phase 9 pilot precedent: `EVIDENCE_ROOT` redirect +
  in-process import; read-only reuse — driver code NEVER edited).
- **Procedure per seed:** preconditions → phase8b stack up → reset
  (release-all + clear marks, runner-side; then the driver's own reset case)
  → **pilot-verified case sequence: `reset` → `baseline` → `run`** (the
  driver CREATES the baseline service; `run` = F-P8-001 injection → detect
  (500 ms × 2 confirm) → QoT alternate via-r3 → provision → probe-verified
  recovery edge → confirm → clear) → ingest the driver output tree verbatim
  (`raw/a5-driver/`) + extract the measurement timeline → release the
  service → phase8b down → canonical stack restore → derived analysis →
  finalize. 5 independent physical runs (fresh stack each; no RNG consumed —
  "seeds" s1..s5 are run-identity labels; manifest random_seed = null +
  note, pilot precedent).
- **Metrics:** the 7-point t_* timeline + derived intervals (§2.5: detection,
  computation, restoration provisioning, total restoration — mono_ns-only
  arithmetic); service_interruption_duration from the PROBE (0.1 s cadence
  quantization declared, §3.2 DD); restoration success rate (A5 criteria
  R-1..R-3); affected-service count (= 1, declared); path stretch = 4/3
  (§2.3 reference case); no-restoration baseline = the baseline case outputs
  (plan E4 step 6 — control, zero-cost).
- **Pass/fail per run:** A5 criteria R-1..R-3 are the run's pass criteria; a
  failed restoration is preserved as FAILED evidence with reason (never
  hidden, Phase 8/9 precedent).
- **Out (declared, campaign 2):** multi-service sets, multiple cut links
  (L-R1-R2, L-R1-R3, L-R3-R4), load variation → BD-3.
- **Evidence:** pilot run dir shape (proven): measurement.json, probe CSV,
  canonical events from 3 stores, fault citations, manifest; analysis
  `experiments/campaign/analysis/e4_restoration.py` →
  `derived/restoration-timeline.csv` + `derived/restoration-distribution.json`
  (5 runs → distribution).
- **Build deltas:** none for the core set. **Footprint:** ~5 min/seed.

### 3.6 EXP-P10-006 (E6) — Model consistency & sensitivity

- **Inputs (matched as far as both tools permit, plan E6 step 2):** path set =
  {via-r2, via-r3} × {both directions} (the adapter-realizable set;
  single-span intra-diamond paths are NOT adapter-realizable — declared
  limitation). Modes: all 5 (GNPy side). Spectral loading: {baseline, 1
  active, 3 active channels} (A4 dynamic-state spike precedent; candidate
  keeps slot 1).
- **GNPy side:** pinned worker model 3.0.1 through the E1 in-container
  executor seam (same `build_evaluator` constructor), baseline scenario =
  canonical fixture control + sensitivity variant = fiber loss +0.1 dB/km on
  L-R2-R4 (+8 dB over the 80 km span; spike-precedent rate) →
  osnr_db/gsnr_db/q_margin/pre_fec_ber (§1.1-§1.4, reference bandwidth
  0.1 nm declared). EDFA-NF knob rejected on the fixture (no nf fields —
  §3.2); receiver SNR refs via the -HS synthetic mode family (MODES.md).
- **mnoptical side (REVISION-2 scope, declared):** harness-owned mn net
  (fault_inject architecture: adapter DOWN — two nets cannot coexist, OVS
  bridge names in the shared netns; canonical stack restored after), built
  from the proven primitives only (`diamond_runtime` build/read surface +
  `fault_inject` veth scrub). Minimal proven session: auto-established
  artifact lightpath (canonical), baseline loading, T-R4 monitor ch1.
  via-r3 + multi-channel mn reads are a RECORDED follow-up; unmatched pair
  keys are reported honestly (`derived/unmatched-keys.json`), never silently
  dropped.
- **Matched-parameter provenance:** both models derive from the SAME canonical
  fixture via `topology/converters/{to_gnpy,to_mnoptical}.py` — declared in
  the run manifest; residual differences = model-scope differences (plan E6
  step 5: explained, e.g. mnoptical rule-driven propagation vs GNPy span
  integration; OSNR reference-bandwidth conventions; channel-level vs
  transceiver-mode dimensions).
- **Outputs (plan E6):** cross-model residual table + sensitivity deltas +
  **limitations paragraph** (this doubles as the campaign limitations source,
  §9).
- **Pass/fail:** integrity; no pass criterion on agreement (the question IS
  the measurement — a large residual is a result, not a failure). A failed
  mn session preserves the run as FAILED with the procedure recorded
  (`raw/mnoptical/PROCEDURE.md`) — re-run after the session (new run id;
  the GNPy side re-runs cheaply).
- **Build deltas:** none (protocol tasks only). **Footprint:** ~1.5 h incl.
  one harness session with stack swap.

---

## 4. Build deltas (REVISION 2 status; A0 ruled Option B funding)

| ID | What | Status (REVISION 2) | Blocks |
|---|---|---|---|
| **BD-1** | `least_loaded` slot policy: `config.SLOT_POLICIES` allowlist + selection rule (maximize the MINIMUM free-slot count over the path's links; deterministic tie-break: fixture link order, then slot frequency) | **A5 BUILDING** (contract TASK-A5-003, branch `a5-build-deltas`). Runner preflights `config.SLOT_POLICIES` and fails hard on least_loaded cells if absent | E3 Option B grid (spectrum factor) |
| **BD-2** | Route preference through normal admission: `ServiceRequest.route` (via-r2\|via-r3\|null); `qot_aware_k` + route=null evaluates BOTH declared candidate routes through the existing worker seam and returns a RANKED feasible list (K_effective becomes real); route=null default byte-identical (A5 regression) | **A5 BUILDING** (contract TASK-A5-003). Runner preflights the `route` field and fails hard if absent | E1 layers (b2)/(d) + E3 Option B grid (routing factor) |
| **BD-3** | Multi-service restoration driver generalization (N affected services, multiple cut links, load variation) | campaign 2 — not this campaign | E4 expansion only |
| **BD-4** | Prometheus scrape-target wiring + metric-set declaration | **NOT FUNDED** — honest-empty stands (declared, accepted) | nothing |

**Protocol-owned tasks (A6, inside `experiments/campaign/`, no A0 build
ruling needed — BUILT under TASK-A6-004):** campaign runner
(`run_campaign.py`), variant-model generator (`make_variant_model.py`),
in-container sweep executor (`e1_sweep_executor.py`), workload sampler
(`workload.py`), analysis scripts (`analysis/*.py` + `analysis/common.py`),
catalog validation (`validate_catalog.py` — stdlib, in tests.sh battery),
unit tests (`tests/`).

---

## 5. Workload model (fills the manifest's null traffic fields — C16)

Declared ONCE here, reused by every experiment that generates traffic
(E3 primarily; E0/E2/E4 fixed demands are declared as the degenerate case):

| Manifest field | Declared value (REVISION 2) |
|---|---|
| `traffic.generation_model` | `campaign-p10-v1` — `experiments/campaign/workload.py` (stdlib `random.Random(seed)`; no new deps) |
| `traffic.arrival_process` | Poisson: inter-arrival ~ Exp(1/λ); λ = offered_load / mean_holding_s per declared level. **Sequential pacing:** the driver submits arrival i only after arrival i−1 reached its terminal state (dispatch constraint 4 — no concurrent-provisioning assumption; the serialized admission queue is modeled honestly); scheduled vs actual submit times + pacing delays recorded per request (W4 honesty) |
| `traffic.holding_time_distribution` | Exponential, mean **15 s** (REVISION 2, measured-justified §3.4; Option-A fallback: 60 s), lower-truncated at MIN_HOLD_TIME_S = 1 s, integer-second granularity (CLI `--hold-time` semantics); expiry enforced by DRIVER-INITIATED release (W5: no auto-teardown, C12) |
| `traffic.demand_size_distribution` | Single class: T-R1↔T-R4 bidirectional, 1 slot/lightpath (C1), mode = first-feasible (E3) or declared fixed (E0/E2); ceiling 8 concurrent services (W3) |
| `traffic.offered_load` | Erlangs = λ × E[holding] (§2.1 declared definition); levels per catalog (E3: {6, 9}) |
| warm-up policy | First **20** arrivals excluded from measurement (occupancy still builds); phase column in `raw/outcomes.csv`; length recorded in the manifest (plan §E3 step 3) |
| measured interval | Fixed **50** measured requests per seed per cell (declared before any full run — §10.1) |
| seeds | E3: pilot 1001-1003 × 5 arms, full 1001-1030 (30-seed floor, §10.1); paired-seed mechanism declared (same seed = same underlying exponential draws; schedule scales as 1/lambda across levels, holdings level-independent — common random numbers) |

Erlangs support: the Poisson+exponential model SUPPORTS Erlangs (§2.1
condition met) — no alternative unit needed. The E[h] split (15 s) does not
change Erlang-load results (blocking depends on A = λ·E[h]); it is a
lab-feasibility choice, declared (§3.4).

---

## 6. Statistics & replication (plan §10.1, binding for all stochastic cells)

1. Pilot first (E3: 3 seeds × 5 arms = 15 runs) → variance estimate → A0/user
   approves the full cell count before the full phase.
2. 30 independent seeds floor for stochastic experiments (E3); increase only
   with a declared power/CI reason.
3. Paired seeds across compared algorithms (same underlying exponential draws;
   arrival schedule scales as 1/lambda, holdings level-independent).
4. Measured request count (50 per cell) declared before the full campaign.
5. Report replications (runs), not request counts, as the unit; means/sd only
   where appropriate + median/p95/p99 for latency.
6. Wilson intervals for run-level proportions (labeled pooled where request
   counts are pooled); bootstrap over independent run summaries where needed.
7. Exclusion criteria predeclared (§3.4); excluded runs KEPT with reasons.
8. E0/E1/E2/E4/E6 are deterministic or physical-repeat experiments: seed =
   run identity, `random_seed` = null + note in the manifest (pilot precedent)
   — no stochastic inflation claimed.

---

## 7. Reproducibility & gate G10

- **Single command per run (G10):**
  `python3 experiments/campaign/run_campaign.py --catalog EXP-P10-<nn> --seed <s>`
  (E3 adds `--level <A> [--routing <p> --spectrum <p>]`; default cell = the
  declared reference arm) → preconditions (OVS modules FIRST, .env, ONOS
  REST authenticated, QoT worker identity, adapter/emulator reachable —
  fail-hard; a failed precondition never produces a run dir) →
  `RunStore.create` → collect → derived analysis (pre-seal) →
  `build_manifest` (+ workload facts filling C16 nulls; manifest `traffic`
  dict patched post-build — pilot precedent of manifest dict patching) →
  `finalize` (sanitize + SHA256SUMS + seal). FAILED runs keep everything
  + `failure_reason` (Phase 8/9 precedent).
- **Run-id convention:** `p10-e<nn>-s<seed>[-a<level>][-<routing>][-<spectrum>]-<UTC stamp>`
  (run-store-valid charset; unique; corrected re-runs get NEW ids, never
  edits).
- **Catalog ↔ manifest binding:** every run manifest records the catalog ID,
  catalog entry hash (CATALOG.yaml sha256), seed, and the versioned analysis
  script paths + hashes (§9.4 provenance — analysis sidecars record script +
  every raw input's sha256; NO clock values in derived artifacts, so a
  sealed run's derived output reproduces byte-identically from the run dir
  alone).
- **A7-reproduction story (named):** **EXP-P10-000, seed 1.** Command:
  `run_campaign.py --catalog EXP-P10-000 --seed 1`. A7 verifies independently:
  (i) run dir seals + checksums verify; (ii) derived repeatability report
  reproduces byte-identically from the sealed dir alone (reanalysis —
  provenance sidecars pin script + input identities); (iii) QoT metrics +
  route/mode/slot match the catalog run EXACTLY (the system is deterministic
  — exact equality is the expected reproduction result, which is what makes
  E0 the cleanest reproduction vehicle). Deep alternative:
  EXP-P10-004 seed 1 (richer evidence: fault timeline + probe + 3 event
  stores) — distributional, not byte-exact, by design.
- **Prometheus:** honest-empty story stands (config + run-window export
  recorded; no invented series). BD-4 NOT funded (declared).
- **Tests:** `./experiments/tests.sh` (incl. the campaign step) +
  `./observability/tests.sh` stay green (stdlib-only).

---

## 8. Execution footprint estimate (host time, codespaces Docker-in-Docker)

Basis: measured pilot timings (C17: admission wall ≈ 1.1 s serialized; QoT
eval 2-4 ms; restoration run ~38 s incl. probe window) + the workload
arithmetic below. E3 pilot calibrates before the full phase per §10.1.

| Cell | Runs | Est. wall time |
|---|---|---|
| EXP-P10-000 (E0) | 3 | ~10 min |
| EXP-P10-001 (E1) | offline sweep (5 variants × 2 routes) + 5 live submissions | ~40 min |
| EXP-P10-002 (E2) | 5 modes × 2 paths × 5 levels offline + 6 live runs | ~40 min |
| EXP-P10-003 (E3) pilot | 3 seeds × 5 arms | ~45 min |
| EXP-P10-003 (E3) full (A0-gated) | 30 seeds × 5 arms (A=6 reference + A=9 grid) | **~6.5-7.5 h** |
| EXP-P10-004 (E4) | 5 | ~25 min |
| EXP-P10-006 (E6) | offline + 1 harness session | ~1.5 h |
| **Total (Option B)** | | **~9-11 h → one overnight window** |

E3 arithmetic (A=9 grid, per arm): 70 arrivals × 1.67 s mean inter-arrival
(λ=0.6/s) ≈ 117 s pacing + releases absorbed into pacing waits + reset/
store overhead ≈ 2.5-3.5 min/run → 4 arms × 30 seeds ≈ 5-6 h; A=6 reference
(λ=0.4/s, gap 2.5 s) ≈ 3.5-4 min/run → 30 seeds ≈ 1.75-2 h. Dispatch
recommendation "{6, 9} Erlangs + control ≈ 6 h" (A0 brief) is consistent
with this within the measurement uncertainty; the pilot calibrates it.

Stack-swap sequencing is declared in every run's COMMANDS (types 1-3 harness
net requires adapter DOWN — C10; phase8b stack for E4; canonical restore
after; E6 mn session swaps both ways).

---

## 9. Risks & limitations (plan E6 output requirement + general)

1. **Policy degeneracy (W1/C3) — RESOLVED for campaign 1 by BD-2** (A5
   building). Until BD-2 merges, route/policy cells refuse to run (fail
   hard); the Option-A fallback (E1 layers a+b1; E3 defaults-only) remains
   documented and executable without BD.
2. **Single demand pair (W2):** no demand-distribution factor; E3 conclusions
   hold for R1↔R4 only.
3. **Capacity ceiling (W3):** carried load ≤ 8 Erlang-equivalents; heavy-load
   behavior is a loss-system (Erlang-B-like) result, declared as such.
4. **No auto-teardown (W5):** driver-enforced holding; a driver crash leaks
   reservations → run-end leak check + FAILED preservation + reconcile path.
5. **Serialization (W4):** setup latency includes queueing (lab property,
   declared; not comparable to unscheduled literature values); the traffic
   model paces arrivals sequentially and records every pacing delay.
6. **Probe quantization:** 0.1 s cadence → interruption-duration resolution
   ±100 ms (A0-ratified cadence; documented).
7. **Model-scope differences:** E6 compares two models, not truth; mnoptical
   propagation is rule-driven (A2/A3 findings) — residuals are explained,
   limitations paragraph mandatory. The mn session scope is minimal-proven
   (T-R4 ch1, baseline loading) — recorded, follow-up declared.
8. **Poisson/exponential are declared assumptions** (plan-sanctioned starting
   assumption), not validated against any real traffic. **E[hold]=15 s is a
   lab-feasibility split** (Erlang-invariant load; §3.4) — not a measured
   traffic property.
9. **Host variability:** Docker-in-Docker; devcontainer restarts kill OVS
   daemons (brief hard rule: module check before stack work); OVS BTF
   workaround documented (`evidence/environment/codespaces-01/`).
10. **E3 sample size vs wall time:** 30-seed floor × 5 arms ≈ 6.5-7.5 h;
    pilot-first + A0 cell-count ruling manages it.
11. **Variant-model identity (E1 b2/d):** in-process swap of the pipeline's
    `QoTClient` instance + `EXPECTED_TOPOLOGY_SHA256` patch is a declared
    deviation (recorded in manifests; restored afterwards; no production
    file modified). The offline sweep deviation (in-container
    `build_evaluator` instead of per-level `worker_http`) preserves the
    identity chain (same image digest, same constructor, same eqpt file).
12. **In-driver policy patching (E3 cells):** `config.DEFAULT_*_POLICY`
    constants are patched per cell and the manifest's `algorithm_config` is
    collected AFTER the patch (recorded config = used config). If A5's BD-1
    lands a different dispatch surface than the contract's allowlist +
    default-constant reading, the runner's preflight + the recorded slot
    distributions make the mismatch visible (never silent).

### 9.1 Post-execution lessons (added TASK-A6-006, A7 G10 review — F-A7-8)

Written after Campaign 1 execution; these are exactly the lessons §9 (written
pre-execution) could not contain. Addendum style: items 1-12 above unchanged.

13. **Request-id contract boundary trap (F-A7-1/2):** every generated request
    id must satisfy `qot/contract.py` REQUEST_ID_PATTERN (≤64 chars) WITH
    margin — a harness-level contract violation can masquerade as a
    measurement result (campaign 1: 66-char ids → every candidate eval died
    pre-physics → a legitimate-looking 100% BLOCKED_QOT arm). The runner now
    PREFLIGHT-VALIDATES every generated id against the contract regex before
    anything is sent (fail hard pre-flight, never mid-run), and the id
    convention keeps the longest arm at 45 chars (21-char margin).
14. **Pilot-review red flag (F-A7-4, process):** an arm at 100% blocking with
    run-level sd=0.0000 sitting next to a same-route sibling at 0% was waved
    through pilot variance review. Determinism at an extreme, adjacent to a
    contradictory sibling, is a red flag that must be investigated (ledger
    check first) BEFORE the full grid runs — not after.
15. **Systematic-error masking + hard guard (F-A7-3 → TASK-A5-004):**
    `admission.py` swallowed systematic QoT contract violations as per-
    candidate continues → BLOCKED_QOT. A5's hard-guard (merged on
    a0-orchestration, 453d47d) now raises `SystematicQoTError` after
    `SYSTEMATIC_QOT_ERROR_STREAK` (3) consecutive requests with an identical
    error signature, force-records the HALTed request BLOCKED_INVALID (never
    BLOCKED_QOT), and propagates. Campaign-runner interaction (TASK-A6-006
    decision): `Driver.submit` calls `AdmissionPipeline.run` IN-PROCESS, so
    the exception lands in `e3_traffic_run`'s generic catch-all → clean
    FAILED seal with the full diagnostic as `reason` + rc=1 → driver HALT.
    That is the A0-preferred handling; no runner-side special case was added
    (zero new code; identical behaviour with or without the guard merged).
16. **Tooling boundaries are documented, not silently assumed (F-A7-5/7):**
    `reanalyze.py` covers the event+measurement schema only — E3 sealed-dir-
    alone reanalysis is owned by `e3_blocking.py` (boundary noted in the
    script docstring). E4's p95 on n=5 equals the max: distributional
    reference only, never a tail estimate (Phase 11 constraint).

---

## 10. What execution needs from A0 (approval checklist — REVISION 2)

1. Core set approval (E0/E1/E2/E3-B/E4/E6 IN; E5/E7 OUT; §2 table).
2. E3 level set {6, 9} + arm structure (A=6 reference + A=9 full grid) +
   pilot 3×5 → full 30-seed ruling — §3.4/§6.
3. E[hold]=15 s revision (measured justification §3.4; Erlang-invariant) —
   §5.
4. Build deltas: BD-1/BD-2 = A5 building (contract TASK-A5-003); BD-3
   campaign 2; BD-4 NOT funded — §4.
5. Declared deviations: variant-worker in-process swap (E1 b2/d),
   in-container sweep executor (E1a/E2/E6), in-driver policy patching (E3
   cells), E6 minimal mn session scope — §9 items 11-12 + §3.6.
6. A7-reproduction target EXP-P10-000 seed 1 — §7.

NO campaign runs and NO `evidence/runs/` writes happen under TASK-A6-004.