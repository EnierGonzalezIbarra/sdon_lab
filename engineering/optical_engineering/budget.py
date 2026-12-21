"""Power budget: component-by-component loss decomposition, margins, FEC.

Pure core (numbers/policies in -> values out) plus the thin scenario wrapper
``calculate_power_budget`` (CONTRACTS.md §7). Canonical form per CONTRACTS.md
§5.2 including amendments A0-9 (fiber aging in the loss chain BEFORE any
margin) and A0-10 (``available_power_budget_db`` = PT − sensitivity, distinct
from ``raw_margin_db`` which is after physical loss).

Formulas (frozen; ``course-power-budget-v1``):

    fiber_loss_db      = Σ(edge.length_km × resolved attenuation_db_per_km)
    fiber_aging_db     = Σ(edge.length_km × reserves.fiber_aging_db_per_km)
    connector_loss_db  = connectors.count × loss_db_each
    splice_loss_db     = per splice policy (§5.3 — echoed, never switched)
    splitter_loss_db   = Σ(selected output insertion losses; explicit loss
                         used AS-IS, ideal 10·log10(N) only as fallback)
    other_passive_db   = Σ(other_passive losses)
    physical_loss_db   = the five physical items above (NOT aging, NOT reserves)
    available_power_budget_db = PT − sensitivity            # A0-10
    received_power_dbm = PT − (physical_loss_db + fiber_aging_db)   # A0-9
    raw_margin_db      = received_power_dbm − sensitivity
    total_allocated_db = physical + fiber_aging + equipment_aging
                         + isi_penalty + safety_margin      # A0-9
    residual_margin_db = raw_margin − equipment_aging − isi_penalty
                         − safety_margin ± fec_effective_db

``received_power_dbm`` is the explicit named dBm − dB operation of CONTRACTS
§3 rule 1 (an absolute power minus a ratio loss yields an absolute power).

FEC (frozen, §5.2): ``coding_gain`` -> +value_db; ``penalty`` -> −value_db;
``ambiguous`` (or a value whose treatment the source never defined) -> BOTH
interpretations are computed, ``fec_effective_db``/``residual_margin_db``
stay null, warning ``fec_treatment_ambiguous`` fires and the status is
``indeterminate`` — the engine never picks one silently (plan §12.4).

Null semantics: null = "not provided", never zero. A null edge length or an
unresolved attenuation makes the dependent losses/fields null with the missing
input named (amendments A0-2/A0-5); nothing is invented.
"""

from __future__ import annotations

from typing import Any

from .errors import CalculationError
from .models import attenuation as attenuation_model
from .results import (
    STATUS_FEASIBLE,
    STATUS_INDETERMINATE,
    STATUS_INFEASIBLE,
    FecInterpretation,
    PowerBudgetResult,
    build_result_envelope,
)

__all__ = [
    "FORMULA_ID",
    "FORMULA_IDS",
    "MODEL_VERSION",
    "CONVENTIONS",
    "physical_loss_db",
    "total_allocated_db",
    "received_power_dbm",
    "raw_margin_db",
    "residual_margin_db",
    "fec_effective_db",
    "calculate_power_budget",
]

FORMULA_ID = "course-power-budget-v1"
FORMULA_IDS = (FORMULA_ID, attenuation_model.FORMULA_ID)
MODEL_VERSION = "1.0.0"

