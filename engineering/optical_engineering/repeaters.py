"""Repeater planning: EDFA gain-budget segments and 3R regeneration (CONTRACTS §5.8).

Pure cores (numbers/policies in -> values out) plus the thin scenario wrapper
``calculate_repeater_plan``. Output is ALWAYS labelled
``evidence_class: "gain_budget_estimate"`` — a textbook gain-budget estimate,
NEVER a validated QoT result (plan §5.8/§12.5).

Element semantics (frozen):

* EDFA amplifies; it does NOT reset dispersion (plan §5.8). Required gain
  (v1) = the segment's fiber loss; per-segment connector attribution is
  unsupported by the scenario data model (connectors are declared route-wide)
  — documented limitation, v1.
* 3R regeneration resets ONLY the impairments its profile declares in
  ``resets_impairments`` (v1: ``[chromatic_dispersion]``) and re-transmits at
  the declared power. It is a DISTINCT element from an EDFA — never conflated
  with amplification. Explicitly NOT vendor-calibrated or bit-accurate
  (plan §6.4).

Aggregate check (amendment A0-7, dual reporting): the plan reports BOTH the
engine-computed requirement and the scenario-declared
``course_required_gain_db``; ``shortfall_db`` evaluates Σ(proposed) against
BOTH requirements; any divergence between the two requirements is reported
(``requirement_divergence_db``), never silently replaced. T2.3 P4 golden:
proposed Σ = 135 dB vs course-declared 135.9 dB -> ``shortfall_db: 0.9``,
status ``infeasible`` — the proposed combination must never be marked
sufficient (plan §8 Phase 4, §12.4).

Segmentation (v1): an EDFA entry is segmented only when its ``node`` is a
route node; the segment is the route portion ending at that node (entries
consumed in declared order). Unanchored entries (``node: null``, e.g. T2.3 P4
whose single entry carries the whole proposed set) cannot be segmented —
their segment loss and the engine requirement stay null with a reason; the
aggregate shortfall still evaluates against the course-declared requirement.
"""

from __future__ import annotations

from typing import Any

from .errors import CalculationError
from .models import attenuation as attenuation_model
from .results import (
    STATUS_FEASIBLE,
    STATUS_INFEASIBLE,
    STATUS_INDETERMINATE,
    RepeaterPlan,
    build_result_envelope,
)

__all__ = [
    "FORMULA_ID",
    "MODEL_VERSION",
    "CONVENTIONS",
    "EVIDENCE_CLASS_GAIN_BUDGET",
    "segment_gain_checks",
    "calculate_repeater_plan",
]

FORMULA_ID = "course-gain-budget-v1"
FORMULA_IDS = (FORMULA_ID,)
MODEL_VERSION = "1.0.0"

#: CONSTANT evidence label — gain-budget estimates are never QoT results.
EVIDENCE_CLASS_GAIN_BUDGET = "gain_budget_estimate"

CONVENTIONS: dict = {
    "course-gain-budget-v1": (
        "Required gain (v1) = segment fiber loss (Σ length × attenuation over the "
        "segment's edges). Per-segment connector attribution is unsupported by the "
        "scenario data model (connectors are route-wide) — documented v1 limitation."
    ),
    "edfa_semantics": (
        "EDFA amplifies; it does NOT reset dispersion (plan §5.8). gain_range/band/"
        "output checks are null-safe: missing profile data -> check not_evaluated, "
        "never pass and never invented."
    ),
    "3r_semantics": (
        "3R regeneration resets ONLY the profile-declared resets_impairments (v1: "
        "[chromatic_dispersion]) and re-transmits at the declared power. DISTINCT "
        "element from an EDFA; NOT vendor-calibrated or bit-accurate (plan §6.4)."
    ),
    "aggregate_dual_reporting": (
        "A0-7: shortfall_db = max(0, max(engine_req, course_req) − Σ(proposed)) over "
        "PRESENT requirements; requirement_divergence_db = |engine − course| when "
        "both present. The course arithmetic is preserved, never replaced."
    ),
    "segmentation": (
        "v1: an EDFA entry is segmented only when its node is a route node (entries "
        "in declared order). Unanchored entries (node null) leave segment loss and "
        "the engine requirement null with a reason."
    ),
    "units": "losses/gains dB; lengths km; powers dBm; checks dimensionless booleans",
}


# --- pure core ------------------------------------------------------------------


def segment_gain_checks(
    required_gain_db: float | None,
    gain_range_db: tuple[float, float] | None,
    max_output_power_dbm: float | None,
) -> tuple[bool | None, bool | None]:
    """Null-safe EDFA checks: (gain_range_ok, output_power_ok).

    ``None`` means not evaluated (missing data) — never pass, never fail.
    """
    if required_gain_db is None or gain_range_db is None:
        gain_range_ok = None
    else:
        low, high = gain_range_db
        gain_range_ok = low <= required_gain_db <= high
    # Output-power check needs a per-segment input-power model v1 does not have
    # (and the course profiles leave max_output_power_dbm null) -> not evaluated.
    output_power_ok = None
    return gain_range_ok, output_power_ok


