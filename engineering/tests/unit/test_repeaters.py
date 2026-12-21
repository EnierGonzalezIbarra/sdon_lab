"""Unit tests: repeater planning — A0-7 dual reporting, gain-range checks,
3R reset semantics, evidence class (CONTRACTS §5.8, amendment A0-7).

T2.3 P4 golden: proposed Σ = 135 dB (2×30 + 3×25) vs course-declared
135.9 dB → shortfall 0.9, status infeasible. The 135.9 is a FLAGGED course
claim (ruling R-LE004-1): the engine reports its own requirement, the declared
one, the shortfall vs the claim and the divergence — never silently adopts the
slide arithmetic, never marks the proposed set sufficient.
"""

from __future__ import annotations

import pytest

from optical_engineering.errors import CalculationError
from optical_engineering.repeaters import (
    EVIDENCE_CLASS_GAIN_BUDGET,
    calculate_repeater_plan,
    segment_gain_checks,
)
from optical_engineering.results import (
    STATUS_FEASIBLE,
    STATUS_INDETERMINATE,
    STATUS_INFEASIBLE,
)

from scenario_builders import make_edge, make_resolved, make_scenario

REL = 1e-9


def _p4_shape_repeaters():
    """P4: single 700 km edge, one EDFA repeater entry WITHOUT a node (the
    entry carries the whole proposed set), course-declared 135.9 dB."""
    return make_scenario(
        scenario_id="unit-p4-repeaters",
        operating_point={
            "transmitter_power_dbm": 0.0,
            "receiver_sensitivity_dbm": -35.0,
            "spectral_width_nm": 0.1,
            "bit_rate_gbps": 2.5,
        },
        edges=(
            make_edge(
                length_km=700.0,
                resolved=make_resolved(attenuation_db_per_km=0.35),
            ),
        ),
        repeaters=(
            {
                "kind": "edfa",
                "node": None,
                "component_profile_id": "edfa-course-example",
                "proposed_gain_db": (30.0, 30.0, 25.0, 25.0, 25.0),
                "course_required_gain_db": 135.9,
                "course_required_gain_provenance": "slide arithmetic per plan §8",
            },
        ),
    )


# --- A0-7 dual reporting: the P4 golden ------------------------------------------------


def test_p4_dual_reporting_golden(catalog):
    result = calculate_repeater_plan(_p4_shape_repeaters(), catalog)
    assert result.proposed_gain_db_sum == pytest.approx(135.0, rel=REL)  # 2×30+3×25
    assert result.course_required_gain_db == pytest.approx(135.9, rel=REL)
    # engine cannot segment an unanchored repeater → engine requirement null,
    # shortfall evaluates against the course-declared claim
    assert result.engine_required_gain_db is None
    assert result.shortfall_db == pytest.approx(0.9, rel=1e-8)
    assert result.status == STATUS_INFEASIBLE  # never marked sufficient
    assert any(
        "short by" in r or "constraint_violated" in r for r in result.status_reasons
    )


def test_evidence_class_is_always_gain_budget_estimate(catalog):
    for scenario in (_p4_shape_repeaters(), make_scenario()):
        result = calculate_repeater_plan(scenario, catalog)
        assert result.evidence_class == "gain_budget_estimate"
        assert result.evidence_class == EVIDENCE_CLASS_GAIN_BUDGET


def test_no_repeaters_is_indeterminate_not_feasible(catalog):
    result = calculate_repeater_plan(make_scenario(), catalog)
    assert result.segments == ()
    assert result.status == STATUS_INDETERMINATE
    assert any("no repeaters" in r for r in result.status_reasons)


# --- anchored segmentation: engine requirement + gain-range checks ---------------------


def _anchored_scenario(span_km: float):
    return make_scenario(
        scenario_id="unit-anchored",
        edges=(
            make_edge(
                "span-1",
                "TX",
                "J",
                length_km=span_km,
                resolved=make_resolved(attenuation_db_per_km=0.35),
            ),
            make_edge(
                "span-2",
                "J",
                "RX",
                length_km=span_km,
                resolved=make_resolved(attenuation_db_per_km=0.35),
            ),
        ),
        nodes=(
            {"id": "TX", "kind": "terminal"},
            {"id": "J", "kind": "junction"},
            {"id": "RX", "kind": "terminal"},
        ),
        repeaters=(
            {
                "kind": "edfa",
                "node": "J",
                "component_profile_id": "edfa-course-example",
                "proposed_gain_db": (25.0,),
                "course_required_gain_db": None,
                "course_required_gain_provenance": None,
            },
        ),
    )


def test_anchored_segment_engine_requirement(catalog):
    # 60 km × 0.35 dB/km = 21 dB required gain (v1: fiber loss only)
    result = calculate_repeater_plan(_anchored_scenario(60.0), catalog)
    segment = result.segments[0]
    assert segment["segment_loss_db"] == pytest.approx(21.0, rel=REL)
    assert segment["required_gain_db"] == pytest.approx(21.0, rel=REL)
    assert result.engine_required_gain_db == pytest.approx(21.0, rel=REL)
    # gain 21 dB is inside the EDFA course range [5, 30] → ok, no violation
    assert segment["gain_range_ok"] is True
    assert segment["violations"] == []
    # course requirement absent → no divergence computable; proposed present
    assert result.course_required_gain_db is None
    assert result.requirement_divergence_db is None
    assert result.proposed_gain_db_sum == pytest.approx(25.0, rel=REL)
    # shortfall vs the only present requirement (engine): 21 − 25 → 0
    assert result.shortfall_db == pytest.approx(0.0, rel=REL)
    assert result.status == STATUS_FEASIBLE


