"""Result dataclasses, canonical serialisation and the shared §5.9 envelope.

Owned by A2 (TASK-LE-003). Field names are FROZEN (CONTRACTS.md §5/§7): A3
reports and A5 goldens depend on them. Every calculator result carries the
common envelope fields (scenario_id, status, status_reasons, warnings,
assumptions, models, provenance) plus its calculation-specific fields.

Status semantics (CONTRACTS.md §5.1, frozen):

* ``status`` is one of ``feasible | infeasible | indeterminate``.
  ``feasible`` is NEVER returned when a required impairment was not
  evaluated — missing inputs yield ``indeterminate`` and ``status_reasons``
  names every missing input / violated constraint.
* Nulls are semantic (house rule): ``None`` = "not produced / not provided",
  never "zero" and never "unknown measurement".
* ``warnings`` and ``assumptions`` are tuples; the engine records EVERY
  default it applies (plan §9.8: no unrecorded default).
"""

from __future__ import annotations

import dataclasses
import json
import math
from dataclasses import dataclass
from typing import Any, Iterable

from .provenance import build_result_provenance

__all__ = [
    "STATUS_FEASIBLE",
    "STATUS_INFEASIBLE",
    "STATUS_INDETERMINATE",
    "STATUSES",
    "FecInterpretation",
    "PowerBudgetResult",
    "DispersionResult",
    "PMDResult",
    "ReachConstraint",
    "ReachResult",
    "CompensationResult",
    "RepeaterPlan",
    "result_to_dict",
    "canonical_result_json",
    "build_result_envelope",
]

STATUS_FEASIBLE = "feasible"
STATUS_INFEASIBLE = "infeasible"
STATUS_INDETERMINATE = "indeterminate"
STATUSES = frozenset({STATUS_FEASIBLE, STATUS_INFEASIBLE, STATUS_INDETERMINATE})

#: Per-model/constraint evaluation states (CONTRACTS.md §5.1).
EVALUATED = "evaluated"
NOT_EVALUATED = "not_evaluated"


# --- frozen result dataclasses (field names are contract) ----------------------


@dataclass(frozen=True)
class FecInterpretation:
    """One explicit FEC interpretation (CONTRACTS.md §5.2).

    ``ambiguous`` FEC yields BOTH interpretations and the engine never picks
    one: the parent result then carries ``fec_effective_db = None``,
    ``residual_margin_db = None``, warning ``fec_treatment_ambiguous`` and
    status ``indeterminate``.
    """

    treatment: str  # coding_gain | penalty
    fec_effective_db: float  # +value_db (coding_gain) | -value_db (penalty)
    residual_margin_db: float | None  # None when raw margin not_evaluated (house
    # null semantics; frozen field names unchanged, type widened for honesty)


@dataclass(frozen=True)
class PowerBudgetResult:
    scenario_id: str
    status: str
    status_reasons: tuple[str, ...]
    warnings: tuple[str, ...]
    assumptions: tuple[str, ...]
    models: tuple[dict, ...]  # each {formula_id, model_version}
    provenance: dict  # CONTRACTS.md §5.9 envelope
    available_power_budget_db: (
        float | None
    )  # A0-10: PT - sensitivity; null if either null
    fiber_loss_db: float | None
    fiber_aging_db: float | None
    connector_loss_db: float | None
    splice_loss_db: float | None
    splitter_loss_db: float | None
    other_passive_db: float | None
    physical_loss_db: float | None  # five physical items, NOT aging/reserves
    total_allocated_db: (
        float | None
    )  # A0-9: physical + fiber aging + equip + ISI + safety
    received_power_dbm: float | None  # A0-9: PT - (physical + fiber_aging)
    raw_margin_db: float | None  # received - sensitivity
    fec_interpretations: tuple[FecInterpretation, ...] | None
    fec_effective_db: float | None  # None when ambiguous
    residual_margin_db: float | None  # None when ambiguous (see fec_interpretations)
    splice_policy: str  # echoed (§5.3); policy echo, never silent switch


