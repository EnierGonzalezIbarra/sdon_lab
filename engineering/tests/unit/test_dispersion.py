"""Unit tests: chromatic dispersion — course reach goldens, inverse, Gaussian
broadening, signed accumulation, null semantics (CONTRACTS §5.4/§5.6, A0-3/A0-5).

All reach literals are the brief's (plan §5/§8 derived), rel 1e-9, no rounding
before comparison. The 440 coefficient and 2.35 factor are COURSE conventions
(documented in the model's CONVENTIONS), asserted here as model behavior, not
universal physics.
"""

from __future__ import annotations

import math

import pytest

from optical_engineering.errors import UnitError
from optical_engineering.models import chromatic_dispersion as cd
from optical_engineering.results import (
    STATUS_FEASIBLE,
    STATUS_INDETERMINATE,
    STATUS_INFEASIBLE,
)

from scenario_builders import make_edge, make_resolved, make_scenario

REL = 1e-9


# --- course reach goldens (440 convention) ----------------------------------------


@pytest.mark.parametrize(
    ("rate_gbps", "width_nm", "d_ps_nm_km", "expected_km"),
    [
        (0.155, 3.0, 3.0, 315.4121863799283),  # T2.3 P1a 1300 nm window
        (0.155, 3.0, 20.0, 47.311827956989255),  # T2.3 P1a 1550 nm window
        (0.622, 2.0, 3.0, 117.89924973204715),  # T2.3 P2
        (2.5, 2.0, 3.0, 29.333333333333332),  # T2.3 P3
        (10.0, 0.1, 2.0, 220.0),  # Exam B G.652B
        (10.0, 0.1, 5.0, 88.0),  # Exam B G.655
        (2.5, 0.1, 5.0, 352.0),  # T2.3 P4
    ],
)
def test_dispersion_reach_goldens(rate_gbps, width_nm, d_ps_nm_km, expected_km):
    assert cd.dispersion_reach_km(rate_gbps, width_nm, d_ps_nm_km) == pytest.approx(
        expected_km, rel=REL
    )


def test_reach_is_monotone_in_rate_and_dispersion():
    # More dispersion or more rate → shorter reach (strictly decreasing).
    base = cd.dispersion_reach_km(2.5, 0.1, 5.0)
    assert cd.dispersion_reach_km(5.0, 0.1, 5.0) < base
    assert cd.dispersion_reach_km(2.5, 0.2, 5.0) < base
    assert cd.dispersion_reach_km(2.5, 0.1, 10.0) < base


def test_reach_rejects_degenerate_inputs():
    with pytest.raises(UnitError):
        cd.dispersion_reach_km(0.0, 3.0, 3.0)  # zero rate
    with pytest.raises(UnitError):
        cd.dispersion_reach_km(2.5, 0.0, 5.0)  # zero spectral width
    with pytest.raises(UnitError):
        cd.dispersion_reach_km(2.5, 0.1, 0.0)  # zero dispersion: no finite course limit
    with pytest.raises(UnitError):
        cd.dispersion_reach_km(float("nan"), 0.1, 5.0)


# --- inverse (A0-3): max bit rate ---------------------------------------------------


def test_max_bit_rate_goldens():
    assert cd.max_bit_rate_gbps(50.0, 3.0, 3.0) == pytest.approx(
        0.9777777777777777, rel=REL
    )
    assert cd.max_bit_rate_gbps(60.0, 3.0, 3.0) == pytest.approx(
        0.8148148148148148, rel=REL
    )


def test_reach_inverse_round_trip():
    # reach(L) and max-rate(L) are inverses at fixed Δλ and D
    reach = cd.dispersion_reach_km(2.5, 0.1, 5.0)
    assert cd.max_bit_rate_gbps(reach, 0.1, 5.0) == pytest.approx(2.5, rel=REL)


# --- Gaussian broadening (2.35 course factor) ---------------------------------------


def test_gaussian_broadening_formula():
    sigma = cd.gaussian_broadening_ps(150.0, 2.0)  # |D_total| × Δλ / 2.35
    assert sigma == pytest.approx(150.0 * 2.0 / 2.35, rel=REL)
    assert cd.GAUSSIAN_FWHM_TO_SIGMA == 2.35
    assert cd.COURSE_REACH_COEFFICIENT == 440.0


# --- signed accumulation BEFORE abs (SMF + DCF must cancel) --------------------------


def test_signed_accumulation_cancels():
    # P5 physics: +17 ps/(nm·km) SMF against −80 ps/(nm·km) DCF
    l_smf = 25.0 * 2.35 / (17.0 * 0.2)
    l_dcf = 17.0 * l_smf / 80.0
    total = cd.signed_dispersion_total_ps_nm([(17.0, l_smf), (-80.0, l_dcf)])
    assert total == pytest.approx(0.0, abs=1e-9)


def test_signed_accumulation_is_not_abs_summed():
    # per-segment abs summation is FORBIDDEN: a canceling pair must NOT give 2×
    total = cd.signed_dispersion_total_ps_nm([(17.0, 10.0), (-80.0, 3.0)])
    assert total == pytest.approx(170.0 - 240.0, rel=REL)
    assert total < 0.0  # abs summation would give +410.0


