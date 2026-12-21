"""Chromatic dispersion: signed accumulation, course broadening, course reach.

Pure core (numbers/policies in -> values out) plus the thin scenario wrapper
``calculate_dispersion`` (CONTRACTS.md §7). Dispersion is reported as a
constraint DISTINCT from attenuation and PMD (CONTRACTS.md §5.6).

Frozen formula conventions (each is a COURSE convention, documented in
``CONVENTIONS`` — never presented as universal physics, plan §12.3):

* ``course-signed-dispersion-accumulation-v1``:
  ``D_total_ps_nm = Σ(D_i_ps_nm_km × L_i_km)`` accumulated SIGNED BEFORE any
  absolute value. Per-segment abs summation is FORBIDDEN: SMF(+17) with
  DCF(−80) must be able to cancel (plan §5.4).
* ``course-gaussian-broadening-v1``:
  ``sigma_chromatic_ps = |D_total_ps_nm| × Δλ_nm / 2.35`` — 2.35 is the
  course's Gaussian FWHM→σ factor (plan §5.4, §12.3).
* ``course-dispersion-reach-v1``:
  ``Lmax_km = 440 / (bit_rate_gbps × Δλ_nm × |D_ps_nm_km|)`` — the 440
  coefficient embeds the COURSE's stated unit convention (155 Mbps-era
  slides); it is NOT a universal constant (plan §12.3). Single-edge form uses
  the span's own D and Δλ; multi-edge use requires ALL edges to share one D
  value (uniform), otherwise the value is null with a reason (frozen field
  semantics; with uniform D the accumulated form 440/(B×Δλ×|D_total|/L_total)
  is algebraically identical).

Null semantics (CONTRACTS.md §5.1, amendment A0-5): null = "not provided",
never zero. A null edge length makes ``D_total_ps_nm`` null (partial sums are
not reported) while length-free per-km forms still compute; a null spectral
width makes broadening and every Δλ-dependent reach null.
"""

from __future__ import annotations

from typing import Iterable

from ..errors import UnitError
from ..results import (
    EVALUATED,
    NOT_EVALUATED,
    STATUS_FEASIBLE,
    STATUS_INDETERMINATE,
    STATUS_INFEASIBLE,
    DispersionResult,
    build_result_envelope,
)
from ..units import check_number

__all__ = [
    "FORMULA_ID",
    "FORMULA_IDS",
    "MODEL_VERSION",
    "CONVENTIONS",
    "COURSE_REACH_COEFFICIENT",
    "GAUSSIAN_FWHM_TO_SIGMA",
    "signed_dispersion_total_ps_nm",
    "gaussian_broadening_ps",
    "dispersion_reach_km",
    "max_bit_rate_gbps",
    "calculate_dispersion",
]

FORMULA_ID = "course-dispersion-reach-v1"
FORMULA_IDS = (
    FORMULA_ID,
    "course-gaussian-broadening-v1",
    "course-signed-dispersion-accumulation-v1",
)
MODEL_VERSION = "1.0.0"

#: Course reach coefficient. EMBEDS THE COURSE'S STATED UNIT CONVENTION
#: (155 Mbps-era slides); NOT a universal physical constant (plan §12.3).
COURSE_REACH_COEFFICIENT = 440.0

#: Course Gaussian FWHM→σ factor. A course convention, not universal (plan §12.3).
GAUSSIAN_FWHM_TO_SIGMA = 2.35

CONVENTIONS: dict = {
    "course-dispersion-reach-v1": (
        "Lmax_km = 440 / (bit_rate_gbps × delta_lambda_nm × |D_ps_nm_km|). The 440 "
        "coefficient embeds the COURSE's stated unit convention (155 Mbps-era slides) "
        "and is NOT a universal constant (plan §12.3). Single-edge form uses the "
        "span's own D and Δλ; multi-edge results require uniform D across all edges, "
        "else null + reason."
    ),
    "course-gaussian-broadening-v1": (
        "sigma_ps = |D_total_ps_nm| × delta_lambda_nm / 2.35. 2.35 = the course's "
        "Gaussian FWHM→σ factor; a course convention, not a universal constant "
        "(plan §5.4, §12.3)."
    ),
    "course-signed-dispersion-accumulation-v1": (
        "D_total_ps_nm = Σ(D_i_ps_nm_km × L_i_km) accumulated SIGNED BEFORE abs; "
        "per-segment abs summation is FORBIDDEN — SMF(+17) with DCF(−80) must cancel "
        "(plan §5.4)."
    ),
    "null_semantics": (
        "null = not provided, never zero (CONTRACTS §5.1). A0-5: a null edge length "
        "makes D_total null (no partial sums); length-free per-km forms still compute."
    ),
    "units": "D ps/(nm·km) SIGNED; lengths km; Δλ nm; rates Gbps; time ps",
}


