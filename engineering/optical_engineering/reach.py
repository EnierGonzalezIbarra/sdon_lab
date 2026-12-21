"""Reach analysis: the MINIMUM over distinct attenuation/dispersion/PMD constraints.

Pure cores (numbers/policies in -> values out) plus the thin scenario wrapper
``calculate_reach`` (CONTRACTS.md §7). Each impairment is a SEPARATE constraint
(CONTRACTS.md §5.6); the operative unregenerated reach is the minimum over the
constraints that have a valid threshold/model. A constraint is never silently
dropped: every non-evaluated constraint is reported with its missing input.

Formula conventions (frozen):

* ``course-atten-reach-v1`` (amendment A0-6, exact form)::

      available_db = (PT_dbm − sens_dbm) − equipment_aging − isi − safety
                     (± fec_effective_db exactly as §5.2 when FEC present)
      fixed_db     = connector + splitter + other_passive (+ explicit_count splice)
      per_km_db    = fiber attenuation + fiber_aging_db_per_km
                     (+ loss_db_each/reel_length_km when splices.policy = course_reel_rate)
      L_atten_km   = (available_db − fixed_db) / per_km_db

  Rules (A0-6): power inputs null -> ``not_evaluated`` (never invented);
  ``per_km_db <= 0`` or ``available_db − fixed_db <= 0`` -> ``infeasible`` +
  reason; ``splices.policy = discrete_reel_count`` -> attenuation reach
  ``not_evaluated`` (discrete splice counts make reach piecewise; a continuous
  reach requires ``course_reel_rate``). Uniformity rule: the per-km fiber
  attenuation must be the same on every route edge (mirrors the dispersion
  uniform-D rule); non-uniform attenuation -> ``not_evaluated`` + reason.
  Ambiguous FEC -> ``not_evaluated`` (the engine never picks an interpretation
  to feed a reach number — CONTRACTS §5.2).

* Dispersion constraint: consumes ``calculate_dispersion``'s
  ``Lmax_dispersion_km`` (course 440 convention, uniform-D rule live inside
  that model). Null there -> ``not_evaluated`` + the model's own reasons.

* PMD constraint: evaluated ONLY with an explicit ``pmd.allowable_delay_ps``
  threshold (CONTRACTS §5.5, plan §12.4 — never pass/fail without one). With
  a threshold, uniform coefficient -> ``L = (threshold / coeff)^2``; mixed
  coefficients with a declared ``rss_independent`` rule and known lengths ->
  ``L = threshold^2 × L_total / Σ(coeff_i² × L_i)`` (same declared
  independent-span approximation as the delay model). Mixed coefficients
  without a declared rule -> ``not_evaluated`` (arithmetic sum forbidden).

Reach is an unregenerated estimate, NOT a pass/fail claim; repeater-declared
routes still report UNREGENERATED reach (segment placement is repeaters.py's
concern — CONTRACTS §5.6). Status: ``infeasible`` when any constraint is
infeasible; otherwise ``indeterminate`` when any constraint is not evaluated
(``feasible`` is NEVER returned with an unevaluated constraint, §5.1).
"""

from __future__ import annotations

import math
from typing import Any

from .errors import UnitError
from .models.chromatic_dispersion import FORMULA_IDS as DISPERSION_FORMULA_IDS
from .models.chromatic_dispersion import calculate_dispersion
from .models.pmd import FORMULA_IDS as PMD_FORMULA_IDS
from .results import (
    EVALUATED,
    NOT_EVALUATED,
    STATUS_FEASIBLE,
    STATUS_INFEASIBLE,
    STATUS_INDETERMINATE,
    ReachConstraint,
    ReachResult,
    build_result_envelope,
)
from .units import check_number

__all__ = [
    "FORMULA_IDS",
    "MODEL_VERSION",
    "CONVENTIONS",
    "attenuation_reach_km",
    "pmd_reach_km_uniform",
    "pmd_reach_km_rss",
    "calculate_reach",
]

