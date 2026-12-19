# Campaign 1 report — Phase 10 (TASK-A6-005, gate G10)

**Status: COMPLETE.** All catalog-IN experiments executed per PROTOCOL.md
rev 2 / CATALOG v2; every cell sealed through the run-store lifecycle.

| | |
|---|---|
| Branch | `a6-campaign-exec` (worktree `/workspaces/sdon_lab-wt/phase9-a6`) |
| Window | 2026-12-17T14:01Z → 2026-12-19T18:19Z, across ≤2 h power windows |
| Cells | **161/161 sealed PASSED** (E0×3 + E1 + E2 + E3×150 + E4×5 + E6) |
| Run dirs | 188 total = 161 identities + 27 lineage dirs (see §Inventory) |
| Audit trail | `evidence/phase10/console/campaign-driver.log` (single copy) |
| Resume protocol | `evidence/phase10/RESUME.md` (manifest-authoritative) |
| Findings | `evidence/phase10/FINDINGS.md` F-10.1 … F-10.7 |
| Host | UP for A7 at handoff (adapter 8090 healthy, 6 containers, no driver running) |

## Inventory and lineage

Run-store truth (manifest-authoritative, `sealed_cells.py` + direct manifest
scan, 2026-12-19T18:4xZ):

- **188 run dirs** under `evidence/runs/` (host-local, gitignored per policy).
- **161 unique cell identities**, every one with a **sealed PASSED** run.
- 27 lineage dirs (never counted as cells):
  - 15 E3 pilot duplicate identities (seeds 1001-1003 × 5 arms run twice
    pre-amendment; both copies sealed PASSED, deterministic categories
    verified identical — e.g. s1001 A6 reference: ACTIVE×50 in both).
  - 5 E3 dirs killed mid-flight by power-window ends: preserved **unsealed**,
    each re-run to PASSED with a new run id (no SHA256SUMS — never finalized;
    that is the correct state for a killed dir).
  - 4 E1 dirs sealed FAILED (early build bugs, root causes below).
  - 3 E6 lineage dirs (F-10.6: FAILED → hollow PASSED → FAILED; canonical
    PASSED is the 4th).

Resume verified 4× across windows (skip counts matched predictions exactly;
final relaunch: 175 SKIPs = 160 sealed cells + 15 pilot dup identities, then
the single remaining cell ran).

## E0 — EXP-P10-000, seeds 1-3: repeatability

**Headline: PASS — lab-state repeatability holds.** All three repetitions are
identical in every physics field: final_state ACTIVE, route R1-R2-R4 (via-r2),
mode QPSK-32GBd-RX, OSNR 21.90556317230515 dB, gSNR 21.72431839679117 dB,
pre-FEC BER, Q-margin, received power. The only cross-seed difference is
`setup_latency_s` (1.1038-1.1133 s — wall-clock timing noise, F-10.1; the
report itself classifies it run-recorded, not a system signal).

- Canonical dirs: `p10-e000-s1-20261217T140103Z` (**A7 target**),
  `p10-e000-s2-20261217T140105Z`, `p10-e000-s3-20261217T140107Z`.
- Analysis: `evidence/phase10/analysis/e0/repeatability-report.json`
  (`all_identical: false` solely from setup_latency; `per_field` shows every
  other field `identical: true`).

## E1 — EXP-P10-001, seed 1: route choice + feasibility boundary

**Headline: PASS with one recorded finding (F-10.2).** Layers a/b1/b2/d
executed. Sweep: both routes feasible at every sampled impairment level
(`crossing_level_db: null` — no feasibility crossing inside the sweep; Diamond
has margin headroom: q_margin ≈ 3.85 dB at level 0). Prediction table shows
the declared divergence at 8.0 dB: qot_aware_k picks via-r3 (lower cost via
margin term), shortest_path picks via-r2. Live layer b2 observed via-r3
**BLOCKED_QOT** where the protocol's expected-outcome table said ACTIVE —
recorded, not relabeled; the run sealed PASSED with the observation inside
its evidence.

- Canonical dir: `p10-e001-s1-20261217T141416Z`.
- Derived: `derived/route-choice-table.csv`, `feasibility-boundary.json`,
  `qot-blocking-prediction.json` (+ provenance sidecars).
- 4 FAILED dirs preserved with root causes (all campaign build bugs fixed in
  window, then PASSED): missing `qot` module in sweep executor import;
  libyang topology missing key `uid`; missing `yamlmini` in analysis;
  analysis ran before finalize wrote `manifest.yaml` (ordering).

## E2 — EXP-P10-002, seed 1: adaptive mode selection

