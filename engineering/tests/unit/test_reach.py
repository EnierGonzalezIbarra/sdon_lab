"""Unit tests: reach analysis — A0-6 attenuation-reach goldens, distinct
constraints, limiting-impairment analysis, degenerate/infeasible cases
(CONTRACTS §5.6, amendment A0-6).

Attenuation, chromatic dispersion and PMD stay DISTINCT constraints; the
operative reach is the minimum over constraints with a valid threshold/model.
"""

from __future__ import annotations

import math

import pytest

from optical_engineering.errors import UnitError
from optical_engineering.reach import (
    attenuation_reach_km,
    calculate_reach,
    pmd_reach_km_rss,
    pmd_reach_km_uniform,
)
from optical_engineering.results import (
    EVALUATED,
    NOT_EVALUATED,
    STATUS_FEASIBLE,
    STATUS_INDETERMINATE,
    STATUS_INFEASIBLE,
)

from scenario_builders import make_edge, make_resolved, make_scenario

REL = 1e-9


# --- pure core: A0-6 exact form ------------------------------------------------------


def test_attenuation_reach_goldens():
    # T2.3 P4: available 30, fixed 1.4, per_km 0.45 → 63.555... (plan ≈63.5)
    reach, violation = attenuation_reach_km(30.0, 1.4, 0.45)
    assert violation is None
    assert reach == pytest.approx(63.55555555555556, rel=REL)
    # Exam B 10G G.652B: available 17, fixed 1.4, per_km 0.47 → 33.19...
    reach, violation = attenuation_reach_km(17.0, 1.4, 0.47)
    assert violation is None
    assert reach == pytest.approx(33.19148936170213, rel=REL)
    # Exam B 10G G.655: per_km 0.37 → 42.16...
    reach, violation = attenuation_reach_km(17.0, 1.4, 0.37)
    assert violation is None
    assert reach == pytest.approx(42.16216216216216, rel=REL)


def test_attenuation_reach_degenerate_infeasible():
    # per_km ≤ 0 → infeasible with reason (A0-6)
    reach, violation = attenuation_reach_km(30.0, 1.4, 0.0)
    assert reach is None and violation is not None and "infeasible" in violation
    reach, violation = attenuation_reach_km(30.0, 1.4, -0.45)
    assert reach is None and violation is not None
    # available − fixed ≤ 0 → infeasible with reason (A0-6)
    reach, violation = attenuation_reach_km(1.4, 1.4, 0.45)
    assert reach is None and violation is not None and "infeasible" in violation
    reach, violation = attenuation_reach_km(1.0, 1.4, 0.45)
    assert reach is None and violation is not None


def test_attenuation_reach_rejects_invalid_units():
    with pytest.raises(UnitError):
        attenuation_reach_km(float("nan"), 1.4, 0.45)
    with pytest.raises(UnitError):
        attenuation_reach_km(30.0, -1.0, 0.45)  # negative fixed loss


def test_pmd_reach_pure_cores():
    # uniform: L = (threshold/coeff)²
    assert pmd_reach_km_uniform(0.2, 1.0) == pytest.approx(25.0, rel=REL)
    assert pmd_reach_km_uniform(0.1, 0.6493239727760108) == pytest.approx(
        42.16216216216216, rel=REL
    )
    # RSS declared approximation: reach = threshold² × L_total / Σ(c²L)
    # with threshold = sqrt(Σ c²L) = sqrt(0.6), the route delay equals the
    # threshold → scaling factor 1 → reach = L_total = 30 km
    reach = pmd_reach_km_rss([0.2, 0.1], [10.0, 20.0], math.sqrt(0.6))
    assert reach == pytest.approx(30.0, rel=REL)
    # a tighter threshold scales the reach by (thr/delay)²
    reach = pmd_reach_km_rss([0.2, 0.1], [10.0, 20.0], 0.4898979485566356)
    assert reach == pytest.approx(12.0, rel=REL)
    with pytest.raises(UnitError):
        pmd_reach_km_uniform(0.0, 1.0)  # zero coefficient: no finite limit
    with pytest.raises(UnitError):
        pmd_reach_km_rss([0.2, 0.1], [10.0], 1.0)  # mismatched sequences


# --- wrapper: P4-shaped scenario -------------------------------------------------------


