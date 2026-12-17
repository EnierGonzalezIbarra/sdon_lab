# ADR-002: GNPy v3 QoT integration (DRAFT)

- Status: **Draft** (TASK-A4-001 spike output; awaiting orchestrator sign-off)
- Date: 2026-12-16
- Author: A4 (GNPy QoT spike), branch `spike/a4-gnpy`
- Scope: how the SDON-lab orchestrator obtains Quality-of-Transmission (QoT)
  estimates from GNPy: version pin, dependency lock, integration mechanism,
  result contract, receiver-model provenance, known limitations.

## 1. Decision summary

1. Pin **GNPy 3.0.1** (PyPI wheel + git tag `v3.0.1`), installed from a
   hashed lockfile (`qot/requirements.lock.txt`).
2. Integrate via a **project-owned QoT worker**: direct in-process evaluator
   (`qot/worker.py`, option (a)) exposed to the orchestrator as a stdlib-only
   HTTP service (`qot/worker_http.py`, option (c)). CLI subprocess (option
   (b)) is rejected for online admission control (latency, missing contract
   fields, no dynamic-state input) but retained for batch planning and
   upstream cross-checks.
3. Return a **typed result contract** (plan §6.3, `schema_version: 1`,
   `qot/contract.py`, JSON Schema exported at `qot/qot_result_schema.json`).
   Every field GNPy does not produce is `null` — the worker never fabricates
   metrics.
4. Represent **dynamic spectrum state** by passing currently-active channels
   in the request (`active_spectrum`); the worker merges them with the
   candidate carrier into one propagated spectrum. The GNPy CLIs cannot do
   this (section 7).

## 2. Version pin: GNPy 3.0.1

| item | value |
|---|---|
| version | 3.0.1 |
| git tag / commit | `v3.0.1` / `fd32bf544310ac76172224bf2c2054a7d4e6d87a` |
| wheel sha256 | `c091907db2cd44787684c1ddcf6d9dcd53e25fb1b4cdba51041cf2a1f9345b49` |
| 3.0.0 wheel sha256 (for contrast) | `34656d16b866697c30337c2b4312360ea8c91300bfafe44e5f67dcea136801a0` |

**3.0.0 vs 3.0.1 rationale.** GitHub compare `v3.0.0...v3.0.1` shows exactly
one commit: *"fix: update python release in dockerfile"*
(`python:3.9-slim` → `python:3.12-slim`). Zero library code changed; 3.0.1 is
the latest PyPI patch release. We pin 3.0.1 and record the 3.0.0 commit
(`ee1f924dc1e9d078553dfe280b70d31a1ac7a31f`) for contrast. Evidence:
`evidence/spikes/gnpy-v3/COMMANDS.md` §0-§1 (compare API output, PyPI JSON,
clone verification).

v3 module layout (differs from v2 — no `gnpy.core.simulation`):
`gnpy.core.{elements,equipment,info,network,parameters,science_utils,utils}`,
`gnpy.topology.{request,spectrum_assignment}`,
`gnpy.tools.{json_io,worker_utils,cli_examples,cli_utils}`. Console scripts:
`gnpy-path-request`, `gnpy-transmission-example` (plus three more).

## 3. Dependency lock

- Input pin: `qot/requirements.in` (`gnpy==3.0.1`).
- Lock: `qot/requirements.lock.txt` — `uv pip compile --generate-hashes`,
  695 lines, sha256
  `218df467842f1281e4edebeb7cfc17abac30eff90ee6675642b6ab5046db3fc1`
  (recorded in `evidence/spikes/gnpy-v3/logs/lockfile-sha256.txt`).
- Resolved set (python 3.12.3): numpy 2.5.5, scipy 1.18.1, networkx 3.7,
  pandas 2.3.3, matplotlib 3.11.2, oopt-gnpy-libyang 0.0.14 (+ transitive).
