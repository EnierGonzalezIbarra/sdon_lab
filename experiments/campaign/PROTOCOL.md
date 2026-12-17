# PROTOCOL.md — Phase 10 experimental campaign protocol (DESIGN, TASK-A6-003)

Status: **DESIGN ONLY — awaiting A0 + user approval before any execution.**
Owner: A6. Branch: `a6-campaign-design`. Machine-readable companion:
`CATALOG.yaml` (this file explains; the catalog is authoritative for IDs,
levels, seeds, run counts).

Plan source: `sdon_ai_agent_handoff_plan.md` §Phase 10 (E0-E7, §10.1
replication/statistics, §10.2 protocol files, gate G10). Plan guidance honored
verbatim: *"The first scientific campaign should focus on a small number of
well-controlled questions rather than many loosely specified demonstrations."*

---

## 1. Capability baseline (the crux — every claim below cites code/evidence)

Every protocol claim maps to what the lab ACTUALLY does. Verified 2026-12-17
against `e46287d`:

| # | Capability | Status | Evidence |
|---|---|---|---|
| C1 | Topology: diamond R1-R2-R3-R4, 4 loop-free R1↔R4 paths (2 two-span: via-r2 `R1-R2-R4`, via-r3 `R1-R3-R4`; 2 three-span), 8 × 50 GHz slots 191.35-191.70 THz, 1 slot/lightpath, guard-band `contiguous_raster_no_extra_guard_band` | EXISTS | `orchestrator/config.py` (grid block); `orchestrator/topology_model.py candidate_paths()` (enumeration verified live: 4 paths, hops 2/2/3/3) |
| C2 | Adapter route table: **only T-R1↔T-R4** (both directions); via-r3 reachable ONLY as an explicit route variant | EXISTS (limitation) | `config.ADAPTER_ROUTES` (4 keys); `adapters/onos/lab_adapter.py ROUTES` |
| C3 | **Normal-admission provisionability: via-r2 ONLY.** `is_provisionable()` (no variant) matches canonical keys only → K_config=3 yields K_effective=1. Both routing policies therefore select via-r2 identically in normal admission; the occupancy/margin cost terms are unobservable there | VERIFIED (limitation) | `topology_model.is_provisionable()`; pilot run ledger row `CANDIDATES_COMPUTED K_config=3 loop_free=4 provisionable=1 K_effective=1` (`evidence/runs/p9-pilot-20261217T113130Z`) |
| C4 | Adapter: single-lightpath serialization (one provisioning at a time, `serialized_provisioning()` lock); fault modes `none/sb_down/timeout/mid_fail` (TEST-ONLY POST /faults); POST /paths accepts optional `route` variant suffix | EXISTS | `adapters/onos/lab_adapter.py` (fault modes + ROUTES + route param); `admission.py` step 9 |
| C5 | QoT worker: serialised (~2-4 ms/eval, lock enforced), loads topology via CLI `--topology` (variant artifacts loadable without code change), identity gate compares worker-declared hashes vs `config.EXPECTED_*` | EXISTS (variant seam) | `qot/worker_http.py` docstring + `--topology` arg; `config.py` identity constants; `admission.py` stale-worker gate |
| C6 | Routing policies: BOTH `shortest_path` + `qot_aware_k` implemented; declared cost formula `hop_count + 1.0×occupancy_fraction + margin_term` (nulls-semantic) | EXISTS | `routing.py select()/cost()`; `config.cost_formula_documentation()` |
| C7 | Slot policies: **`first_fit` ONLY.** `SLOT_POLICIES = (SLOT_FIRST_FIT,)`. Least-loaded does NOT exist (plan E3 asks for it) | MISSING → BD-1 | `config.py` lines 32-35; `routing.first_fit_slot()` |
| C8 | Modes: 5 declared (`QPSK-32GBd`, `QPSK-32GBd-RX`, `QPSK-32GBd-RX-HS`, `QAM16-32GBd`, `QAM16-32GBd-RX`), first-feasible admission order = MODE_ORDER; per-request fixed mode supported | EXISTS | `config.MODE_ORDER/MODE_ALLOWLIST`; `evidence/phase6/MODES.md`; `admission.py _select()` + `ServiceRequest.mode` |
| C9 | Admission policy thresholds (declared, per-request override mechanism): min_q_margin 0.0 dB, max_pre_fec_ber 0.068, min_osnr 11.0 dB, rx window −35..+5 dBm | EXISTS | `config.POLICY`; `ServiceRequest.policy` → effective policy recorded per request |
| C10 | Fault primitives: type 1 span cut (WSS cross-connect removal, L-R2-R4 = F-P8-001), type 2 EDFA impairment (mock_amp_gain_adjust), type 3 node reset, type 4 control-channel (adapter NB). Types 1-3 need the harness-owned mn net (adapter DOWN — OVS bridge namespaces); type 4 runs against the live adapter | EXISTS | `experiments/fault_inject.py` (architecture docstring); `experiments/instances/F-P8-001..005.json` |
| C11 | Restoration: A5 pipeline — detect (0.5 s × 2 confirm), QoT-evaluated via-r3 alternate, transactional reservation, probe-verified recovery edge, no-preemption; 7-point t_* measurement timeline | EXISTS (proven) | `orchestrator/restoration.py`; `evidence/phase8b/20261217T031735Z`; Phase 9 pilot (reproduced: detection 500.29 vs 500.299 ms) |
| C12 | Hold time: `hold_time_s` declared + validated (≥1 s) but **NO automatic tear-down** ("Phase 8+ concern") — releases must be driven explicitly | MISSING (driver-enforced) | `config.py` lines 163-169; `orchestrator/cli.py release` |
| C13 | Blocking classification: pipeline terminal states BLOCKED_NO_ROUTE / BLOCKED_QOT / BLOCKED_SPECTRUM / BLOCKED_INVALID / PROVISION_FAILED with honest labels (e.g. spectrum exhaustion vs QoT never asked) | EXISTS | `admission.py _select()` + step 8 |
| C14 | Evidence subsystem: run-store (immutable dirs, auto-manifests, SHA256SUMS, seal), canonical events + 4 normalizers, sanitization, versioned reanalysis, DATA_DICTIONARY §2 campaign metric definitions | EXISTS (Phase 9, merged; G9 closed) | `observability/`; `evidence/phase9/` |
| C15 | Cross-model material: GNPy pinned 3.0.1 worker (identity-verified); mnoptical monitors report osnr + gosnr per channel; A4 spike already produced sensitivity + dynamic-state raw evidence | EXISTS | `qot/`; `emulation/diamond_runtime.py get_monitor_values()`; `evidence/spikes/gnpy-v3/{sensitivity,dynamic-state}/` |
| C16 | Manifest traffic fields: `generation_model`, `arrival_process`, `holding_time_distribution`, `demand_size_distribution`, `offered_load` = explicit nulls awaiting Phase 10 | NULLS → filled by §5 workload model | Phase 9 manifest (`traffic.*` nulls; `evidence/phase9/manifest-coverage.txt`) |

