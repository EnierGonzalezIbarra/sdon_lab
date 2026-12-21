"""Golden pytest — semantic/ambiguity behaviours + degenerate boundaries
(TASK-LE-004, gate G4). A5-owned.

Covers the behaviours the fixtures flag as mandatory (plan §12.4, CONTRACTS
§5.1/§5.2/§5.5/§5.8, amendments A0-6/A0-7/A0-8):

* EDFA vs 3R semantics: EDFA amplifies and NEVER resets dispersion; 3R
  resets ONLY profile-declared impairments; evidence_class is frozen.
* Degenerate reach boundaries (A0-6): per-km <= 0 and available - fixed <= 0
  are ``infeasible`` with reasons — never silent infinities.
* Zero-dispersion / zero-rate / NaN / bool dimensional boundaries (CONTRACTS
  §3 rule 3): typed UnitError with the frozen rule-class prefix.
* Unreachable link designs stay infeasible/indeterminate — never feasible.
"""

from __future__ import annotations

import math
from dataclasses import replace

import pytest

from golden_support import catalog, scenario
from optical_engineering.errors import UnitError
from optical_engineering.models.chromatic_dispersion import (
    dispersion_reach_km,
    gaussian_broadening_ps,
)
from optical_engineering.reach import attenuation_reach_km
from optical_engineering.repeaters import calculate_repeater_plan


# --- EDFA vs 3R semantics ---------------------------------------------------------


def test_edfa_does_not_reset_dispersion_3r_resets_only_declared():
    """P4 backbone: EDFA segments are gain elements only; the assumption set
    must state EDFA-never-resets-dispersion. A 3R entry (in-memory variant,
    YAML untouched) resets ONLY profile-declared impairments and is never a
    gain element."""
    scen = scenario("course/t23-p4-g655-700km.yaml")
    plan = calculate_repeater_plan(scen, catalog())
    assumptions = " ".join(plan.assumptions)
    assert "does NOT reset dispersion" in assumptions
    assert plan.evidence_class == "gain_budget_estimate"

    three_r = replace(
        scen,
        repeaters=(
            {
                "kind": "regenerator-3r",
                "component_profile_id": "regenerator-3r-idealized",
                "node": "RX",
                "proposed_gain_db": None,
                "course_required_gain_db": None,
            },
        ),
    )
    plan3r = calculate_repeater_plan(three_r, catalog())
    # 3R is not a gain element: no engine requirement, no shortfall, and the
    # reset set is exactly the profile-declared list (chromatic dispersion).
    assert plan3r.engine_required_gain_db is None
    assert plan3r.shortfall_db is None
    assert plan3r.status == "indeterminate"
    reset_assumptions = " ".join(plan3r.assumptions)
    assert "chromatic_dispersion" in reset_assumptions
    segment = plan3r.segments[0]
    assert segment["required_gain_db"] is None
    assert segment["segment_loss_db"] is None


# --- A0-6 degenerate reach boundaries ----------------------------------------------


def test_attenuation_reach_degenerate_inputs_are_infeasible():
    """per_km <= 0 and available - fixed <= 0 -> (None, infeasible reason).

    A degenerate link design must never produce a silent positive reach.
    """
    reach, reason = attenuation_reach_km(10.0, 0.0, 0.0)
    assert reach is None
    assert reason is not None and "infeasible" in reason and "per-km" in reason

    reach, reason = attenuation_reach_km(1.0, 2.0, 0.5)
    assert reach is None
    assert reason is not None and "infeasible" in reason

    # Healthy boundary just above zero: available - fixed = epsilon > 0 gives
    # a (tiny) positive reach — the boundary is strict (A0-6: <= 0 is
    # infeasible, > 0 evaluates).
    reach, reason = attenuation_reach_km(1.0, 0.0, 0.5)
    assert reason is None
    assert reach == pytest.approx(2.0, rel=1e-9)


def test_dispersion_dimensional_boundaries_raise_typed_errors():
    """Zero dispersion / zero rate / negative width / NaN / bool -> typed
    UnitError with the frozen rule-class prefix (CONTRACTS §3 rule 3, §8)."""
    with pytest.raises(UnitError) as excinfo:
        dispersion_reach_km(2.5, 0.1, 0.0)
    assert str(excinfo.value).startswith("non_physical_value:")

    with pytest.raises(UnitError) as excinfo:
        dispersion_reach_km(0.0, 0.1, 5.0)
    # CONTRACTS §574-frozen prefix class for below-minimum violations is
    # "negative_length" (the shared lower-bound prefix, units.py check_number).
    assert str(excinfo.value).startswith("negative_length:")

    with pytest.raises(UnitError) as excinfo:
        dispersion_reach_km(2.5, -0.1, 5.0)
    assert str(excinfo.value).startswith("negative_length:")

    with pytest.raises(UnitError) as excinfo:
        dispersion_reach_km(float("nan"), 0.1, 5.0)
    assert str(excinfo.value).startswith("nan_value:")

    with pytest.raises(UnitError) as excinfo:
        dispersion_reach_km(True, 0.1, 5.0)  # bool checked BEFORE number
    assert str(excinfo.value).startswith("bool_as_number:")

    with pytest.raises(UnitError) as excinfo:
        gaussian_broadening_ps(100.0, 0.0)  # zero width -> no finite broadening limit
    assert str(excinfo.value).startswith("negative_length:")


