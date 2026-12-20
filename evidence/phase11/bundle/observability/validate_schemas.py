#!/usr/bin/env python3
"""validate_schemas.py — stdlib-only validator for the lab schemas
(observability/fault_protocol.schema.json, observability/measurement_schema.json,
observability/canonical_event.schema.json — Phase 9 addition, TASK-A6-002).

TASK-A6-001: "Validate with a small validator (stdlib jsonschema subset or
hand-rolled — no new deps without justification)." Hand-rolled, stdlib only.

Supported schema subset (draft-07 keywords):
  type (incl. unions like ["object","null"]), required, properties,
  additionalProperties (false only), items (single schema), enum, pattern,
  minimum. Local $ref ("#/definitions/...") resolves within the same document.

Validator semantics (documented deviations):
  * "required" is enforced only when the value is an object; a value whose
    type union includes "null" passes as null (used for nullable timestamps).
  * Two semantic rules the draft-07 subset cannot express (if/then dropped to
    keep the subset small) are implemented here:
      - trigger.kind == "scheduled" -> trigger.scheduled_utc required;
      - trigger.kind == "event"     -> trigger.event required.

Usage:
  validate_schemas.py                 positive suite: every protocol instance
                                      in experiments/instances/*.json + every
                                      measurement sample in
                                      experiments/samples/*.json
                                      (exit 0 iff ALL validate)
  validate_schemas.py --negative      negative self-test: an intentionally
                                      INVALID instance must be REJECTED
                                      (exit 0 iff rejected; 1 iff accepted —
                                      a validator that accepts garbage is a
                                      broken validator)
  validate_schemas.py --file F --schema S   validate one file against one schema
"""

import glob
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

TYPE_CHECKS = {
    "object": lambda v: isinstance(v, dict),
    "array": lambda v: isinstance(v, list),
    "string": lambda v: isinstance(v, str),
    # bool is NOT a number in JSON Schema semantics
    "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
    "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "boolean": lambda v: isinstance(v, bool),
    "null": lambda v: v is None,
}


def _types_of(schema):
    t = schema.get("type")
    if t is None:
        return None
    return [t] if isinstance(t, str) else list(t)


def resolve(schema, root, node):
    """Resolve a local $ref within the same document."""
    ref = node.get("$ref", "")
    if not ref.startswith("#/"):
        raise ValueError(f"only local $ref supported, got {ref!r}")
    cur = root
    for part in ref[2:].split("/"):
        cur = cur[part]
    return cur


def validate(value, schema, root, path="$"):
    """Return a list of violation strings (empty == valid)."""
    errs = []

    if "$ref" in schema:
        return validate(value, resolve(schema, root, schema), root, path)

    types = _types_of(schema)
    if types is not None:
        if not any(TYPE_CHECKS[t](value) for t in types):
            errs.append(
                f"{path}: expected type {'|'.join(types)}, got {type(value).__name__}"
            )
            return errs  # type mismatch: no deeper checks
        # null passes a type union; required/properties apply to objects only
        if value is None and "null" in types:
            return errs

    if "enum" in schema and value not in schema["enum"]:
        errs.append(f"{path}: {value!r} not in enum {schema['enum']}")

    if "const" in schema and value != schema["const"]:
        errs.append(f"{path}: {value!r} != const {schema['const']!r}")

    if isinstance(value, str) and "pattern" in schema:
        if not re.search(schema["pattern"], value):
            errs.append(
                f"{path}: {value!r} does not match pattern {schema['pattern']!r}"
            )

    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            errs.append(f"{path}: {value} < minimum {schema['minimum']}")

    if isinstance(value, dict):
        for req in schema.get("required", []):
            if req not in value:
                errs.append(f"{path}: missing required field {req!r}")
        props = schema.get("properties", {})
        for k, v in value.items():
            if k in props:
                errs += validate(v, props[k], root, f"{path}.{k}")
            elif schema.get("additionalProperties") is False:
                errs.append(f"{path}: additional property {k!r} not allowed")
        # semantic rules the JSON-Schema subset cannot express: applied only
        # to trigger-shaped objects (schema declares kind + scheduled_utc)
        if "kind" in schema.get("properties", {}) and "scheduled_utc" in schema.get(
            "properties", {}
        ):
            kind = value.get("kind")
            if kind == "scheduled" and "scheduled_utc" not in value:
                errs.append(f"{path}: kind=scheduled requires scheduled_utc")
            if kind == "event" and "event" not in value:
                errs.append(f"{path}: kind=event requires event")

    if isinstance(value, list) and "items" in schema:
        for i, item in enumerate(value):
            errs += validate(item, schema["items"], root, f"{path}[{i}]")

    return errs


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def positive_suite():
    """Validate all protocol instances + measurement samples. Returns failures."""
    failures = []
    proto_schema = load(os.path.join(HERE, "fault_protocol.schema.json"))
    meas_schema = load(os.path.join(HERE, "measurement_schema.json"))

    instances = sorted(glob.glob(os.path.join(ROOT, "experiments/instances/*.json")))
    if not instances:
        failures.append("no protocol instances found in experiments/instances/")
    for p in instances:
        errs = validate(load(p), proto_schema, proto_schema, path=os.path.basename(p))
        status = "PASS" if not errs else "FAIL"
        print(f"[{status}] {os.path.relpath(p, ROOT)}")
        for e in errs:
            print(f"       {e}")
        if errs:
            failures.append(p)

    samples = sorted(glob.glob(os.path.join(ROOT, "experiments/samples/*.json")))
    if not samples:
        failures.append("no measurement samples found in experiments/samples/")
    for p in samples:
        errs = validate(load(p), meas_schema, meas_schema, path=os.path.basename(p))
        status = "PASS" if not errs else "FAIL"
        print(f"[{status}] {os.path.relpath(p, ROOT)} (measurement schema)")
        for e in errs:
            print(f"       {e}")
        if errs:
            failures.append(p)

    # Phase 9 (TASK-A6-002): canonical event samples (plan §9.3).
    canon_schema = load(os.path.join(HERE, "canonical_event.schema.json"))
    canon_samples = sorted(
        glob.glob(os.path.join(ROOT, "experiments/samples/canonical/*.json"))
    )
    if not canon_samples:
        failures.append("no canonical event samples in experiments/samples/canonical/")
    for p in canon_samples:
        errs = validate(load(p), canon_schema, canon_schema, path=os.path.basename(p))
        status = "PASS" if not errs else "FAIL"
        print(f"[{status}] {os.path.relpath(p, ROOT)} (canonical event schema)")
        for e in errs:
            print(f"       {e}")
        if errs:
            failures.append(p)
    return failures


