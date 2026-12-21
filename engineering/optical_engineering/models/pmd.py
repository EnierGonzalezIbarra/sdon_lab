"""PMD: first-order delay estimate, combination rules, threshold handling.

Pure core (numbers/policies in -> values out) plus the thin scenario wrapper
``calculate_pmd`` (CONTRACTS.md §7). PMD is reported as a constraint DISTINCT
from chromatic dispersion and attenuation (CONTRACTS.md §5.6).

Frozen formula conventions (course conventions, plan §5.5):

* ``course-pmd-sqrt-law-v1``: ``delay_ps = coefficient_ps_sqrt_km ×
  sqrt(length_km)`` — first-order estimate; for uniform coefficients over a
  route, ``coefficient × sqrt(L_total)``.
* ``course-pmd-rss-combination-v1``: ``sqrt(Σ(coeff_i² × L_i))`` — a DECLARED
  approximation for independent spans, used ONLY when the scenario declares
  ``pmd.combination_rule: rss_independent``. The arithmetic sum of coefficients
  is FORBIDDEN (plan §5.5): mixing spans by simple addition would invent a
  physical model the source never stated.

Threshold rule (CONTRACTS.md §5.5, plan §12.4 — frozen): feasibility is
``evaluated`` only when an explicit ``pmd.allowable_delay_ps`` threshold is
supplied; otherwise it is ``not_evaluated`` and NEVER ``pass``. The exam
gives PMD coefficients but no acceptance threshold — that absence is reported,
not filled.
"""

from __future__ import annotations

import math
from typing import Sequence

from ..errors import UnitError
from ..results import (
    EVALUATED,
    NOT_EVALUATED,
    STATUS_FEASIBLE,
    STATUS_INDETERMINATE,
    STATUS_INFEASIBLE,
    PMDResult,
    build_result_envelope,
)
from ..units import check_number

__all__ = [
    "FORMULA_ID",
    "FORMULA_IDS",
    "MODEL_VERSION",
    "CONVENTIONS",
    "pmd_delay_ps",
    "uniform_pmd_delay_ps",
    "rss_pmd_delay_ps",
    "calculate_pmd",
]

FORMULA_ID = "course-pmd-sqrt-law-v1"
FORMULA_IDS = (FORMULA_ID, "course-pmd-rss-combination-v1")
MODEL_VERSION = "1.0.0"

CONVENTIONS: dict = {
    "course-pmd-sqrt-law-v1": (
        "delay_ps = coefficient_ps_sqrt_km × sqrt(length_km) — first-order PMD "
        "estimate (plan §5.5). Uniform route form: coefficient × sqrt(L_total)."
    ),
    "course-pmd-rss-combination-v1": (
        "sqrt(Σ(coeff_i² × L_i)) — DECLARED approximation for independent spans "
        "only; used ONLY when the scenario declares pmd.combination_rule "
        "rss_independent. Arithmetic sum of coefficients is FORBIDDEN (plan §5.5)."
    ),
    "threshold": (
        "Feasibility is never pass/fail without an explicit allowable_delay_ps "
        "threshold (CONTRACTS §5.5, plan §12.4): absent threshold -> feasibility "
        "not_evaluated, status indeterminate."
    ),
    "mixed_coefficients": (
        "Mixed coefficients without a declared combination rule -> null delay + "
        "reason + not_evaluated; a declared 'uniform' rule with mixed coefficients "
        "is rejected (never silently combined)."
    ),
    "units": "coefficient ps/sqrt-km; length km; delay ps",
}


# --- pure core ------------------------------------------------------------------


def pmd_delay_ps(coefficient_ps_sqrt_km: float, length_km: float) -> float:
    """First-order PMD delay: coefficient × sqrt(length) (ps)."""
    coefficient = check_number(
        coefficient_ps_sqrt_km, "pmd_coefficient_ps_sqrt_km", minimum=0.0
    )
    length = check_number(length_km, "length_km", minimum=0.0)
    return coefficient * math.sqrt(length)


def uniform_pmd_delay_ps(
    coefficient_ps_sqrt_km: float, total_length_km: float
) -> float:
    """Uniform-coefficient route delay: coefficient × sqrt(L_total) (ps)."""
    return pmd_delay_ps(coefficient_ps_sqrt_km, total_length_km)


def rss_pmd_delay_ps(
    coefficients_ps_sqrt_km: Sequence[float], lengths_km: Sequence[float]
) -> float:
    """Declared RSS approximation: sqrt(Σ(coeff_i² × L_i)) (ps).

    Requires equal-length sequences and non-negative coefficients/lengths.
    This is the declared independent-span approximation only — never the
    arithmetic sum of coefficients (plan §5.5).
    """
    if len(coefficients_ps_sqrt_km) != len(lengths_km):
        raise UnitError(
            "invalid_type: RSS combination needs equal-length coefficient/length "
            "sequences, got "
            f"{len(coefficients_ps_sqrt_km)} vs {len(lengths_km)}"
        )
    total = 0.0
    for index, (coefficient, length) in enumerate(
        zip(coefficients_ps_sqrt_km, lengths_km)
    ):
        coeff_value = check_number(coefficient, f"coefficients[{index}]", minimum=0.0)
        length_value = check_number(length, f"lengths[{index}]", minimum=0.0)
        total += coeff_value * coeff_value * length_value
    return math.sqrt(total)


