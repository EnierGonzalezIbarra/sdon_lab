"""TASK-A4-001 (SDON lab): typed QoT result contract, plan section 6.3.

Schema version 1. Every field GNPy does not produce MUST be null — this module
never synthesizes metrics. Units and metric definitions:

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

import json
from dataclasses import dataclass, field, asdict
from typing import Any, Optional

SCHEMA_VERSION = 1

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
    """Export the JSON schema for reuse by other agents."""
    with open(path, "w", encoding="utf-8") as f:
        json.dump(QOT_RESULT_SCHEMA, f, indent=2)
        f.write("\n")