**Headline: PASS.** 6/6 adaptive-vs-first-feasible checks match, 0 findings.
Mode-feasibility table over both routes: QPSK-32GBd-RX (q_margin 3.86 dB),
QPSK-32GBd-RX-HS (9.14 dB), QAM16-32GBd-RX (8.18 dB) feasible;
**QPSK-32GBd (non-RX) recorded deviation** — `AttributeError: 'Transceiver'
object has no attribute 'raw_snr_tot'` in the impairment path (same deviation
as sealed-PASSED E6 sweep evals; preserved in raw, excluded from feasibility
rows, never relabeled).

- Canonical dir: `p10-e002-s1-20261217T141422Z`.
- Derived: `derived/mode-feasibility-table.csv`, `adaptive-check.json`.

## E3 — EXP-P10-003, 150 cells: blocking grid (Option B)

**Headline: four arms block 0%; one arm blocks 100% on QoT (F-10.7).**

| arm | blocked/requests | run-mean | run-sd | Wilson (pooled) |
|---|---|---|---|---|
| A6 \| qot_aware_k \| first_fit (reference) | 0/1500 | 0.0000 | 0.0000 | [0.0, 0.0026] |
| A9 \| qot_aware_k \| first_fit | 0/1500 | 0.0000 | 0.0000 | [0.0, 0.0026] |
| A9 \| qot_aware_k \| least_loaded | 0/1500 | 0.0000 | 0.0000 | [0.0, 0.0026] |
| A9 \| shortest_path \| first_fit | 0/1500 | 0.0000 | 0.0000 | [0.0, 0.0026] |
| A9 \| shortest_path \| least_loaded | **1500/1500** | 1.0000 | 0.0000 | [0.9974, 1.0] |