FORMULA_ID = "course-atten-reach-v1"
FORMULA_IDS = (
    FORMULA_ID,
    *DISPERSION_FORMULA_IDS,
    *PMD_FORMULA_IDS,
)
MODEL_VERSION = "1.0.0"

CONVENTIONS: dict = {
    "course-atten-reach-v1": (
        "A0-6 exact form: available_db = (PT − sens) − equipment_aging − isi − safety "
        "(± fec_effective_db as §5.2); fixed_db = connector + splitter + other_passive "
        "(+ explicit_count splice loss); per_km_db = fiber attenuation + fiber aging "
        "(+ splice rate when course_reel_rate); L = (available − fixed) / per_km. "
        "per_km ≤ 0 or available − fixed ≤ 0 -> infeasible; discrete_reel_count -> "
        "not_evaluated (piecewise reach). Uniform attenuation across edges required."
    ),
    "dispersion_constraint": (
        "Consumes the dispersion model's Lmax_dispersion_km (course 440 convention, "
        "uniform-D rule). Null -> not_evaluated with the model's own reasons."
    ),
    "pmd_constraint": (
        "Evaluated ONLY with an explicit allowable_delay_ps threshold. Uniform: "
        "L = (threshold/coeff)². Mixed with declared rss_independent and known "
        "lengths: L = threshold² × L_total / Σ(coeff_i² × L_i). No threshold or "
        "no declared rule for mixed coefficients -> not_evaluated (never pass/fail "
        "without a stated threshold, plan §12.4)."
    ),
    "limiting_impairment": (
        "argmin over EVALUATED constraints, deterministic tie-break by constraint "
        "name. Attenuation, chromatic dispersion and PMD stay DISTINCT constraints."
    ),
    "units": "reach km; powers dBm; losses dB; rates dB/km; thresholds ps",
}


# --- pure cores ------------------------------------------------------------------


def attenuation_reach_km(
    available_db: float, fixed_db: float, per_km_db: float
) -> tuple[float | None, str | None]:
    """A0-6 attenuation reach: (L_km, violation) — exactly one of the two.

    Returns ``(L, None)`` for a positive finite reach, ``(None, reason)`` when
    ``per_km_db <= 0`` or ``available_db − fixed_db <= 0`` (degenerate ->
    ``infeasible`` with the reason, amendment A0-6).
    """
    available = check_number(available_db, "available_db")
    fixed = check_number(fixed_db, "fixed_db", minimum=0.0)
    per_km = check_number(per_km_db, "per_km_db")
    if per_km <= 0.0:
        return None, (
            f"infeasible: per-km loss coefficient {per_km} dB/km is <= 0 — the link "
            "cannot sustain any unregenerated span under this loss model"
        )
    budget_left = available - fixed
    if budget_left <= 0.0:
        return None, (
            f"infeasible: available power budget {available} dB minus fixed losses "
            f"{fixed} dB leaves {budget_left} dB <= 0 for fiber — no reach"
        )
    return budget_left / per_km, None


def pmd_reach_km_uniform(
    coefficient_ps_sqrt_km: float, allowable_delay_ps: float
) -> float:
    """PMD reach for a uniform coefficient: (threshold / coeff)² (km).

    Inverts ``delay = coeff × √L`` at the declared threshold. Requires coeff > 0
    (a zero coefficient has no finite course-form limit) and threshold >= 0.
    """
    coefficient = check_number(
        coefficient_ps_sqrt_km,
        "pmd_coefficient_ps_sqrt_km",
        minimum=0.0,
        exclusive_min=True,
        below_prefix="non_physical_value",
    )
    threshold = check_number(allowable_delay_ps, "allowable_delay_ps", minimum=0.0)
    return (threshold / coefficient) ** 2