**Consequences the design must respect (evidence-based, not assumed):**

- **W1 — policy degeneracy (C3):** in normal admission, `shortest_path` and
  `qot_aware_k` are behaviorally identical (one provisionable candidate). Any
  experiment claiming to compare routing policies in normal admission would be
  a phantom experiment. Policy comparison is real ONLY in (a) the restoration
  context (via-r3 variant), (b) after BD-2, or (c) at the QoT-evaluation layer
  (scoring both routes against the declared cost function offline).
- **W2 — single demand pair (C2):** no demand source/destination distribution
  factor exists. E3's "demand distribution" factor is OUT (declared).
- **W3 — capacity ceiling (C1+C3):** 8 slots on via-r2 links = max 8 concurrent
  services under current admission. Carried load cannot exceed that (declared
  in the workload model).
- **W4 — serialization (C4+C5):** provisioning is serial; setup latency includes
  queueing behind in-flight provisioning. Declared as a lab property, never
  hidden.
- **W5 — no auto-teardown (C12):** holding-time expiry must be enforced by the
  campaign driver (explicit releases). A crashed driver leaks reservations —
  run-end leak check mandatory (A5 suite step-07-leak precedent).

---

## 2. Experiment selection + justification (plan guidance: small, well-controlled)

Catalog IDs `EXP-P10-<nn>` map 1:1 to plan experiments E0-E7 (nn = plan number;
registered in `experiments/README.md`). Full detail in `CATALOG.yaml`.