@dataclass(frozen=True)
class DispersionResult:
    scenario_id: str
    status: str
    status_reasons: tuple[str, ...]
    warnings: tuple[str, ...]
    assumptions: tuple[str, ...]
    models: tuple[dict, ...]
    provenance: dict
    D_total_ps_nm: float | None  # SIGNED Σ(D_i × L_i); null when any length null (A0-5)
    sigma_chromatic_ps: float | None  # |D_total| × Δλ / 2.35; null when Δλ null
    Lmax_dispersion_km: (
        float | None
    )  # 440/(B × Δλ × |D|) single-edge form; uniform-D multi-edge only
    max_bit_rate_gbps: float | None  # A0-3 inverse: 440/(L × Δλ × |D|); uniform-D rule
    per_edge: tuple[
        dict, ...
    ]  # {edge_id, D_ps_nm_km, length_km, contribution_ps_nm | None}


@dataclass(frozen=True)
class PMDResult:
    scenario_id: str
    status: str
    status_reasons: tuple[str, ...]
    warnings: tuple[str, ...]
    assumptions: tuple[str, ...]
    models: tuple[dict, ...]
    provenance: dict
    pmd_delay_ps: float | None
    combination_rule: str | None  # the rule actually used
    allowable_delay_ps: float | None
    feasibility: str  # evaluated | not_evaluated — NEVER pass/fail without threshold
    per_edge: tuple[dict, ...]  # {edge_id, coefficient, length_km, delay_ps}


@dataclass(frozen=True)
class ReachConstraint:
    name: str  # attenuation | chromatic_dispersion | pmd
    value_km: float | None
    status: str  # evaluated | not_evaluated | infeasible (A0-6 degenerate inputs)
    missing_input: str | None  # names the absent input when not evaluated/infeasible


@dataclass(frozen=True)
class ReachResult:
    scenario_id: str
    status: str
    status_reasons: tuple[str, ...]
    warnings: tuple[str, ...]
    assumptions: tuple[str, ...]
    models: tuple[dict, ...]
    provenance: dict
    max_unregenerated_reach_km: (
        float | None
    )  # min over EVALUATED constraints; null if none
    limiting_impairment: str | None  # argmin; null if none evaluated
    constraints: tuple[ReachConstraint, ...]
    attenuation_detail: (
        dict | None
    )  # A0-6: {available_db, fixed_db, per_km_db, formula_id}


@dataclass(frozen=True)
class CompensationResult:
    scenario_id: str
    status: str
    status_reasons: tuple[str, ...]
    warnings: tuple[str, ...]
    assumptions: tuple[str, ...]
    models: tuple[dict, ...]
    provenance: dict
    mode: str  # echoed scenario field (A0-8 modes)
    bit_period_ps: float | None  # 1000/bit_rate_gbps
    permitted_broadening_ps: float | None  # dispersion_budget.max_pulse_broadening_ps
    L_smf_km: float | None
    L_dcf_km: float | None
    residual_dispersion_ps_nm: float | None  # signed D_smf×L_smf + D_dcf×L_dcf
    residual_broadening_ps: float | None  # |residual D| × Δλ / 2.35


@dataclass(frozen=True)
class RepeaterPlan:
    scenario_id: str
    status: str
    status_reasons: tuple[str, ...]
    warnings: tuple[str, ...]
    assumptions: tuple[str, ...]
    models: tuple[dict, ...]
    provenance: dict
    evidence_class: str  # CONSTANT "gain_budget_estimate" — never QoT
    segments: tuple[dict, ...]  # per repeater: {index, node, edfa_profile_id,
    # segment_loss_db, required_gain_db, gain_range_ok, band_ok,
    # output_power_ok, violations: [...]} — checks null-safe
    engine_required_gain_db: float | None  # engine-computed Σ required gains
    course_required_gain_db: float | None  # declared in scenario (A0-7), null if absent
    proposed_gain_db_sum: float | None  # Σ scenario proposed gains, null if absent
    shortfall_db: (
        float | None
    )  # max(0, max(requirement) − proposed) vs BOTH requirements
    requirement_divergence_db: float | None  # |engine − course| when both present