Every block in the failing arm is category `qot` ("no candidate passed QoT +
declared policy"), zero `spectrum` blocks — free slots exist; same route
(R1-R2-R4) as the passing sp×first_fit arm. Mechanism + A0-ruling request:
F-10.7. Setup latency (measured phase): p50 ≈ 1.19-1.20 s for the qot_aware_k
arms at both levels; A9 qot_aware_k×least_loaded mean ≈ 1.70 s.

- **Pilot calibration record:** seeds 1001-1003 × 5 arms ran FIRST
  (dir stamps 14:14-15:15Z, 2026-12-17) as calibration only; A0 pre-approved
  the full grid (brief §Authorization — no re-ask). Calibration outcome: no
  variance red flags; pilot cells count toward the 150-cell grid (same cell
  identities, not re-run — RESUME.md §Pilot cells).
- **De-dup declaration:** 15 pilot dup identities existed (pre-amendment
  driver re-ran them); the aggregate keeps the **earliest** sealed dir per
  identity. Deterministic categories verified identical between dup copies
  (ACTIVE×50 both), so the choice does not affect any blocking number.
- Grid: seeds 1001-1030 × 5 arms; E[hold] = 15 s; warm-up 20 + measured 50
  per run; analysis unit = the RUN (Wilson on pooled counts, run-level
  mean/sd) — per PROTOCOL §3.4.
- 5 mid-flight kills (power windows) left unsealed dirs, each re-run to
  PASSED; FAILED-only cells: none.
- Canonical dirs: 150 (see `evidence/phase10/analysis/e3/*.provenance.json`
  for the exact selected set with input sha256).
- Analysis: `evidence/phase10/analysis/e3/` —
  `blocking-curves.json`, `blocking-breakdown.csv`,
  `request-results-rollup.csv`, `latency-percentiles.json`,
  `utilization.json` (+ sidecars). `RUNS: 150; unknown-category findings: 0`.

## E4 — EXP-P10-004, seeds 1-5: fiber cut & restoration

**Headline: PASS — 5/5 restoration success.** Success rate 1.0 over 5
independent physical runs (fresh stack each; no RNG consumed — seed is run
identity). Median total restoration time 38 051 ms (probe quantization
±100 ms, DD §3.2 binding).

- Canonical dirs: `p10-e004-s1-20261218T032853Z` … `s5` (5 dirs).
- Analysis: `evidence/phase10/analysis/e4/` — `restoration-timeline.csv`,
  `restoration-distribution.json`, `restoration-summary.json`.

## E6 — EXP-P10-006, seed 1: cross-model gnpy ↔ mn-optical

**Headline: PASS — real cross-model comparison after 3 fix iterations (F-10.6).**

Matched pair (canonical scope: baseline loading, artifact lightpath via
`dr.lightpath_create` — pilot cmd_all precedent, T-R4 monitor ch1, canonical
fixed mode QPSK-32GBd-RX since mn monitors are per-channel — CATALOG REVISION
2 scope note):

| metric | gnpy | mn-optical | residual |
|---|---|---|---|
| OSNR | 21.9056 dB | 27.526 dB | **−5.620 dB** |
| gSNR | 21.7243 dB | 26.799 dB | **−5.075 dB** |

Residuals are honest model-scope differences (the experiment's declared
question), not errors. Consistency anchor: the mn readings are bit-for-bit
identical to the Phase-8 pilot fixture baseline
(`evidence/phase8/02-type2-edfa-gain/type2-03-clear-after.json`). Sensitivity:
27 delta pairs within the gnpy sweep (scenario `fiber_loss_plus_0.1dB_per_km`
vs baseline). Unmatched recorded honestly: 11 gnpy-only keys (mn single
canonical read) + 48 excluded evals aggregated (non-canonical mode or errored
eval — includes the 6 QPSK-32GBd `raw_snr_tot` deviation evals; full set
preserved in `raw/gnpy/evals.json`).

- **Canonical dir: `p10-e006-s1-20261219T181958Z`** (lineage: 033939Z FAILED
  → 180713Z hollow PASSED, preserved → 181138Z FAILED → 181958Z; F-10.6).
- Derived: `derived/cross-model-residuals.csv`,
  `sensitivity-deltas.json`, `unmatched-keys.json` (+ sidecars); procedure +
  transcripts in `raw/mnoptical/` and `logs/commands/`.

## Acceptance (G10 draft)

- [x] All catalog-IN experiments executed per protocol; every run sealed.
      (161/161; E6 required 3 documented fix iterations — F-10.6.)
- [x] Derived metrics via versioned scripts; provenance sidecars complete
      (every analysis artifact has `.provenance.json` with input sha256).
- [x] E3 pilot calibrated before the full grid; calibration recorded (§E3).
- [x] FAILED runs preserved with root causes (E1×4, E6×2; §Inventory, F-10.6).
- [x] A7-reproduction run sealed and named (§A7 target).

## Deviations register (summary — full text in FINDINGS.md)

1. F-10.1 — E0 setup_latency wall jitter (timing noise, not a signal).
2. F-10.2 — E1 b2 via-r3 BLOCKED_QOT vs expected ACTIVE (recorded, run PASSED).
3. F-10.3 — `cli release` cannot release reservation-only rows (A0 ruling
   requested; §7.6 `reconcile` is the repair path).
4. F-10.4 — environment-level kills beyond window boundaries.
5. F-10.5 — cold-FS inventory scans need marker counting.
6. F-10.6 — E6 hollow seal once; canonical re-run lineage (fixes committed).
7. F-10.7 — E3 sp×least_loaded 100% QoT block (mechanism recorded; A0 ruling
   requested).
8. QPSK-32GBd `raw_snr_tot` deviation (E2 + E6 sweep) — recorded, preserved,
   excluded from feasibility/matching, never relabeled.

## Checksums & provenance state

- SHA256SUMS + sanitize-report.json present in all 183 finalized dirs; the
  5 killed-in-flight dirs have none by design (never finalized; preserved
  unsealed as kill evidence).
- Every derived artifact in run dirs and in `evidence/phase10/analysis/`
  carries a `.provenance.json` sidecar (input paths + sha256).
- Determinism note (A7): E3 rollups carry no clock values; sorted keys;
  fixed field order — sealed-dir-alone reproduction.

## Session independence (explicit confirmation)

**No experiment's statistics assume one unbroken session** (verified against
CATALOG v2; RESUME.md §Session-independence):

- E3: `reset_between_replications: yes`; per-run warm-up + measured window;
  RNG re-seeded per run from the declared seed (common random numbers);
  analysis unit = the RUN with Wilson intervals.
- E4: 5 independent physical runs, fresh stack each.
- E0: 3 independent repetitions; E1/E2/E6: deterministic single-run
  experiments.

The campaign survived 7 power-window kills and one ~38 h machine stop with
zero data loss: every cell seals independently; killed dirs are preserved
unsealed and re-run with new ids.

## A7 reproduction target

`EXP-P10-000` seed 1 → sealed run **`p10-e000-s1-20261217T140103Z`**.
Reproduction: `python3 experiments/campaign/run_campaign.py --catalog
EXP-P10-000 --seed 1` (single command, run-store lifecycle), then compare
derived metrics against the sealed dir (E0 is deterministic in every physics
field; setup_latency is the only wall-clock field, F-10.1).