CONVENTIONS: dict = {
    "formula_id": FORMULA_ID,
    "model_version": MODEL_VERSION,
    "decomposition": "CONTRACTS.md §5.2 with amendments A0-9 (fiber aging before "
    "margins) and A0-10 (available_power_budget_db = PT − sensitivity, distinct "
    "from raw_margin_db)",
    "received_power": "PT_dbm − (physical_loss_db + fiber_aging_db): the explicit "
    "named dBm − dB operation (CONTRACTS §3 rule 1)",
    "physical_loss": "fiber + connector + splice + splitter + other_passive; "
    "reserves/aging are reported separately and NEVER summed into physical loss",
    "fec_coding_gain": "fec_effective_db = +value_db (improves effective margin)",
    "fec_penalty": "fec_effective_db = −value_db (reduces margin)",
    "fec_ambiguous": "BOTH interpretations computed; fec_effective_db/residual_margin_db "
    "null; warning fec_treatment_ambiguous; status indeterminate — never a silent pick",
    "splice_policies": "explicit_count | course_reel_rate | discrete_reel_count "
    "(models/attenuation.py); the selected policy is echoed, never switched silently",
    "splitter_loss": "explicit insertion loss used AS-IS; ideal 10·log10(N) only when "
    "the profile lacks an explicit loss, then warning splitter_ideal_loss_used",
    "units": "powers dBm; losses/gains/margins dB; lengths km; rates dB/km",
}


# --- pure core (numbers/policies in -> values out) ------------------------------


def physical_loss_db(
    fiber_loss_db_: float,
    connector_loss_db_: float,
    splice_loss_db_: float,
    splitter_loss_db_: float,
    other_passive_db: float,
) -> float:
    """The five physical path-loss items (dB) — aging/reserves excluded."""
    return attenuation_model.physical_loss_db(
        fiber_loss_db_,
        connector_loss_db_,
        splice_loss_db_,
        splitter_loss_db_,
        other_passive_db,
    )


def total_allocated_db(
    physical_loss_db_: float,
    fiber_aging_db: float,
    equipment_aging_db: float,
    isi_penalty_db: float,
    safety_margin_db: float,
) -> float:
    """A0-9 allocated-loss convention: physical + fiber aging + equipment aging +
    ISI penalty + safety margin (dB)."""
    from .units import check_number

    return sum(
        check_number(value, name, minimum=0.0)
        for value, name in (
            (physical_loss_db_, "physical_loss_db"),
            (fiber_aging_db, "fiber_aging_db"),
            (equipment_aging_db, "equipment_aging_db"),
            (isi_penalty_db, "isi_penalty_db"),
            (safety_margin_db, "safety_margin_db"),
        )
    )


def received_power_dbm(
    transmitter_power_dbm: float, physical_loss_db_: float, fiber_aging_db: float
) -> float:
    """A0-9: PT − (physical loss + fiber aging). Explicit dBm − dB → dBm."""
    from .units import check_number

    return check_number(transmitter_power_dbm, "transmitter_power_dbm") - (
        check_number(physical_loss_db_, "physical_loss_db", minimum=0.0)
        + check_number(fiber_aging_db, "fiber_aging_db", minimum=0.0)
    )


def raw_margin_db(received_power_dbm_: float, receiver_sensitivity_dbm: float) -> float:
    """Raw receiver margin: received − sensitivity (dB)."""
    from .units import check_number

    return check_number(received_power_dbm_, "received_power_dbm") - check_number(
        receiver_sensitivity_dbm, "receiver_sensitivity_dbm"
    )


def residual_margin_db(
    raw_margin_db_: float,
    equipment_aging_db: float,
    isi_penalty_db: float,
    safety_margin_db: float,
    fec_effective_db_: float,
) -> float:
    """Residual margin: raw − reserves ± FEC effect (dB)."""
    from .units import check_number

    return (
        check_number(raw_margin_db_, "raw_margin_db")
        - check_number(equipment_aging_db, "equipment_aging_db")
        - check_number(isi_penalty_db, "isi_penalty_db")
        - check_number(safety_margin_db, "safety_margin_db")
        + check_number(fec_effective_db_, "fec_effective_db")
    )


