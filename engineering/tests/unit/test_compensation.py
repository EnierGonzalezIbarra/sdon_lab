"""Unit tests: SMF + DCF signed compensation (CONTRACTS §5.7, amendment A0-8).

P5 goldens: bit period 100 ps, permitted 25 ps, L_smf = 25×2.35/(17×0.2) =
17.279411764705884 km, L_dcf = 17×17.2794.../80 = 3.671875 km, signed residual
≈ 0. Solver strictness: missing inputs raise CalculationError — never silent
zeros. The algebraic-vs-rounded (17.3 vs 20 km) distinction stays a report
concern (A3); the solver reports the algebraic value only.
"""

from __future__ import annotations

import pytest

from optical_engineering.compensation import (
    solve_dcf_length_for_residual_target,
    solve_dcf_length_for_zero_residual,
    solve_smf_length_from_budget,
)
from optical_engineering.errors import CalculationError, UnitError
from optical_engineering.results import STATUS_FEASIBLE, STATUS_INDETERMINATE

from scenario_builders import make_edge, make_resolved, make_scenario

REL = 1e-9


def _p5_scenario(mode="solve_smf_then_dcf_zero_residual", **overrides):
    """T2.3 P5 inputs: SMF +17, DCF −80, 10 Gbps, Δλ 0.2 nm, budget 25 ps.

    Edge lengths are null (amendment A0-5) — the solver SUPPLIES them.
    """
    operating_point = {
        "wavelength_nm": 1550.0,
        "spectral_width_nm": 0.2,
        "bit_rate_gbps": 10.0,
        "bit_rate_bps": 10e9,
    }
    operating_point.update(overrides.pop("operating_point", {}))
    edges = overrides.pop(
        "edges",
        (
            make_edge(
                "span-smf", "TX", "J", length_km=None,
                resolved=make_resolved(chromatic_dispersion_ps_nm_km=17.0),
            ),
            make_edge(
                "span-dcf", "J", "RX", length_km=None,
                resolved=make_resolved(chromatic_dispersion_ps_nm_km=-80.0),
            ),
        ),
    )
    dispersion_budget = overrides.pop(
        "dispersion_budget",
        {
            "max_pulse_broadening_ps": 25.0,
            "max_residual_dispersion_ps_nm": None,
        },
    )
    return make_scenario(
        scenario_id="unit-p5",
        operating_point=operating_point,
        edges=edges,
        nodes=(
            {"id": "TX", "kind": "terminal"},
            {"id": "J", "kind": "junction"},
            {"id": "RX", "kind": "terminal"},
        ),
        dispersion_budget=dispersion_budget,
        compensation={"mode": mode},
        **overrides,
    )


# --- pure solver cores ------------------------------------------------------------------


def test_solve_smf_length_from_budget():
    assert solve_smf_length_from_budget(25.0, 17.0, 0.2) == pytest.approx(
        17.279411764705884, rel=REL
    )
    with pytest.raises(CalculationError):
        solve_smf_length_from_budget(25.0, 0.0, 0.2)  # zero D: no finite limit


def test_solve_dcf_length_for_zero_residual():
    # slide value: L_smf = 20 km → L_dcf = 17×20/80 = 4.25 km
    assert solve_dcf_length_for_zero_residual(17.0, 20.0, -80.0) == pytest.approx(
        4.25, rel=REL
    )
    with pytest.raises(CalculationError):
        solve_dcf_length_for_zero_residual(17.0, 20.0, 0.0)  # zero DCF D


def test_solve_dcf_length_for_residual_target():
    # R = 5 ps/nm on P5-like inputs with L_smf = 20: L_dcf = (5 − 340)/(−80) = 4.1875
    assert solve_dcf_length_for_residual_target(
        17.0, 20.0, -80.0, 5.0
    ) == pytest.approx(4.1875, rel=REL)


# --- wrapper: P5 mode --------------------------------------------------------------------


def test_p5_zero_residual_goldens(catalog):
    from optical_engineering.compensation import calculate_compensation

    result = calculate_compensation(_p5_scenario(), catalog)
    assert result.mode == "solve_smf_then_dcf_zero_residual"
    assert result.bit_period_ps == pytest.approx(100.0, rel=REL)  # 1000/10 Gbps
    assert result.permitted_broadening_ps == pytest.approx(25.0, rel=REL)
    assert result.L_smf_km == pytest.approx(17.279411764705884, rel=REL)
    assert result.L_dcf_km == pytest.approx(3.671875, rel=REL)
    # signed accumulation cancels BEFORE abs (per-segment abs summation forbidden)
    assert result.residual_dispersion_ps_nm == pytest.approx(0.0, abs=1e-9)
    assert result.residual_broadening_ps == pytest.approx(0.0, abs=1e-9)
    assert result.status == STATUS_FEASIBLE


def test_p5_residual_is_signed_not_abs(catalog):
    from optical_engineering.compensation import calculate_compensation

    # residual_target mode: target 5 ps/nm → residual is the signed target
    scenario = _p5_scenario(
        mode="residual_target",
        edges=(
            make_edge(
                "span-smf",
                "TX",
                "J",
                length_km=20.0,
                resolved=make_resolved(chromatic_dispersion_ps_nm_km=17.0),
            ),
            make_edge(
                "span-dcf",
                "J",
                "RX",
                length_km=None,
                resolved=make_resolved(chromatic_dispersion_ps_nm_km=-80.0),
            ),
        ),
        dispersion_budget={
            "max_pulse_broadening_ps": 25.0,
            "max_residual_dispersion_ps_nm": 5.0,
        },
    )
    result = calculate_compensation(scenario, catalog)
    assert result.L_smf_km == pytest.approx(20.0, rel=REL)
    assert result.L_dcf_km == pytest.approx(4.1875, rel=REL)
    assert result.residual_dispersion_ps_nm == pytest.approx(5.0, rel=REL)
    assert result.residual_broadening_ps == pytest.approx(5.0 * 0.2 / 2.35, rel=REL)