- Fresh-venv verification: all locked packages installed hash-verified in a
  clean venv; `from gnpy.tools.json_io import load_network,
  load_equipments_and_configs` import check passed (gnpy 3.0.1). Logs:
  `evidence/spikes/gnpy-v3/logs/lockcheck-import.log`.
- Test-only dependencies are locked separately (`qot/requirements-test.in` →
  `qot/requirements-test.lock.txt`, pytest 9.2.0, sha256
  `ff3824672f9d10e9b229f7133d94b085b67ccfc1dced9c70ab45c4fa182b6e30`) so the
  runtime lock stays minimal.

## 4. Integration options compared

Same single-path evaluation (trx Lorient_KMA → trx Vannes_KBE, 193.1 THz,
50 GHz, QPSK-32GBd-RX), N=10 warm iterations. Full data:
`evidence/spikes/gnpy-v3/integration/summary.{json,md}`.

| | (a) direct API | (b) CLI subprocess | (c) HTTP worker (wraps a) |
|---|---|---|---|
| per-request mean / median | 2.43 / 2.28 ms | 2812.8 / 2479.2 ms | 4.13 / 4.11 ms |
| cold start | 175 ms | n/a (redesigns per call) | 1412 ms |
| plan §6.3 contract fields | all | SNR/OSNR only — no BER/Q/rx-power | all |
| invalid input | `QoTInputError` | exit 1 + stderr | HTTP 400/500 + error JSON |
| dynamic state | `active_spectrum` | none (batch, first-come/first-served) | via (a) |
| deps | gnpy | gnpy | stdlib only |

**Recommendation: (c)** for the orchestrator (process isolation, typed
contract boundary, ~4 ms/evaluation, no new dependencies), with **(a)**
available in-process for same-language callers. **(b)** only for batch
planning and reproducing/cross-checking official example behaviour.
Latency note: admission control evaluating dozens of candidate paths per
service request stays well inside budget at 2-4 ms/evaluation; the CLI's ~2.8
s per evaluation (~1150x) rules it out for online use.

## 5. Result contract (plan §6.3, schema_version 1)

Fields: `schema_version, request_id, candidate_path, mode, feasible, osnr_db,
gsnr_db, pre_fec_ber, q_margin_db, received_power_dbm, rejection_reasons,
gnpy_version, model_sha256, raw_result_file`. JSON Schema (draft-07 subset,
hand-rolled validator — no `jsonschema` dependency): `qot/qot_result_schema.json`
/ `qot/contract.py:QOT_RESULT_SCHEMA` + `validate_result()`.

Metric definitions and GNPy sources:

| field | definition | GNPy 3.0.1 source |
|---|---|---|
| `osnr_db` | ASE-limited OSNR, signal bandwidth, dB | `Transceiver.osnr_ase` |
| `gsnr_db` | generalized SNR (ASE+NLI), signal bandwidth, dB | `Transceiver.snr` |
| `pre_fec_ber` | pre-FEC BER, linear (see §5.1) | recomputed (not exported by GNPy) |
| `q_margin_db` | Q(ber) − Q(BER-threshold), dB; ≥0 feasible | `Transceiver.q_margin` (detailed_rx modes only) |
| `received_power_dbm` | received channel power, dBm | `Transceiver.rx_power_dbm` |
| `rejection_reasons` | project vocabulary: `NO_FEASIBILITY_MARGIN`, `Q_MARGIN_NEGATIVE`, `RX_POWER_OUT_OF_RANGE`, `MODE_NOT_FEASIBLE`, `ACTIVE_CARRIER_INFEASIBLE`, `RECEIVER_MODEL_UNDEFINED` | worker logic |

Nulls are semantic: `null` = "GNPy did not produce this metric for this mode",
never "unknown measurement". Non-finite values are sanitised to `null`
(`RECEIVER_MODEL_UNDEFINED` marks infeasible instead of emitting NaN).