def pmd_reach_km_rss(
    coefficients_ps_sqrt_km: list[float],
    lengths_km: list[float],
    allowable_delay_ps: float,
) -> float:
    """PMD reach under the declared RSS approximation: km.

    Scaling every span length by k scales Σ(c_i²·L_i) by k, so the reach is
    ``threshold² × L_total / Σ(c_i² × L_i)``. Requires known lengths and a
    positive total (division). Same declared independent-span approximation as
    the delay model (plan §5.5).
    """
    if len(coefficients_ps_sqrt_km) != len(lengths_km):
        raise UnitError(
            "invalid_type: RSS reach needs equal-length coefficient/length sequences"
        )
    total = 0.0
    route_length = 0.0
    for index, (coefficient, length) in enumerate(
        zip(coefficients_ps_sqrt_km, lengths_km)
    ):
        coeff_value = check_number(
            coefficient,
            f"coefficients[{index}]",
            minimum=0.0,
            exclusive_min=True,
            below_prefix="non_physical_value",
        )
        length_value = check_number(length, f"lengths[{index}]", minimum=0.0)
        total += coeff_value * coeff_value * length_value
        route_length += length_value
    threshold = check_number(allowable_delay_ps, "allowable_delay_ps", minimum=0.0)
    if total <= 0.0:
        raise UnitError(
            "non_physical_value: zero total PMD variance — RSS reach has no finite "
            "course-form limit"
        )
    return threshold * threshold * route_length / total


# --- scenario wrapper -----------------------------------------------------------


def _model_entries() -> tuple[dict, ...]:
    from .models.attenuation import MODEL_VERSION as ATTENUATION_MODEL_VERSION
    from .models.chromatic_dispersion import MODEL_VERSION as DISPERSION_MODEL_VERSION
    from .models.pmd import MODEL_VERSION as PMD_MODEL_VERSION

    version_by_formula = {
        FORMULA_ID: ATTENUATION_MODEL_VERSION,
        **{fid: DISPERSION_MODEL_VERSION for fid in DISPERSION_FORMULA_IDS},
        **{fid: PMD_MODEL_VERSION for fid in PMD_FORMULA_IDS},
    }
    return tuple(
        {"formula_id": formula_id, "model_version": version_by_formula[formula_id]}
        for formula_id in FORMULA_IDS
    )