| Catalog ID | Plan exp | Decision | Question (plan) | One-line justification |
|---|---|---|---|---|
| `EXP-P10-000` | E0 | **IN** | Stable, known service setup + consistent QoT? | Cheapest way to prove lab repeatability; doubles as the G10/A7-reproduction vehicle; every step exists (C5, C8, C11-adjacent). E0 steps 4-5 (cross-model) delegated to EXP-P10-005, declared. |
| `EXP-P10-001` | E1 | **SIMPLIFIED IN** | Does QoT-aware routing avoid physically-infeasible paths? | Strongest real candidate, but W1 forces a redesign: offline QoT sweep (both routes × impairment, real worker, variant artifacts) + live BLOCKED_QOT verification + restoration-side RESTORE_FAILED check. Full live policy comparison = BD-2 (campaign 2). |
| `EXP-P10-002` | E2 | **SIMPLIFIED IN** | How does adaptive mode selection affect reach + spectral efficiency? | 5 modes + first-feasible order exist (C8); feasibility boundary via the SAME impairment-sweep seam as E1 (no new deltas). The "blocking" leg of E2's question is E3 territory — declared out here. |
| `EXP-P10-003` | E3 | **SIMPLIFIED IN (Option A)** / full grid deferred | How does blocking scale with offered traffic? | Seeded Poisson + exponential holding + warm-up + replications are all implementable in the driver (no orchestrator change). BUT: least-loaded (C7) and policy comparison (W1/W2) are not. Option A = offered-load sweep under declared default policies (K_effective=1 documented; shortest_path kept as an empirical equivalence control at one level). Option B (full grid) waits for BD-1+BD-2. A0 rules. |
| `EXP-P10-004` | E4 | **SIMPLIFIED IN** | How quickly/reliably are services restored after a fiber cut? | Single cut link (L-R2-R4, F-P8-001) + single affected service + 5 independent physical runs: zero build deltas (A5 driver + phase8b stack + pilot precedent, all proven). Multi-service / multi-link = BD-3 (campaign 2). |
| `EXP-P10-005` | E5 | **OUT** | Can QoT workflow reject/reroute after amplifier degradation? | The impairment surface does not exist end-to-end: type-2 setgain lives only in the harness-owned mn net (adapter DOWN — two nets cannot coexist, C10); the QoT model is a static artifact; the adapter exposes NO gain HTTP surface (A3 finding: REST /setgain dead code). A "degraded amplifier → live QoT recalc → live reroute" loop is unimplementable without new production code. E1's sweep answers the QoT-side question cheaper; F-P8-002 injection evidence already exists (Phase 8). Revisit if a setgain HTTP surface or model-refresh mechanism lands. |
| `EXP-P10-006` | E6 | **IN** | How closely do GNPy and mnoptical agree; sensitivity to physical assumptions? | Offline-capable (C15): both models derive from the SAME canonical fixture via the converters; A4 spike priors exist (sensitivity + dynamic-state raw JSONs). Cheap, scientifically valuable, and it is the honest place for the cross-model comparison E0 steps 4-5 hand off. |
| `EXP-P10-007` | E7 | **OUT** | Scale-out (topology size / request rate) | Topology is the fixed diamond-v1 fixture behind an identity-hash chain (topology sha → worker identity → orchestrator expectations, C5). Scale-out = new fixture + full re-derivation (A2 topology work), not a campaign run. Plan itself: "optional after core results". |

**Core set = 6 runs-groups (E0, E1, E2, E3-A, E4, E6), 5 IN/SIMPLIFIED-IN + 2
declared OUT.** This is deliberately small: every question maps to verified
capabilities; every gap is an explicit build delta, never a phantom capability.

---

## 3. Per-experiment protocols

Common to ALL experiments: single-command start (§7); run-store lifecycle
(create → collect → manifest → reanalyze → finalize; FAILED preserved with
reason); every metric bound to a DATA_DICTIONARY definition (dictionary refs
below + in CATALOG.yaml); seeds declared per catalog entry; sanitization at
finalize; provenance sidecars for every derived artifact (§9.4).

### 3.1 EXP-P10-000 (E0) — Baseline & repeatability

- **Inputs (fixed):** demand T-R1→T-R4, directionality bidirectional, mode
  `QPSK-32GBd-RX` (detailed_rx — produces q_margin + pre_fec_ber, the richest
  metric set), slot 1 explicit, K=3, hold_time 3600 s (released at run end).
- **Procedure per seed:** `reset` (fresh-state guard) → stack precondition →
  submit fixed demand → record (route, mode, slot, QoT metrics, setup latency)
  → ONOS topology/intent + emulator dataplane snapshots → release → repeat.
  3 seeds = 3 independent repetitions (fresh run each; the system is
  deterministic, so repetition tests LAB-STATE repeatability, not RNG).
- **Metrics (dictionary-bound):** QoT metrics osnr_db (§1.1), gsnr_db (§1.2),
  pre_fec_ber (§1.3), q_margin_db (§1.4), received_power_dbm (MODES.md window);
  setup latency (§2.4: request created_utc → adapter PROVISIONED + emulator
  verified); repeatability = exact-equality report across seeds.
- **Pass/fail per run:** integrity (checksums, schema validation) PASS/FAILED;
  scientific criterion: all 3 seeds identical on (route, mode, slot, QoT
  metrics) — a mismatch is a FINDING (recorded, run not relabeled).
- **Evidence:** run dir per seed; `raw/` submit.json + adapter/emulator
  snapshots + ledger rows; `derived/repeatability-report.json` (versioned
  analysis script `experiments/campaign/analysis/e0_repeatability.py`).