def test_gain_range_violation_is_listed(catalog):
    # 100 km × 0.35 = 35 dB required > 30 dB max gain → violation listed
    result = calculate_repeater_plan(_anchored_scenario(100.0), catalog)
    segment = result.segments[0]
    assert segment["required_gain_db"] == pytest.approx(35.0, rel=REL)
    assert segment["gain_range_ok"] is False
    assert segment["violations"]  # non-empty violation list
    assert any("gain range" in v for v in segment["violations"])
    assert result.status == STATUS_INFEASIBLE


def test_missing_nf_and_output_data_checks_not_evaluated(catalog):
    # the course EDFA profile declares no noise figure / max output power →
    # those checks are not_evaluated (None), NEVER pass
    result = calculate_repeater_plan(_anchored_scenario(60.0), catalog)
    segment = result.segments[0]
    assert segment["output_power_ok"] is None  # not evaluated, never pass
    assert segment["band_ok"] is None  # no declared band-boundary data in v1
    assert any(
        "output-power" in r or "not_evaluated" in r for r in result.status_reasons
    )


def test_segment_gain_checks_pure_core():
    assert segment_gain_checks(25.0, (5.0, 30.0), None) == (True, None)
    assert segment_gain_checks(35.0, (5.0, 30.0), None) == (False, None)
    assert segment_gain_checks(5.0, (5.0, 30.0), None) == (
        True,
        None,
    )  # boundary inclusive
    assert segment_gain_checks(30.0, (5.0, 30.0), None) == (True, None)
    assert segment_gain_checks(None, (5.0, 30.0), None) == (None, None)
    assert segment_gain_checks(25.0, None, None) == (None, None)


# --- 3R regeneration semantics ----------------------------------------------------------


def _three_r_scenario():
    return make_scenario(
        scenario_id="unit-3r",
        edges=(
            make_edge(
                "span-1",
                "TX",
                "J",
                length_km=50.0,
                resolved=make_resolved(attenuation_db_per_km=0.35),
            ),
            make_edge(
                "span-2",
                "J",
                "RX",
                length_km=50.0,
                resolved=make_resolved(attenuation_db_per_km=0.35),
            ),
        ),
        nodes=(
            {"id": "TX", "kind": "terminal"},
            {"id": "J", "kind": "junction"},
            {"id": "RX", "kind": "terminal"},
        ),
        repeaters=(
            {
                "kind": "regenerator-3r",
                "node": "J",
                "component_profile_id": "regenerator-3r-idealized",
                "proposed_gain_db": None,
                "course_required_gain_db": None,
                "course_required_gain_provenance": None,
            },
        ),
    )


def test_3r_resets_only_declared_impairments(catalog):
    result = calculate_repeater_plan(_three_r_scenario(), catalog)
    # the profile declares resets_impairments = [chromatic_dispersion] only
    reset_assumptions = [a for a in result.assumptions if "resets ONLY" in a]
    assert reset_assumptions, "3R reset assumption must be recorded"
    assert any("chromatic_dispersion" in a for a in reset_assumptions)
    # PMD is NOT in the declared reset list → never reset by the 3R element
    assert not any("'pmd'" in a or "pmd]" in a for a in reset_assumptions)
    # 3R is not a gain element: no required gain, no gain checks
    segment = result.segments[0]
    assert segment["required_gain_db"] is None
    assert segment["gain_range_ok"] is None
    # all-3R scenario → engine gain requirement not evaluated
    assert result.engine_required_gain_db is None
    assert result.status == STATUS_INDETERMINATE


def test_edfa_never_resets_dispersion(catalog):
    from optical_engineering.models.chromatic_dispersion import calculate_dispersion

    scenario = _anchored_scenario(60.0)
    without = calculate_dispersion(scenario, catalog)
    # adding an EDFA repeater entry must NOT change any dispersion value
    with_repeater = calculate_repeater_plan(scenario, catalog)  # exercises the plan
    assert any("does NOT reset dispersion" in a for a in with_repeater.assumptions)
    after = calculate_dispersion(scenario, catalog)
    assert after.D_total_ps_nm == without.D_total_ps_nm
    assert after.sigma_chromatic_ps == without.sigma_chromatic_ps
    assert after.Lmax_dispersion_km == without.Lmax_dispersion_km


# --- error handling ---------------------------------------------------------------------


def test_unknown_component_raises(catalog):
    scenario = _anchored_scenario(60.0)
    repeaters = (
        {**scenario.repeaters[0], "component_profile_id": "edfa-does-not-exist"},
    )
    scenario = make_scenario(**{**scenario.__dict__, "repeaters": repeaters})
    with pytest.raises(CalculationError) as excinfo:
        calculate_repeater_plan(scenario, catalog)
    assert "missing_required_input" in str(excinfo.value)


def test_kind_mismatch_raises(catalog):
    scenario = _anchored_scenario(60.0)
    repeaters = (
        {**scenario.repeaters[0], "kind": "regenerator-3r"},  # EDFA profile, 3R kind
    )
    scenario = make_scenario(**{**scenario.__dict__, "repeaters": repeaters})
    with pytest.raises(CalculationError) as excinfo:
        calculate_repeater_plan(scenario, catalog)
    assert "invalid_solver_input" in str(excinfo.value)