def _attenuation_constraint(
    scenario: Any,
    catalog: Any,
) -> tuple[ReachConstraint, dict | None, list[str]]:
    """A0-6 attenuation constraint + detail dict + reasons (pure consumption)."""
    from .models import attenuation as attenuation_model

    reasons: list[str] = []
    operating_point = scenario.operating_point
    transmitter_dbm = operating_point.get("transmitter_power_dbm")
    sensitivity_dbm = operating_point.get("receiver_sensitivity_dbm")
    reserves = scenario.reserves

    # FEC term: only a DEFINED treatment feeds a reach number (§5.2).
    fec = scenario.fec
    fec_effective: float | None = None
    if fec is not None and fec.get("value_db") is not None:
        treatment = fec.get("treatment")
        if treatment in ("coding_gain", "penalty"):
            fec_effective = (
                fec["value_db"] if treatment == "coding_gain" else -fec["value_db"]
            )
        else:
            reasons.append(
                "missing_input: fec treatment is ambiguous — attenuation reach "
                "not_evaluated (the engine never picks a FEC interpretation to "
                "feed a reach number, CONTRACTS §5.2)"
            )
            return (
                ReachConstraint(
                    name="attenuation",
                    value_km=None,
                    status=NOT_EVALUATED,
                    missing_input="fec.treatment (ambiguous — both interpretations "
                    "reported by the power budget, never picked here)",
                ),
                None,
                reasons,
            )

    if transmitter_dbm is None or sensitivity_dbm is None:
        missing = [
            name
            for name, value in (
                ("operating_point.transmitter_power_dbm", transmitter_dbm),
                ("operating_point.receiver_sensitivity_dbm", sensitivity_dbm),
            )
            if value is None
        ]
        reasons.append(
            f"missing_input: {', '.join(missing)} not provided — attenuation reach "
            "not_evaluated (power inputs never invented, A0-6)"
        )
        return (
            ReachConstraint(
                name="attenuation",
                value_km=None,
                status=NOT_EVALUATED,
                missing_input=", ".join(missing),
            ),
            None,
            reasons,
        )

    # Discrete splice policy makes reach piecewise -> not_evaluated (A0-6).
    splices = scenario.splices
    if splices["policy"] == "discrete_reel_count":
        reasons.append(
            "missing_input: splices.policy discrete_reel_count — attenuation reach "
            "not_evaluated (discrete splice counts make reach piecewise; a continuous "
            "reach requires course_reel_rate, A0-6)"
        )
        return (
            ReachConstraint(
                name="attenuation",
                value_km=None,
                status=NOT_EVALUATED,
                missing_input="splices.policy discrete_reel_count (piecewise reach)",
            ),
            None,
            reasons,
        )

    # Uniform resolved attenuation across edges (uniformity rule, mirrors the
    # dispersion uniform-D rule).
    attenuations = [
        edge.resolved.attenuation_db_per_km if edge.resolved is not None else None
        for edge in scenario.edges
    ]
    if any(value is None for value in attenuations):
        reasons.append(
            "missing_input: an edge has no resolved fiber attenuation at the declared "
            "wavelength — attenuation reach not_evaluated"
        )
        return (
            ReachConstraint(
                name="attenuation",
                value_km=None,
                status=NOT_EVALUATED,
                missing_input="resolved fiber attenuation (missing on >= 1 edge)",
            ),
            None,
            reasons,
        )
    distinct = {float(value) for value in attenuations}
    if len(distinct) != 1:
        reasons.append(
            "missing_input: edges do not share one attenuation value (non-uniform "
            "per-km loss) — the continuous A0-6 reach form does not apply "
            "(not_evaluated; mirrors the uniform-D dispersion rule)"
        )
        return (
            ReachConstraint(
                name="attenuation",
                value_km=None,
                status=NOT_EVALUATED,
                missing_input="uniform per-km attenuation across edges",
            ),
            None,
            reasons,
        )
    fiber_per_km = next(iter(distinct))

    available_db = (
        transmitter_dbm
        - sensitivity_dbm
        - reserves["equipment_aging_db"]
        - reserves["isi_penalty_db"]
        - reserves["safety_margin_db"]
    )
    if fec_effective is not None:
        available_db += fec_effective  # §5.2: ± exactly as declared

    fixed_db = scenario.connectors["count"] * scenario.connectors["loss_db_each"]
    for entry in scenario.splitters:
        component_id = entry.get("component_profile_id")
        component = catalog.components.get(component_id) if component_id else None
        if component is None:
            reasons.append(
                f"missing_input: splitter references no catalogue component — "
                "attenuation reach not_evaluated"
            )
            return (
                ReachConstraint(
                    name="attenuation",
                    value_km=None,
                    status=NOT_EVALUATED,
                    missing_input="splitter component losses (unresolvable)",
                ),
                None,
                reasons,
            )
        loss, _ideal_used = attenuation_model.splitter_output_loss_db(
            component.insertion_loss_db_per_output, component.split_ratio
        )
        fixed_db += loss * len(entry.get("selected_outputs", ()))
    for entry in scenario.other_passive:
        loss = entry.get("loss_db")
        if loss is None:
            reasons.append(
                "missing_input: an other-passive entry has no loss_db — attenuation "
                "reach not_evaluated"
            )
            return (
                ReachConstraint(
                    name="attenuation",
                    value_km=None,
                    status=NOT_EVALUATED,
                    missing_input="other_passive loss_db (null entry)",
                ),
                None,
                reasons,
            )
        fixed_db += loss
    if splices["policy"] == "explicit_count":
        fixed_db += splices["count"] * splices["loss_db_each"]
    # course_reel_rate splice loss is per-km (added to per_km_db below);
    # discrete_reel_count already returned not_evaluated above.

    per_km_db = fiber_per_km + reserves["fiber_aging_db_per_km"]
    if splices["policy"] == "course_reel_rate":
        per_km_db += attenuation_model.splice_rate_db_per_km(
            splices["loss_db_each"], splices["reel_length_km"]
        )

    reach, violation = attenuation_reach_km(available_db, fixed_db, per_km_db)
    detail = {
        "available_db": available_db,
        "fixed_db": fixed_db,
        "per_km_db": per_km_db,
        "formula_id": FORMULA_ID,
    }
    if violation is not None:
        reasons.append(violation)
        return (
            ReachConstraint(
                name="attenuation",
                value_km=None,
                status="infeasible",
                missing_input=None,
            ),
            detail,
            reasons,
        )
    assert reach is not None
    return (
        ReachConstraint(
            name="attenuation", value_km=reach, status=EVALUATED, missing_input=None
        ),
        detail,
        reasons,
    )