def _p4_shape_scenario():
    """T2.3 P4 inputs: 700 km G.655, course reel-rate splices, full reserves."""
    return make_scenario(
        scenario_id="unit-p4-shape",
        operating_point={
            "transmitter_power_dbm": 0.0,
            "receiver_sensitivity_dbm": -35.0,
            "wavelength_nm": 1550.0,
            "spectral_width_nm": 0.1,
            "bit_rate_gbps": 2.5,
            "bit_rate_bps": 2.5e9,
        },
        edges=(
            make_edge(
                length_km=700.0,
                resolved=make_resolved(
                    attenuation_db_per_km=0.35, chromatic_dispersion_ps_nm_km=5.0
                ),
            ),
        ),
        connectors={
            "count": 2,
            "loss_db_each": 0.7,
            "component_profile_id": None,
            "assumed": False,
        },
        splices={
            "policy": "course_reel_rate",
            "count": 0,
            "loss_db_each": 0.1,
            "reel_length_km": 2.0,
        },
        reserves={
            "fiber_aging_db_per_km": 0.05,
            "equipment_aging_db": 3.0,
            "isi_penalty_db": 1.0,
            "safety_margin_db": 1.0,
        },
    )


def test_p4_reach_attenuation_limiting(catalog):
    result = calculate_reach(_p4_shape_scenario(), catalog)
    detail = result.attenuation_detail
    assert detail is not None
    assert detail["available_db"] == pytest.approx(30.0, rel=REL)  # (0−(−35))−3−1−1
    assert detail["fixed_db"] == pytest.approx(1.4, rel=REL)  # 2 × 0.7
    assert detail["per_km_db"] == pytest.approx(0.45, rel=REL)  # 0.35+0.05+0.05
    constraints = {c.name: c for c in result.constraints}
    assert constraints["attenuation"].status == EVALUATED
    assert constraints["attenuation"].value_km == pytest.approx(
        63.55555555555556, rel=REL
    )
    assert constraints["chromatic_dispersion"].status == EVALUATED
    assert constraints["chromatic_dispersion"].value_km == pytest.approx(352.0, rel=REL)
    assert constraints["pmd"].status == NOT_EVALUATED  # no threshold in the exam
    # operative reach = min over evaluated constraints
    assert result.max_unregenerated_reach_km == pytest.approx(
        63.55555555555556, rel=REL
    )
    assert result.limiting_impairment == "attenuation"  # 63.56 < 352
    # PMD unevaluated → feasible NEVER returned (§5.1)
    assert result.status == STATUS_INDETERMINATE


def test_pmd_constraint_with_coefficient_and_threshold(catalog):
    scenario = make_scenario(
        operating_point={
            "transmitter_power_dbm": 0.0,
            "receiver_sensitivity_dbm": -35.0,
            "spectral_width_nm": 0.1,
            "bit_rate_gbps": 2.5,
        },
        edges=(
            make_edge(
                length_km=100.0,
                resolved=make_resolved(
                    attenuation_db_per_km=0.35,
                    chromatic_dispersion_ps_nm_km=5.0,
                    pmd_coefficient_ps_sqrt_km=0.2,
                ),
            ),
        ),
        connectors={
            "count": 2,
            "loss_db_each": 0.7,
            "component_profile_id": None,
            "assumed": False,
        },
        splices={
            "policy": "explicit_count",
            "count": 0,
            "loss_db_each": 0.0,
            "reel_length_km": None,
        },
        pmd={"combination_rule": "uniform", "allowable_delay_ps": 2.0},
    )
    result = calculate_reach(scenario, catalog)
    constraints = {c.name: c for c in result.constraints}
    assert constraints["pmd"].status == EVALUATED
    assert constraints["pmd"].value_km == pytest.approx(100.0, rel=REL)  # (2.0/0.2)²
    # all three constraints evaluated, none infeasible → feasible
    assert result.status == STATUS_FEASIBLE
    # min(atten 96.0, dispersion 352, pmd 100) = attenuation (96.0 km)
    assert result.limiting_impairment == "attenuation"


def test_discrete_reel_policy_makes_attenuation_not_evaluated(catalog):
    scenario = _p4_shape_scenario()
    splices = dict(scenario.splices)
    splices["policy"] = "discrete_reel_count"
    scenario = make_scenario(**{**scenario.__dict__, "splices": splices})
    result = calculate_reach(scenario, catalog)
    constraints = {c.name: c for c in result.constraints}
    assert constraints["attenuation"].status == NOT_EVALUATED
    assert "piecewise" in (constraints["attenuation"].missing_input or "")
    # dispersion still evaluated → reach is dispersion-limited
    assert result.max_unregenerated_reach_km == pytest.approx(352.0, rel=REL)
    assert result.limiting_impairment == "chromatic_dispersion"


def test_null_power_is_not_evaluated_never_zero(catalog):
    scenario = _p4_shape_scenario()
    op = dict(scenario.operating_point)
    op["transmitter_power_dbm"] = None
    scenario = make_scenario(**{**scenario.__dict__, "operating_point": op})
    result = calculate_reach(scenario, catalog)
    constraints = {c.name: c for c in result.constraints}
    assert constraints["attenuation"].status == NOT_EVALUATED
    assert constraints["attenuation"].value_km is None
    assert result.attenuation_detail is None  # null power → no detail, never invented