- **Build deltas:** none. **Footprint:** ~3 min/seed.

### 3.2 EXP-P10-001 (E1) — Impairment-aware routing (SIMPLIFIED per W1)

Three layers, each mapped to real capability:

- **Layer (a) — offline QoT feasibility sweep (core).** Variant topology
  artifacts: canonical fixture → declared impairment deltas on span L-R2-R4
  (the via-r2 carrier span): `fiber_loss +0.0/+2.0/+4.0/+6.0/+8.0 dB` (declared
  increments; A4 spike precedent used +0.1 dB/km and EDFA NF +2 dB — recorded
  in `evidence/spikes/gnpy-v3/sensitivity/`). Generator
  `experiments/campaign/make_variant_model.py` (protocol task, A6-owned)
  emits variant `network.json` + a delta record. Evaluation through the REAL
  pinned worker: `python -m qot.worker_http --topology <variant>` on a scratch
  port; the campaign driver points `ORCH_QOT_WORKER`/in-process client at it
  and patches `config.EXPECTED_TOPOLOGY_SHA256` IN-PROCESS (A5/pilot
  in-process precedent) — **the deviation (variant model identity) is recorded
  in every run manifest; no production file is modified.** For each level:
  evaluate via-r2 AND via-r3 (both are valid QoT candidates; provisionability
  is an admission-layer concept) × both routing policies scored against the
  declared cost function (C6) → route-choice table, feasibility boundary
  (q_margin < 0 crossing), QoT-blocking prediction.
- **Layer (b) — live admission BLOCKED_QOT verification.** At sweep levels
  where via-r2 is predicted infeasible: submit via the real pipeline → expect
  terminal BLOCKED_QOT ("no candidate passed QoT + declared policy") → verify
  the rejected path is ABSENT from ONOS intents + emulator active state
  (plan E1 step 6 — snapshots before/after).
- **Layer (c) — restoration-side check (optional, cheap).** With the variant
  worker (impaired via-r3 model) + live stack + F-P8-001 cut: restoration's
  QoT-evaluated alternate rejects via-r3 → terminal RESTORE_FAILED with clean
  state (A5 `run-restore-failed` primitive). This exercises QoT-aware routing
  in the ONLY context where two routes are provisionable today (W1).
- **Metrics:** feasibility per (route, level) (§1.4 q_margin, §1.1 osnr);
  route-choice table (cost function components: hop/occupancy/margin, C6);
  QoT blocking rate (denominator = declared requests, §2.2 rule fixed in §6);
  path stretch for any cross-route outcome (§2.3); setup latency (§2.4).
- **Pass/fail:** run integrity PASS/FAILED; prediction-vs-pipeline mismatches
  recorded as findings (honest, never relabeled).
- **Evidence:** variant artifacts + delta records in `inputs/model-variants/`;
  per-level evaluation JSONs in `raw/qot-sweep/`; analysis
  `experiments/campaign/analysis/e1_sweep.py` → `derived/route-choice-table.csv`
  + `derived/feasibility-boundary.json`.
- **Build deltas:** none for (a)+(b)+(c) (protocol tasks only). BD-2 (below)
  unlocks full live policy comparison — campaign 2.

### 3.3 EXP-P10-002 (E2) — Modulation adaptation (SIMPLIFIED)

- **Inputs:** the 5 declared modes (C8). Fixed-mode runs: `--mode <m>` for each
  of the 5; adaptive runs: `mode=None` (first-feasible over MODE_ORDER — the
  lab's declared adaptive semantics). Paths: via-r2 live (baseline + the E1
  degraded levels reusing its variant artifacts); via-r3 via the offline
  evaluation seam (declaring: via-r3 is NOT provisionable in normal admission,
  C3).
- **Procedure:** for each (mode, path, impairment level): QoT evaluation →
  record feasibility + metrics vs declared POLICY thresholds (C9: min_q_margin
  0.0, max_pre_fec_ber 0.068, min_osnr 11.0, rx window −35..+5). Adaptive runs:
  verify the selected mode equals the first feasible in MODE_ORDER (cross-check
  against the fixed-mode table).
- **Metrics:** mode feasibility table (reach-vs-mode); spectral efficiency =
  bit rate per slot (64 Gb/s QPSK / 128 Gb/s QAM16 per 50 GHz slot — declared
  arithmetic, MODES.md; resource consumption = 1 slot/service always, C1);
  q_margin/osnr/pre_fec_ber (§1.1-§1.4); setup latency (§2.4) for the live
  subset.
- **Out (declared):** the "blocking" leg of E2's question (needs contention →
  E3); fixed QPSK vs fixed 16-QAM vs adaptive comparison across LOAD levels.
- **Pass/fail:** integrity; adaptive selection must match the first-feasible
  prediction (mismatch = finding).