# --- scenario wrapper --------------------------------------------------------------


def _model_entries() -> tuple[dict, ...]:
    return ({"formula_id": FORMULA_ID, "model_version": MODEL_VERSION},)


def _find_segment_boundary(scenario: Any, node: Any, used: set) -> int | None:
    """Index of the last route edge ending at *node*, or None (unanchored)."""
    if node is None:
        return None
    boundary = None
    for index, edge in enumerate(scenario.edges):
        if edge.to_node == node:
            boundary = index
    if boundary is None:
        return None
    if boundary in used:
        return None  # duplicate anchor: both entries become unsegmentable
    used.add(boundary)
    return boundary


def calculate_repeater_plan(scenario, catalog) -> RepeaterPlan:
    """Gain-budget repeater plan for a validated scenario (A0-7 dual reporting)."""
    reasons: list[str] = []
    warnings: list[str] = []
    assumptions: list[str] = [
        "evidence_class gain_budget_estimate: textbook gain-budget planning only — "
        "NEVER a validated QoT result (plan §5.8/§12.5)",
        "EDFA amplifies; it does NOT reset dispersion (plan §5.8). 3R regeneration "
        "resets ONLY profile-declared resets_impairments and is a distinct element",
        "v1 required gain = segment fiber loss only; per-segment connector "
        "attribution unsupported by the route-wide connector declaration",
    ]

    segments: list[dict] = []
    required_gains: list[float] = []
    used_boundaries: set[int] = set()
    declared_course_requirements: list[float] = []
    proposed_sum: float | None = None
    proposed_present = False

    for index, entry in enumerate(scenario.repeaters):
        kind = entry["kind"]
        component_id = entry["component_profile_id"]
        component = catalog.components.get(component_id)
        if component is None:
            raise CalculationError(
                f"missing_required_input: repeater[{index}] references component "
                f"{component_id!r} which is not in the catalogue"
            )
        if component.kind != kind:
            raise CalculationError(
                f"invalid_solver_input: repeater[{index}] kind {kind!r} does not "
                f"match component profile {component_id!r} kind {component.kind!r}"
            )

        proposed = entry.get("proposed_gain_db")
        if proposed is not None:
            proposed_present = True
            proposed_sum = (proposed_sum or 0.0) + sum(proposed)
        course_req = entry.get("course_required_gain_db")
        if course_req is not None:
            declared_course_requirements.append(course_req)

        segment: dict = {
            "index": index,
            "node": entry.get("node"),
            "edfa_profile_id": component_id,
            "segment_loss_db": None,
            "required_gain_db": None,
            "gain_range_ok": None,
            "band_ok": None,
            "output_power_ok": None,
            "violations": [],
        }

        if kind == "regenerator-3r":
            # 3R: resets declared impairments only; not a gain element.
            resets = list(component.resets_impairments)
            assumptions.append(
                f"3R repeater[{index}] ({component_id}) resets ONLY "
                f"{resets or 'nothing'} (profile-declared); re-transmits at declared "
                "power; NOT vendor-calibrated or bit-accurate (plan §6.4)"
            )
            segments.append(segment)
            continue

        # kind == "edfa": segmentation by route node (v1 convention).
        boundary = _find_segment_boundary(scenario, entry.get("node"), used_boundaries)
        if boundary is None:
            reason = (
                f"missing_input: repeater[{index}] has no route node (or a duplicate "
                "anchor) — segment loss and engine-required gain not_evaluated "
                "(v1 cannot segment unanchored repeaters)"
            )
            if reason not in reasons:
                reasons.append(reason)
            segments.append(segment)
            continue

        start = 0
        for earlier in sorted(used_boundaries):
            if earlier < boundary:
                start = earlier + 1
        segment_edges = scenario.edges[start : boundary + 1]

        segment_loss: float | None = None
        for edge in segment_edges:
            attenuation = (
                edge.resolved.attenuation_db_per_km
                if edge.resolved is not None
                else None
            )
            if edge.length_km is None or attenuation is None:
                segment_loss = None
                reasons.append(
                    f"missing_input: segment edge {edge.id!r} lacks length or "
                    "resolved attenuation — segment loss not_evaluated (A0-5)"
                )
                break
            segment_loss = (segment_loss or 0.0) + attenuation_model.fiber_loss_db(
                edge.length_km, attenuation
            )

        segment["segment_loss_db"] = segment_loss
        if segment_loss is None:
            segments.append(segment)
            continue

        required_gain = segment_loss  # v1: fiber loss only (see assumptions)
        segment["required_gain_db"] = required_gain
        required_gains.append(required_gain)

        gain_range_ok, output_power_ok = segment_gain_checks(
            required_gain, component.gain_range_db, component.max_output_power_dbm
        )
        segment["gain_range_ok"] = gain_range_ok
        segment["output_power_ok"] = output_power_ok
        # Band check: no declared band-boundary data exists in v1 (the catalogue
        # carries band NAMES, not spectral edges) -> not evaluated, never guessed.
        if gain_range_ok is False:
            segment["violations"].append(
                f"required gain {required_gain} dB outside EDFA gain range "
                f"{component.gain_range_db} dB"
            )
        if gain_range_ok is None:
            reasons.append(
                f"not_evaluated: repeater[{index}] gain-range check lacks a gain "
                "range or required gain"
            )
        if output_power_ok is None:
            reasons.append(
                f"not_evaluated: repeater[{index}] output-power check — v1 has no "
                "per-segment input-power model and the profile declares no maximum "
                "output power"
            )
        segments.append(segment)

    # --- A0-7 dual aggregate reporting ------------------------------------------
    engine_required: float | None = None
    edfa_entries = [e for e in scenario.repeaters if e["kind"] == "edfa"]
    if edfa_entries:
        edfa_segments = [
            segment
            for entry, segment in zip(scenario.repeaters, segments)
            if entry["kind"] == "edfa"
        ]
        if all(segment["required_gain_db"] is not None for segment in edfa_segments):
            engine_required = sum(required_gains)
        else:
            reasons.append(
                "missing_input: engine-required gain not fully evaluable (some EDFA "
                "segments unsegmented or unresolved) — no partial sums reported "
                "(house null semantics)"
            )
    elif scenario.repeaters:
        reasons.append(
            "missing_input: all repeater entries are 3R regeneration — no gain "
            "elements to aggregate (engine requirement not_evaluated)"
        )

    course_required: float | None = None
    if declared_course_requirements:
        distinct = {float(value) for value in declared_course_requirements}
        if len(distinct) == 1:
            course_required = next(iter(distinct))
        else:
            reasons.append(
                "missing_input: repeater entries declare divergent "
                "course_required_gain_db values — aggregate requirement not_evaluated "
                "(never averaged or picked)"
            )

    if not proposed_present:
        reasons.append(
            "missing_input: no repeater entry declares proposed_gain_db — aggregate "
            "shortfall check not_evaluated"
        )
    shortfall: float | None = None
    requirements_present = [
        value for value in (engine_required, course_required) if value is not None
    ]
    if proposed_sum is not None and requirements_present:
        shortfall = max(0.0, max(requirements_present) - proposed_sum)
    elif proposed_sum is not None:
        reasons.append(
            "missing_input: no requirement (engine or course) declared — shortfall "
            "not_evaluated"
        )

    divergence: float | None = None
    if engine_required is not None and course_required is not None:
        divergence = abs(engine_required - course_required)
        if divergence > 0.0:
            warnings.append(
                f"requirement_divergence: engine-required gain {engine_required} dB "
                f"diverges from course-declared {course_required} dB by "
                f"{divergence} dB — both are reported, neither replaces the other "
                "(A0-7)"
            )

    # --- status -------------------------------------------------------------------
    any_violation = any(segment["violations"] for segment in segments)
    if shortfall is not None and shortfall > 0.0:
        status = STATUS_INFEASIBLE
        reasons.append(
            f"constraint_violated: proposed gain Σ {proposed_sum} dB is short by "
            f"{shortfall} dB against the declared requirement — the proposed "
            "combination must never be marked sufficient (A0-7, plan §12.4)"
        )
    elif any_violation:
        status = STATUS_INFEASIBLE
    elif not scenario.repeaters:
        status = STATUS_INDETERMINATE
        reasons.append(
            "missing_input: no repeaters declared — repeater planning not evaluated "
            "(conservative: absence of repeaters is not a validated pass)"
        )
    elif engine_required is None or proposed_sum is None:
        # The engine requirement or the proposed set is the binding sufficiency
        # evidence; a MISSING course claim only removes the optional A0-7
        # cross-check and never blocks feasibility on its own.
        status = STATUS_INDETERMINATE
    else:
        status = STATUS_FEASIBLE

    envelope = build_result_envelope(
        scenario,
        catalog,
        _model_entries(),
        extra_assumptions=assumptions,
        extra_warnings=warnings,
    )
    return RepeaterPlan(
        status=status,
        status_reasons=tuple(reasons),
        evidence_class=EVIDENCE_CLASS_GAIN_BUDGET,
        segments=tuple(segments),
        engine_required_gain_db=engine_required,
        course_required_gain_db=course_required,
        proposed_gain_db_sum=proposed_sum,
        shortfall_db=shortfall,
        requirement_divergence_db=divergence,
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