def fec_effective_db(value_db: float, treatment: str) -> float:
    """FEC effective contribution (dB) for a DEFINED treatment.

    ``coding_gain`` -> +value_db; ``penalty`` -> −value_db. Any other value is
    a malformed request (ambiguous handling lives in the wrapper, which never
    calls this for ambiguous FEC).
    """
    from .units import check_number

    value = check_number(value_db, "fec.value_db", minimum=0.0)
    if treatment == "coding_gain":
        return value
    if treatment == "penalty":
        return -value
    raise CalculationError(
        "missing_required_input: fec treatment must be 'coding_gain' or 'penalty' "
        f"for a single-valued FEC effect, got {treatment!r}"
    )


# --- scenario wrapper -----------------------------------------------------------


def _model_entries() -> tuple[dict, ...]:
    return tuple(
        {"formula_id": formula_id, "model_version": MODEL_VERSION}
        for formula_id in FORMULA_IDS
    )


def _splitter_losses(
    scenario: Any, catalog: Any, warnings: list[str]
) -> tuple[float | None, list[str]]:
    """Σ selected-output insertion losses (dB); null inputs -> None + reasons."""
    total = 0.0
    reasons: list[str] = []
    for entry in scenario.splitters:
        component_id = entry.get("component_profile_id")
        component = catalog.components.get(component_id) if component_id else None
        if component is None:
            reasons.append(
                f"missing_input: splitter at node {entry.get('node')!r} references no "
                "catalogue component — splitter loss not_evaluated"
            )
            continue
        for output in entry.get("selected_outputs", ()):
            loss, ideal_used = attenuation_model.splitter_output_loss_db(
                component.insertion_loss_db_per_output, component.split_ratio
            )
            total += loss
            if ideal_used and "splitter_ideal_loss_used" not in warnings:
                warnings.append(
                    "splitter_ideal_loss_used: splitter profile "
                    f"{component.component_id!r} lacks an explicit insertion loss — "
                    "ideal 10·log10(N) split loss used (never a course value)"
                )
    return total, reasons