- **Build deltas:** none (shares E1's seam). **Footprint:** ~40 min.

### 3.4 EXP-P10-003 (E3) — Contention & blocking (Option A for campaign 1)

- **Question (reduced, honest):** how does blocking scale with offered traffic
  under the declared default policies (qot_aware_k + first_fit, K_effective=1
  documented per W1/C3)? The plan's full factor grid (routing × spectrum
  policies) requires BD-1 + BD-2 → **Option B, campaign 2, A0 ruling.**
- **Control cell:** `shortest_path` at one load level — predicted behaviorally
  identical to qot_aware_k under K_effective=1 (W1); empirical equivalence is
  itself a finding (it proves the degeneracy claim on real runs).
- **Workload:** §5 model (seeded Poisson arrivals + exponential holding,
  declared once). Load levels (Erlangs, §2.1): **{3, 6, 9, 12}** straddling the
  8-slot capacity ceiling (W3): λ = A/E[holding] = A/60 s → {0.05, 0.10, 0.15,
  0.20} req/s. Single demand class R1↔R4 (W2 declared), mode = first-feasible
  (baseline impairment — QoT blocking expected ≈ 0; any QoT block is a finding).
- **Per-seed procedure:** reset → warm-up 50 arrivals (excluded; length
  recorded — plan §E3 step 3) → measured interval = fixed 250 requests
  (declared before running — §10.1) → driver enforces holding-time expiry via
  explicit releases (W5) → run-end leak check (zero live reservations/services
  beyond declared ones — A5 step-07 precedent) → release all → finalize.
- **Blocking counting rule (FIXED here, refines DATA_DICTIONARY §2.2):** the
  pipeline gives each request exactly ONE terminal state (C13), so categories
  are mutually exclusive by construction: category = terminal state;
  total blocking = blocked/offered; sum of categories = total blocking (the
  §2.2 "sum can exceed total" case cannot arise in this lab — declared, with
  the reason). Provisioning failure = PROVISION_FAILED terminal (reservation
  rolled back); no-route = BLOCKED_NO_ROUTE (both sub-kinds: no loop-free path
  AND feasible-but-not-adapter-realizable, distinguished by the recorded
  reason string).
- **Metrics (all dictionary-bound):** total / QoT / spectrum / no-route
  blocking probability + provisioning failure rate (§2.2, rule above);
  setup latency mean/median/p95/p99 (§2.4 + §10.1 percentile rule — includes
  serialization queueing, W4, declared); link/slot utilization (reserved slots
  per link / 8, sampled at every reservation + release event — declared
  sampling rule); accepted traffic + carried load in Erlangs (§2.1:
  carried = admitted_fraction × offered Erlangs).
- **Replication/statistics (§10.1):** pilot first — 3 seeds (1001-1003) per
  level → variance review → A0/user decides measured cell count; full phase
  floor = 30 independent seeds (1001-1030) per cell. Paired-seed mechanism
  declared (same seed = identical arrival sequence across cells — used by
  Option B and the control cell). Each RUN is the independent unit (requests
  within a run are never treated as independent); Wilson intervals for
  run-level proportions; exclusion criteria predeclared: (i) run-dir integrity
  failure, (ii) driver crash mid-window (FAILED runs preserved, excluded from
  statistics WITH reason, never deleted).
- **Pass/fail per run:** integrity + warm-up recorded + leak check clean.
- **Evidence:** `raw/arrivals.csv` (seeded, replayable), `raw/outcomes.csv`
  (terminal state + reason per request), reservation snapshots, ledger rows;
  analysis `experiments/campaign/analysis/e3_blocking.py` →
  `derived/blocking-breakdown.csv` + `derived/latency-percentiles.json`.
- **Build deltas:** Option A: none. Option B: BD-1 + BD-2 (below).

### 3.5 EXP-P10-004 (E4) — Fiber cut & restoration (SIMPLIFIED)

- **Inputs:** single cut link L-R2-R4 (F-P8-001 — the proven primitive, C10/C11);
  single affected service (baseline via-r2, declared mode QPSK-32GBd-RX, slot 1);
  phase8b stack (A5 precedent) + A5 driver in-process (Phase 9 pilot precedent:
  `EVIDENCE_ROOT` redirect + in-process import; read-only reuse).
- **Procedure per seed:** reset → stack up → baseline service (E0-style submit)
  → probe warm-up → inject F-P8-001 → detect (500 ms × 2 confirm) → QoT
  alternate via-r3 → provision → probe-verified recovery edge → confirm →
  clear → snapshots → teardown. 5 independent physical runs (fresh stack each;
  no RNG consumed — "seeds" s1..s5 are run-identity labels; manifest
  random_seed = null + note, pilot precedent).