# ---------------------------------------------------------------------------
# Negative self-test: an INVALID instance MUST be rejected. Multiple violations
# in one instance (brief: "invalid protocol instance must FAIL validation"):
#   1. missing required field (hold_duration_s)
#   2. fault_type not in enum
#   3. fault_id pattern violation
#   4. expected_metrics empty (minItems 1)
#   5. target_resource.id wrong type (number instead of string)
#   6. semantic rule: trigger.kind=scheduled without scheduled_utc
# ---------------------------------------------------------------------------
INVALID_INSTANCE = {
    "protocol_version": "1.0",
    "fault_id": "NOT-A-VALID-ID",
    "fault_type": "fiber_cut_whatever",
    "target_resource": {"kind": "link", "id": 42},
    "injection_method": {
        "mechanism": "x",
        "surface": "in_process_mn",
        "command_sequence": ["echo hi"],
    },
    "trigger": {"kind": "scheduled"},
    "clear_method": {
        "mechanism": "x",
        "command_sequence": ["echo bye"],
        "verification": "v",
    },
    "expected_affected_services": [],
    "restoration_enabled": "yes",  # string, not boolean
    "announcement_mode": "sometimes",
    "expected_metrics": [],
    "pass_fail_criteria": [{"id": "PF-1", "criterion": "something"}],
}

INVALID_MEASUREMENT = {
    "protocol_version": "1.0",
    "fault_id": "F-P8-001",
    "fault_type": "span_cut",
    "service": {"source": "T-R1", "destination": "T-R4", "channel": 1},
    "correlation": {"correlation_id": "p8-test"},
    "timestamps": {
        "t_fault_injected": {"mono_ns": "not-an-int", "utc": "2026-12-17 02:00"},
        "t_fault_detected": None,
        "t_recompute_started": None,
        "t_recompute_finished": None,
        "t_provision_started": None,
        "t_service_restored": None,
        "t_fault_cleared": None,
    },
    "derived": {
        "detection_time_ms": None,
        "computation_time_ms": None,
        "restoration_provisioning_time_ms": None,
        "total_restoration_time_ms": None,
        "service_interruption_duration_ms": None,
    },
    "probe": {"definition": "probe-icmp-echo-v1", "ran": False, "measurements": None},
}


INVALID_CANONICAL_EVENT = {
    # Multiple violations in one row (same battery as the instances):
    #   1. schema_version wrong (const 1)
    #   2. component not in enum
    #   3. trace_id missing (required — honest nulls are null, never omitted)
    #   4. monotonic_ns wrong type (string instead of integer|null)
    #   5. details missing (required)
    #   6. timestamp_utc wrong type (number instead of string|null)
    "schema_version": 2,
    "timestamp_utc": 1765930000,
    "monotonic_ns": "not-an-int",
    "run_id": "run-20261217000000-deadbeef",
    "request_id": None,
    "component": "wizard",
    "event": "",
    "state": None,
    "topology_sha256": None,
}


def negative_suite():
    """The invalid instances MUST be rejected; returns True iff all rejected."""
    proto_schema = load(os.path.join(HERE, "fault_protocol.schema.json"))
    meas_schema = load(os.path.join(HERE, "measurement_schema.json"))
    canon_schema = load(os.path.join(HERE, "canonical_event.schema.json"))

    ok = True
    for name, inst, schema in (
        ("invalid protocol instance", INVALID_INSTANCE, proto_schema),
        ("invalid measurement record", INVALID_MEASUREMENT, meas_schema),
        ("invalid canonical event", INVALID_CANONICAL_EVENT, canon_schema),
    ):
        errs = validate(inst, schema, schema, path=name)
        if errs:
            print(
                f"[PASS-NEGATIVE] {name} correctly REJECTED ({len(errs)} violations):"
            )
            for e in errs:
                print(f"       {e}")
        else:
            print(f"[FAIL-NEGATIVE] {name} was ACCEPTED — validator is broken")
            ok = False
    return ok


def main(argv):
    if argv and argv[0] == "--negative":
        return 0 if negative_suite() else 1
    if argv and argv[0] == "--file":
        if len(argv) < 4 or argv[2] != "--schema":
            print("usage: --file F --schema S", file=sys.stderr)
            return 2
        schema = load(argv[3])
        errs = validate(load(argv[1]), schema, schema, path=argv[1])
        for e in errs:
            print(e)
        return 1 if errs else 0
    failures = positive_suite()
    print(
        f"VALIDATOR RESULT: {'PASS' if not failures else 'FAIL'}"
        f" ({'all valid' if not failures else f'{len(failures)} invalid'})"
    )
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