def test_solve_dcf_length_mode_uses_edge_length(catalog):
    from optical_engineering.compensation import calculate_compensation

    scenario = _p5_scenario(
        mode="solve_dcf_length",
        edges=(
            make_edge(
                "span-smf",
                "TX",
                "J",
                length_km=20.0,
                resolved=make_resolved(chromatic_dispersion_ps_nm_km=17.0),
            ),
            make_edge(
                "span-dcf",
                "J",
                "RX",
                length_km=None,
                resolved=make_resolved(chromatic_dispersion_ps_nm_km=-80.0),
            ),
        ),
    )
    result = calculate_compensation(scenario, catalog)
    assert result.L_dcf_km == pytest.approx(4.25, rel=REL)  # 17×20/80, slide value
    assert result.residual_dispersion_ps_nm == pytest.approx(0.0, abs=1e-9)


# --- solver strictness: typed errors, never silent zeros ---------------------------------


def test_missing_compensation_block_raises(catalog):
    from optical_engineering.compensation import calculate_compensation

    with pytest.raises(CalculationError) as excinfo:
        calculate_compensation(make_scenario(compensation=None), catalog)
    assert "missing_required_input" in str(excinfo.value)


def test_missing_dispersion_raises(catalog):
    from optical_engineering.compensation import calculate_compensation

    scenario = _p5_scenario(
        edges=(
            make_edge(
                "span-smf",
                "TX",
                "J",
                length_km=None,
                resolved=make_resolved(chromatic_dispersion_ps_nm_km=None),
            ),
            make_edge(
                "span-dcf",
                "J",
                "RX",
                length_km=None,
                resolved=make_resolved(chromatic_dispersion_ps_nm_km=-80.0),
            ),
        ),
    )
    with pytest.raises(CalculationError) as excinfo:
        calculate_compensation(scenario, catalog)
    assert "missing_required_input" in str(excinfo.value)


def test_missing_spectral_width_raises(catalog):
    from optical_engineering.compensation import calculate_compensation

    scenario = _p5_scenario(operating_point={"spectral_width_nm": None})
    with pytest.raises(CalculationError) as excinfo:
        calculate_compensation(scenario, catalog)
    assert "missing_required_input" in str(excinfo.value)


def test_missing_pulse_budget_raises_for_budget_modes(catalog):
    from optical_engineering.compensation import calculate_compensation

    scenario = _p5_scenario(
        dispersion_budget={
            "max_pulse_broadening_ps": None,
            "max_residual_dispersion_ps_nm": None,
        }
    )
    with pytest.raises(CalculationError) as excinfo:
        calculate_compensation(scenario, catalog)
    assert "missing_required_input" in str(excinfo.value)


def test_missing_smf_length_raises_for_length_modes(catalog):
    from optical_engineering.compensation import calculate_compensation

    # solve_dcf_length needs the SMF edge length; null length → typed error
    scenario = _p5_scenario(
        mode="solve_dcf_length",
        edges=(
            make_edge(
                "span-smf",
                "TX",
                "J",
                length_km=None,
                resolved=make_resolved(chromatic_dispersion_ps_nm_km=17.0),
            ),
            make_edge(
                "span-dcf",
                "J",
                "RX",
                length_km=None,
                resolved=make_resolved(chromatic_dispersion_ps_nm_km=-80.0),
            ),
        ),
    )
    with pytest.raises(CalculationError) as excinfo:
        calculate_compensation(scenario, catalog)
    assert "missing_required_input" in str(excinfo.value)


def test_zero_spectral_width_raises_unit_error():
    # regression: width 0.0 must raise a typed UnitError, never ZeroDivisionError
    with pytest.raises(UnitError):
        solve_smf_length_from_budget(25.0, 17.0, 0.0)


def test_wrapper_zero_width_and_zero_rate_raise_unit_error(catalog):
    from optical_engineering.compensation import calculate_compensation

    with pytest.raises(UnitError):
        calculate_compensation(
            _p5_scenario(operating_point={"spectral_width_nm": 0.0}), catalog
        )
    with pytest.raises(UnitError):
        calculate_compensation(
            _p5_scenario(operating_point={"bit_rate_gbps": 0.0}), catalog
        )


def test_same_sign_dispersion_is_invalid_solver_input(catalog):
    from optical_engineering.compensation import calculate_compensation

    # zero-residual modes require D_smf > 0 and D_dcf < 0
    scenario = _p5_scenario(
        edges=(
            make_edge(
                "span-smf",
                "TX",
                "J",
                length_km=None,
                resolved=make_resolved(chromatic_dispersion_ps_nm_km=17.0),
            ),
            make_edge(
                "span-dcf",
                "J",
                "RX",
                length_km=None,
                resolved=make_resolved(chromatic_dispersion_ps_nm_km=80.0),
            ),
        ),
    )
    with pytest.raises(CalculationError) as excinfo:
        calculate_compensation(scenario, catalog)
    assert "invalid_solver_input" in str(excinfo.value)


def test_wrong_edge_count_is_invalid_solver_input(catalog):
    from optical_engineering.compensation import calculate_compensation

    scenario = _p5_scenario(
        edges=(
            make_edge(
                length_km=None,
                resolved=make_resolved(chromatic_dispersion_ps_nm_km=17.0),
            ),
        )
    )
    with pytest.raises(CalculationError) as excinfo:
        calculate_compensation(scenario, catalog)
    assert "invalid_solver_input" in str(excinfo.value)
