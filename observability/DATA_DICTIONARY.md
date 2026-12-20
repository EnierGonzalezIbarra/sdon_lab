# DATA_DICTIONARY.md — field definitions for the evidence subsystem

Plan §9.5 (gate G9): "every reported metric has a corresponding raw record
and data-dictionary definition." Every definition below is SOURCED from
existing lab documents (cited inline) — nothing reinvented. Scope: every
field the plan §9.5 lists, plus the Phase 9 subsystem's own fields
(canonical events, manifest, derived artifacts).

Ownership: A6 (TASK-A6-002). Schema approval A0/A7.

---

## 1. Optical / QoT metrics

### 1.1 OSNR (`osnr_db`) — reference bandwidth + signal/noise vs generalized

- **Definition:** OSNR limited by amplified spontaneous emission (ASE),
  expressed in the **signal (baud-rate) bandwidth**, dB. GNPy source field:
  `Transceiver.osnr_ase` (after tx-OSNR/ROADM penalties).
  Source: `qot/contract.py` §"osnr_db" (contract fields, plan §6.3).
- **Reference bandwidth clarification (plan §9.5 item 1):** the REPORTED
  `osnr_db` is in baud-rate (signal) bandwidth — NOT 0.1 nm. The **0.1 nm
  figures** in this lab are the RECEIVER SENSITIVITY REFERENCES of the
  detailed_rx modes: `snr_trx_db_0.1nm` / `snr_prx_db_0.1nm`
  (QPSK-32GBd-RX: 10 / 70; QPSK-32GBd-RX-HS: 30 / 76; QAM16-32GBd-RX: 25 / 71
  — tightened by the mode OSNR-requirement delta). Sources:
  `evidence/phase6/MODES.md` mode tables; `docs/decisions/ADR-002-gnpy-integration.md`
  §5.1. They are signal-to-noise references (transmit-receive and pre-FEC
  noise references), used inside the BER/Q model — they are NOT a reporting
  bandwidth for osnr_db.
- **Signal/noise vs generalized:** `osnr_db` is signal/noise (ASE-limited).
  The generalized variant is `gsnr_db` (§1.2). The EMULATOR monitor's
  `gosnr_db` (T-R4-monitor readings, Phase 4/8 evidence) is the emulator
  dataplane's own generalized-OSNR observation — an OBSERVED quantity, not a
  GNPy prediction; do not mix the two in one series.

### 1.2 GSNR (`gsnr_db`) — definition per GNPy 3.0.1

- **Definition:** Generalized SNR (ASE + nonlinear interference), signal
  bandwidth, dB. GNPy source field: `Transceiver.snr`. Source:
  `qot/contract.py` §"gsnr_db"; GNPy version pinned 3.0.1
  (`qot/requirements.lock.txt`, ADR-002).
- Observed counterpart: emulator monitor `gosnr_db` (see §1.1). Phase 8
  precedent: −4 dB EDFA gain impairment moved monitor gOSNR 26.799 → 24.541
  (−2.258 dB) — `evidence/phase8/02-type2-edfa-gain/`.

### 1.3 pre-FEC BER + threshold + FEC/profile provenance

- **Computation:** GNPy 3.0.1 computes pre-FEC BER inside its receiver model
  from the cited k1/k2 constants (Q(ber) model); `pre_fec_ber` is the
  linear-domain pre-FEC BER. It is `null` in OSNR-only modes and whenever
  the recomputation is unavailable — **nulls-semantic: never fabricated**.
  Sources: `docs/decisions/ADR-002-gnpy-integration.md` §5.1/§14 nulls
  semantics; `evidence/phase6/MODES.md` caveat 3.
- **Threshold:** 0.068 (linear). Provenance: the pinned GNPy v3.0.1 release
  test fixture value (`tests/data/trx/eqpt_config_with_detailed_rx.json`,
  tag v3.0.1) — an **ASSUMED test threshold per plan §3.3, NOT a vendor FEC
  code**. There is NO vendor FEC profile in this lab; the admission policy
  ceiling `max_pre_fec_ber = 0.068` (`orchestrator/config.py` POLICY)
  inherits that assumption and is labelled as such everywhere it is used.
  Sources: `evidence/phase6/MODES.md` caveats 2-3; `models/gnpy/MANIFEST.json`
  caveats.
- Stricter assumed thresholds (e.g. 1e-12) are declared per-test, never
  implied by the fixture value (MODES.md caveat 2).

