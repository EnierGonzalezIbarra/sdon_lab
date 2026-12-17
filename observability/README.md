# observability/ — Phase 8 schemas + validator (TASK-A6-001)

Owner: A6 (Phase 8 part 1). These schemas are the CONTRACT A5's restoration
pipeline (TASK-A5-002) must emit against — plan §2.4 dependency rule: "A6
defines experiment IDs and event schemas before A5/A4 emit events."

## Files

| File | What |
|---|---|
| `fault_protocol.schema.json` | Fault protocol instance schema — every field of the plan's fault protocol list: fault ID + type, target resource ID (canonical topology ids), injection method (named reproducible command sequence), scheduled injection time or event trigger, hold duration, clear/recovery method, expected affected services, restoration enabled (bool), announcement mode (hidden-from-routing vs announced-immediately), expected metrics + pass/fail criteria. Instances live in `experiments/instances/`. |
| `measurement_schema.json` | Measurement record schema — the plan's seven `t_*` fields, the derived quantities, dual mono/UTC timestamps, the probe block, and the correlation keys. |
| `validate_schemas.py` | Hand-rolled stdlib validator (no new deps). Positive suite: every instance + sample. `--negative`: an invalid instance MUST be rejected. `--file F --schema S`: one-off. |

## Validator subset (documented deviations)

Supported draft-07 keywords: `type` (incl. unions like `["object","null"]`),
`required`, `properties`, `additionalProperties` (false only), `items` (single
schema), `enum`, `pattern`, `minimum`, local `$ref` (`#/definitions/...`).
Two semantic rules the subset cannot express (if/then dropped to keep it
small) are implemented in code: `trigger.kind == "scheduled"` requires
`scheduled_utc`; `trigger.kind == "event"` requires `event`.
`required` is enforced only for object values; a value whose type union
includes `"null"` passes as null (nullable timestamps).

## Timestamp semantics (plan requirement, encoded in the schema)

Every timestamp is a DUAL pair:

- `mono_ns` — `time.monotonic_ns()` in the recording process. **Intervals
  only** (immune to wall-clock steps).
- `utc` — RFC3339 UTC wall clock (`YYYY-MM-DDTHH:MM:SSZ`). **Cross-component
  correlation only** (never compute intervals from these).

Derived quantities (`detection_time_ms`, `computation_time_ms`,
`restoration_provisioning_time_ms`, `total_restoration_time_ms`) are computed
from `mono_ns` pairs per the plan formulas; `service_interruption_duration_ms`
comes from the dataplane probe (`probe-icmp-echo-v1`, see
`experiments/README.md`), never from timestamp arithmetic. Nulls where a stage
did not run — never fabricated values.

## Join to A5's event fields (the schemas cross-reference, not fork)

A5's orchestrator already emits event rows (`orchestrator/store.py`,
`events` table): `run_id, request_id, previous_state, new_state, reason,
utc_timestamp, monotonic_timestamp, correlation_id`. The adapter emits
`runtime/emulator/events.jsonl` rows: `{ts_utc, correlation_id, event, state,
reason}` (e.g. `FAULT_SET`).

| Join key | Where | Rule |
|---|---|---|
| `correlation_id` | measurement record `correlation.correlation_id` ⇄ orchestrator `events.correlation_id` ⇄ adapter `events.jsonl.correlation_id` ⇄ adapter path submissions (`POST /paths` body) | PRIMARY key. A6 harness convention: `p8-<fault_id>-<runstamp>` (e.g. `p8-F-P8-001-20261217T023000Z`). A5 MUST reuse the id, not fork it. Caveat: adapter `FAULT_SET` rows carry `correlation_id: "-"` (the adapter emits them without a cid) — join those via `ts_utc` proximity + the events tail captured in the run evidence. |
| `request_id` | measurement `correlation.request_id` ⇄ orchestrator `requests.request_id` / `events.request_id` | Set when the restoration ran through the orchestrator (format `it-grid-<8hex>`); null for injection-only runs. |
| `run_id` | measurement `correlation.run_id` ⇄ orchestrator `runs.run_id` | Format `run-YYYYMMDDHHMMSS-<8hex>`; null otherwise. Phase 9 run directories will key on this. |
| clock conversion | measurement `mono_ns` ⇄ orchestrator `monotonic_timestamp` | Orchestrator stores `time.monotonic()` REAL **seconds**; measurement records store **nanoseconds**: `orchestrator_seconds * 1e9 == mono_ns` (same clock source). |
| state transitions | measurement `timestamps.t_fault_detected .. t_service_restored` ⇄ orchestrator `events.previous_state/new_state` | A5's state machine emits DEGRADED → RESTORING → RESTORED/RESTORE_FAILED transitions; each measurement timestamp corresponds to the event row that recorded it (match on `correlation_id` + `new_state`). |

## Field ownership (who fills what)

| Field | Owner |
|---|---|
| `t_fault_injected`, `t_fault_cleared` | A6 injection harness (`experiments/fault_inject.py`) |
| `probe.*`, `derived.service_interruption_duration_ms` | A6 harness runs the probe; A5 re-runs it for restoration windows |
| `observation.*` (harness detection point, criteria results) | A6 harness (injection-only runs) |
| `t_fault_detected`, `t_recompute_started`, `t_recompute_finished`, `t_provision_started`, `t_service_restored` | A5 restoration pipeline (TASK-A5-002) — null in injection-only runs |
| `derived.detection_time_ms`, `computation_time_ms`, `restoration_provisioning_time_ms`, `total_restoration_time_ms` | Computed by whoever records the restoration (A5); formulas fixed by the plan |
| `correlation.request_id` / `run_id` | A5 (orchestrator run context) |

## Running the validator

```bash
python3 observability/validate_schemas.py             # positive: all instances + samples
python3 observability/validate_schemas.py --negative  # invalid instance MUST be rejected
python3 observability/validate_schemas.py --file experiments/instances/F-P8-001.json --schema observability/fault_protocol.schema.json
# one command covering all of the above + harness/probe selfchecks:
./experiments/tests.sh
```

Exit codes: 0 = pass, 1 = fail (validator negative mode: 0 = invalid instance
correctly rejected, 1 = it was accepted — a validator that accepts garbage is
broken).
