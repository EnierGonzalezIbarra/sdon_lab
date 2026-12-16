# Simulation parameters — production QoT model set (TASK-A4-002, plan §6.1)

Default-vs-override table for everything that influences a QoT evaluation.
"Source" follows the plan §3.3 provenance vocabulary. The equipment model file
(`eqpt_config.json`) and the topology artifact carry their own hashes in
`MANIFEST.json`; this file documents the *parameters*, their origins and how
each can be overridden.

## 1. SI reference design (network design channel set)

Copied **verbatim** from the pinned GNPy 3.0.1 bundled `example-data/eqpt_config.json`
(`SI` section; base hash `fba37c8c…` per `evidence/spikes/gnpy-v3/inputs/SHA256SUMS.txt`).
The worker runs the SI-reference design once at startup (same one-time design step
the `gnpy-path-request` CLI performs); requests never redesign the network.

| parameter | value | source | override |
|---|---|---|---|
| `SI.f_min` / `SI.f_max` | 191.35 / 195.1 THz | gnpy_example (baseline SI, = fixture declared C-band window) | edit eqpt (model-set change → new `model_sha256`) |
| `SI.spacing` | 50 GHz | gnpy_example (baseline SI; = fixture slot width) | edit eqpt |
| `SI.baud_rate` | 32 GBd | gnpy_example (baseline SI; = fixture baud) | edit eqpt |
| `SI.power_dbm` / `SI.tx_power_dbm` | 0 / 0 dBm | gnpy_example (baseline SI; = fixture terminal tx power) | request `tx_power_dbm` (candidate carrier only) |
| `SI.roll_off` | 0.15 | gnpy_example (baseline SI; = fixture roll-off) | edit eqpt |
| `SI.tx_osnr` | 40 dB | gnpy_example (baseline SI) | edit eqpt |
| `SI.sys_margins` | 2 dB | gnpy_example (baseline SI) | edit eqpt |
| `SI.use_si_channel_count_for_design` | true | gnpy_example (baseline SI) | edit eqpt |

## 2. Span / power sweep

| parameter | value | source | override |
|---|---|---|---|
| `Span.power_mode` | true (gain mode) | gnpy_example (baseline Span) | edit eqpt |
| `SI.power_range_db` | [0, 0, 1] → single power point | gnpy_example (baseline SI) | edit eqpt |
| Power sweep | **not exercised** (single step; `delta_power_range_db` unused in gain mode) | declared limitation, ADR-002 §12.6 | — |

## 3. Worker evaluation parameters

| parameter | default | source | override |
|---|---|---|---|
| candidate tx power | SI `tx_power_dbm` (0 dBm) | worker rule | request `tx_power_dbm` |
| active carriers | none (`active_spectrum: []`) | plan §6.4 dynamic state | request `active_spectrum` + verified `active_services_snapshot_sha256` |
| directionality | per request (`unidirectional` \| `bidirectional`) | plan §6.3 | request `directionality`; bidirectional = both directions, conservative aggregation (ADR-002 amendment 1) |
| network design | SI-reference design at init, once | mirrors `gnpy-path-request` one-time design | `QoTEvaluator(design=False)` for warm re-use |
| concurrency | serialised by lock (GNPy mutates element state during propagation) | ADR-002 §12.1 | none (documented design; A5 must respect it) |
| HTTP body limit | 1 MiB (`MAX_BODY_BYTES`) | worker hardening (bounded payloads) | code constant |
| raw result persistence | off (`raw_result_file` null) unless `--results-dir` given | plan §6.3 (`raw_result_file`) | `qot.worker_http --results-dir DIR` |

## 4. Physics model

| item | value | source |
|---|---|---|
| NLI model | GNPy GN model, no measurement-based calibration | gnpy default (ADR-002 §12.3) |
| BER model | `ber = k1·erfc(√(k2·snr))` via `gnpy.core.science_utils.ber_lin_ideal_transceiver`, applied to GNPy's own intermediate state (dB-scale upstream quirk replicated exactly — ADR-002 §5.1) | gnpy_example (pinned function) |
| Q-margin | `calc_q_db(ber) − calc_q_db(BER-threshold)`, ≥0 feasible | gnpy_example (pinned function) |
| rx-ref-channel-power-dbm | carried in detailed_rx but **NOT consumed by GNPy 3.0.1** (documented-but-unconsumed caveat, ADR-002 §5.1/§7.5) | caveat, stated not faked |

## 5. Determinism

Same request + same model set + same snapshot ⇒ byte-identical raw output
(proven in-suite and across fresh OS processes; `evidence/phase6/`). GNPy 3.0.1
with the locked dependency set (numpy 2.5.5, scipy 1.18.1, …) is deterministic
for this workload; a dependency or model change changes `model_sha256` / lock
hashes, which every result echoes.
