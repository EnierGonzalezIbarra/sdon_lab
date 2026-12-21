"""Engineering-scenario validation, load-time resolution and normalisation.

A scenario is ONE exercise part × wavelength window (amendment A0-1): route
graph, operating point, component blocks, reserves, policies and declared
assumptions — never hidden parameter overrides. Validation is collect-all
(house style): structural violations raise the frozen ``ScenarioSchemaError``;
route-graph violations raise ``RouteError``; catalogue misses raise
``UnknownProfileReferenceError``; wavelengths outside a referenced profile's
coverage raise ``WavelengthRangeError`` (brief, frozen-shape note).

Every referenced fiber profile is resolved at ``operating_point.wavelength_nm``
at LOAD time (even for null-length edges — resolution is length-independent)
and attached to each ``RouteEdge``; calculation modules (A2) consume the
resolved values and never re-resolve or branch on profile identity.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from . import graph
from .catalog import load_catalog
from .errors import (
    ScenarioSchemaError,
    UnknownProfileReferenceError,
    WavelengthRangeError,
)
from .graph import RouteEdge
from .profile import (
    ID_RE as _PROFILE_ID_RE,
    ProvenanceRecord,
    parse_provenance_records,
    resolve_fiber_properties,
)
from .provenance import (
    canonical_json,
    is_provenance_error,
    sha256_text,
    validate_provenance_records,
)

SCENARIO_SCHEMA_VERSION = 1

CALCULATION_POLICIES = frozenset({"course_compatible", "discrete_component"})
SPLICE_POLICIES = frozenset(
    {"explicit_count", "course_reel_rate", "discrete_reel_count"}
)
FEC_TREATMENTS = frozenset({"coding_gain", "penalty", "ambiguous"})
PMD_COMBINATION_RULES = frozenset({"uniform", "rss_independent"})
COMPENSATION_MODES = frozenset(
    {
        "solve_dcf_length",
        "solve_smf_length",
        "residual_target",
        "solve_smf_then_dcf_zero_residual",  # amendment A0-8 (T2.3 P5)
    }
)
REPEATER_KINDS = frozenset({"edfa", "regenerator-3r"})

OPERATING_POINT_KEYS = (
    "transmitter_power_dbm",
    "wavelength_nm",
    "spectral_width_nm",
    "bit_rate_gbps",
    "receiver_sensitivity_dbm",
    "required_ber",
)
RESERVE_KEYS = (
    "fiber_aging_db_per_km",
    "equipment_aging_db",
    "isi_penalty_db",
    "safety_margin_db",
)
TOP_FIELDS = {
    "scenario_schema_version",
    "scenario_id",
    "purpose",
    "description",
    "provenance",
    "operating_point",
    "route",
    "components",
    "reserves",
    "fec",
    "calculation_policy",
    "dispersion_budget",
    "pmd",
    "repeaters",
    "assumptions",
    "compensation",  # amendment A0-8, top-level scenario field
}


@dataclass(frozen=True)
class ValidatedScenario:
    scenario_schema_version: int
    scenario_id: str
    purpose: str
    description: str
    provenance: tuple[ProvenanceRecord, ...]
    operating_point: dict  # frozen keys per CONTRACTS §4.3 (nullable values)
    source: str
    destination: str
    nodes: tuple[dict, ...]  # {id, kind}
    edges: tuple[RouteEdge, ...]
    connectors: dict  # {count, loss_db_each, component_profile_id, assumed}
    splices: dict  # {policy, count, loss_db_each, reel_length_km}
    splitters: tuple[dict, ...]  # {node, component_profile_id, selected_outputs}
    other_passive: tuple[dict, ...]
    reserves: dict  # {fiber_aging_db_per_km, equipment_aging_db, isi_penalty_db, safety_margin_db}
    fec: dict | None  # {value_db, treatment}
    calculation_policy: str
    dispersion_budget: dict  # {max_pulse_broadening_ps, max_residual_dispersion_ps_nm}
    pmd: dict  # {combination_rule, allowable_delay_ps}
    repeaters: tuple[dict, ...]
    assumptions: tuple[str, ...]
    warnings: tuple[str, ...]  # computed at load
    scenario_sha256: str  # sha256 of canonical JSON of the source document
    profile_sha256: dict[str, str]  # referenced profile ids -> file sha256
    # Amendment A0-8 requires the top-level compensation mode to reach A2's
    # compensation.py; the brief's frozen shape omits it, so it is appended
    # here as an optional trailing field (flagged in the task report).
    compensation: dict | None = None


# --- small guards (bool checked BEFORE number, house rule) --------------------


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _finite(value: Any) -> bool:
    return _is_number(value) and math.isfinite(float(value))


def _check_number(
    errors: list[str],
    where: str,
    value: Any,
    *,
    minimum: float | None = None,
    exclusive_min: bool = False,
    nullable: bool = False,
    require: bool = True,
) -> bool:
    if value is None:
        if nullable or not require:
            return False
        errors.append(f"missing_field: {where} is required")
        return False
    if isinstance(value, bool):
        errors.append(f"bool_as_number: {where} must be a number, got a boolean")
        return False
    if not _finite(value):
        errors.append(f"nan_value: {where} must be a finite number, got {value!r}")
        return False
    if exclusive_min and minimum is None:
        minimum = 0.0  # an exclusive minimum on a physical quantity means > 0
    if minimum is not None:
        bad = float(value) <= minimum if exclusive_min else float(value) < minimum
        if bad:
            errors.append(
                f"impossible_range: {where} must be {'>' if exclusive_min else '>='} {minimum}, got {value}"
            )
            return False
    return True


def _check_string(errors: list[str], where: str, value: Any, *, nullable: bool = False):
    if value is None:
        if nullable:
            return None
        errors.append(f"missing_field: {where} is required")
        return None
    if not isinstance(value, str) or not value.strip():
        errors.append(
            f"invalid_type: {where} must be a non-empty string, got {value!r}"
        )
        return None
    return value


def _check_string_list(
    errors: list[str], where: str, value: Any, *, require: bool = True
):
    if value is None:
        if require:
            errors.append(f"missing_field: {where} is required")
        return []
    if not isinstance(value, list):
        errors.append(f"invalid_type: {where} must be a list, got {value!r}")
        return []
    result = []
    for index, item in enumerate(value):
        if not isinstance(item, str) or not item.strip():
            errors.append(
                f"invalid_type: {where}[{index}] must be a non-empty string, got {item!r}"
            )
        else:
            result.append(item)
    return result


# --- block parsers (structural; collect everything) ---------------------------


def _parse_operating_point(errors: list[str], raw: Any) -> dict | None:
    if not isinstance(raw, dict):
        errors.append(f"invalid_type: operating_point must be a mapping, got {raw!r}")
        return None
    unknown = sorted(set(raw) - set(OPERATING_POINT_KEYS))
    if unknown:
        errors.append(f"invalid_type: operating_point has unknown fields {unknown}")
    for key in OPERATING_POINT_KEYS:
        if key not in raw:
            errors.append(
                f"missing_field: operating_point.{key} is required (null is allowed)"
            )
    out: dict[str, Any] = {}
    out["transmitter_power_dbm"] = (
        float(raw["transmitter_power_dbm"])
        if _check_number(
            errors,
            "operating_point.transmitter_power_dbm",
            raw.get("transmitter_power_dbm"),
            nullable=True,
            require=False,
        )
        else None
    )
    if _check_number(
        errors,
        "operating_point.wavelength_nm",
        raw.get("wavelength_nm"),
        exclusive_min=True,
    ):
        out["wavelength_nm"] = float(raw["wavelength_nm"])
    else:
        out["wavelength_nm"] = None
    out["spectral_width_nm"] = (
        float(raw["spectral_width_nm"])
        if _check_number(
            errors,
            "operating_point.spectral_width_nm",
            raw.get("spectral_width_nm"),
            minimum=0.0,
            nullable=True,
            require=False,
        )
        else None
    )
    out["bit_rate_gbps"] = (
        float(raw["bit_rate_gbps"])
        if _check_number(
            errors,
            "operating_point.bit_rate_gbps",
            raw.get("bit_rate_gbps"),
            minimum=0.0,
            nullable=True,
            require=False,
        )
        else None
    )
    out["receiver_sensitivity_dbm"] = (
        float(raw["receiver_sensitivity_dbm"])
        if _check_number(
            errors,
            "operating_point.receiver_sensitivity_dbm",
            raw.get("receiver_sensitivity_dbm"),
            nullable=True,
            require=False,
        )
        else None
    )
    out["required_ber"] = (
        float(raw["required_ber"])
        if _check_number(
            errors,
            "operating_point.required_ber",
            raw.get("required_ber"),
            minimum=0.0,
            nullable=True,
            require=False,
        )
        else None
    )
    # §4.3: bit_rate_gbps is converted to bit_rate_bps ONCE, at load.
    out["bit_rate_bps"] = (
        out["bit_rate_gbps"] * 1.0e9 if out["bit_rate_gbps"] is not None else None
    )
    return out


def _parse_connectors(errors: list[str], raw: Any) -> dict | None:
    if not isinstance(raw, dict):
        errors.append(
            f"invalid_type: components.connectors must be a mapping, got {raw!r}"
        )
        return None
    unknown = sorted(
        set(raw) - {"count", "loss_db_each", "component_profile_id", "assumed"}
    )
    if unknown:
        errors.append(
            f"invalid_type: components.connectors has unknown fields {unknown}"
        )
    count = raw.get("count")
    if not isinstance(count, int) or isinstance(count, bool) or count < 0:
        errors.append(
            f"invalid_type: components.connectors.count={count!r} must be an integer >= 0"
        )
    if not _check_number(
        errors,
        "components.connectors.loss_db_each",
        raw.get("loss_db_each"),
        minimum=0.0,
    ):
        pass
    assumed = raw.get("assumed")
    if not isinstance(assumed, bool):
        errors.append(
            f"invalid_type: components.connectors.assumed={assumed!r} must be a boolean"
        )
    component_id = raw.get("component_profile_id")
    if component_id is not None:
        _check_string(
            errors, "components.connectors.component_profile_id", component_id
        )
    return {
        "count": count
        if isinstance(count, int) and not isinstance(count, bool)
        else None,
        "loss_db_each": float(raw["loss_db_each"])
        if _finite(raw.get("loss_db_each"))
        else None,
        "component_profile_id": component_id,
        "assumed": assumed,
    }


def _parse_splices(errors: list[str], raw: Any) -> dict | None:
    if not isinstance(raw, dict):
        errors.append(
            f"invalid_type: components.splices must be a mapping, got {raw!r}"
        )
        return None
    unknown = sorted(set(raw) - {"policy", "count", "loss_db_each", "reel_length_km"})
    if unknown:
        errors.append(f"invalid_type: components.splices has unknown fields {unknown}")
    policy = raw.get("policy")
    if policy not in SPLICE_POLICIES:
        errors.append(
            f"invalid_policy: components.splices.policy={policy!r} is not one of {sorted(SPLICE_POLICIES)}"
        )
    if not _check_number(
        errors, "components.splices.loss_db_each", raw.get("loss_db_each"), minimum=0.0
    ):
        pass
    count = raw.get("count")
    reel = raw.get("reel_length_km")
    if policy == "explicit_count":
        if not isinstance(count, int) or isinstance(count, bool) or count < 0:
            errors.append(
                f"invalid_policy: components.splices.policy explicit_count requires an integer count >= 0, got {count!r}"
            )
    elif policy in ("course_reel_rate", "discrete_reel_count"):
        if reel is None:
            errors.append(
                f"invalid_policy: components.splices.policy {policy!r} requires a positive reel_length_km (got null)"
            )
        elif not _check_number(
            errors, "components.splices.reel_length_km", reel, exclusive_min=True
        ):
            pass  # _check_number already appended impossible_range / nan_value / bool_as_number
        if count is not None:
            errors.append(
                f"invalid_policy: components.splices.policy {policy!r} does not accept an explicit count (got {count!r}); count stays null"
            )
    return {
        "policy": policy,
        "count": count
        if isinstance(count, int) and not isinstance(count, bool)
        else None,
        "loss_db_each": float(raw["loss_db_each"])
        if _finite(raw.get("loss_db_each"))
        else None,
        "reel_length_km": float(reel) if _finite(reel) else None,
    }


def _parse_splitters(
    errors: list[str], raw: Any, node_kinds: dict[str, str]
) -> tuple[dict, ...]:
    if raw is None:
        return ()
    if not isinstance(raw, list):
        errors.append(f"invalid_type: components.splitters must be a list, got {raw!r}")
        return ()
    result: list[dict] = []
    for index, entry in enumerate(raw):
        where = f"components.splitters[{index}]"
        if not isinstance(entry, dict):
            errors.append(f"invalid_type: {where} must be a mapping")
            continue
        unknown = sorted(
            set(entry) - {"node", "component_profile_id", "selected_outputs"}
        )
        if unknown:
            errors.append(f"invalid_type: {where} has unknown fields {unknown}")
        node = _check_string(errors, f"{where}.node", entry.get("node"))
        if node is not None and node_kinds.get(node) != "splitter":
            errors.append(
                f"invalid_type: {where}.node {node!r} is not a declared splitter node (kinds: {node_kinds.get(node)!r})"
            )
        component_id = _check_string(
            errors, f"{where}.component_profile_id", entry.get("component_profile_id")
        )
        outputs = entry.get("selected_outputs")
        if not isinstance(outputs, list) or not outputs:
            errors.append(
                f"invalid_type: {where}.selected_outputs must be a non-empty list of output port numbers"
            )
            outputs = []
        else:
            for port in outputs:
                if not isinstance(port, int) or isinstance(port, bool) or port < 1:
                    errors.append(
                        f"invalid_type: {where}.selected_outputs entry {port!r} must be an integer >= 1"
                    )
        result.append(
            {
                "node": node,
                "component_profile_id": component_id,
                "selected_outputs": tuple(outputs),
            }
        )
    return tuple(result)


def _parse_other_passive(errors: list[str], raw: Any) -> tuple[dict, ...]:
    if raw is None:
        return ()
    if not isinstance(raw, list):
        errors.append(
            f"invalid_type: components.other_passive must be a list, got {raw!r}"
        )
        return ()
    result: list[dict] = []
    for index, entry in enumerate(raw):
        where = f"components.other_passive[{index}]"
        if not isinstance(entry, dict):
            errors.append(f"invalid_type: {where} must be a mapping")
            continue
        unknown = sorted(set(entry) - {"name", "loss_db"})
        if unknown:
            errors.append(f"invalid_type: {where} has unknown fields {unknown}")
        name = _check_string(errors, f"{where}.name", entry.get("name"))
        loss = entry.get("loss_db")
        if not _check_number(errors, f"{where}.loss_db", loss, minimum=0.0):
            pass
        result.append({"name": name, "loss_db": float(loss) if _finite(loss) else None})
    return tuple(result)


def _parse_reserves(errors: list[str], raw: Any) -> dict | None:
    if not isinstance(raw, dict):
        errors.append(f"invalid_type: reserves must be a mapping, got {raw!r}")
        return None
    unknown = sorted(set(raw) - set(RESERVE_KEYS))
    if unknown:
        errors.append(f"invalid_type: reserves has unknown fields {unknown}")
    out: dict[str, float] = {}
    for key in RESERVE_KEYS:
        if key not in raw:
            errors.append(f"missing_field: reserves.{key} is required")
        if _check_number(
            errors,
            f"reserves.{key}",
            raw.get(key),
            minimum=0.0,
        ):
            out[key] = float(raw[key])
        else:
            out[key] = (
                0.0  # unreachable on success: errors above already fail validation
            )
    return out


def _parse_fec(errors: list[str], raw: Any) -> dict | None:
    if raw is None:
        return None
    if not isinstance(raw, dict):
        errors.append(f"invalid_type: fec must be a mapping or null, got {raw!r}")
        return None
    unknown = sorted(set(raw) - {"value_db", "treatment"})
    if unknown:
        errors.append(f"invalid_type: fec has unknown fields {unknown}")
    value_db = raw.get("value_db")
    if not _check_number(
        errors, "fec.value_db", value_db, minimum=0.0, nullable=True, require=False
    ):
        pass
    treatment = raw.get("treatment")
    if treatment is not None and treatment not in FEC_TREATMENTS:
        errors.append(
            f"invalid_type: fec.treatment={treatment!r} is not one of {sorted(FEC_TREATMENTS)}"
        )
    return {
        "value_db": float(value_db) if _finite(value_db) else None,
        "treatment": treatment,
    }


def _parse_dispersion_budget(errors: list[str], raw: Any) -> dict | None:
    if raw is None:
        return None
    if not isinstance(raw, dict):
        errors.append(
            f"invalid_type: dispersion_budget must be a mapping or null, got {raw!r}"
        )
        return None
    unknown = sorted(
        set(raw) - {"max_pulse_broadening_ps", "max_residual_dispersion_ps_nm"}
    )
    if unknown:
        errors.append(f"invalid_type: dispersion_budget has unknown fields {unknown}")
    out = {}
    for key in ("max_pulse_broadening_ps", "max_residual_dispersion_ps_nm"):
        if not _check_number(
            errors,
            f"dispersion_budget.{key}",
            raw.get(key),
            minimum=0.0,
            nullable=True,
            require=False,
        ):
            pass
        out[key] = float(raw[key]) if _finite(raw.get(key)) else None
    return out


def _parse_pmd(errors: list[str], raw: Any) -> dict:
    out = {"combination_rule": None, "allowable_delay_ps": None}
    if raw is None:
        return out
    if not isinstance(raw, dict):
        errors.append(f"invalid_type: pmd must be a mapping, got {raw!r}")
        return out
    unknown = sorted(set(raw) - {"combination_rule", "allowable_delay_ps"})
    if unknown:
        errors.append(f"invalid_type: pmd has unknown fields {unknown}")
    rule = raw.get("combination_rule")
    if rule is not None and rule not in PMD_COMBINATION_RULES:
        errors.append(
            f"invalid_type: pmd.combination_rule={rule!r} is not one of {sorted(PMD_COMBINATION_RULES)}"
        )
    out["combination_rule"] = rule
    if not _check_number(
        errors,
        "pmd.allowable_delay_ps",
        raw.get("allowable_delay_ps"),
        minimum=0.0,
        nullable=True,
        require=False,
    ):
        pass
    out["allowable_delay_ps"] = (
        float(raw["allowable_delay_ps"])
        if _finite(raw.get("allowable_delay_ps"))
        else None
    )
    return out


def _parse_repeaters(errors: list[str], raw: Any) -> tuple[dict, ...]:
    if raw is None:
        return ()
    if not isinstance(raw, list):
        errors.append(f"invalid_type: repeaters must be a list, got {raw!r}")
        return ()
    result: list[dict] = []
    for index, entry in enumerate(raw):
        where = f"repeaters[{index}]"
        if not isinstance(entry, dict):
            errors.append(f"invalid_type: {where} must be a mapping")
            continue
        unknown = sorted(
            set(entry)
            - {
                "kind",
                "node",
                "component_profile_id",
                "proposed_gain_db",
                "course_required_gain_db",
                "course_required_gain_provenance",
            }
        )
        if unknown:
            errors.append(f"invalid_type: {where} has unknown fields {unknown}")
        kind = entry.get("kind")
        if kind not in REPEATER_KINDS:
            errors.append(
                f"invalid_type: {where}.kind={kind!r} is not one of {sorted(REPEATER_KINDS)}"
            )
        component_id = _check_string(
            errors, f"{where}.component_profile_id", entry.get("component_profile_id")
        )
        node = _check_string(errors, f"{where}.node", entry.get("node"), nullable=True)
        proposed = entry.get("proposed_gain_db")
        if proposed is not None:
            if (
                not isinstance(proposed, list)
                or not proposed
                or any(not _finite(item) or float(item) <= 0 for item in proposed)
            ):
                errors.append(
                    f"invalid_type: {where}.proposed_gain_db must be a non-empty list of positive gains or null"
                )
        required_gain = entry.get("course_required_gain_db")
        if required_gain is not None and not _finite(required_gain):
            errors.append(
                f"invalid_type: {where}.course_required_gain_db must be a number or null"
            )
        provenance_note = entry.get("course_required_gain_provenance")
        if provenance_note is not None and (
            not isinstance(provenance_note, str) or not provenance_note.strip()
        ):
            errors.append(
                f"invalid_type: {where}.course_required_gain_provenance must be a string or null"
            )
        result.append(
            {
                "kind": kind,
                "node": node,
                "component_profile_id": component_id,
                "proposed_gain_db": tuple(float(item) for item in proposed)
                if isinstance(proposed, list)
                else None,
                "course_required_gain_db": float(required_gain)
                if _finite(required_gain)
                else None,
                "course_required_gain_provenance": provenance_note,
            }
        )
    return tuple(result)


def _parse_compensation(errors: list[str], raw: Any) -> dict | None:
    if raw is None:
        return None
    if not isinstance(raw, dict):
        errors.append(
            f"invalid_type: compensation must be a mapping or null, got {raw!r}"
        )
        return None
    unknown = sorted(set(raw) - {"mode"})
    if unknown:
        errors.append(f"invalid_type: compensation has unknown fields {unknown}")
    mode = _check_string(errors, "compensation.mode", raw.get("mode"))
    if mode is not None and mode not in COMPENSATION_MODES:
        errors.append(
            f"invalid_policy: compensation.mode={mode!r} is not one of {sorted(COMPENSATION_MODES)}"
        )
    return {"mode": mode}


# --- main entry points ---------------------------------------------------------


def validate_scenario(
    document: dict, *, catalog_root: Path | None = None
) -> ValidatedScenario:
    """Validate a scenario document; raise the frozen error class per failure kind."""
    if not isinstance(document, dict):
        raise ScenarioSchemaError(
            f"invalid_type: scenario must be a mapping, got {type(document).__name__}"
        )
    errors: list[str] = []
    unknown = sorted(set(document) - TOP_FIELDS)
    if unknown:
        errors.append(
            f"invalid_type: unknown scenario fields {unknown}; allowed: {sorted(TOP_FIELDS)}"
        )
    for key in (
        "scenario_schema_version",
        "scenario_id",
        "purpose",
        "description",
        "provenance",
        "operating_point",
        "route",
        "components",
        "reserves",
        "calculation_policy",
        "assumptions",
    ):
        if key not in document:
            errors.append(f"missing_field: {key} is required")
    version = document.get("scenario_schema_version")
    if isinstance(version, bool) or version != SCENARIO_SCHEMA_VERSION:
        errors.append(
            f"unsupported_schema_version: scenario_schema_version={version!r}; this validator supports {SCENARIO_SCHEMA_VERSION}"
        )
    scenario_id = document.get("scenario_id")
    if not isinstance(scenario_id, str) or not _PROFILE_ID_RE.match(scenario_id):
        errors.append(
            f"invalid_id: scenario_id {scenario_id!r} must match {_PROFILE_ID_RE.pattern}"
        )
    for key in ("purpose", "description"):
        _check_string(errors, key, document.get(key))

    operating_point = _parse_operating_point(errors, document.get("operating_point"))
    route = document.get("route")
    nodes: tuple[dict, ...] = ()
    raw_edges: list[dict] = []
    source = destination = None
    if not isinstance(route, dict):
        errors.append(f"invalid_type: route must be a mapping, got {route!r}")
    else:
        route_unknown = sorted(set(route) - {"source", "destination", "nodes", "edges"})
        if route_unknown:
            errors.append(f"invalid_type: route has unknown fields {route_unknown}")
        source = _check_string(errors, "route.source", route.get("source"))
        destination = _check_string(
            errors, "route.destination", route.get("destination")
        )
        raw_nodes = route.get("nodes")
        if not isinstance(raw_nodes, list) or not raw_nodes:
            errors.append("invalid_type: route.nodes must be a non-empty list")
        else:
            nodes = tuple(dict(node) for node in raw_nodes if isinstance(node, dict))
        raw_edges_raw = route.get("edges")
        if not isinstance(raw_edges_raw, list) or not raw_edges_raw:
            errors.append("invalid_type: route.edges must be a non-empty list")
        else:
            for index, edge in enumerate(raw_edges_raw):
                where = f"route.edges[{index}]"
                if not isinstance(edge, dict):
                    errors.append(f"invalid_type: {where} must be a mapping")
                    continue
                edge_unknown = sorted(
                    set(edge) - {"id", "from", "to", "fiber_profile_id", "length_km"}
                )
                if edge_unknown:
                    errors.append(
                        f"invalid_type: {where} has unknown fields {edge_unknown}"
                    )
                edge_id = _check_string(errors, f"{where}.id", edge.get("id"))
                from_node = _check_string(errors, f"{where}.from", edge.get("from"))
                to_node = _check_string(errors, f"{where}.to", edge.get("to"))
                fiber_id = _check_string(
                    errors, f"{where}.fiber_profile_id", edge.get("fiber_profile_id")
                )
                length = edge.get("length_km")
                if length is not None and not _check_number(
                    errors, f"{where}.length_km", length, exclusive_min=True
                ):
                    pass
                raw_edges.append(
                    {
                        "id": edge_id,
                        "from": from_node,
                        "to": to_node,
                        "fiber_profile_id": fiber_id,
                        "length_km": float(length) if _finite(length) else None,
                    }
                )

    components = document.get("components")
    connectors = splices = None
    splitters: tuple[dict, ...] = ()
    other_passive: tuple[dict, ...] = ()
    node_kinds: dict[str, str] = {}
    if not isinstance(components, dict):
        errors.append(f"invalid_type: components must be a mapping, got {components!r}")
    else:
        comp_unknown = sorted(
            set(components) - {"connectors", "splices", "splitters", "other_passive"}
        )
        if comp_unknown:
            errors.append(f"invalid_type: components has unknown fields {comp_unknown}")
        if "connectors" not in components:
            errors.append("missing_field: components.connectors is required")
        if "splices" not in components:
            errors.append("missing_field: components.splices is required")
        connectors = _parse_connectors(errors, components.get("connectors"))
        splices = _parse_splices(errors, components.get("splices"))
        for node in nodes:
            if isinstance(node.get("id"), str):
                node_kinds[node["id"]] = node.get("kind")
        splitters = _parse_splitters(errors, components.get("splitters"), node_kinds)
        other_passive = _parse_other_passive(errors, components.get("other_passive"))

    reserves = _parse_reserves(errors, document.get("reserves"))
    fec = _parse_fec(errors, document.get("fec"))
    calculation_policy = document.get("calculation_policy")
    if calculation_policy not in CALCULATION_POLICIES:
        errors.append(
            f"invalid_policy: calculation_policy={calculation_policy!r} is not one of {sorted(CALCULATION_POLICIES)}"
        )
    dispersion_budget = _parse_dispersion_budget(
        errors, document.get("dispersion_budget")
    )
    pmd = _parse_pmd(errors, document.get("pmd"))
    repeaters = _parse_repeaters(errors, document.get("repeaters"))
    compensation = _parse_compensation(errors, document.get("compensation"))
    assumptions = _check_string_list(errors, "assumptions", document.get("assumptions"))

    if errors:
        raise ScenarioSchemaError(
            f"scenario {document.get('scenario_id')!r} is invalid: " + "; ".join(errors)
        )

    assert (
        operating_point is not None
        and source
        and destination
        and connectors
        and splices
    )
    wavelength = operating_point["wavelength_nm"]

    # Route graph (graph.py): dangling/duplicate/endpoint/cycle/connectivity.
    splitter_destination_nodes = frozenset(
        entry["node"]
        for entry in splitters
        if entry.get("node") and entry.get("selected_outputs")
    )
    graph.validate_route(
        nodes,
        raw_edges,
        source,
        destination,
        splitter_destination_nodes=splitter_destination_nodes,
    )

    # Catalogue references (fail-closed, typed).
    catalog = load_catalog(catalog_root)
    fiber_refs: set[str] = set()
    component_refs: set[str] = set()
    for edge in raw_edges:
        if edge["fiber_profile_id"]:
            fiber_refs.add(edge["fiber_profile_id"])
    if connectors["component_profile_id"]:
        component_refs.add(connectors["component_profile_id"])
    for entry in splitters:
        if entry["component_profile_id"]:
            component_refs.add(entry["component_profile_id"])
    for entry in repeaters:
        if entry["component_profile_id"]:
            component_refs.add(entry["component_profile_id"])

    missing_fibers = sorted(fiber_refs - set(catalog.fibers))
    if missing_fibers:
        raise UnknownProfileReferenceError(
            f"unknown_fiber_profile: {missing_fibers} are not in the catalogue"
        )
    missing_components = sorted(component_refs - set(catalog.components))
    if missing_components:
        raise UnknownProfileReferenceError(
            f"unknown_component_profile: {missing_components} are not in the catalogue"
        )

    kind_errors: list[str] = []
    if connectors["component_profile_id"]:
        component = catalog.components[connectors["component_profile_id"]]
        if component.kind != "connector":
            kind_errors.append(
                f"invalid_type: components.connectors.component_profile_id {component.component_id!r} has kind {component.kind!r}, expected 'connector'"
            )
    for entry in splitters:
        component = catalog.components[entry["component_profile_id"]]
        if component.kind != "splitter":
            kind_errors.append(
                f"invalid_type: components.splitters node {entry['node']!r} references {component.component_id!r} with kind {component.kind!r}, expected 'splitter'"
            )
        if component.split_ratio is not None:
            out_of_range = [
                port
                for port in entry["selected_outputs"]
                if port > component.split_ratio
            ]
            if out_of_range:
                kind_errors.append(
                    f"impossible_range: components.splitters node {entry['node']!r} selects outputs {out_of_range} beyond split_ratio {component.split_ratio}"
                )
    for entry in repeaters:
        component = catalog.components[entry["component_profile_id"]]
        if component.kind != entry["kind"]:
            kind_errors.append(
                f"invalid_type: repeaters entry kind {entry['kind']!r} references {component.component_id!r} with kind {component.kind!r}"
            )
    if kind_errors:
        raise ScenarioSchemaError(
            "scenario component references are invalid: " + "; ".join(kind_errors)
        )

    # Load-time resolution at the declared wavelength (brief: frozen-shape note;
    # amendment A0-5: resolution is length-independent, null lengths still resolve).
    resolved_edges: list[RouteEdge] = []
    for edge in raw_edges:
        profile = catalog.fibers[edge["fiber_profile_id"]]
        minimum, maximum = profile.wavelength_coverage_nm
        if not minimum <= wavelength <= maximum:
            raise WavelengthRangeError(
                f"wavelength_out_of_coverage: scenario {scenario_id!r} operates at {wavelength} nm but "
                f"fiber profile {profile.profile_id!r} declares coverage [{minimum}, {maximum}] nm"
            )
        resolved = resolve_fiber_properties(profile, wavelength)
        resolved_edges.append(
            RouteEdge(
                id=edge["id"],
                from_node=edge["from"],
                to_node=edge["to"],
                fiber_profile_id=edge["fiber_profile_id"],
                length_km=edge["length_km"],
                resolved=resolved,
            )
        )

    # Provenance (frozen record shape; shared with profiles).
    provenance_errors = validate_provenance_records(document.get("provenance"))
    if provenance_errors:
        raise _provenance_or_schema(document, provenance_errors)
    records = parse_provenance_records(document["provenance"])

    # Warnings computed at load (brief step 7).
    warnings: list[str] = []
    if connectors["assumed"] is True:
        warnings.append(
            "assumed_connector_count: components.connectors.assumed is true — the connector count is an "
            "assumed input, not stated by the source document"
        )
    if fec is not None and fec["value_db"] is not None and fec["treatment"] is None:
        warnings.append(
            "fec_source_unspecified: fec.value_db is present without a treatment definition — the source "
            "did not state whether it is a coding gain or a penalty"
        )

    try:
        scenario_sha256 = sha256_text(canonical_json(document))
    except TypeError as exc:
        raise ScenarioSchemaError(
            f"invalid_type: scenario document is not canonical-JSON serialisable: {exc}"
        ) from exc

    profile_hashes: dict[str, str] = {}
    for profile_id in sorted(fiber_refs):
        profile_hashes[profile_id] = catalog.fiber_sha256[profile_id]
    for component_id in sorted(component_refs):
        profile_hashes[component_id] = catalog.component_sha256[component_id]

    return ValidatedScenario(
        scenario_schema_version=SCENARIO_SCHEMA_VERSION,
        scenario_id=scenario_id,
        purpose=document["purpose"],
        description=document["description"],
        provenance=records,
        operating_point=operating_point,
        source=source,
        destination=destination,
        nodes=nodes,
        edges=tuple(resolved_edges),
        connectors=connectors,
        splices=splices,
        splitters=splitters,
        other_passive=other_passive,
        reserves=reserves,
        fec=fec,
        calculation_policy=calculation_policy,
        dispersion_budget=dispersion_budget,
        pmd=pmd,
        repeaters=repeaters,
        assumptions=tuple(assumptions),
        warnings=tuple(warnings),
        scenario_sha256=scenario_sha256,
        profile_sha256=profile_hashes,
        compensation=compensation,
    )


def _provenance_or_schema(document: dict, provenance_errors: list[str]):
    """Provenance failures raise the frozen ProvenanceError (shared taxonomy)."""
    from .errors import ProvenanceError

    return ProvenanceError(
        f"scenario {document.get('scenario_id')!r} provenance is invalid: "
        + "; ".join(provenance_errors)
    )


def load_scenario(path: Path, *, catalog_root: Path | None = None) -> ValidatedScenario:
    """Read a scenario YAML file, validate it and resolve edges at load time."""
    path = Path(path)
    try:
        with path.open("r", encoding="utf-8") as stream:
            document = yaml.safe_load(stream)
    except yaml.YAMLError as exc:
        raise ScenarioSchemaError(
            f"invalid_type: {path} is not valid YAML: {exc}"
        ) from exc
    if not isinstance(document, dict):
        raise ScenarioSchemaError(
            f"invalid_type: {path} must contain a YAML mapping, got {type(document).__name__}"
        )
    scenario_id = document.get("scenario_id")
    if isinstance(scenario_id, str) and scenario_id != path.stem:
        raise ScenarioSchemaError(
            f"invalid_id: scenario_id {scenario_id!r} does not match the file name stem {path.stem!r} "
            "(scenario ids match filenames, brief data-catalog rule)"
        )
    return validate_scenario(document, catalog_root=catalog_root)