- **Metrics:** the 7-point t_* timeline + derived intervals (§2.5: detection,
  computation, restoration provisioning, total restoration — mono_ns-only
  arithmetic); service_interruption_duration from the PROBE (0.1 s cadence
  quantization declared, §3.2 DD); restoration success rate (A5 criteria
  R-1..R-3); affected-service count (= 1, declared); path stretch = 4/3
  (§2.3 reference case); no-restoration baseline = the baseline case outputs
  (plan E4 step 6 — control, zero-cost).
- **Pass/fail per run:** A5 criteria R-1..R-3 are the run's pass criteria; a
  failed restoration is preserved as FAILED evidence with reason (never hidden,
  Phase 8/9 precedent).
- **Out (declared, campaign 2):** multi-service sets, multiple cut links
  (L-R1-R2, L-R1-R3, L-R3-R4), load variation → BD-3 (A6-owned driver
  generalization, no A0 build ruling needed beyond protocol approval).
- **Evidence:** pilot run dir shape (proven): measurement.json, probe CSV,
  canonical events from 3 stores, fault citations, manifest; analysis
  `experiments/campaign/analysis/e4_restoration.py` →
  `derived/restoration-timeline.csv` (5 runs → distribution).
- **Build deltas:** none for the core set. **Footprint:** ~5 min/seed.

### 3.6 EXP-P10-006 (E6) — Model consistency & sensitivity

- **Inputs (matched as far as both tools permit, plan E6 step 2):** path set =
  {via-r2, via-r3} × {both directions} (the adapter-realizable set; single-span
  intra-diamond paths are NOT adapter-realizable — declared limitation, plan
  asks for single-span paths: the honest mapping is the two canonical routes +
  their span-level monitors). Modes: all 5. Spectral loading: {baseline, 1
  active, 3 active channels} (A4 dynamic-state spike precedent).
- **GNPy side:** pinned worker 3.0.1 (identity-verified), declared requests →
  osnr_db/gsnr_db/q_margin/pre_fec_ber (§1.1-§1.4 definitions, reference
  bandwidth 0.1 nm declared).
- **mnoptical side:** harness-owned mn net (fault_inject architecture: adapter
  DOWN, same generated artifact — single source of truth), equivalent
  lightpaths, monitor reads (osnr + gosnr per channel, T-R4 ch1 + intermediate
  monitors).
- **Matched-parameter provenance:** both models derive from the SAME canonical
  fixture via `topology/converters/{to_gnpy,to_mnoptical}.py` — declared in the
  run manifest; residual differences = model-scope differences (plan E6 step 5:
  explained, e.g. mnoptical rule-driven propagation vs GNPy span integration;
  OSNR reference-bandwidth conventions).
- **Sensitivity (plan E6 step 6, one-at-a-time):** EDFA NF +2 dB, fiber loss
  +0.1 dB/km (spike precedents exist), receiver SNR refs (the -HS synthetic
  mode family, MODES.md). GNPy side: variant artifacts (E1 seam). mnoptical
  side: setgain mechanism (F-P8-002 precedent: −4 dB → gOSNR 26.799→24.541,
  `evidence/phase4/02-faults/fault-impairment.json`).
- **Outputs (plan E6):** cross-model scatter + residual/error table +
  sensitivity deltas + **limitations paragraph** (this doubles as the campaign
  limitations source, §9).
- **Pass/fail:** integrity; no pass criterion on agreement (the question IS the
  measurement — a large residual is a result, not a failure).
- **Build deltas:** none (protocol tasks: comparison harness
  `experiments/campaign/analysis/e6_crossmodel.py`, A6-owned). **Footprint:**
  ~1.5 h incl. one harness session with stack swap.

---

## 4. Build deltas (explicit; A0 rules on each)

| ID | What | Why needed | Owner (proposed) | Blocks |
|---|---|---|---|---|
| **BD-1** | `least_loaded` slot policy: `routing.py` + `config.SLOT_POLICIES` + tests. Proposed formula (to be declared before implementation, plan §7.3 rule): pick the path maximizing the MINIMUM free-slot count over the path's links; tie-break = first_fit slot order. ~30 lines + suite. | Plan E3 factor "spectrum: First-Fit and least-loaded (with formula documented)"; C7 shows it does NOT exist | A5 (orchestrator-owned) or A6 with A0 approval | E3 Option B only — NOT campaign 1 |
| **BD-2** | Thread route-variant through normal admission: selection passes `route_variant` → `adapter_client.submit_path(route=...)` (adapter POST /paths ALREADY accepts the param, C4); `ADAPTER_ROUTES`/provisionability semantics declared. | W1: without it, via-r3 is unprovisionable in normal admission → E1/E3 policy comparison is structurally degenerate | A5 | E1 full-policy layer + E3 Option B — campaign 2 |
| **BD-3** | Multi-service restoration driver generalization (N affected services, multiple cut links, load variation). | E4 expansion beyond the proven single-cut core | A6 (experiments/campaign/, mine) | E4 expansion only — campaign 2 |
| **BD-4** | Prometheus scrape-target wiring (compose/infra) + metric-set declaration. | Current: no targets (A1 foundation state) → honest-empty exports; optional upgrade | A1 (infra-owned) | Nothing — honest-empty is acceptable (declared) |