### 1.4 Q-margin (`q_margin_db`) — calculation + sign convention

- **Calculation:** `q_margin_db = Q(ber) − Q(BER-threshold)`, dB, from
  `Transceiver.q_margin` (detailed_rx modes only). Source:
  `docs/decisions/ADR-002-gnpy-integration.md` §field table.
- **Sign convention:** POSITIVE = margin above the BER threshold; `>= 0` is
  GNPy-feasible. The admission policy additionally declares a floor
  `min_q_margin_db = 0.0` (`orchestrator/config.py` POLICY).
- **Caveat (ADR-002):** `q_margin_db` is a COMPRESSED metric near the FEC
  threshold — gate feasibility on OSNR/GSNR/BER, not on q_margin magnitude.
- **Nulls:** OSNR-only modes produce `null` (no detailed receiver) — never
  fabricated; policy thresholds apply only to metrics the mode can produce.

### 1.5 Spectrum: slot width, frequency, guard band

- **Slot width:** 50 GHz (`slot_width_hz: 50000000000`), fixed raster.
  Source: `topology/reference-diamond.yaml` spectrum block.
- **Frequency grid:** 8 slots, start 191.35 THz; slot i (1-based) centre =
  `191.35 THz + (i−1) × 50 GHz`; last = 191.70 THz. Reference lightpath =
  slot 1 (191.35 THz). Source: fixture + `orchestrator/config.py` GRID_*
  (grid enforcement is the admission layer's job; the plan §6.3 example
  193.1 THz is OUTSIDE the grid and rejected).
