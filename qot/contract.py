"""SDON lab QoT contract (plan section 6.3) — request AND response.

TASK-A4-001 spike formalised the response contract; TASK-A4-002 (Phase 6)
reconciles the REQUEST with the plan 6.3 example fields:

    schema_version, request_id, topology_id, topology_sha256,
    active_services_snapshot_sha256, source, destination, candidate_path,
    spectrum {center_frequency_hz, slot_width_hz}, transceiver_mode,
    directionality   (+ optional extensions, see QOT_REQUEST_SCHEMA)

Documented deviations (ADR-002 amendment 1, evidence/phase6/):
- transceiver_mode is "<trx_type>/<trx_mode>": GNPy transceiver modes are only
  unique within a transceiver type, so the plan's flat "QPSK-32GBd" example is
  carried as "sdon-lab-trx/QPSK-32GBd". The response "mode" field echoes it.
- active_services_snapshot_sha256 semantics (plan 6.4 dynamic state): the
  request ALSO carries the snapshot content in `active_spectrum`; the worker
  recomputes sha256(canonical_snapshot(active_spectrum)) and rejects a mismatch
  (400). Canonical serialisation: service objects sorted by frequency_hz, each
  with frequency_hz/slot_width_hz/tx_power_dbm coerced to float, serialised with
  json.dumps(..., sort_keys=True, separators=(",", ":"), ensure_ascii=True) and
  UTF-8 encoded; empty snapshot = the JSON text "[]".
- directionality: "unidirectional" evaluates candidate_path as given;
  "bidirectional" evaluates BOTH directions (forward = candidate_path,
  reverse = reversed candidate_path with source/destination swapped) and
  aggregates conservatively: feasible = AND over directions; each metric =
  worst case across directions (min osnr/gsnr/q_margin, max pre_fec_ber, min
  received_power_dbm); rejection_reasons = union. Aggregation uses only values
  GNPy actually produced; per-direction detail lives in the raw result file.

Response schema (unchanged from the spike): schema_version 1. Every field GNPy
does not produce MUST be null — this module never synthesizes metrics. Units
and metric definitions:

- osnr_db:            OSNR limited by amplified spontaneous emission, in the
                      signal (baud-rate) bandwidth, dB. GNPy: Transceiver.osnr_ase
                      (after tx-OSNR/ROADM penalties; gnpy/core/elements.py).
- gsnr_db:            Generalized SNR (ASE + nonlinear interference), signal
                      bandwidth, dB. GNPy: Transceiver.snr.
- pre_fec_ber:        Pre-FEC bit error rate, linear scale. GNPy 3.0.1 computes
                      BER internally (gnpy/core/elements.py calc_feasibility) but
                      does NOT export it. This worker recomputes it with the pinned
                      model function gnpy.core.science_utils.ber_lin_ideal_transceiver
                      applied to GNPy's own intermediate state (raw_snr_tot -
                      total_penalty). It is null whenever the mode has no
                      detailed_rx (OSNR-only mode) or the recomputation is not
                      possible. See ADR-002 section "pre_fec_ber provenance".
- q_margin_db:        Q(dB) at the computed BER minus Q(dB) at the mode's
                      BER-threshold (both via gnpy.core.science_utils.calc_q_db).
                      >= 0 means feasible. Only present for detailed_rx modes.
- received_power_dbm: Received channel power at the destination transceiver, dBm.
                      GNPy: Transceiver.rx_power_dbm.

Nulls are semantic: null means "GNPy did not produce this metric for this mode",
never "unknown measurement".
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field, asdict
from typing import Any, Optional

SCHEMA_VERSION = 1

REQUEST_ID_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$"
SHA256_PATTERN = r"^[0-9a-f]{64}$"
TRX_MODE_PATTERN = r"^[^/]+/[^/]+$"
DIRECTIONALITIES = ("unidirectional", "bidirectional")

# --------------------------------------------------------------------------- #
# Request contract (plan 6.3, reconciled — see module docstring deviations)   #
# --------------------------------------------------------------------------- #
ACTIVE_SERVICE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": ["frequency_hz", "transceiver"],
    "additionalProperties": False,
    "properties": {
        "frequency_hz": {"type": "number", "exclusiveMinimum": 0},
        "slot_width_hz": {"type": "number", "exclusiveMinimum": 0},
        "transceiver": {
            "type": "object",
            "required": ["trx_type", "trx_mode"],
            "additionalProperties": False,
            "properties": {
                "trx_type": {"type": "string", "minLength": 1},
                "trx_mode": {"type": "string", "minLength": 1},
            },
        },
        "tx_power_dbm": {"type": "number"},
    },
}

QOT_REQUEST_SCHEMA: dict[str, Any] = {
    "$schema": "http://json-schema.org/draft-07/schema#",
    "title": "SDON-lab QoT request (plan 6.3), schema_version 1",
    "type": "object",
    "required": [
        "request_id",
        "topology_id",
        "topology_sha256",
        "active_services_snapshot_sha256",
        "source",
        "destination",
        "candidate_path",
        "spectrum",
        "transceiver_mode",
        "directionality",
    ],
    "additionalProperties": False,
    "properties": {
        "schema_version": {"const": SCHEMA_VERSION},
        "request_id": {"type": "string", "pattern": REQUEST_ID_PATTERN},
        "topology_id": {"type": "string", "minLength": 1},
        "topology_sha256": {"type": "string", "pattern": SHA256_PATTERN},
        "active_services_snapshot_sha256": {
            "type": "string",
            "pattern": SHA256_PATTERN,
        },
        "source": {"type": "string", "minLength": 1},
        "destination": {"type": "string", "minLength": 1},
        "candidate_path": {
            "type": "array",
            "items": {"type": "string", "minLength": 1},
            "minItems": 2,
        },
        "spectrum": {
            "type": "object",
            "required": ["center_frequency_hz", "slot_width_hz"],
            "additionalProperties": False,
            "properties": {
                "center_frequency_hz": {"type": "number", "exclusiveMinimum": 0},
                "slot_width_hz": {"type": "number", "exclusiveMinimum": 0},
            },
        },
        "transceiver_mode": {"type": "string", "pattern": TRX_MODE_PATTERN},
        "directionality": {"enum": list(DIRECTIONALITIES)},
        # Extensions beyond the plan example (documented in ADR-002 amendment 1):
        "active_spectrum": {
            "type": "array",
            "items": ACTIVE_SERVICE_SCHEMA,
        },
        "tx_power_dbm": {"type": "number"},
    },
}


def validate_request(d: Any) -> list[str]:
    """Hand-rolled structural validation of a request dict (no jsonschema dep).

    Returns a list of violation strings (empty = structurally valid). Semantic
    checks (snapshot-hash match, topology-hash match, mode resolvability) live
    in qot.worker.evaluate, which raises QoTInputError.
    """
    errors: list[str] = []
    if not isinstance(d, dict):
        return ["request is not a JSON object"]
    for key in QOT_REQUEST_SCHEMA["required"]:
        if key not in d:
            errors.append(f"missing required field: {key}")
    for key in d:
        if key not in QOT_REQUEST_SCHEMA["properties"]:
            errors.append(f"unexpected field: {key}")
    props = QOT_REQUEST_SCHEMA["properties"]

    if "schema_version" in d and d["schema_version"] != SCHEMA_VERSION:
        errors.append(f"schema_version must be {SCHEMA_VERSION}")
    if "request_id" in d and not re.match(
        props["request_id"]["pattern"], str(d.get("request_id", ""))
    ):
        errors.append(
            f"request_id must match {REQUEST_ID_PATTERN} (used as a file name "
            "when raw results are persisted)"
        )
    for hex_field in ("topology_sha256", "active_services_snapshot_sha256"):
        if hex_field in d and not re.match(SHA256_PATTERN, str(d.get(hex_field, ""))):
            errors.append(f"{hex_field} must be 64 lowercase hex chars")
    for str_field in ("topology_id", "source", "destination"):
        if str_field in d and not (isinstance(d[str_field], str) and d[str_field]):
            errors.append(f"{str_field} must be a non-empty string")
    if "candidate_path" in d:
        cp = d["candidate_path"]
        if not (
            isinstance(cp, list)
            and len(cp) >= 2
            and all(isinstance(x, str) and x for x in cp)
        ):
            errors.append("candidate_path must be a list of >= 2 non-empty strings")
    if "spectrum" in d:
        sp = d["spectrum"]
        if not isinstance(sp, dict):
            errors.append("spectrum must be an object")
        else:
            for f in ("center_frequency_hz", "slot_width_hz"):
                v = sp.get(f)
                if not isinstance(v, (int, float)) or isinstance(v, bool) or v <= 0:
                    errors.append(f"spectrum.{f} must be a number > 0")
            for f in sp:
                if f not in ("center_frequency_hz", "slot_width_hz"):
                    errors.append(f"unexpected spectrum field: {f}")
    if "transceiver_mode" in d and not re.match(
        TRX_MODE_PATTERN, str(d.get("transceiver_mode", ""))
    ):
        errors.append(
            "transceiver_mode must be '<trx_type>/<trx_mode>' "
            "(GNPy modes are unique only within a transceiver type)"
        )
    if "directionality" in d and d["directionality"] not in DIRECTIONALITIES:
        errors.append(f"directionality must be one of {list(DIRECTIONALITIES)}")
    if "active_spectrum" in d:
        acts = d["active_spectrum"]
        if not isinstance(acts, list):
            errors.append("active_spectrum must be a list")
        else:
            seen: set[float] = set()
            for i, a in enumerate(acts):
                errs = _validate_active_service(a, f"active_spectrum[{i}]")
                errors.extend(errs)
                if not errs and isinstance(a, dict):
                    f = float(a["frequency_hz"])
                    if f in seen:
                        errors.append(
                            f"active_spectrum[{i}]: frequency_hz {f} duplicated"
                        )
                    seen.add(f)
    if "tx_power_dbm" in d and not isinstance(d["tx_power_dbm"], (int, float)):
        errors.append("tx_power_dbm must be a number")
    return errors


def _validate_active_service(a: Any, where: str) -> list[str]:
    errors: list[str] = []
    if not isinstance(a, dict):
        return [f"{where}: must be an object"]
    for key in ACTIVE_SERVICE_SCHEMA["required"]:
        if key not in a:
            errors.append(f"{where}: missing required field {key}")
    for key in a:
        if key not in ACTIVE_SERVICE_SCHEMA["properties"]:
            errors.append(f"{where}: unexpected field {key}")
    for f in ("frequency_hz", "slot_width_hz"):
        if f in a:
            v = a[f]
            if not isinstance(v, (int, float)) or isinstance(v, bool) or v <= 0:
                errors.append(f"{where}: {f} must be a number > 0")
    if "tx_power_dbm" in a and not isinstance(a["tx_power_dbm"], (int, float)):
        errors.append(f"{where}: tx_power_dbm must be a number")
    trx = a.get("transceiver")
    if "transceiver" in a:
        if not isinstance(trx, dict):
            errors.append(f"{where}: transceiver must be an object")
        else:
            for f in ("trx_type", "trx_mode"):
                if not (isinstance(trx.get(f), str) and trx.get(f)):
                    errors.append(
                        f"{where}: transceiver.{f} must be a non-empty string"
                    )
            for f in trx:
                if f not in ("trx_type", "trx_mode"):
                    errors.append(f"{where}: transceiver unexpected field {f}")
    return errors


# --------------------------------------------------------------------------- #
# active_services_snapshot_sha256 canonical semantics (plan 6.4)               #
# --------------------------------------------------------------------------- #
def canonical_snapshot_bytes(services: list[dict]) -> bytes:
    """Canonical serialisation hashed into active_services_snapshot_sha256.

    Rules (the full definition is in the module docstring):
    - each service's frequency_hz / slot_width_hz / tx_power_dbm are coerced to
      float so int/float spellings of the same value hash identically;
    - services are sorted by frequency_hz (order-independent hash);
    - json.dumps(sort_keys=True, separators=(",", ":"), ensure_ascii=True),
      UTF-8 encoded.
    All other keys are hashed verbatim (callers must not add volatile fields).
    """

    def _norm(s: dict) -> dict:
        out = dict(s)
        out["frequency_hz"] = float(out["frequency_hz"])
        if "slot_width_hz" in out:
            out["slot_width_hz"] = float(out["slot_width_hz"])
        if "tx_power_dbm" in out:
            out["tx_power_dbm"] = float(out["tx_power_dbm"])
        return out

    ordered = sorted((_norm(s) for s in services), key=lambda s: s["frequency_hz"])
    return json.dumps(
        ordered, sort_keys=True, separators=(",", ":"), ensure_ascii=True
    ).encode("utf-8")


def snapshot_sha256(services: list[dict]) -> str:
    return hashlib.sha256(canonical_snapshot_bytes(services)).hexdigest()


# --------------------------------------------------------------------------- #
# Response contract (plan 6.3) — unchanged from TASK-A4-001                    #
# --------------------------------------------------------------------------- #
# JSON Schema (draft-07 subset) for the response contract. Exported by
# qot.contract.write_schema() for reuse by other agents (A5 orchestrator).
QOT_RESULT_SCHEMA: dict[str, Any] = {
    "$schema": "http://json-schema.org/draft-07/schema#",
    "title": "SDON-lab QoT result (plan 6.3), schema_version 1",
    "type": "object",
    "required": [
        "schema_version",
        "request_id",
        "candidate_path",
        "mode",
        "feasible",
        "osnr_db",
        "gsnr_db",
        "pre_fec_ber",
        "q_margin_db",
        "received_power_dbm",
        "rejection_reasons",
        "gnpy_version",
        "model_sha256",
        "raw_result_file",
    ],
    "additionalProperties": False,
    "properties": {
        "schema_version": {"const": SCHEMA_VERSION},
        "request_id": {"type": "string", "minLength": 1},
        "candidate_path": {"type": "array", "items": {"type": "string"}, "minItems": 2},
        "mode": {"type": "string", "minLength": 1},
        "feasible": {"type": "boolean"},
        "osnr_db": {"type": ["number", "null"]},
        "gsnr_db": {"type": ["number", "null"]},
        "pre_fec_ber": {"type": ["number", "null"], "minimum": 0},
        "q_margin_db": {"type": ["number", "null"]},
        "received_power_dbm": {"type": ["number", "null"]},
        "rejection_reasons": {"type": "array", "items": {"type": "string"}},
        "gnpy_version": {"type": "string", "pattern": "^\\d+\\.\\d+\\.\\d+$"},
        "model_sha256": {"type": "string", "pattern": "^[0-9a-f]{64}$"},
        "raw_result_file": {"type": ["string", "null"]},
    },
}

# Rejection reason vocabulary (project-defined; see ADR-002).
REASON_NO_FEASIBILITY_MARGIN = "NO_FEASIBILITY_MARGIN"
REASON_Q_MARGIN_NEGATIVE = "Q_MARGIN_NEGATIVE"
REASON_RX_POWER_OUT_OF_RANGE = "RX_POWER_OUT_OF_RANGE"
REASON_MODE_NOT_FEASIBLE = "MODE_NOT_FEASIBLE"
REASON_ACTIVE_CARRIER_INFEASIBLE = "ACTIVE_CARRIER_INFEASIBLE"
# GNPy produced a non-finite margin (e.g. receiver SNR assumptions outside the
# BER model's validity: negative total SNR -> NaN). Never report NaN as a
# number; never fabricate a BER. Mark infeasible with this reason instead.
REASON_RECEIVER_MODEL_UNDEFINED = "RECEIVER_MODEL_UNDEFINED"


@dataclass
class QoTResult:
    """Typed QoT result. Fields mirror plan 6.3 exactly (no extras)."""

    schema_version: int
    request_id: str
    candidate_path: list[str]
    mode: str
    feasible: bool
    osnr_db: Optional[float]
    gsnr_db: Optional[float]
    pre_fec_ber: Optional[float]
    q_margin_db: Optional[float]
    received_power_dbm: Optional[float]
    rejection_reasons: list[str] = field(default_factory=list)
    gnpy_version: str = ""
    model_sha256: str = ""
    raw_result_file: Optional[str] = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "QoTResult":
        return cls(**d)


def validate_result(d: dict[str, Any]) -> list[str]:
    """Hand-rolled validation of a result dict against QOT_RESULT_SCHEMA.

    Returns a list of violation strings (empty = valid). No external dependency:
    the brief allows hand-rolled checks; keeps the dependency lock minimal.
    """
    errors: list[str] = []
    if not isinstance(d, dict):
        return ["result is not a JSON object"]
    for key in QOT_RESULT_SCHEMA["required"]:
        if key not in d:
            errors.append(f"missing required field: {key}")
    for key in d:
        if key not in QOT_RESULT_SCHEMA["properties"]:
            errors.append(f"unexpected field: {key}")
    props = QOT_RESULT_SCHEMA["properties"]
    if "schema_version" in d and d["schema_version"] != SCHEMA_VERSION:
        errors.append(f"schema_version must be {SCHEMA_VERSION}")
    if "request_id" in d and not (isinstance(d["request_id"], str) and d["request_id"]):
        errors.append("request_id must be a non-empty string")
    if "candidate_path" in d:
        cp = d["candidate_path"]
        if not (
            isinstance(cp, list)
            and len(cp) >= 2
            and all(isinstance(x, str) for x in cp)
        ):
            errors.append("candidate_path must be a list of >= 2 strings")
    if "mode" in d and not (isinstance(d["mode"], str) and d["mode"]):
        errors.append("mode must be a non-empty string")
    if "feasible" in d and not isinstance(d["feasible"], bool):
        errors.append("feasible must be a boolean")
    for num_field in (
        "osnr_db",
        "gsnr_db",
        "pre_fec_ber",
        "q_margin_db",
        "received_power_dbm",
    ):
        v = d.get(num_field)
        if v is not None and not isinstance(v, (int, float)):
            errors.append(f"{num_field} must be number or null")
    if (
        "pre_fec_ber" in d
        and isinstance(d["pre_fec_ber"], (int, float))
        and d["pre_fec_ber"] < 0
    ):
        errors.append("pre_fec_ber must be >= 0")
    if "rejection_reasons" in d and not (
        isinstance(d["rejection_reasons"], list)
        and all(isinstance(x, str) for x in d["rejection_reasons"])
    ):
        errors.append("rejection_reasons must be a list of strings")
    import re

    if "gnpy_version" in d and not re.match(
        props["gnpy_version"]["pattern"], str(d.get("gnpy_version", ""))
    ):
        errors.append("gnpy_version must match X.Y.Z")
    if "model_sha256" in d and not re.match(
        props["model_sha256"]["pattern"], str(d.get("model_sha256", ""))
    ):
        errors.append("model_sha256 must be 64 lowercase hex chars")
    if (
        "raw_result_file" in d
        and d["raw_result_file"] is not None
        and not isinstance(d["raw_result_file"], str)
    ):
        errors.append("raw_result_file must be string or null")
    return errors


def write_schema(path: str) -> None:
    """Export the response JSON schema for reuse by other agents."""
    with open(path, "w", encoding="utf-8") as f:
        json.dump(QOT_RESULT_SCHEMA, f, indent=2)
        f.write("\n")