**Protocol-owned tasks (A6, inside `experiments/campaign/`, no A0 build
ruling needed — they are part of protocol approval):** campaign runner
(`run_campaign.py`), variant-model generator (`make_variant_model.py`),
workload sampler (`workload.py`), analysis scripts (`analysis/*.py`), CATALOG
validation (`validate_catalog.py` — stdlib, in tests.sh battery).

---

## 5. Workload model (fills the manifest's null traffic fields — C16)

Declared ONCE here, reused by every experiment that generates traffic
(E3 primarily; E0/E2 fixed demands are declared as the degenerate case):

| Manifest field | Declared value |
|---|---|
| `traffic.generation_model` | `campaign-p10-v1` — `experiments/campaign/workload.py` (stdlib `random.Random(seed)`; no new deps) |
| `traffic.arrival_process` | Poisson: inter-arrival ~ Exp(1/λ); λ = offered_load / mean_holding_s per declared level. Sequential arrival pacing: the driver awaits each admission result before the next arrival; admission-overlap delays are RECORDED (W4 honesty), not hidden |
| `traffic.holding_time_distribution` | Exponential, mean 60 s (declared), lower-truncated at MIN_HOLD_TIME_S = 1 s; expiry enforced by DRIVER-INITIATED release (W5: the lab has no auto-teardown, C12) |
| `traffic.demand_size_distribution` | Single class: T-R1↔T-R4 bidirectional, 1 slot/lightpath (C1), mode = first-feasible (E3) or declared fixed (E0/E2); ceiling 8 concurrent services (W3) |
| `traffic.offered_load` | Erlangs = λ × E[holding] (§2.1 declared definition); levels per catalog (E3: {3, 6, 9, 12}) |
| warm-up policy | First 50 arrivals excluded from measurement; length recorded in the run manifest (plan §E3 step 3) |
| measured interval | Fixed 250 requests per seed (declared before any full run — §10.1) |
| seeds | E3: pilot 1001-1003, full 1001-1030 (30-seed floor, §10.1); paired-seed mechanism declared (same seed = same arrival sequence across cells) |

Erlangs support: the Poisson+exponential model SUPPORTS Erlangs (§2.1
condition met) — no alternative unit needed.

---

## 6. Statistics & replication (plan §10.1, binding for all stochastic cells)

1. Pilot first (E3: 3 seeds) → variance estimate → A0/user approves the full
   cell count before the full phase.
2. 30 independent seeds floor for stochastic experiments (E3); increase only
   with a declared power/CI reason.
3. Paired seeds across compared algorithms (same arrival sequence).
4. Measured request count (250) declared before the full campaign.
5. Report replications (runs), not request counts, as the unit; means/sd only
   where appropriate + median/p95/p99 for latency.
6. Wilson intervals for run-level proportions; bootstrap over independent run
   summaries where needed.
7. Exclusion criteria predeclared (E3 §3.4); excluded runs KEPT with reasons.
8. E0/E1/E2/E4/E6 are deterministic or physical-repeat experiments: seed =
   run identity, `random_seed` = null + note in the manifest (pilot precedent)
   — no stochastic inflation claimed.

---

## 7. Reproducibility & gate G10

- **Single command per run (G10):**
  `python3 experiments/campaign/run_campaign.py --catalog EXP-P10-<nn> --seed <s>`
  → preconditions (OVS modules, .env, ONOS REST, QoT identity, images — pilot
  battery, fail-hard) → `RunStore.create` → collect → `build_manifest`
  (+ workload facts filling C16 nulls) → `reanalyze.py` → `report.md` →
  `finalize` (sanitize + SHA256SUMS + seal). FAILED runs keep everything
  + `failure_reason` (Phase 8/9 precedent).
- **Run-id convention:** `p10-e<nn>-s<seed>-<UTC stamp>` (run-store-valid
  charset; unique; corrected re-runs get NEW ids, never edits).
- **Catalog ↔ manifest binding:** every run manifest records the catalog ID,
  catalog entry hash (CATALOG.yaml sha256), seed, and the versioned analysis
  script paths + hashes (§9.4 provenance).