def _dispersion_constraint(
    scenario: Any, catalog: Any
) -> tuple[ReachConstraint, list[str]]:
    """Dispersion reach constraint via the dispersion model (uniform-D rule inside)."""
    reasons: list[str] = []
    dispersion = calculate_dispersion(scenario, catalog)
    value = dispersion.Lmax_dispersion_km
    if value is None:
        missing = [
            reason
            for reason in dispersion.status_reasons
            if reason.startswith("missing_input")
        ]
        reasons.extend(missing or ["dispersion reach not evaluated"])
        return (
            ReachConstraint(
                name="chromatic_dispersion",
                value_km=None,
                status=NOT_EVALUATED,
                missing_input=(
                    "; ".join(missing) if missing else "dispersion inputs incomplete"
                ),
            ),
            reasons,
        )
    return (
        ReachConstraint(
            name="chromatic_dispersion",
            value_km=value,
            status=EVALUATED,
            missing_input=None,
        ),
        reasons,
    )


def _pmd_constraint(scenario: Any) -> tuple[ReachConstraint, list[str]]:
    """PMD reach constraint: threshold-gated, never pass/fail without one."""
    reasons: list[str] = []
    pmd_block = scenario.pmd or {}
    threshold = pmd_block.get("allowable_delay_ps")
    if threshold is None:
        reasons.append(
            "missing_input: pmd.allowable_delay_ps not provided — PMD reach "
            "not_evaluated (PMD is never pass/fail without a stated threshold, "
            "CONTRACTS §5.5, plan §12.4)"
        )
        return (
            ReachConstraint(
                name="pmd",
                value_km=None,
                status=NOT_EVALUATED,
                missing_input="pmd.allowable_delay_ps (no stated threshold)",
            ),
            reasons,
        )

    coefficients = [
        edge.resolved.pmd_coefficient_ps_sqrt_km if edge.resolved is not None else None
        for edge in scenario.edges
    ]
    lengths = [edge.length_km for edge in scenario.edges]
    if any(value is None for value in coefficients):
        reasons.append(
            "missing_input: an edge has no resolved PMD coefficient — PMD reach "
            "not_evaluated"
        )
        return (
            ReachConstraint(
                name="pmd",
                value_km=None,
                status=NOT_EVALUATED,
                missing_input="resolved PMD coefficients (missing on >= 1 edge)",
            ),
            reasons,
        )
    known_coefficients = [float(value) for value in coefficients]
    uniform = len(set(known_coefficients)) == 1
    if uniform:
        coefficient = known_coefficients[0]
        if coefficient == 0.0:
            reasons.append(
                "missing_input: zero PMD coefficient — no finite course-form PMD "
                "limit (not_evaluated)"
            )
            return (
                ReachConstraint(
                    name="pmd",
                    value_km=None,
                    status=NOT_EVALUATED,
                    missing_input="zero PMD coefficient (no finite sqrt-law limit)",
                ),
                reasons,
            )
        reach = pmd_reach_km_uniform(coefficient, threshold)
        return (
            ReachConstraint(
                name="pmd", value_km=reach, status=EVALUATED, missing_input=None
            ),
            reasons,
        )

    # Mixed coefficients: declared rss_independent + known lengths required.
    declared_rule = pmd_block.get("combination_rule")
    if declared_rule != "rss_independent":
        reasons.append(
            "missing_input: mixed PMD coefficients without a declared "
            "pmd.combination_rule rss_independent — PMD reach not_evaluated "
            "(arithmetic summation forbidden, plan §5.5)"
        )
        return (
            ReachConstraint(
                name="pmd",
                value_km=None,
                status=NOT_EVALUATED,
                missing_input="pmd.combination_rule for mixed coefficients",
            ),
            reasons,
        )
    if any(length is None for length in lengths):
        reasons.append(
            "missing_input: RSS PMD reach needs every edge length — not_evaluated "
            "(amendment A0-5: null lengths are never defaulted)"
        )
        return (
            ReachConstraint(
                name="pmd",
                value_km=None,
                status=NOT_EVALUATED,
                missing_input="edge lengths (null — RSS reach needs a length scale)",
            ),
            reasons,
        )
    known_lengths = [float(value) for value in lengths]
    reach = pmd_reach_km_rss(known_coefficients, known_lengths, threshold)
    return (
        ReachConstraint(
            name="pmd", value_km=reach, status=EVALUATED, missing_input=None
        ),
        reasons,
    )