def test_ambiguous_fec_makes_attenuation_not_evaluated(catalog):
    scenario = _p4_shape_scenario()
    scenario = make_scenario(
        **{
            **scenario.__dict__,
            "fec": {"value_db": 2.0, "treatment": "ambiguous"},
        }
    )
    result = calculate_reach(scenario, catalog)
    constraints = {c.name: c for c in result.constraints}
    assert constraints["attenuation"].status == NOT_EVALUATED
    assert "fec" in (constraints["attenuation"].missing_input or "").lower()
    # the engine never picks an interpretation to feed a reach number
    assert result.attenuation_detail is None


def test_defined_fec_gain_feeds_attenuation_reach(catalog):
    scenario = _p4_shape_scenario()
    base = calculate_reach(scenario, catalog)
    with_gain = make_scenario(
        **{
            **scenario.__dict__,
            "fec": {"value_db": 2.0, "treatment": "coding_gain"},
        }
    )
    result = calculate_reach(with_gain, catalog)
    detail = result.attenuation_detail
    assert detail["available_db"] == pytest.approx(32.0, rel=REL)  # 30 + 2 gain
    assert detail["fixed_db"] == pytest.approx(1.4, rel=REL)
    # (32 − 1.4)/0.45 = 68.0 km — longer than the no-FEC reach
    constraints = {c.name: c for c in result.constraints}
    assert constraints["attenuation"].value_km == pytest.approx(68.0, rel=REL)
    assert result.max_unregenerated_reach_km == pytest.approx(68.0, rel=REL)
    assert base.max_unregenerated_reach_km == pytest.approx(63.55555555555556, rel=REL)


def test_infeasible_attenuation_status(catalog):
    # available − fixed ≤ 0 → infeasible constraint → infeasible result
    scenario = _p4_shape_scenario()
    reserves = dict(scenario.reserves)
    reserves["equipment_aging_db"] = 40.0  # swamps the 35 dB budget
    scenario = make_scenario(**{**scenario.__dict__, "reserves": reserves})
    result = calculate_reach(scenario, catalog)
    constraints = {c.name: c for c in result.constraints}
    assert constraints["attenuation"].status == "infeasible"
    assert result.status == STATUS_INFEASIBLE
    assert any("infeasible" in r for r in result.status_reasons)


def test_zero_evaluated_constraints_is_indeterminate(catalog):
    # no power, no dispersion resolution, no PMD threshold → nothing evaluated
    scenario = make_scenario(
        operating_point={
            "transmitter_power_dbm": None,
            "receiver_sensitivity_dbm": None,
        },
        edges=(make_edge(length_km=None, resolved=None),),
    )
    result = calculate_reach(scenario, catalog)
    assert all(c.status == NOT_EVALUATED for c in result.constraints)
    assert result.max_unregenerated_reach_km is None
    assert result.limiting_impairment is None
    assert result.status == STATUS_INDETERMINATE


def test_reach_is_min_of_evaluated_constraints(catalog):
    # construct dispersion-limiting case: small dispersion reach, large atten reach
    scenario = make_scenario(
        operating_point={
            "transmitter_power_dbm": 0.0,
            "receiver_sensitivity_dbm": -40.0,
            "spectral_width_nm": 3.0,
            "bit_rate_gbps": 0.155,
        },
        edges=(
            make_edge(
                length_km=10.0,
                resolved=make_resolved(
                    attenuation_db_per_km=0.2, chromatic_dispersion_ps_nm_km=20.0
                ),
            ),
        ),
        connectors={
            "count": 0,
            "loss_db_each": 0.0,
            "component_profile_id": None,
            "assumed": False,
        },
        splices={
            "policy": "explicit_count",
            "count": 0,
            "loss_db_each": 0.0,
            "reel_length_km": None,
        },
    )
    result = calculate_reach(scenario, catalog)
    constraints = {c.name: c for c in result.constraints}
    # attenuation: available 40, fixed 0, per_km 0.2 → 200 km
    assert constraints["attenuation"].value_km == pytest.approx(200.0, rel=REL)
    # dispersion: 440/(0.155×3×20) = 47.31... km → limiting
    assert constraints["chromatic_dispersion"].value_km == pytest.approx(
        47.311827956989255, rel=REL
    )
    assert result.limiting_impairment == "chromatic_dispersion"
    assert result.max_unregenerated_reach_km == pytest.approx(
        47.311827956989255, rel=REL
    )