- **A7-reproduction story (named):** **EXP-P10-000, seed 1.** Command:
  `run_campaign.py --catalog EXP-P10-000 --seed 1`. A7 verifies independently:
  (i) run dir seals + checksums verify; (ii) derived repeatability report
  reproduces byte-identically from the sealed dir alone (reanalysis); (iii)
  QoT metrics + route/mode/slot match the catalog run EXACTLY (the system is
  deterministic — exact equality is the expected reproduction result, which is
  what makes E0 the cleanest reproduction vehicle). Deep alternative:
  EXP-P10-004 seed 1 (richer evidence: fault timeline + probe + 3 event
  stores) — distributional, not byte-exact, by design.
- **Prometheus:** honest-empty story stands (config + run-window export
  recorded; no invented series). BD-4 optional.
- **Tests:** `./experiments/tests.sh` + `./observability/tests.sh` stay green
  (catalog validation added to the experiments battery; stdlib-only).

---

## 8. Execution footprint estimate (host time, codespaces Docker-in-Docker)

| Cell | Runs | Est. wall time |
|---|---|---|
| EXP-P10-000 (E0) | 3 | ~10 min |
| EXP-P10-001 (E1) | offline sweep + 2-3 live verification runs | ~35 min |
| EXP-P10-002 (E2) | ~20 eval points + 2 live runs | ~40 min |
| EXP-P10-003 (E3) pilot | 3 seeds × 4 levels | ~25 min |
| EXP-P10-003 (E3) full (A0-gated) | 30 seeds × 2 levels (+ control) | ~6 h (30×4 = ~12 h) |
| EXP-P10-004 (E4) | 5 | ~25 min |
| EXP-P10-006 (E6) | offline + 1 harness session | ~1.5 h |
| **Total (Option A, 2 full levels)** | | **~8-9 h → one overnight window** |

Stack-swap sequencing is declared in every run's COMMANDS (types 1-3 harness
net requires adapter DOWN — C10; phase8b stack for E4; canonical restore after).
Basis: measured pilot timings (provisioning leg ~1-2 s serialized; QoT eval
2-4 ms; restoration run ~38 s incl. probe window; E3 pilot calibrates before
the full phase per §10.1).

---

## 9. Risks & limitations (plan E6 output requirement + general)

1. **Policy degeneracy (W1/C3):** routing-policy comparison is unobservable in
   normal admission until BD-2; campaign 1 reports this as a MEASURED property
   (control cell), not papered over.
2. **Single demand pair (W2):** no demand-distribution factor; E3 conclusions
   hold for R1↔R4 only.
3. **Capacity ceiling (W3):** carried load ≤ 8 Erlang-equivalents; heavy-load
   behavior is a loss-system (Erlang-B-like) result, declared as such.
4. **No auto-teardown (W5):** driver-enforced holding; a driver crash leaks
   reservations → run-end leak check + FAILED preservation + reconcile path.
5. **Serialization (W4):** setup latency includes queueing (lab property,
   declared; not comparable to unscheduled literature values).
6. **Probe quantization:** 0.1 s cadence → interruption-duration resolution
   ±100 ms (A0-ratified cadence; documented).
7. **Model-scope differences:** E6 compares two models, not truth; mnoptical
   propagation is rule-driven (A2/A3 findings) — residuals are explained,
   limitations paragraph mandatory.
8. **Poisson/exponential are declared assumptions** (plan-sanctioned starting
   assumption), not validated against any real traffic.
9. **Host variability:** Docker-in-Docker; devcontainer restarts kill OVS
   daemons (brief hard rule: module check before stack work); OVS BTF workaround
   documented (`evidence/environment/codespaces-01/`).
10. **E3 sample size vs wall time:** 30-seed floor × cells ≈ 6-12 h; pilot-first
    + A0 cell-count ruling manages it.
11. **Variant-model identity patching (E1/E2):** in-process patch of
    `EXPECTED_TOPOLOGY_SHA256` is a declared deviation (recorded in manifests);
    fallback if A0 prefers zero patching: direct `QoTEvaluator` use (no HTTP
    identity gate) — same numbers, weaker "real worker" claim.

---

## 10. What execution needs from A0 (approval checklist)

1. Core set approval (E0/E1/E2/E3-A/E4/E6 IN; E5/E7 OUT; §2 table).
2. E3 Option A vs Option B (BD-1 + BD-2 build vs reduced question) — §3.4.
3. E3 load levels {3, 6, 9, 12} + warm-up 50 + measured 250 + 30-seed floor —
   §5/§6.
4. Build deltas BD-1..BD-4: rule on each (owner + campaign timing).
5. Variant-model identity patching deviation (E1/E2) — §9 item 11.
6. A7-reproduction target EXP-P10-000 seed 1 — §7.

After approval: execution dispatch (separate task). NO campaign runs and NO
`evidence/runs/` writes happen under this design task.