def calculate_reach(scenario, catalog) -> ReachResult:
    """Unregenerated reach = minimum over distinct evaluated constraints.

    Attenuation, chromatic dispersion and PMD are evaluated as SEPARATE
    constraints; the result never merges them into one unlabeled number.
    """
    reasons: list[str] = []
    extra_assumptions: list[str] = []

    atten_constraint, atten_detail, atten_reasons = _attenuation_constraint(
        scenario, catalog
    )
    reasons.extend(atten_reasons)
    disp_constraint, disp_reasons = _dispersion_constraint(scenario, catalog)
    reasons.extend(disp_reasons)
    pmd_constraint, pmd_reasons = _pmd_constraint(scenario)
    reasons.extend(pmd_reasons)

    constraints = (atten_constraint, disp_constraint, pmd_constraint)
    evaluated = [
        constraint
        for constraint in constraints
        if constraint.status == EVALUATED and constraint.value_km is not None
    ]

    max_reach: float | None = None
    limiting: str | None = None
    if evaluated:
        best = min(evaluated, key=lambda c: (c.value_km, c.name))
        max_reach = best.value_km
        limiting = best.name
    else:
        reasons.append(
            "missing_input: no reach constraint is evaluated — unregenerated reach "
            "not_evaluated (min over evaluated constraints only, §5.6)"
        )

    # Status: infeasible wins over indeterminate wins over feasible (§5.1:
    # feasible is NEVER returned with an unevaluated constraint).
    infeasible = [c for c in constraints if c.status == "infeasible"]
    if infeasible:
        status = STATUS_INFEASIBLE
    elif any(c.status != EVALUATED for c in constraints):
        status = STATUS_INDETERMINATE
        for constraint in constraints:
            if constraint.status == NOT_EVALUATED:
                reasons.append(
                    f"not_evaluated: constraint {constraint.name!r} — "
                    f"{constraint.missing_input}"
                )
    else:
        status = STATUS_FEASIBLE

    extra_assumptions.append(
        "reach is the unregenerated estimate: min over constraints with a valid "
        "threshold/model only; repeater-declared routes still report UNREGENERATED "
        "reach (CONTRACTS §5.6); attenuation/dispersion/PMD stay distinct constraints"
    )

    envelope = build_result_envelope(
        scenario, catalog, _model_entries(), extra_assumptions=extra_assumptions
    )
    return ReachResult(
        status=status,
        status_reasons=tuple(reasons),
        max_unregenerated_reach_km=max_reach,
        limiting_impairment=limiting,
        constraints=constraints,
        attenuation_detail=atten_detail,
        **{
            key: envelope[key]
            for key in (
                "scenario_id",
                "assumptions",
                "warnings",
                "models",
                "provenance",
            )
        },
    )