# --- canonical serialisation (house rule: qot/contract.py style) ---------------


def _is_dataclass_instance(value: Any) -> bool:
    return dataclasses.is_dataclass(value) and not isinstance(value, type)


def _to_json_safe(value: Any, where: str) -> Any:
    """Recursively convert a result tree to canonical-JSON-safe primitives.

    Rejects sets, Paths, dataclass remnants and any other non-JSON type, and
    non-finite floats, so ``json.dumps(..., sort_keys=True, separators=(",",
    ":"), ensure_ascii=True)`` always succeeds on the output (CONTRACTS §5.9).
    """
    if _is_dataclass_instance(value):
        return {
            field.name: _to_json_safe(
                getattr(value, field.name), f"{where}.{field.name}"
            )
            for field in dataclasses.fields(value)
        }
    if isinstance(value, dict):
        return {
            str(key): _to_json_safe(item, f"{where}[{key!r}]")
            for key, item in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [
            _to_json_safe(item, f"{where}[{index}]") for index, item in enumerate(value)
        ]
    if isinstance(value, bool) or value is None:
        return value
    if isinstance(value, (int, float)):
        if isinstance(value, float) and not math.isfinite(value):
            raise ValueError(
                f"invalid_type: {where} is a non-finite float ({value!r}); "
                "results must be canonical-JSON-safe"
            )
        return value
    if isinstance(value, str):
        return value
    raise TypeError(
        f"invalid_type: {where} has type {type(value).__name__}, which is not "
        "canonical-JSON-safe (no sets, no Paths, no custom objects)"
    )


def result_to_dict(result: Any) -> dict:
    """Convert any result dataclass to a canonical-JSON-safe ``dict``.

    Tuples become lists; nested dataclasses (FecInterpretation,
    ReachConstraint) become dicts. Determinism: identical computations yield
    byte-identical canonical JSON except the declared ``provenance.
    timestamp_utc`` field (CONTRACTS §5.9 / §10.2).
    """
    if not _is_dataclass_instance(result):
        raise TypeError(
            f"invalid_type: result_to_dict expects a result dataclass, got {type(result).__name__}"
        )
    converted = _to_json_safe(result, "result")
    assert isinstance(converted, dict)
    return converted


def canonical_result_json(result: Any) -> str:
    """House canonical serialisation of a result (sort_keys, tight separators)."""
    return json.dumps(
        result_to_dict(result), sort_keys=True, separators=(",", ":"), ensure_ascii=True
    )


def build_result_envelope(
    scenario: Any,
    catalog: Any,
    models: tuple[dict, ...],
    *,
    extra_assumptions: Iterable[str] = (),
    extra_warnings: Iterable[str] = (),
) -> dict:
    """Build the fields every calculator result shares (CONTRACTS.md §5.9).

    Returns ``{scenario_id, assumptions, warnings, models, provenance}``.
    ``provenance`` comes from A1's ``provenance.build_result_provenance``
    (engine_version, scenario ids/hashes, profile ids + per-id hashes,
    models, resolved_inputs, timestamp_utc, units). Result-level
    ``assumptions``/``warnings`` are the scenario's plus the engine's own
    additions (order-preserving, de-duplicated).
    """
    from . import (
        ENGINE_VERSION,
    )  # local import: package __init__ is A0-frozen and light

    def _merged(base: Iterable[str], extra: Iterable[str]) -> tuple[str, ...]:
        merged = list(base)
        for item in extra:
            if item not in merged:
                merged.append(item)
        return tuple(merged)

    return {
        "scenario_id": scenario.scenario_id,
        "assumptions": _merged(scenario.assumptions, extra_assumptions),
        "warnings": _merged(scenario.warnings, extra_warnings),
        "models": models,
        "provenance": build_result_provenance(
            scenario, catalog, ENGINE_VERSION, [dict(model) for model in models]
        ),
    }