def calculate_power_budget(scenario, catalog) -> PowerBudgetResult:
    """Component-by-component power budget for a validated scenario.

    The scenario's resolved edge values and declared splice policy are consumed
    as-is (never re-resolved, never switched, never branched on fiber identity).
    """
    reasons: list[str] = []
    warnings: list[str] = []
    extra_assumptions: list[str] = []

    operating_point = scenario.operating_point
    transmitter_dbm = operating_point.get("transmitter_power_dbm")
    sensitivity_dbm = operating_point.get("receiver_sensitivity_dbm")
    reserves = scenario.reserves
    fiber_aging_per_km = reserves["fiber_aging_db_per_km"]
    equipment_aging_db = reserves["equipment_aging_db"]
    isi_penalty_db = reserves["isi_penalty_db"]
    safety_margin_db = reserves["safety_margin_db"]

    # --- fiber + fiber-aging losses (length-dependent; A0-2/A0-5) --------------
    fiber_total = 0.0
    aging_total = 0.0
    lengths_known = True
    for edge in scenario.edges:
        attenuation_per_km = (
            edge.resolved.attenuation_db_per_km if edge.resolved is not None else None
        )
        if edge.length_km is None:
            lengths_known = False
            reasons.append(
                f"missing_input: edge {edge.id!r} length_km not provided (amendment "
                "A0-5) — fiber/aging loss not_evaluated"
            )
            continue
        if attenuation_per_km is None:
            reasons.append(
                f"missing_input: edge {edge.id!r} fiber attenuation not resolved at "
                f"{operating_point.get('wavelength_nm')} nm — fiber loss not_evaluated"
            )
            continue
        fiber_total += attenuation_model.fiber_loss_db(
            edge.length_km, attenuation_per_km
        )
        aging_total += edge.length_km * fiber_aging_per_km
    fiber_loss_db_ = fiber_total if lengths_known else None
    fiber_aging_db = aging_total if lengths_known else None

    # --- connectors / splices / splitters / other passives ---------------------
    connectors = scenario.connectors
    connector_loss_db_ = attenuation_model.connector_loss_db(
        connectors["count"], connectors["loss_db_each"]
    )

    splices = scenario.splices
    splice_policy = splices["policy"]
    total_length_km: float | None = (
        sum(edge.length_km for edge in scenario.edges) if lengths_known else None
    )
    splice_loss_db_: float | None = None
    if splice_policy == "explicit_count":
        splice_loss_db_ = attenuation_model.splice_loss_explicit_count_db(
            splices["count"], splices["loss_db_each"]
        )
    elif splice_policy == "course_reel_rate":
        rate = attenuation_model.splice_rate_db_per_km(
            splices["loss_db_each"], splices["reel_length_km"]
        )
        if total_length_km is not None:
            splice_loss_db_ = rate * total_length_km
        else:
            reasons.append(
                "missing_input: course_reel_rate splice loss needs route lengths — "
                "not_evaluated (amendment A0-5)"
            )
    elif splice_policy == "discrete_reel_count":
        if total_length_km is not None:
            _, splice_loss_db_ = attenuation_model.discrete_reel_splice_loss_db(
                total_length_km, splices["reel_length_km"], splices["loss_db_each"]
            )
        else:
            reasons.append(
                "missing_input: discrete_reel_count splice count needs route lengths "
                "— not_evaluated (amendment A0-5)"
            )
    else:  # pragma: no cover — A1 validation rejects unknown policies
        raise CalculationError(
            f"invalid_solver_input: unsupported splice policy {splice_policy!r}"
        )

    splitter_loss_db_, splitter_reasons = _splitter_losses(scenario, catalog, warnings)
    reasons.extend(splitter_reasons)

    other_total = 0.0
    other_known = True
    for entry in scenario.other_passive:
        loss = entry.get("loss_db")
        if loss is None:
            other_known = False
            reasons.append(
                f"missing_input: other passive {entry.get('name')!r} has no loss_db — "
                "not_evaluated"
            )
            continue
        other_total += loss
    other_passive_db = other_total if other_known else None

    # --- physical loss + power fields ------------------------------------------
    five_physical = [
        fiber_loss_db_,
        connector_loss_db_,
        splice_loss_db_,
        splitter_loss_db_,
        other_passive_db,
    ]
    if any(value is None for value in five_physical):
        physical: float | None = None
    else:
        physical = attenuation_model.physical_loss_db(*five_physical)  # type: ignore[arg-type]

    available_db: float | None = None
    if transmitter_dbm is not None and sensitivity_dbm is not None:
        available_db = transmitter_dbm - sensitivity_dbm  # A0-10: dBm − dBm = dB budget
    else:
        if transmitter_dbm is None:
            reasons.append(
                "missing_input: operating_point.transmitter_power_dbm not provided — "
                "available budget / received power / margins not_evaluated"
            )
        if sensitivity_dbm is None:
            reasons.append(
                "missing_input: operating_point.receiver_sensitivity_dbm not provided — "
                "available budget / raw and residual margins not_evaluated"
            )

    received_dbm: float | None = None
    if (
        transmitter_dbm is not None
        and physical is not None
        and fiber_aging_db is not None
    ):
        received_dbm = received_power_dbm(
            transmitter_dbm, physical, fiber_aging_db
        )  # A0-9: explicit dBm − dB

    raw_margin: float | None = None
    if received_dbm is not None and sensitivity_dbm is not None:
        raw_margin = raw_margin_db(received_dbm, sensitivity_dbm)

    total_allocated: float | None = None
    if physical is not None and fiber_aging_db is not None:
        total_allocated = total_allocated_db(
            physical,
            fiber_aging_db,
            equipment_aging_db,
            isi_penalty_db,
            safety_margin_db,
        )

    # --- FEC (frozen semantics; ambiguous -> BOTH + indeterminate) -------------
    fec = scenario.fec
    fec_interpretations: tuple[FecInterpretation, ...] | None = None
    fec_effective: float | None = None
    residual_margin: float | None = None

    def _fec_residual(effective: float) -> float | None:
        """Residual margin for one FEC effect; None when raw margin is null."""
        if raw_margin is None:
            return None
        return residual_margin_db(
            raw_margin, equipment_aging_db, isi_penalty_db, safety_margin_db, effective
        )

    if fec is None or fec.get("value_db") is None:
        if fec is not None:
            extra_assumptions.append(
                "fec.value_db not provided — no FEC term applied (null = not provided)"
            )
        if raw_margin is not None:
            residual_margin = residual_margin_db(
                raw_margin, equipment_aging_db, isi_penalty_db, safety_margin_db, 0.0
            )
    else:
        value_db = fec["value_db"]
        treatment = fec.get("treatment")
        if treatment in ("coding_gain", "penalty"):
            fec_effective = fec_effective_db(value_db, treatment)
            fec_interpretations = (
                FecInterpretation(
                    treatment=treatment,
                    fec_effective_db=fec_effective,
                    residual_margin_db=_fec_residual(fec_effective),
                ),
            )
            residual_margin = fec_interpretations[0].residual_margin_db
        else:
            # Ambiguous (or source-undefined) treatment: BOTH interpretations,
            # never a silent pick (CONTRACTS §5.2, plan §12.4).
            fec_interpretations = tuple(
                FecInterpretation(
                    treatment=candidate,
                    fec_effective_db=fec_effective_db(value_db, candidate),
                    residual_margin_db=_fec_residual(
                        fec_effective_db(value_db, candidate)
                    ),
                )
                for candidate in ("coding_gain", "penalty")
            )
            if "fec_treatment_ambiguous" not in warnings:
                warnings.append(
                    "fec_treatment_ambiguous: the source does not define whether the "
                    "FEC value is a coding gain or a penalty — both interpretations "
                    "are reported and the engine never picks one"
                )
            reasons.append(
                "fec_treatment_ambiguous: FEC treatment undefined — residual margin "
                "not_evaluated until the treatment is declared"
            )

    # --- status -----------------------------------------------------------------
    if (
        any(
            value is None
            for value in (
                fiber_loss_db_,
                physical,
                received_dbm,
                raw_margin,
                total_allocated,
            )
        )
        or transmitter_dbm is None
        or sensitivity_dbm is None
    ):
        status = STATUS_INDETERMINATE
        if not reasons:
            reasons.append(
                "missing_input: power-budget inputs not fully provided — "
                "feasibility not_evaluated"
            )
    elif (
        fec_interpretations is not None and residual_margin is None and fec is not None
    ):
        status = STATUS_INDETERMINATE
    elif residual_margin is not None and residual_margin < 0.0:
        status = STATUS_INFEASIBLE
        reasons.append(
            f"constraint_violated: residual margin {residual_margin} dB is negative"
        )
    else:
        status = STATUS_FEASIBLE

    envelope = build_result_envelope(
        scenario,
        catalog,
        _model_entries(),
        extra_assumptions=extra_assumptions,
        extra_warnings=warnings,
    )
    return PowerBudgetResult(
        status=status,
        status_reasons=tuple(reasons),
        warnings=envelope["warnings"],
        assumptions=envelope["assumptions"],
        available_power_budget_db=available_db,
        fiber_loss_db=fiber_loss_db_,
        fiber_aging_db=fiber_aging_db,
        connector_loss_db=connector_loss_db_,
        splice_loss_db=splice_loss_db_,
        splitter_loss_db=splitter_loss_db_,
        other_passive_db=other_passive_db,
        physical_loss_db=physical,
        total_allocated_db=total_allocated,
        received_power_dbm=received_dbm,
        raw_margin_db=raw_margin,
        fec_interpretations=fec_interpretations,
        fec_effective_db=fec_effective,
        residual_margin_db=residual_margin,
        splice_policy=splice_policy,
        **{key: envelope[key] for key in ("scenario_id", "models", "provenance")},
    )
