"""SMF + DCF signed dispersion compensation (CONTRACTS.md §5.7, amendment A0-8).

Pure solver cores (numbers in -> lengths out) plus the thin scenario wrapper
``calculate_compensation``. The signed accumulation convention is shared with
``models/chromatic_dispersion.py``: D_total = D_smf×L_smf + D_dcf×L_dcf is
accumulated SIGNED — SMF(+17) with DCF(−80) must cancel (per-segment abs
summation is forbidden).

Modes (A0-8, echoed from ``scenario.compensation["mode"]``):

* ``solve_dcf_length`` — given SMF length (edge[0].length_km) -> DCF length
  for zero residual signed dispersion: ``L_dcf = −D_smf×L_smf / D_dcf``.
* ``solve_smf_length`` — given the pulse budget -> max SMF length
  ``L_smf = permitted_ps × 2.35 / (|D_smf| × Δλ)``, then the zero-residual
  DCF length for it.
* ``residual_target`` — given a target residual residual dispersion
  (``dispersion_budget.max_residual_dispersion_ps_nm``) and SMF length ->
  ``L_dcf = (R − D_smf×L_smf) / D_dcf``.
* ``solve_smf_then_dcf_zero_residual`` — P5's exact mode: solve max SMF length
  from the pulse budget, then the zero-residual DCF length for it.

Role convention (documented assumption, v1): the FIRST route edge is the SMF
span and the SECOND is the DCF span (the scenario data model carries no
per-edge role field); exactly two edges are required.

Solver strictness: compensation is a SOLVER, not a report — missing solver
inputs raise the frozen ``CalculationError`` (``missing_required_input``);
zero-residual modes require D_smf > 0 and D_dcf < 0 else
``CalculationError(invalid_solver_input)`` (same-sign spans cannot cancel).
The algebraic-vs-rounded-design distinction (17.279... km vs the slide's
20 km) is a REPORT concern (A3 keeps them separate — plan §8 Phase 4 P5).
"""

from __future__ import annotations

from typing import Any

from .errors import CalculationError
from .models.chromatic_dispersion import (
    FORMULA_IDS as DISPERSION_FORMULA_IDS,
    GAUSSIAN_FWHM_TO_SIGMA,
    gaussian_broadening_ps,
)
from .results import (
    STATUS_FEASIBLE,
    STATUS_INFEASIBLE,
    STATUS_INDETERMINATE,
    CompensationResult,
    build_result_envelope,
)

__all__ = [
    "FORMULA_IDS",
    "MODEL_VERSION",
    "CONVENTIONS",
    "solve_dcf_length_for_zero_residual",
    "solve_smf_length_from_budget",
    "solve_dcf_length_for_residual_target",
    "calculate_compensation",
]

FORMULA_ID = "course-smf-dcf-zero-residual-v1"
FORMULA_IDS = (FORMULA_ID, *DISPERSION_FORMULA_IDS)
MODEL_VERSION = "1.0.0"

CONVENTIONS: dict = {
    "course-smf-dcf-zero-residual-v1": (
        "Zero residual: L_dcf = −D_smf×L_smf/D_dcf (solve_dcf_length); max SMF "
        "length from the pulse budget: L_smf = permitted_ps×2.35/(|D_smf|×Δλ) "
        "(solve_smf_length / solve_smf_then_dcf_zero_residual); residual target: "
        "L_dcf = (R − D_smf×L_smf)/D_dcf (residual_target). Signed accumulation "
        "BEFORE abs (shared with course-signed-dispersion-accumulation-v1)."
    ),
    "role_convention": (
        "v1: first route edge = SMF span, second = DCF span (no per-edge role "
        "field exists in the scenario data model); exactly two edges required."
    ),
    "solver_strictness": (
        "Compensation is a solver: missing solver inputs raise "
        "CalculationError(missing_required_input); zero-residual modes require "
        "D_smf > 0 and D_dcf < 0 else CalculationError(invalid_solver_input) — "
        "same-sign spans cannot cancel."
    ),
    "algebraic_vs_rounded": (
        "The solver reports the algebraic value (e.g. 17.279... km); the slide's "
        "rounded design suggestion (20 km) stays a REPORT concern (A3, plan §8 "
        "Phase 4 P5) — never mixed into the result."
    ),
    "units": (
        "D ps/(nm·km) signed; lengths km; Δλ nm; broadening/period ps; rates Gbps"
    ),
}


# --- pure solver cores ------------------------------------------------------------


def solve_dcf_length_for_zero_residual(
    dispersion_smf_ps_nm_km: float,
    length_smf_km: float,
    dispersion_dcf_ps_nm_km: float,
) -> float:
    """DCF length (km) that zeroes the signed residual: −D_smf×L_smf/D_dcf.

    Caller must enforce the zero-residual configuration (opposite signs);
    this core is pure algebra.
    """
    if dispersion_dcf_ps_nm_km == 0.0:
        raise CalculationError(
            "invalid_solver_input: DCF dispersion is zero — no finite DCF length "
            "can compensate any SMF dispersion"
        )
    return -dispersion_smf_ps_nm_km * length_smf_km / dispersion_dcf_ps_nm_km