# --- pure core ------------------------------------------------------------------


def signed_dispersion_total_ps_nm(
    pairs: Iterable[tuple[float | None, float | None]],
) -> float | None:
    """Signed accumulation Σ(D_i × L_i) in ps/nm.

    *pairs* are (D_ps_nm_km, length_km) contributors. Returns ``None`` when
    ANY contributor is null (amendment A0-5: partial sums are not reported);
    D values are consumed SIGNED — cancellation across spans is the point.
    """
    total = 0.0
    for index, (dispersion, length_km) in enumerate(pairs):
        if dispersion is None or length_km is None:
            return None
        total += check_number(dispersion, f"edge[{index}].D_ps_nm_km") * check_number(
            length_km, f"edge[{index}].length_km", minimum=0.0
        )
    return total


def gaussian_broadening_ps(d_total_ps_nm: float, spectral_width_nm: float) -> float:
    """Course Gaussian broadening: |D_total| × Δλ / 2.35 (ps)."""
    dispersion = check_number(d_total_ps_nm, "D_total_ps_nm")
    width = check_number(
        spectral_width_nm, "spectral_width_nm", minimum=0.0, exclusive_min=True
    )
    return abs(dispersion) * width / GAUSSIAN_FWHM_TO_SIGMA


def dispersion_reach_km(
    bit_rate_gbps: float, spectral_width_nm: float, dispersion_ps_nm_km: float
) -> float:
    """Course dispersion reach: 440 / (B_Gbps × Δλ_nm × |D_ps_nm_km|) (km).

    Single-fiber form; the 440 convention is course-specific (see CONVENTIONS).
    Requires B > 0, Δλ > 0 and D ≠ 0 (a zero dispersion coefficient has no
    course-form limit).
    """
    rate = check_number(bit_rate_gbps, "bit_rate_gbps", minimum=0.0, exclusive_min=True)
    width = check_number(
        spectral_width_nm, "spectral_width_nm", minimum=0.0, exclusive_min=True
    )
    dispersion = check_number(dispersion_ps_nm_km, "dispersion_ps_nm_km")
    if dispersion == 0.0:
        raise UnitError(
            "non_physical_value: dispersion_ps_nm_km is zero — the course reach "
            "form has no finite limit for a zero dispersion coefficient"
        )
    return COURSE_REACH_COEFFICIENT / (rate * width * abs(dispersion))


def max_bit_rate_gbps(
    length_km: float, spectral_width_nm: float, dispersion_ps_nm_km: float
) -> float:
    """A0-3 inverse of the course reach: 440 / (L_km × Δλ_nm × |D|) (Gbps).

    Same 440 course convention; requires L > 0, Δλ > 0, D ≠ 0.
    """
    length = check_number(length_km, "length_km", minimum=0.0, exclusive_min=True)
    width = check_number(
        spectral_width_nm, "spectral_width_nm", minimum=0.0, exclusive_min=True
    )
    dispersion = check_number(dispersion_ps_nm_km, "dispersion_ps_nm_km")
    if dispersion == 0.0:
        raise UnitError(
            "non_physical_value: dispersion_ps_nm_km is zero — the inverse course "
            "form has no finite bit rate for a zero dispersion coefficient"
        )
    return COURSE_REACH_COEFFICIENT / (length * width * abs(dispersion))


# --- scenario wrapper -----------------------------------------------------------


def _model_entries() -> tuple[dict, ...]:
    return tuple(
        {"formula_id": formula_id, "model_version": MODEL_VERSION}
        for formula_id in FORMULA_IDS
    )


