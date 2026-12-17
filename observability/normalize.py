#!/usr/bin/env python3
"""normalize.py — canonical event normalizers (plan §9.3; TASK-A6-002 step 4).

Reads the three existing event stores THROUGH THEIR DOCUMENTED INTERFACES
(orchestrator SQLite events table via orchestrator.store.Store.list_events —
read-only; adapter runtime/emulator/events.jsonl — read-only; measurement
records per observability/measurement_schema.json) and maps them LOSSLESSLY
to the canonical event schema (observability/canonical_event.schema.json).
Emitters are NEVER modified: normalizers adapt (brief hard rule).

FIELD MAPPING (lossless — every source field lands top-level or in details;
the authoritative table is observability/DATA_DICTIONARY.md 'Normalizer
field mapping'):

  orchestrator events row (store.py: id, run_id, request_id, previous_state,
    new_state, reason, utc_timestamp, monotonic_timestamp, correlation_id):
    run_id->run_id, request_id->request_id, new_state->event+state,
    utc_timestamp->timestamp_utc, monotonic_timestamp(REAL s) x1e9 ->
    monotonic_ns, id->details.source_row_id, previous_state->details,
    reason->details, correlation_id->details. trace_id = request_id.

  adapter events.jsonl row ({ts_utc, correlation_id, event, state, reason}):
    ts_utc->timestamp_utc, event->event, state->state, correlation_id->
    details.correlation_id, reason->details. monotonic_ns = null (the adapter
    records NO monotonic clock — honest null, §9.3 semantics). trace_id =
    correlation_id, EXCEPT correlation_id == "-" (adapter FAULT_SET/
    FAULT_CLEARED rows carry no cid): trace_id = null, details.
    fault_window_join = true — join via ts_utc proximity inside the fault
    window (the Phase 8 join rule, kept per the A6/A5 handoff).

  measurement record (timestamps block + derived + observation + probe):
    one row per populated t_* timestamp (event = "measurement.<key>") + one
    summary row (event = "measurement_record") carrying derived quantities +
    criteria results. The record itself is ALSO copied verbatim into raw/
    (the canonical rows are a view, the raw record is the source of truth).

  probe result (interruption_probe.py summarize output): one row
    (event = "probe_window_completed") with the measurements summary; the
    per-probe rows land in raw/traffic-probes.csv (raw data, not events).

trace_id semantics (A6-defined, TASK-A6-002; full chain in DATA_DICTIONARY):
  per-request trace grouping orchestrator + adapter + probe events. Root =
  request_id. Orchestrator rows: trace_id = request_id. Adapter rows:
  trace_id = correlation_id (lab convention: submissions pass request_id as
  the adapter cid) or null for cid-"-" rows (proximity join). Probe and
  measurement rows: trace_id = the request_id of the service under test.

Usage:
  from observability.normalize import (norm_orchestrator_events,
      norm_adapter_events, norm_measurement_record, norm_probe_result,
      merge_canonical)
"""

from __future__ import annotations

SCHEMA_VERSION = 1


def _row(
    timestamp_utc,
    monotonic_ns,
    run_id,
    request_id,
    trace_id,
    component,
    event,
    state,
    topology_sha256,
    details,
):
    return {
        "schema_version": SCHEMA_VERSION,
        "timestamp_utc": timestamp_utc,
        "monotonic_ns": monotonic_ns,
        "run_id": run_id,
        "request_id": request_id,
        "trace_id": trace_id,
        "component": component,
        "event": event,
        "state": state,
        "topology_sha256": topology_sha256,
        "details": details,
    }


def norm_orchestrator_events(
    rows: list[dict], run_id: str, topology_sha256: str | None = None
) -> list[dict]:
    """Orchestrator events-table rows -> canonical rows. Lossless per the
    mapping table above. rows: Store.list_events() output (dicts)."""
    out = []
    for r in rows:
        details = {
            "source": "orchestrator.events (SQLite, via Store.list_events)",
            "source_row_id": r.get("id"),
            "previous_state": r.get("previous_state"),
            "reason": r.get("reason", ""),
            "correlation_id": r.get("correlation_id"),
        }
        out.append(
            _row(
                timestamp_utc=r.get("utc_timestamp"),
                monotonic_ns=int(round(float(r["monotonic_timestamp"]) * 1e9))
                if r.get("monotonic_timestamp") is not None
                else None,
                run_id=r.get("run_id") or run_id,
                request_id=r.get("request_id"),
                trace_id=r.get("request_id"),  # trace root = request
                component="orchestrator",
                event=r.get("new_state"),
                state=r.get("new_state"),
                topology_sha256=topology_sha256,
                details=details,
            )
        )
    return out