- **Guard band:** declared policy = `contiguous_raster_no_extra_guard_band`
  — contiguous 50 GHz raster positions; NO additional guard band beyond the
  raster spacing; occupied bandwidth per lightpath = baud × (1 + roll-off)
  = 32e9 × 1.15 = 36.8 GHz ≤ one 50 GHz slot; adjacent-slot usage on a
  shared link is ALLOWED (a slot is free iff unreserved on every link of
  the path). Sources: fixture `spectrum.guard_band_policy`;
  `orchestrator/config.py` GUARD_BAND_* (A5 declaration, plan §7.4 "declare
  ONE policy"). `slots_per_lightpath = 1` (single slot; flex-grid deferred).

---

## 2. Campaign metrics (declared for Phase 10 — not produced by Phase 9)

### 2.1 Offered load (unit declaration)

- **Unit: Erlangs.** Declared definition for Phase 10: offered load
  (Erlangs) = arrival_rate (requests/s) × mean holding_time (s) — the
  dimensionless traffic intensity of the chosen arrival/holding model.
  Plan requirement: "Express offered load as Erlangs where the chosen
  arrival/holding model supports it" (plan §Phase 10); if the model does not
  support Erlangs, the alternative unit MUST be explicitly defined in the
  Phase 10 protocol (A0-approved) before use. Phase 9 manifest carries
  `traffic.*` as explicit nulls (placeholder — never fabricated).

### 2.2 Blocking categories + denominator

- **Categories (declared, per plan experiment E3):** total blocking
  probability; QoT blocking probability; spectrum blocking probability;
  no-route blocking probability. Cause breakdown is MANDATORY — "Do not
  combine distinct blocking causes into one number without reporting the
  breakdown" (plan §E3).
- **Denominator (declared):** total OFFERED requests (requests admitted into
  the pipeline, including those rejected); per-category numerators count
  requests rejected for that cause (first-recause per request; a request
  rejected for multiple causes counts in each category's numerator — the
  categories are NOT mutually exclusive, so their sum can exceed the total).
  Phase 10's protocol fixes the exact counting rule before first use.

### 2.3 Path stretch

- **Definition (declared):** stretch = cost(provisioned path) /
  cost(shortest provisionable path), where cost = hop count (number of fibre
  spans) per the orchestrator's declared cost function basis
  (`orchestrator/config.py`: hop_count term). Stretch ≥ 1; 1.0 = no stretch.
  A via-r3 restoration of a canonical R1-R2-R4 cut has hop stretch 4/3
  (3 spans vs 2) unless the shortest alternate is itself 3 spans — the
  Phase 8b happy case (canonical 2-span cut → via-r3 3-span alternate) is
  the reference example. Reported per request in Phase 10 outputs
  ("path-stretch comparison", plan §E-question outputs).

### 2.4 Provisioning latency — start/end events

- **Start:** submission of the service request into the admission pipeline
  (orchestrator request row `created_utc`; adapter `POST /paths` submission
  for the provisioning leg).
- **End:** adapter terminal state PROVISIONED + emulator/ONOS verification
  passed (the orchestrator's provisioned transition).
- In the restoration context the same legs appear as the measurement
  timestamps `t_provision_started` (leg start) and — from Phase 10 — the
  OPTIONAL `t_provision_completed` (control-plane leg end; §3.3).

### 2.5 Restoration latency — start/end events (A5 t_* semantics)

The seven measurement points (`observability/measurement_schema.json`
timestamps block; semantics authored by A5 TASK-A5-002, consumed by A6):

| field | start/end meaning | recorded by |
|---|---|---|
| `t_fault_injected` | emulator/control-path state changed (injection sequence done) | injector (A6 harness / A5 driver) |
| `t_fault_detected` | detection mechanism identified the failure | A5 detector (MonitorDetector: T-R4-monitor ch1, 0.5 s × 2 confirm) |
| `t_recompute_started` | candidate recompute started | A5 |
| `t_recompute_finished` | QoT-evaluated alternate ready | A5 |
| `t_provision_started` | alternate reservation/provisioning started | A5 |
| `t_service_restored` | alternate active + state switched + verification passed **and the probe window confirmed the recovery edge** (window-gated — §3.3) | A5 |
| `t_fault_cleared` | fault cleared + reversion decision recorded | injector (A6 convention) |

Derived quantities (all intervals from `mono_ns` ONLY — never UTC
arithmetic; null when an endpoint is null):
`detection_time_ms = detected − injected`; `computation_time_ms =
recompute_finished − recompute_started`; `restoration_provisioning_time_ms
= restored − provision_started`; `total_restoration_time_ms = restored −
injected` (plan formulas). `service_interruption_duration_ms` comes from
the PROBE (recovery_mono_ns − first_loss_mono_ns), never from timestamps.

---

## 3. Phase 9 subsystem fields

### 3.1 Timestamps (dual convention, every store)

- `mono_ns` (integer): `time.monotonic_ns()` within the recording process —
  USE FOR ALL INTERVALS (immune to wall-clock steps). Clock source declared
  in every manifest (`measurement.clock_source`).
- `utc` / `timestamp_utc` (RFC3339, second precision in the existing stores):
  USE FOR CROSS-COMPONENT CORRELATION only.
- Orchestrator events table stores `monotonic_timestamp` as REAL seconds —
  join conversion: `orchestrator_seconds × 1e9 == mono_ns` (same clock
  source, same process host). Adapter events.jsonl carries `ts_utc` only —
  normalized `monotonic_ns` is an honest null (the adapter records no
  monotonic clock).

### 3.2 Probe (`probe-icmp-echo-v1`) + the A0-ratified cadence

- Definition: `experiments/interruption_probe.py` module docstring (ICMP
  echo H-R1 → H-R4; one `ping -c 1` per probe with dual send timestamps;
  qualifying episode = ≥ `loss_threshold` (default 3) CONSECUTIVE losses;
  interruption = first loss of the first qualifying episode → first success
  after; sub-threshold blips excluded).
- **Cadence deviation (A0-RATIFIED):** the Phase 8b restoration driver runs
  the probe at **0.1 s interval/timeout** instead of the 0.5/1.0 s template
  defaults, because automated restoration recovers in ~1-2 s and a failed
  ping consumes its full −W timeout per probe — at 1.0 s a sub-2 s outage
  can produce fewer losses than the qualification floor. Ruling: A0
  (TASK-A5-002 handoff; recorded in the plan ledger). The probe DEFINITION
  and the ≥3-consecutive-losses qualification are UNCHANGED; the params are
  declared in every record's `probe.params` and in the manifest
  (`measurement.probe_cadence_ruling`).

### 3.3 `t_provision_completed` (OPTIONAL; Phase 9 addition, A0-ratified)

- **Semantics:** control-plane provisioning completion — the adapter reached
  its terminal PROVISIONED state AND emulator/ONOS verification passed.
- **Window-gating caveat (read this before quoting restoration numbers):**
  `t_service_restored` is WINDOW-GATED — restoration is not labelled
  restored until the probe window confirms the recovery edge. Therefore
  `t_provision_completed ≤ t_service_restored` whenever both are present,
  and the gap between them is the probe-confirmation wait, NOT extra
  provisioning work. Quoting `t_service_restored − t_provision_started` as
  "provisioning time" overstates the control-plane leg; quote
  `t_provision_completed − t_provision_started` for that (when emitted).
- **Backward compatibility:** the field is OPTIONAL (not in `required`);
  records without it validate unchanged (A5's phase8b driver does not emit
  it — its records remain valid; the sample pair
  `experiments/samples/F-P8-001.measurement{.p9}.json` is the proof).
  Emitters from Phase 10 MAY populate it.

### 3.4 Canonical event (plan §9.3; `observability/canonical_event.schema.json`)

One JSON object per line. Minimum fields (all required; honest nulls where
the source carries no value):

| field | meaning | null when |
|---|---|---|
| `schema_version` | canonical schema version (const 1) | never |
| `timestamp_utc` | source store's UTC stamp (RFC3339) | source has no UTC |
| `monotonic_ns` | monotonic integer (intervals) | source has no monotonic clock (adapter rows) |
| `run_id` | orchestrator run id the event belongs to | never (normalizer parameter) |
| `request_id` | service request binding | event not bound to a request (adapter cid-"-" rows) |
| `trace_id` | per-request trace grouping (§3.5) | no trace binding exists |
| `component` | orchestrator / adapter / probe / measurement / pilot / emulator | never |
| `event` | event name (state / adapter event / measurement.<t_*> / probe_window_completed) | never |
| `state` | state after the event | source has no state notion |
| `topology_sha256` | run's loaded topology artifact hash (qot identity) | unknown |
| `details` | lossless carrier for unmapped source fields + normalizer provenance | never (may be {}) |

Ordering: sort by `(timestamp_utc, component, event)`; rows without UTC
sort last within their component. NO credentials in any field (sanitize.py
enforces at finalize).

### 3.5 `trace_id` semantics (A6-defined, TASK-A6-002)

**Definition:** `trace_id` groups ALL events of ONE service request across
components — the end-to-end trace of a single admission→provision→fault→
restoration lifecycle.

**Join-key chain (documented, per the Phase 8 join table — kept):**

1. ROOT = `request_id` (orchestrator admission). Lab convention: requests
   are submitted with `correlation_id = request_id`, so the adapter's cid
   IS the request id.
2. Orchestrator rows: `trace_id = request_id` (direct).
3. Adapter rows: `trace_id = correlation_id` when a cid is present.
   EXCEPTION: adapter `FAULT_SET`/`FAULT_CLEARED` rows carry
   `correlation_id: "-"` (the adapter emits them without a cid) →
   `trace_id = null`, `details.fault_window_join = true`; join those via
   `ts_utc` proximity inside the fault window `[t_fault_injected,
   t_fault_cleared]` (the Phase 8 join rule, kept per the A6/A5 handoff).
4. Fault-level events (injection/clear, measurement timestamps): carry
   `correlation.correlation_id` = `p8-<fault_id>-<runstamp>` (A6 harness
   convention) in `details` — the fault trace hangs off the request trace
   via `request_id`; the fault cid is the secondary key joining measurement
   rows ⇄ orchestrator events ⇄ adapter rows.
5. Probe rows: `trace_id = request_id` of the service under test (the probe
   window targets that service's dataplane).

Primary join key overall: `correlation_id` (per the Phase 8 table —
A5 MUST reuse the harness convention, not fork it).

### 3.6 Normalizer field mapping (lossless; emitters never modified)

| source (store) | canonical field / details slot |
|---|---|
| orchestrator `events.id` | `details.source_row_id` |
| orchestrator `events.run_id` | `run_id` |
| orchestrator `events.request_id` | `request_id`, `trace_id` |
| orchestrator `events.previous_state` | `details.previous_state` |
| orchestrator `events.new_state` | `event` + `state` |
| orchestrator `events.reason` | `details.reason` |
| orchestrator `events.utc_timestamp` | `timestamp_utc` |
| orchestrator `events.monotonic_timestamp` (REAL s) | `monotonic_ns` (×1e9) |
| orchestrator `events.correlation_id` | `details.correlation_id` |
| adapter `events.jsonl.ts_utc` | `timestamp_utc` |
| adapter `events.jsonl.correlation_id` | `details.correlation_id` (+ `trace_id` per §3.5) |
| adapter `events.jsonl.event` | `event` |
| adapter `events.jsonl.state` | `state` |
| adapter `events.jsonl.reason` | `details.reason` |
| measurement `timestamps.t_*` (populated) | one row each: `event = measurement.<t_*>`, dual ts top-level, `details.timestamp_field` |
| measurement `correlation.*` | `details.correlation_id/request_id/run_id` (+ top-level request/trace) |
| measurement `derived.*`, `observation.criteria_results` | `measurement_record` summary row `details` |
| probe `measurements` summary | `probe_window_completed` row `details` (per-probe rows → `raw/traffic-probes.csv`) |
| (run-level) topology artifact hash | `topology_sha256` on every row |

Every source field lands top-level or in `details` — losslessness is
tested in `observability/tests.sh` (synthetic rows; a dropped field fails
the suite). The verbatim source records (A5 driver dumps, adapter
events.jsonl, measurement.json) are ALSO copied into `raw/` — the canonical
streams are a view; raw stays the source of truth.

### 3.7 Manifest fields (§9.2) — derivation sources

Every manifest field is derived at collection time (no hand-typed values):
run identity/timings/operator ← RunStore facts; git commit/branch/dirty ←
`git rev-parse`/`status --porcelain`; host+software ← `uname`,
`/etc/os-release`, `/proc/meminfo`, `docker version`, `ovs-vsctl --version`,
`lsmod`; image digests ← `docker image inspect`; topology/equipment/
transceiver/spectrum/config hashes ← sha256 of the live repo files +
`topology/generated/*`; GNPy version + model hash ← QoT worker `GET /health`
(self-reported identity; the orchestrator verifies the same hashes); ONOS
version + apps ← image pin + `GET /onos/v1/applications` (auth never
written); emulator commit ← `.env` source pins (asserted at image build) +
image digest; routing/spectrum algorithms ← orchestrator `run_manifests`
table row (live SQLite read) + `orchestrator.config.algorithm_config()`;
traffic model ← explicit nulls (Phase 10 placeholder); fault schedule +
targets ← A6 protocol instances (sha256-cited); warm-up events + measured
requests ← pilot facts; measurement interval + clock source ← declared
constants + the A0-ratified cadence ruling; deviations / failed checks /
excluded data ← honest recording (Phase 8 runs 1-5 precedent).

### 3.8 Derived artifacts (§9.4)

- Generated ONLY by versioned analysis scripts (`observability/analysis/`);
  each artifact's `*.provenance.json` sidecar records the script path +
  sha256 and every raw input filename + sha256.
- `derived/request-results.csv`: one row per request (final state, fault
  binding, the §2.5 latency quantities, probe summary, criteria counts).
- `derived/run-summary.json`: run identity + status + checksum verification
  result + headline metrics + criteria + deviations/failed checks/excluded
  data (mirrors the manifest) + artifact inventory.
- Raw logs/exports are immutable after finalize; derived CSVs are never
  hand-edited; FAILED runs are preserved with explicit status + reason.

### 3.9 Prometheus seam (recorded honestly)

- Scrape configuration + retention AS FOUND are recorded in the run's
  `environment/` + `raw/metrics/` context: the foundation state is an EMPTY
  job list (`infra/prometheus/prometheus.yml`: "No scrape targets
  configured — wiring lands with the telemetry phase"; "no fabricated
  scrape targets") and NO TSDB volume (compose.yaml). The run-window export
  (`raw/metrics/`) is therefore honestly EMPTY — recorded, not faked.
- **Metrics that matter (declared for Phase 10):** whatever the compose
  prometheus scrapes once wired — emulator monitor gauges (per-channel
  gOSNR/power), adapter/orchestrator counters, host metrics. Phase 10's
  protocol declares the exact metric set; until then this section is the
  seam, and the export machinery (range query → `raw/metrics/*.json`) is
  implemented and exercised by the pilot.

---

## 4. Run-directory layout contract (§9.1)

`evidence/runs/<run_id>/` — manifest.yaml, README.md, environment/, inputs/,
logs/ (+commands/), snapshots/, raw/ (+qot-results/, metrics/), derived/
(+provenance sidecars), plots/, report.md, SHA256SUMS. Immutability:
create fails on duplicate ids; finalize seals (writes fail after); FAILED
runs preserve everything collected + an explicit reason. Full API:
`observability/run_store.py` docstring.