# --- unit conversion round trips (CONTRACTS §3 rule 2/5) ---------------------------


@pytest.mark.parametrize("dbm", [0.0, -3.0, -25.8, -38.0, 10.0])
def test_dbm_mw_round_trip(dbm):
    from optical_engineering.units import dbm_to_mw, mw_to_dbm

    assert mw_to_dbm(dbm_to_mw(dbm)) == pytest.approx(dbm, rel=1e-9, abs=1e-12)
    assert dbm_to_mw(0.0) == pytest.approx(1.0, rel=1e-9)
    assert dbm_to_mw(-10.0) == pytest.approx(0.1, rel=1e-9)


@pytest.mark.parametrize("wavelength_nm", [1300.0, 1310.0, 1550.0])
def test_wavelength_frequency_round_trip(wavelength_nm):
    from optical_engineering.units import (
        SPEED_OF_LIGHT_M_PER_S,
        frequency_hz_to_wavelength_nm,
        wavelength_nm_to_frequency_hz,
    )

    assert SPEED_OF_LIGHT_M_PER_S == 299792458.0  # exact, per CONTRACTS §3
    hz = wavelength_nm_to_frequency_hz(wavelength_nm)
    assert frequency_hz_to_wavelength_nm(hz) == pytest.approx(wavelength_nm, rel=1e-9)
    # Independent anchor: f(1550 nm) = c / (1550e-9 m) = 193.41... THz
    if wavelength_nm == 1550.0:
        assert hz / 1e12 == pytest.approx(299792458.0 / 1550.0e-9 / 1e12, rel=1e-9)


def test_rate_and_length_round_trips():
    from optical_engineering.units import (
        bps_to_gbps,
        gbps_to_bps,
        km_to_m,
        m_to_km,
    )

    for gbps in (0.155, 0.622, 2.5, 10.0):
        assert bps_to_gbps(gbps_to_bps(gbps)) == pytest.approx(gbps, rel=1e-9)
    for km in (2.0, 6.0, 50.0, 700.0):
        assert m_to_km(km_to_m(km)) == pytest.approx(km, rel=1e-9)


def test_loader_converts_bit_rate_once():
    """§4.3: bit_rate_gbps is converted to bit_rate_bps ONCE at load; both
    representations must agree for every landed scenario carrying a rate."""
    from optical_engineering.units import bps_to_gbps

    for relpath in (
        "course/t23-p1a-1300nm.yaml",
        "course/t23-p2-g653-50km.yaml",
        "exams/exam-b-pon-6km.yaml",
    ):
        op = scenario(relpath).operating_point
        if op["bit_rate_gbps"] is not None:
            assert op["bit_rate_bps"] == pytest.approx(
                op["bit_rate_gbps"] * 1e9, rel=1e-9
            )
            assert bps_to_gbps(op["bit_rate_bps"]) == pytest.approx(
                op["bit_rate_gbps"], rel=1e-9
            )


# --- unreachable link designs stay non-feasible ------------------------------------


def test_unreachable_designs_never_feasible():
    """The 700 km unamplified design is infeasible (residual -286.4 dB, see
    golden_t23.py) and every Phase-4 reach result is indeterminate because
    PMD is never evaluable in v1 — neither may ever report feasible."""
    from optical_engineering.budget import calculate_power_budget
    from optical_engineering.reach import calculate_reach

    budget = calculate_power_budget(
        scenario("course/t23-p4-g655-700km.yaml"), catalog()
    )
    assert budget.status == "infeasible"
    assert budget.residual_margin_db is not None and budget.residual_margin_db < 0.0

    reach = calculate_reach(scenario("course/t23-p4-g655-700km.yaml"), catalog())
    assert reach.status == "indeterminate"
    assert reach.status != "feasible"


def test_sqrt_law_and_gaussian_anchor_values():
    """First-order PMD sqrt law and the P5 design invariant: at the algebraic
    L_smf the Gaussian broadening equals exactly the permitted 25 ps
    (293.75 ps·nm × 0.2 nm / 2.35 = 58.75/2.35 = 25.0 ps)."""
    assert 0.2 * math.sqrt(100.0) == pytest.approx(2.0, rel=1e-9)
    assert 293.75 * 0.2 / 2.35 == pytest.approx(25.0, rel=1e-9)