Real example (evidence `outputs/worker-smoke-QPSK-32GBd-RX-raw.json`, 10 km
single span, 193.1 THz): `feasible=true, osnr_db=24.7899, gsnr_db=24.7899,
pre_fec_ber=0.009712, q_margin_db=3.9055, received_power_dbm=-20.0`.

### 5.1 pre_fec_ber provenance

GNPy 3.0.1 computes BER inside `Transceiver.calc_feasibility` but does **not**
store or export it. The worker recomputes it with the pinned model function
`gnpy.core.science_utils.ber_lin_ideal_transceiver(k1, k2, snr)` applied to
the same intermediate state GNPy used (`Transceiver.raw_snr_tot −
total_penalty`), so `pre_fec_ber` and `q_margin_db` are always consistent.
Documented upstream quirk: `calc_feasibility` passes the **dB-scale**
`snr_sum` into `ber_lin_ideal_transceiver`, whose docstring says "linear";
we replicate the call exactly rather than "fix" it, to stay bit-consistent
with GNPy's own `q_margin`. `pre_fec_ber` is `null` in OSNR-only modes or
whenever recomputation is impossible — it is never fabricated.

## 6. Receiver model (`detailed_rx`) outcome and provenance

**Outcome: receiver-aware BER / Q-margin fields ARE produced and validated**
(brief step 4). Baseline profile uses the **pinned v3.0.1 release test
fixture verbatim** (`tests/data/trx/eqpt_config_with_detailed_rx.json` at
commit `fd32bf5`): `k1=0.5, k2=0.5, BER-threshold=0.068,
snr_trx_db_0.1nm=10, snr_prx_db_0.1nm=70, rx-ref-channel-power-dbm=-10.0`
→ mode `QPSK-32GBd-RX`. A second mode `QPSK-32GBd-RX-HS` is **SYNTHETIC**
(labelled everywhere): same k1/k2/threshold but
`snr_trx_db_0.1nm=30, snr_prx_db_0.1nm=76` so line impairments stay visible
in `q_margin` (the fixture receiver's noise dominates otherwise). An earlier
hand-synthesised profile produced NaN (negative total SNR) and was discarded;
the NaN guard (`RECEIVER_MODEL_UNDEFINED`) was added because of it.

Provenance plan (plan §"every parameter must have a declared origin"):
`models/gnpy/README.md` records origin per mode — fixture-verbatim vs
SYNTHETIC vs bundled-equipment. When vendor datasheets become available,
replace the SYNTHETIC profile and re-run `qot/tests/` (the suite validates
directions, not absolute values, so it stays green).

Keys consumed vs ignored (verified by grep of the pinned source):
`k1, k2, BER-threshold, snr_trx_db_0.1nm, snr_prx_db_0.1nm` — consumed;
`rx-ref-channel-power-dbm` — **documented in GNPy but NOT consumed anywhere
in 3.0.1** (recorded as a CLI/library caveat below). Mode-level
`rx_channel_power_min/max_dbm` (eqpt JSON: hyphenated
`rx-channel-power-*`) ARE enforced: out-of-range rx power → infinite penalty →
`RX_POWER_OUT_OF_RANGE` (verified by test 6.5.5).

Mixed receiver models in one spectrum are rejected by the worker
(`QoTInputError`): GNPy 3.0.1 `calc_feasibility` picks the receiver-aware
branch only if NO carrier lacks `detailed_rx`.

## 7. CLI caveats (source-confirmed, pinned 3.0.1)

1. **`gnpy-path-request` has no spectrum/state input.** Options are `-bi`,
   `-o`, `--redesign-per-request`, `-sa` (only `first_fit`), `--sim-params`,
   `--save-network`, `--no-insert-edfas`, `--extra-equipment/--extra-config`,
   `-e`, `-v`. Allocation is first-come/first-served batch planning
   (`planning()` → `pth_assign_spectrum(FIRST_FIT)`); it cannot evaluate one
   additional request against live occupancy.
2. **`gnpy-transmission-example --spectrum FILE`** loads a predefined spectrum
   as a wholesale batch load (`load_initial_spectrum`); verified working
   (evidence `dynamic-state/cli-spectrum-run.json`). It is not an online
   "add one channel to live state" mechanism.
3. **Frequency placement differs from the worker.** `effective-freq-slot`
   `{"N": null, "M": null}` places the channel at the transceiver `f_min`
   (band edge, 191.3250 THz — measured +0.03 dB vs the worker due to EDFA
   gain ripple); non-grid-aligned `f_min/f_max` produces split edge slots.
   The worker places an explicit single carrier at the requested centre via
   `initial_spectrum`. The 0.03 dB worker-vs-CLI delta is fully explained by
   this (COMMANDS.md §6a); the worker is faithful, CLI semantics coarser.
4. **CLI JSON has no BER/Q/received-power** fields (only SNR/OSNR bandwidth
   and 0.1nm + lowest/highest metrics), so option (b) cannot fill the §6.3
   contract without recomputation.
5. **`rx-ref-channel-power-dbm` is unconsumed** (see §6).
6. **BER is computed but not exported** (see §5.1).

## 8. Dynamic state (plan §6.4)

Mechanism: request field `active_spectrum` (list of `{frequency_hz,
slot_width_hz, transceiver, tx_power_dbm}`); the worker merges active
carriers with the candidate into one initial spectrum; the network is **not**
redesigned (designed once on the SI reference), only propagation sees the
live load. Evidence (2-span path, 125 km): candidate GSNR degrades
monotonically with occupancy (24.287 → 24.130 → 23.904 dB for 0/1/3 active
carriers) while OSNR-ASE stays constant (25.156 dB) — degradation is purely
nonlinear, as physics requires. Full write-up:
`evidence/spikes/gnpy-v3/dynamic-state/summary.md`.

## 9. Sensitivity results (brief step 5)

Full data: `evidence/spikes/gnpy-v3/sensitivity/summary.{json,md}` + per
scenario `*-raw.json`. Direction confirmed for both required perturbations
(fibre attenuation, amplifier NF): every perturbation degrades OSNR/GSNR and
raises pre-FEC BER. Graded +0.1 dB/km on a 60 km span: OSNR −2.05 dB, BER
+28%, q_margin −0.11 dB. Extreme +1 dB/km (+60 dB on the span): infeasible,
`RECEIVER_MODEL_UNDEFINED`, no fabricated BER. NF +2 dB on all path amps:
OSNR −1.64 dB, BER +28%. Note: `q_margin_db` is a compressed metric near the
FEC threshold — gate feasibility on OSNR/GSNR/BER, not q_margin magnitude
alone. Restore check after mutations: baseline reproduces exactly (True).

## 10. Determinism (brief step 8, plan §6.5 item 1)

`evidence/spikes/gnpy-v3/determinism/summary.json`: worker contract identical
across repeated runs in-process; worker raw outputs **byte-identical across
fresh OS processes**; `gnpy-path-request` JSON outputs byte-identical across
runs. All deterministic: True. pytest test 6.5.1 re-verifies in-suite.

## 11. Validation suite (brief step 10, plan §6.5 items 1-10)

Command: `.venv/bin/python -m pytest qot/tests/ -v` (pytest from
`qot/requirements-test.lock.txt`, not the runtime lock).
Result: **10 passed** (log: `evidence/spikes/gnpy-v3/logs/pytest-run.log`).
Coverage map: 6.5.1 stable reruns; 6.5.2 fibre attenuation direction; 6.5.3
NF direction; 6.5.4 higher-order mode rejected before lower-order (admission
ordering); 6.5.5 rx-power limit violation rejected; 6.5.6 BER-threshold
direction (both ways); 6.5.7 removed link unselectable; 6.5.8 invalid/missing
receiver params → explicit error (YANG at load time + worker request-time
guard) or OSNR-only, never fabricated BER; 6.5.9 schema validation of output;
6.5.10 model-hash change reflected in metadata.

## 12. Known limitations

1. Evaluations are serialised (worker lock): GNPy mutates element state
   during propagation; no parallel QoT throughput from one warm worker.
2. Spike topology is the bundled `meshTopologyExampleV2` (5 roadms), not
   lab-generated; absolute numbers are example-scale, directions are what
   the acceptance criteria require.
3. No NLI calibration beyond GNPy defaults (GNPy GN model, no
   measurement-based model yet); `q_margin` compression near FEC threshold
   (§9).
4. `pre_fec_ber` depends on upstream internals (`raw_snr_tot`,
   `total_penalty`, dB-scale quirk §5.1) — safe only while the version pin
   holds; a GNPy upgrade must re-run `qot/tests/` and re-check §5.1.
5. `rx-ref-channel-power-dbm` is accepted in the model but ignored by GNPy
   3.0.1 (§6/§7.5) — do not rely on it for power calibration.
6. Power-sweep design mode (`delta_power_range_db` > 1 step) not exercised;
   single-carrier propagation only.
7. One worker per (eqpt, topology) pair; model changes require worker
   restart (model_sha256 in every result makes stale-worker detection
   possible for the orchestrator).

## 13. Open questions for the orchestrator (A5)

1. Adopt option (c) (HTTP daemon) or option (a) (in-process)? Both ship the
   same contract; decision affects deployment, not QoT semantics.
2. Mixed receiver models in one spectrum are currently rejected (§6). If the
   orchestrator must evaluate mixed-mode spectra, a policy decision is needed
   (reject vs per-carrier evaluation).
3. `active_spectrum` is caller-supplied: the orchestrator must keep the
   authoritative list of live channels (reservation state) and pass it on
   every evaluation; the worker does not track state itself.
---

## 14. Amendment 1 (Phase 6 production, TASK-A4-002)

The spike response contract (§5) is unchanged. This amendment records the
Phase 6 production decisions: the reconciled REQUEST contract, snapshot-hash
semantics, directionality aggregation, the production model set, and the
worker/HTTP hardening. Field-by-field reconciliation against plan §6.3:
`evidence/phase6/contract-diff.md`.

### 14.1 Request contract (plan §6.3, reconciled)

Required: `request_id, topology_id, topology_sha256,
active_services_snapshot_sha256, source, destination, candidate_path,
spectrum{center_frequency_hz, slot_width_hz}, transceiver_mode,
directionality`. Optional: `schema_version` (validated as `1` when present —
deviation: not required, so version-less internal callers keep working),
`tx_power_dbm` (defaults to the SI reference), `active_spectrum` (the snapshot
CONTENT, see 14.2). Enforced at the trust boundary: structural violations and
semantic hash mismatches are explicit errors (400 / QoTInputError), never
partially-evaluated or silently reinterpreted results.

Deviations from the plan example (all additive or clarifying):

1. `transceiver_mode` is `"<trx_type>/<trx_mode>"` (e.g.
   `sdon-lab-trx/QPSK-32GBd`), not the flat `"QPSK-32GBd"`: GNPy transceiver
   modes are unique only within a transceiver type. The response `mode`
   echoes the same string.
2. `source`/`destination`/`candidate_path` carry EXACT topology element uids
   (`"trx R1"`, `"roadm R1"`, `"fiber L-R1-R2 (R1->R2)"`, …); the plan
   example's shorthand `"R1"` is not resolvable by GNPy.
3. `request_id` is pattern-constrained (`^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$`)
   because it names raw-result files when the service runs with `--results-dir`.
4. `topology_sha256` must match the loaded topology artifact and
   `topology_id` the loaded `network_name`; mismatches are rejected (a worker
   started on stale models can never serve a result attributed to current
   models). `GET /health` exposes both hashes for stale-worker detection.

### 14.2 `active_services_snapshot_sha256` semantics (extends §8)

Canonical serialisation: services sorted by `frequency_hz`; each service's
`frequency_hz` / `slot_width_hz` / `tx_power_dbm` coerced to float;
`json.dumps(..., sort_keys=True, separators=(",", ":"), ensure_ascii=True)`,
UTF-8 encoded; sha256 over the result. Empty snapshot = JSON text `[]`
(sha256 `4f53cda1…b945`). Order-independent (proven in-suite). The request
carries the snapshot content in `active_spectrum`; the worker recomputes the
hash and rejects a mismatch. Mixed receiver models in one spectrum (some
carriers detailed_rx, some not) are rejected explicitly: GNPy 3.0.1 selects
the receiver-aware feasibility branch only if NO carrier lacks detailed_rx.

### 14.3 Directionality

`transmission_simulation` propagates one direction only (pinned 3.0.1), so
`"bidirectional"` = TWO real evaluations (forward as given; reverse =
reversed path with source/destination swapped) + conservative aggregation:
`feasible` = AND; each metric present only if both directions produced it,
then worst case (min osnr/gsnr/q_margin/received_power, max pre_fec_ber);
`rejection_reasons` = union. No metric is synthesised; per-direction detail
lives in the raw result file. `"unidirectional"` = one evaluation.

### 14.4 Production model set (extends §6)

`models/gnpy/eqpt_config.json` (sha256 `7b2b6ee2…`), generated by
`models/gnpy/make_eqpt.py` from the pinned bundled baseline (verbatim) plus
one project transceiver `sdon-lab-trx` with five modes (two declared
modulation families, plan §6.2): QPSK-32GBd, QPSK-32GBd-RX (detailed_rx
verbatim from the pinned v3.0.1 release test fixture), QPSK-32GBd-RX-HS
(SYNTHETIC sensitivity variant), QAM16-32GBd, QAM16-32GBd-RX (SYNTHETIC
higher-order: no cited 16-QAM profile exists in the pinned baseline; receiver
SNR refs tightened by the 5 dB OSNR-requirement delta — plan §3.3 labelling
rules apply). The spike eqpt (`eqpt_config_spike.json`, `df18f400…`) is kept
untouched: the canonical topology fixture's provenance records cite its hash.
Declarations: `evidence/phase6/MODES.md`, `models/gnpy/README.md`,
`models/gnpy/MANIFEST.json`. The §5.1 caveat stands: `rx-ref-channel-power-dbm`
is documented-but-unconsumed in 3.0.1; carried for schema completeness, never
faked as consumed.

### 14.5 Worker hardening and stale-state guard (extends §12)

GNPy does not reset per-propagation metric arrays on a shared designed network
(e.g. `q_margin` / `remaining_margin` survive from a previous evaluation). The
production worker length-checks every metric array against the CURRENT
spectrum and reads `q_margin` only in detailed modes / `remaining_margin` only
in OSNR-only modes; a stale array is treated as "not produced" (null), never
as data. Regression test: `test_stale_state_guard_reused_evaluator`.

### 14.6 HTTP service surface (option (c), extends §4)

`qot.worker_http`: stdlib-only. `POST /evaluate` (200/400/413/500),
`GET /health` (status, gnpy_version, model_sha256, topology_sha256,
topology_id). Body limit 1 MiB. Optional `--results-dir` persists per-request
raw results (`raw_result_file` populated; request_id validated before any file
name is formed). **Concurrency note for A5 (Phase 7): evaluations are
SERIALISED by a module lock** — GNPy mutates element state during propagation,
so one warm worker yields no parallel QoT throughput; budget ~2–4 ms per
unidirectional evaluation (§4) and serialise admission passes, or run N worker
processes for N-way throughput.

### 14.7 Fixture/plan contradictions flagged for A0

1. `topology/reference-diamond.yaml` `supported_modes` (4 modes, no QAM16-RX
   variant) predates the production model set; fixture update is A0-gated.
2. Plan §6.3 example frequency 193.1 THz lies outside the fixture grid
   (191.35–191.70 THz); service templates use the fixture grid. The contract
   stays frequency-generic (grid enforcement belongs to the admission layer).
