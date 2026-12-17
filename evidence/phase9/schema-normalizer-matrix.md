# Schema + normalizer matrix (Phase 9, TASK-A6-002)

## Schemas (all stdlib-validated by `observability/validate_schemas.py`)

| Schema | File | Produced by | Validated against | Samples |
|---|---|---|---|---|
| Fault protocol | `observability/fault_protocol.schema.json` | A6 injection harness instances | positive suite: every `experiments/instances/*.json` | the instances themselves (F-P8-001..005) |
| Measurement record | `observability/measurement_schema.json` | A5 restoration driver; A6 harness (injection-only runs) | positive suite: every `experiments/samples/*.json` | `F-P8-001.measurement.json` (WITHOUT `t_provision_completed`) + `F-P8-001.measurement.p9.json` (WITH it) — the pair is the backward-compatibility proof (§3.3 of DATA_DICTIONARY) |
| Canonical event | `observability/canonical_event.schema.json` | `observability/normalize.py` (the only producer) | positive suite: every `experiments/samples/canonical/*.json`; EVERY run's `raw/canonical-events.jsonl` rows are validated at ingestion (a schema violation fails the run) | `p9-orchestrator-event.json`, `p9-adapter-fault-event.json`, `p9-measurement-timestamp-event.json` |

Negative suite (`--negative`): invalid protocol instance, invalid measurement
record, AND invalid canonical event (6 violations incl. `const` breach, enum
breach, wrong types) — all MUST be rejected. Exit 0 = correctly rejected.

## Normalizers (`observability/normalize.py` — lossless; emitters NEVER modified)

| Source store | Read interface (read-only) | Normalizer | Canonical output | Honest nulls / notes |
|---|---|---|---|---|
| Orchestrator events | SQLite `events` table (pilot reads via `sqlite3` ro-URI; A5 driver dumps also kept verbatim under `raw/a5-driver/`) | `norm_orchestrator_events` | `event`/`state` = `new_state`; `trace_id` = `request_id`; `monotonic_ns` = `monotonic_timestamp` × 1e9 | every source field lands top-level or in `details` (losslessness table: DATA_DICTIONARY §3.6; tested in `observability/tests.sh`) |
| Adapter events | `runtime/emulator/events.jsonl` (host file, append-only across container runs — run-window slice rule recorded in `raw/normalization-report.json`; verbatim full file kept) | `norm_adapter_events` | `event`/`state` verbatim; `trace_id` = `correlation_id` EXCEPT cid `"-"` rows → `trace_id: null` + `details.fault_window_join: true` (join via ts_utc proximity in the fault window — Phase 8 rule kept) | `monotonic_ns: null` — the adapter records NO monotonic clock (never fabricated) |
| Measurement record | `raw/measurement.json` (verbatim copy = source of truth) | `norm_measurement_record` | one row per POPULATED `t_*` (`event = measurement.<t_*>`) + one `measurement_record` summary row (derived quantities + criteria results) | null timestamps stay null in the raw record; canonical rows exist only for populated points |
| Probe result | A5 driver `probe-window.json` (`summarize()` output) | `norm_probe_result` | one `probe_window_completed` row (measurements summary in `details`) | per-probe rows → `raw/traffic-probes.csv` (raw data, not events) |
| Pilot injection/clear | A5 driver `fault-inject.json` / `fault-clear.json` dumps | (inline in `experiments/p9_pilot.py`) | `component: pilot`, events `fault_injected` / `fault_cleared` (dual ts verbatim) | — |

Merge order (`merge_canonical`): `(timestamp_utc, component, event)`, UTC-less
rows last within their component (none exist in the current stores).
Deterministic — tested.

## trace_id join chain (A6-defined; DATA_DICTIONARY §3.5)

Root = `request_id` (lab convention: submissions pass `request_id` as the
adapter cid). Orchestrator rows: `trace_id = request_id`. Adapter rows:
`trace_id = correlation_id`, except cid `"-"` (FAULT_SET/FAULT_CLEARED) →
null + proximity join. Probe/measurement rows: `trace_id` = request under
test. Fault-level events carry the A6 harness cid (`p8-<fault_id>-<runstamp>`)
in `details` — the secondary key joining measurement ⇄ orchestrator ⇄ adapter.
Primary join key overall: `correlation_id` (Phase 8 join table — kept, not
forked).