def test_signed_accumulation_null_propagates():
    # A0-5: a null contributor makes the total null (no partial sums)
    assert cd.signed_dispersion_total_ps_nm([(17.0, 10.0), (5.0, None)]) is None
    assert cd.signed_dispersion_total_ps_nm([(None, 10.0)]) is None


# --- wrapper: reach/inverse, null semantics, feasibility gating ----------------------


def _dispersion_scenario(**overrides):
    operating_point = {
        "spectral_width_nm": 2.0,
        "bit_rate_gbps": 0.622,
        "bit_rate_bps": 0.622e9,
    }
    operating_point.update(overrides.pop("operating_point", {}))
    edges = overrides.pop(
        "edges",
        (
            make_edge(
                length_km=50.0,
                resolved=make_resolved(
                    chromatic_dispersion_ps_nm_km=3.0, attenuation_db_per_km=0.35
                ),
            ),
        ),
    )
    return make_scenario(
        operating_point=operating_point,
        edges=edges,
        **overrides,
    )


def test_wrapper_reach_and_inverse(catalog):
    result = cd.calculate_dispersion(_dispersion_scenario(), catalog)
    assert result.Lmax_dispersion_km == pytest.approx(117.89924973204715, rel=REL)
    assert result.max_bit_rate_gbps == pytest.approx(1.4666666666666666, rel=REL)
    assert result.D_total_ps_nm == pytest.approx(150.0, rel=REL)
    assert result.sigma_chromatic_ps == pytest.approx(150.0 * 2.0 / 2.35, rel=REL)


def test_wrapper_no_budget_is_indeterminate_not_feasible(catalog):
    # No dispersion_budget → impairment value reported, feasibility NOT evaluated
    result = cd.calculate_dispersion(_dispersion_scenario(), catalog)
    assert result.status == STATUS_INDETERMINATE
    assert any("not provided" in r for r in result.status_reasons)


def test_wrapper_budget_feasible_and_infeasible(catalog):
    feasible = cd.calculate_dispersion(
        _dispersion_scenario(
            dispersion_budget={
                "max_pulse_broadening_ps": 200.0,
                "max_residual_dispersion_ps_nm": None,
            }
        ),
        catalog,
    )
    assert feasible.status == STATUS_FEASIBLE
    infeasible = cd.calculate_dispersion(
        _dispersion_scenario(
            dispersion_budget={
                "max_pulse_broadening_ps": 50.0,
                "max_residual_dispersion_ps_nm": None,
            }
        ),
        catalog,
    )
    assert infeasible.status == STATUS_INFEASIBLE
    assert any("constraint_violated" in r for r in infeasible.status_reasons)


def test_wrapper_null_width_gives_null_sigma_and_reach(catalog):
    scenario = _dispersion_scenario(
        operating_point={"spectral_width_nm": None, "bit_rate_gbps": 0.622}
    )
    result = cd.calculate_dispersion(scenario, catalog)
    assert result.sigma_chromatic_ps is None
    assert result.Lmax_dispersion_km is None
    assert result.D_total_ps_nm == pytest.approx(
        150.0, rel=REL
    )  # length-free form still computes
    assert result.status == STATUS_INDETERMINATE


def test_wrapper_null_length_d_total_null_but_per_km_forms_compute(catalog):
    # A0-5: null edge length → D_total null; the single-D reach form still computes
    scenario = _dispersion_scenario(
        edges=(
            make_edge(
                length_km=None,
                resolved=make_resolved(chromatic_dispersion_ps_nm_km=3.0),
            ),
        )
    )
    result = cd.calculate_dispersion(scenario, catalog)
    assert result.D_total_ps_nm is None
    assert result.Lmax_dispersion_km == pytest.approx(117.89924973204715, rel=REL)
    assert any("A0-5" in r for r in result.status_reasons)


def test_wrapper_non_uniform_d_reach_null_with_reason(catalog):
    scenario = make_scenario(
        operating_point={"spectral_width_nm": 2.0, "bit_rate_gbps": 0.622},
        edges=(
            make_edge(
                "span-1",
                "TX",
                "J",
                length_km=25.0,
                resolved=make_resolved(chromatic_dispersion_ps_nm_km=3.0),
            ),
            make_edge(
                "span-2",
                "J",
                "RX",
                length_km=25.0,
                resolved=make_resolved(chromatic_dispersion_ps_nm_km=17.0),
            ),
        ),
        nodes=(
            {"id": "TX", "kind": "terminal"},
            {"id": "J", "kind": "junction"},
            {"id": "RX", "kind": "terminal"},
        ),
    )
    result = cd.calculate_dispersion(scenario, catalog)
    assert result.Lmax_dispersion_km is None
    assert result.D_total_ps_nm == pytest.approx(25.0 * 3.0 + 25.0 * 17.0, rel=REL)
    assert any("non-uniform" in r or "do not share" in r for r in result.status_reasons)