# --- scenario wrapper -----------------------------------------------------------


def _model_entries() -> tuple[dict, ...]:
    return tuple(
        {"formula_id": formula_id, "model_version": MODEL_VERSION}
        for formula_id in FORMULA_IDS
    )


def calculate_pmd(scenario, catalog) -> PMDResult:
    """PMD delay estimate + threshold handling for a scenario.

    Consumes resolved per-edge PMD coefficients and lengths (never re-resolves,
    never branches on fiber identity). The arithmetic sum of coefficients never
    appears: mixed coefficients require a declared combination rule.
    """
    reasons: list[str] = []
    extra_assumptions: list[str] = []

    pmd_block = scenario.pmd or {}
    declared_rule = pmd_block.get("combination_rule")
    allowable_ps = pmd_block.get("allowable_delay_ps")

    per_edge: list[dict] = []
    coefficients: list[float | None] = []
    lengths: list[float | None] = []
    for edge in scenario.edges:
        coefficient = (
            edge.resolved.pmd_coefficient_ps_sqrt_km
            if edge.resolved is not None
            else None
        )
        length_km = edge.length_km
        delay = (
            pmd_delay_ps(coefficient, length_km)
            if coefficient is not None and length_km is not None
            else None
        )
        per_edge.append(
            {
                "edge_id": edge.id,
                "coefficient": coefficient,
                "length_km": length_km,
                "delay_ps": delay,
            }
        )
        coefficients.append(coefficient)
        lengths.append(length_km)
        if coefficient is None:
            reasons.append(
                f"missing_input: edge {edge.id!r} has no resolved PMD coefficient — "
                "PMD delay not_evaluated"
            )
        elif length_km is None:
            reasons.append(
                f"missing_input: edge {edge.id!r} length_km not provided (amendment "
                "A0-5) — route PMD delay not_evaluated"
            )

    combination_rule: str | None = None
    delay_ps: float | None = None
    missing_coefficient = any(value is None for value in coefficients)
    missing_length = any(value is None for value in lengths)

    if not missing_coefficient and not missing_length:
        known_coefficients = [float(value) for value in coefficients]  # type: ignore[arg-type]
        known_lengths = [float(value) for value in lengths]  # type: ignore[arg-type]
        uniform = len(set(known_coefficients)) == 1
        if uniform:
            if declared_rule == "rss_independent":
                combination_rule = "rss_independent"
                delay_ps = rss_pmd_delay_ps(known_coefficients, known_lengths)
                extra_assumptions.append(
                    "PMD combination: scenario-declared rss_independent (independent-"
                    "span approximation) applied to uniform coefficients"
                )
            else:
                combination_rule = "uniform"
                delay_ps = uniform_pmd_delay_ps(
                    known_coefficients[0], sum(known_lengths)
                )
        else:
            # Mixed coefficients: a declared rule is REQUIRED; arithmetic sum
            # of coefficients is forbidden (plan §5.5).
            if declared_rule == "rss_independent":
                combination_rule = "rss_independent"
                delay_ps = rss_pmd_delay_ps(known_coefficients, known_lengths)
                extra_assumptions.append(
                    "PMD combination: scenario-declared rss_independent — declared "
                    "approximation for independent spans (plan §5.5)"
                )
            elif declared_rule == "uniform":
                reasons.append(
                    "missing_input: pmd.combination_rule 'uniform' is declared but "
                    "the edges carry mixed PMD coefficients — the declared rule is "
                    "rejected; PMD delay not_evaluated (never silently combined)"
                )
            else:
                reasons.append(
                    "missing_input: mixed PMD coefficients without a declared "
                    "pmd.combination_rule — PMD delay not_evaluated (arithmetic "
                    "summation of coefficients is forbidden, plan §5.5)"
                )

    feasibility = NOT_EVALUATED
    if delay_ps is not None and allowable_ps is not None:
        feasibility = EVALUATED
    elif delay_ps is None:
        if not any(reason.startswith("missing_input") for reason in reasons):
            reasons.append(
                "missing_input: PMD delay not evaluated — feasibility not_evaluated"
            )
    else:
        reasons.append(
            "missing_input: pmd.allowable_delay_ps not provided — PMD feasibility "
            "not_evaluated (never pass without a stated threshold, plan §12.4)"
        )

    if feasibility == EVALUATED:
        assert delay_ps is not None and allowable_ps is not None
        status = STATUS_FEASIBLE if delay_ps <= allowable_ps else STATUS_INFEASIBLE
        if status == STATUS_INFEASIBLE:
            reasons.append(
                f"constraint_violated: PMD delay {delay_ps} ps exceeds the declared "
                f"allowable delay {allowable_ps} ps"
            )
    else:
        status = STATUS_INDETERMINATE

    envelope = build_result_envelope(
        scenario, catalog, _model_entries(), extra_assumptions=extra_assumptions
    )
    return PMDResult(
        status=status,
        status_reasons=tuple(reasons),
        pmd_delay_ps=delay_ps,
        combination_rule=combination_rule,
        allowable_delay_ps=allowable_ps,
        feasibility=feasibility,
        per_edge=tuple(per_edge),
        **envelope,
    )