def norm_adapter_events(
    rows: list[dict], run_id: str, topology_sha256: str | None = None
) -> list[dict]:
    """Adapter events.jsonl rows -> canonical rows. cid '-' rows keep
    trace_id null + the proximity-join marker (Phase 8 rule)."""
    out = []
    for r in rows:
        cid = r.get("correlation_id")
        if cid == "-":
            trace_id = None
            fault_window_join = True
        else:
            trace_id = cid
            fault_window_join = False
        details = {
            "source": "adapter runtime/emulator/events.jsonl (read-only)",
            "correlation_id": cid,
            "reason": r.get("reason", ""),
            "fault_window_join": fault_window_join,
        }
        out.append(
            _row(
                timestamp_utc=r.get("ts_utc"),
                monotonic_ns=None,  # adapter records no monotonic clock (honest)
                run_id=run_id,
                request_id=cid if not fault_window_join else None,
                trace_id=trace_id,
                component="adapter",
                event=r.get("event"),
                state=r.get("state"),
                topology_sha256=topology_sha256,
                details=details,
            )
        )
    return out


def norm_measurement_record(
    rec: dict, run_id: str, topology_sha256: str | None = None
) -> list[dict]:
    """Measurement record -> one canonical row per populated timestamp +
    one summary row. Raw record stays verbatim in raw/ (source of truth)."""
    corr = rec.get("correlation") or {}
    request_id = corr.get("request_id")
    base_details = {
        "source": "measurement record (raw/measurement.json, verbatim copy kept)",
        "fault_id": rec.get("fault_id"),
        "fault_type": rec.get("fault_type"),
        "correlation_id": corr.get("correlation_id"),
        "request_id": request_id,
        "run_id": corr.get("run_id"),
    }
    out = []
    for key in sorted((rec.get("timestamps") or {})):
        ts = rec["timestamps"][key]
        if not ts:
            continue  # null timestamps are recorded as null in the raw
        # record itself; canonical rows exist only for populated points
        out.append(
            _row(
                timestamp_utc=ts.get("utc"),
                monotonic_ns=ts.get("mono_ns"),
                run_id=run_id,
                request_id=request_id,
                trace_id=request_id,
                component="measurement",
                event=f"measurement.{key}",
                state=None,
                topology_sha256=topology_sha256,
                details={**base_details, "timestamp_field": key},
            )
        )
    derived = rec.get("derived") or {}
    obs = rec.get("observation") or {}
    out.append(
        _row(
            timestamp_utc=(rec["timestamps"].get("t_service_restored") or {}).get("utc")
            if rec.get("timestamps", {}).get("t_service_restored")
            else None,
            monotonic_ns=None,
            run_id=run_id,
            request_id=request_id,
            trace_id=request_id,
            component="measurement",
            event="measurement_record",
            state="restored" if not obs.get("restore_failed") else "restore_failed",
            topology_sha256=topology_sha256,
            details={
                **base_details,
                "derived": derived,
                "criteria_results": obs.get("criteria_results"),
                "restore_failed": obs.get("restore_failed"),
                "observed_by": obs.get("observed_by"),
            },
        )
    )
    return out


def norm_probe_result(
    res: dict, run_id: str, request_id: str | None, topology_sha256: str | None = None
) -> list[dict]:
    """Probe window result -> one canonical row (measurements summary).
    Per-probe rows: raw/traffic-probes.csv (raw data)."""
    m = (res or {}).get("measurements") or {}
    details = {
        "source": "interruption_probe summarize() output (probe-icmp-echo-v1)",
        "definition": (res or {}).get("definition"),
        "params": (res or {}).get("params"),
        "measurements": m,
    }
    return [
        _row(
            timestamp_utc=m.get("recovery_utc") or m.get("first_loss_utc"),
            monotonic_ns=m.get("recovery_mono_ns"),
            run_id=run_id,
            request_id=request_id,
            trace_id=request_id,
            component="probe",
            event="probe_window_completed",
            state=None,
            topology_sha256=topology_sha256,
            details=details,
        )
    ]


def merge_canonical(streams: list[list[dict]]) -> list[dict]:
    """Merge normalized streams into one deterministic order: by
    (timestamp_utc, component, event). Rows without UTC sort last within
    their component (none exist in the current stores)."""
    merged = [row for s in streams for row in s]
    merged.sort(
        key=lambda r: (r["timestamp_utc"] or "9999", r["component"], str(r["event"]))
    )
    return merged