def solve_smf_length_from_budget(
    permitted_broadening_ps: float,
    dispersion_smf_ps_nm_km: float,
    spectral_width_nm: float,
) -> float:
    """Max SMF length (km) from a permitted pulse broadening (course Gaussian
    broadening inverted): ``permitted × 2.35 / (|D_smf| × Δλ)``.

    The 2.35 factor is the course Gaussian FWHM→σ convention (shared with
    ``course-gaussian-broadening-v1``).
    """
    from .units import check_number

    permitted = check_number(
        permitted_broadening_ps, "permitted_broadening_ps", minimum=0.0
    )
    dispersion = check_number(dispersion_smf_ps_nm_km, "dispersion_smf_ps_nm_km")
    width = check_number(
        spectral_width_nm,
        "spectral_width_nm",
        minimum=0.0,
        exclusive_min=True,
        below_prefix="non_physical_value",
    )
    if dispersion == 0.0:
        raise CalculationError(
            "invalid_solver_input: SMF dispersion is zero — the broadening budget "
            "places no finite length limit (and no compensation is needed)"
        )
    return permitted * GAUSSIAN_FWHM_TO_SIGMA / (abs(dispersion) * width)


def solve_dcf_length_for_residual_target(
    dispersion_smf_ps_nm_km: float,
    length_smf_km: float,
    dispersion_dcf_ps_nm_km: float,
    target_residual_ps_nm: float,
) -> float:
    """DCF length (km) reaching a signed residual target:
    ``(R − D_smf×L_smf) / D_dcf``."""
    if dispersion_dcf_ps_nm_km == 0.0:
        raise CalculationError(
            "invalid_solver_input: DCF dispersion is zero — no finite DCF length "
            "can reach any residual target"
        )
    return (
        target_residual_ps_nm - dispersion_smf_ps_nm_km * length_smf_km
    ) / dispersion_dcf_ps_nm_km


# --- scenario wrapper --------------------------------------------------------------


def _model_entries() -> tuple[dict, ...]:
    from .models.attenuation import MODEL_VERSION as ATTENUATION_MODEL_VERSION
    from .models.chromatic_dispersion import MODEL_VERSION as DISPERSION_MODEL_VERSION

    version_by_formula = {
        FORMULA_ID: MODEL_VERSION,
        **{fid: DISPERSION_MODEL_VERSION for fid in DISPERSION_FORMULA_IDS},
    }
    return tuple(
        {"formula_id": fid, "model_version": version_by_formula[fid]}
        for fid in FORMULA_IDS
    )