def calculate_dispersion(scenario, catalog) -> DispersionResult:
    """Accumulated dispersion, course broadening and course reach for a scenario.

    Consumes the resolved per-edge dispersion/length (never re-resolves, never
    branches on fiber identity). Feasibility is assessed ONLY against a
    declared ``dispersion_budget.max_pulse_broadening_ps``; without a budget
    the impairment value is reported and feasibility stays ``not_evaluated``
    (status ``indeterminate``, plan §5.4).
    """
    reasons: list[str] = []
    extra_assumptions: list[str] = []

    operating_point = scenario.operating_point
    width_nm = operating_point.get("spectral_width_nm")
    rate_gbps = operating_point.get("bit_rate_gbps")

    per_edge: list[dict] = []
    pairs: list[tuple[float | None, float | None]] = []
    for edge in scenario.edges:
        dispersion = (
            edge.resolved.chromatic_dispersion_ps_nm_km
            if edge.resolved is not None
            else None
        )
        length_km = edge.length_km
        contribution = (
            dispersion * length_km
            if dispersion is not None and length_km is not None
            else None
        )
        per_edge.append(
            {
                "edge_id": edge.id,
                "D_ps_nm_km": dispersion,
                "length_km": length_km,
                "contribution_ps_nm": contribution,
            }
        )
        pairs.append((dispersion, length_km))
        if dispersion is None:
            reasons.append(
                f"missing_input: edge {edge.id!r} has no resolved chromatic dispersion "
                "at the declared wavelength — dispersion impairment not_evaluated"
            )
        elif length_km is None:
            reasons.append(
                f"missing_input: edge {edge.id!r} length_km not provided (amendment "
                "A0-5) — accumulated dispersion not_evaluated"
            )

    d_total = signed_dispersion_total_ps_nm(pairs)

    sigma_ps: float | None = None
    if d_total is not None and width_nm is not None:
        sigma_ps = gaussian_broadening_ps(d_total, width_nm)
    elif d_total is not None:
        reasons.append(
            "missing_input: operating_point.spectral_width_nm not provided — "
            "pulse broadening not_evaluated (never invented)"
        )

    # Course reach + A0-3 inverse: uniform-D rule (frozen field semantics).
    dispersions = [
        edge.resolved.chromatic_dispersion_ps_nm_km
        if edge.resolved is not None
        else None
        for edge in scenario.edges
    ]
    uniform_d: float | None = None
    if all(value is not None for value in dispersions):
        distinct = {float(value) for value in dispersions}
        if len(distinct) == 1:
            uniform_d = next(iter(distinct))
        else:
            reasons.append(
                "missing_input: edges do not share one dispersion value (non-uniform "
                "D) — the single-D course reach form does not apply (null reported)"
            )
    else:
        reasons.append(
            "missing_input: an edge has no resolved chromatic dispersion — course "
            "reach forms not_evaluated"
        )

    if uniform_d is not None and rate_gbps is None:
        reasons.append(
            "missing_input: operating_point.bit_rate_gbps not provided — "
            "dispersion reach not_evaluated"
        )

    lmax_km: float | None = None
    if uniform_d is not None and width_nm is not None and rate_gbps is not None:
        lmax_km = dispersion_reach_km(rate_gbps, width_nm, uniform_d)

    total_length_km: float | None = None
    if all(edge.length_km is not None for edge in scenario.edges):
        total_length_km = sum(edge.length_km for edge in scenario.edges)

    max_rate_gbps: float | None = None
    if uniform_d is not None and width_nm is not None and total_length_km is not None:
        max_rate_gbps = max_bit_rate_gbps(total_length_km, width_nm, uniform_d)

    # Feasibility: only against a declared pulse-broadening budget.
    budget = scenario.dispersion_budget or {}
    permitted_ps = budget.get("max_pulse_broadening_ps")
    if sigma_ps is not None and permitted_ps is not None:
        status = STATUS_FEASIBLE if sigma_ps <= permitted_ps else STATUS_INFEASIBLE
        if status == STATUS_INFEASIBLE:
            reasons.append(
                f"constraint_violated: chromatic broadening {sigma_ps} ps exceeds the "
                f"declared budget {permitted_ps} ps"
            )
    else:
        status = STATUS_INDETERMINATE
        if sigma_ps is None:
            if not any(reason.startswith("missing_input") for reason in reasons):
                reasons.append(
                    "missing_input: dispersion impairment not fully evaluated — "
                    "feasibility not_evaluated"
                )
        elif permitted_ps is None:
            reasons.append(
                "missing_input: dispersion_budget.max_pulse_broadening_ps not provided "
                "— feasibility not_evaluated (impairment value reported, never a "
                "invented threshold, plan §5.4)"
            )

    extra_assumptions.append(
        "dispersion model set: " + ", ".join(FORMULA_IDS) + " — course conventions "
        "(440 reach coefficient, 2.35 Gaussian factor), not universal constants"
    )

    envelope = build_result_envelope(
        scenario, catalog, _model_entries(), extra_assumptions=extra_assumptions
    )
    return DispersionResult(
        status=status,
        status_reasons=tuple(reasons),
        D_total_ps_nm=d_total,
        sigma_chromatic_ps=sigma_ps,
        Lmax_dispersion_km=lmax_km,
        max_bit_rate_gbps=max_rate_gbps,
        per_edge=tuple(per_edge),
        **envelope,
    )