def calculate_compensation(scenario, catalog) -> CompensationResult:
    """Solve the scenario's declared compensation mode (A0-8).

    Consumes resolved per-edge dispersion and the declared operating point;
    never re-resolves, never branches on fiber identity.
    """
    from .units import check_number

    compensation = scenario.compensation
    if compensation is None or compensation.get("mode") is None:
        raise CalculationError(
            "missing_required_input: scenario.compensation.mode is not declared — "
            "compensation cannot be computed without a mode (A0-8)"
        )
    mode = compensation["mode"]

    # Role convention: exactly two edges — SMF first, DCF second.
    if len(scenario.edges) != 2:
        raise CalculationError(
            f"invalid_solver_input: compensation requires exactly two route edges "
            f"(SMF span then DCF span), got {len(scenario.edges)}"
        )
    smf_edge, dcf_edge = scenario.edges

    d_smf = (
        smf_edge.resolved.chromatic_dispersion_ps_nm_km
        if smf_edge.resolved is not None
        else None
    )
    d_dcf = (
        dcf_edge.resolved.chromatic_dispersion_ps_nm_km
        if dcf_edge.resolved is not None
        else None
    )
    if d_smf is None or d_dcf is None:
        raise CalculationError(
            "missing_required_input: resolved chromatic dispersion missing on the "
            "SMF/DCF edges — compensation is undefined without both D values"
        )
    d_smf = check_number(d_smf, "SMF edge chromatic_dispersion_ps_nm_km")
    d_dcf = check_number(d_dcf, "DCF edge chromatic_dispersion_ps_nm_km")

    width_nm = scenario.operating_point.get("spectral_width_nm")
    if width_nm is None:
        raise CalculationError(
            "missing_required_input: operating_point.spectral_width_nm not provided "
            "— broadening-based solver inputs are undefined"
        )
    width_nm = check_number(
        width_nm,
        "spectral_width_nm",
        minimum=0.0,
        exclusive_min=True,
        below_prefix="non_physical_value",
    )

    rate_gbps = scenario.operating_point.get("bit_rate_gbps")
    bit_period_ps = (
        1000.0
        / check_number(
            rate_gbps,
            "bit_rate_gbps",
            minimum=0.0,
            exclusive_min=True,
            below_prefix="non_physical_value",
        )
        if rate_gbps is not None
        else None
    )

    budget = scenario.dispersion_budget or {}
    permitted_ps = budget.get("max_pulse_broadening_ps")
    residual_target_ps_nm = budget.get("max_residual_dispersion_ps_nm")

    zero_residual_modes = (
        "solve_dcf_length",
        "solve_smf_length",
        "solve_smf_then_dcf_zero_residual",
    )
    if mode in zero_residual_modes and not (d_smf > 0.0 > d_dcf):
        raise CalculationError(
            f"invalid_solver_input: zero-residual compensation requires opposite-"
            f"signed dispersion (SMF > 0, DCF < 0), got D_smf={d_smf}, "
            f"D_dcf={d_dcf} — same-sign spans cannot cancel"
        )

    l_smf_km: float | None = None
    l_dcf_km: float | None = None
    residual_ps_nm: float | None = None
    reasons: list[str] = []

    if mode == "solve_dcf_length":
        l_smf_input = smf_edge.length_km
        if l_smf_input is None:
            raise CalculationError(
                "missing_required_input: solve_dcf_length needs the SMF edge length "
                "(amendment A0-5: null lengths are never defaulted)"
            )
        l_smf_km = check_number(l_smf_input, "SMF edge length_km", minimum=0.0)
        l_dcf_km = solve_dcf_length_for_zero_residual(d_smf, l_smf_km, d_dcf)
        residual_ps_nm = d_smf * l_smf_km + d_dcf * l_dcf_km
    elif mode in ("solve_smf_length", "solve_smf_then_dcf_zero_residual"):
        if permitted_ps is None:
            raise CalculationError(
                "missing_required_input: dispersion_budget.max_pulse_broadening_ps "
                "not provided — the pulse-budget solver input is undefined"
            )
        permitted_ps = check_number(
            permitted_ps, "dispersion_budget.max_pulse_broadening_ps", minimum=0.0
        )
        l_smf_km = solve_smf_length_from_budget(permitted_ps, d_smf, width_nm)
        l_dcf_km = solve_dcf_length_for_zero_residual(d_smf, l_smf_km, d_dcf)
        residual_ps_nm = d_smf * l_smf_km + d_dcf * l_dcf_km
    elif mode == "residual_target":
        if residual_target_ps_nm is None:
            raise CalculationError(
                "missing_required_input: "
                "dispersion_budget.max_residual_dispersion_ps_nm not provided — "
                "residual_target has no target"
            )
        l_smf_input = smf_edge.length_km
        if l_smf_input is None:
            raise CalculationError(
                "missing_required_input: residual_target needs the SMF edge length "
                "(amendment A0-5: null lengths are never defaulted)"
            )
        l_smf_km = check_number(l_smf_input, "SMF edge length_km", minimum=0.0)
        residual_target_ps_nm = check_number(
            residual_target_ps_nm,
            "dispersion_budget.max_residual_dispersion_ps_nm",
        )
        l_dcf_km = solve_dcf_length_for_residual_target(
            d_smf, l_smf_km, d_dcf, residual_target_ps_nm
        )
        residual_ps_nm = d_smf * l_smf_km + d_dcf * l_dcf_km
    else:  # pragma: no cover — A1 validation rejects unknown modes
        raise CalculationError(
            f"invalid_solver_input: unknown compensation mode {mode!r}"
        )

    assert l_smf_km is not None and l_dcf_km is not None and residual_ps_nm is not None

    residual_broadening_ps = gaussian_broadening_ps(residual_ps_nm, width_nm)

    # Status: negative solved lengths or residual broadening beyond the declared
    # budget are infeasible; an unknown budget leaves feasibility unevaluated.
    if l_smf_km < 0.0 or l_dcf_km < 0.0:
        status = STATUS_INFEASIBLE
        reasons.append(
            f"constraint_violated: solved lengths must be non-negative, got "
            f"L_smf={l_smf_km} km, L_dcf={l_dcf_km} km"
        )
    elif permitted_ps is not None:
        status = (
            STATUS_FEASIBLE
            if residual_broadening_ps <= permitted_ps
            else STATUS_INFEASIBLE
        )
        if status == STATUS_INFEASIBLE:
            reasons.append(
                f"constraint_violated: residual broadening {residual_broadening_ps} ps "
                f"exceeds the declared budget {permitted_ps} ps"
            )
    else:
        status = STATUS_INDETERMINATE
        reasons.append(
            "missing_input: dispersion_budget.max_pulse_broadening_ps not provided — "
            "feasibility not_evaluated (residual reported, threshold never invented)"
        )

    assumptions = [
        "role convention: first route edge = SMF span, second = DCF span (v1; the "
        "scenario data model carries no per-edge role field)",
        "signed accumulation D_smf×L_smf + D_dcf×L_dcf BEFORE abs (per-segment abs "
        "summation forbidden); 2.35 = course Gaussian FWHM→σ convention",
    ]

    envelope = build_result_envelope(
        scenario, catalog, _model_entries(), extra_assumptions=assumptions
    )
    return CompensationResult(
        status=status,
        status_reasons=tuple(reasons),
        mode=mode,
        bit_period_ps=bit_period_ps,
        permitted_broadening_ps=permitted_ps,
        L_smf_km=l_smf_km,
        L_dcf_km=l_dcf_km,
        residual_dispersion_ps_nm=residual_ps_nm,
        residual_broadening_ps=residual_broadening_ps,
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
