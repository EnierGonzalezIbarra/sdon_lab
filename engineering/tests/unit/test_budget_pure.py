"""Unit tests: power budget — PON and T2.3 P2 decompositions, splice policies,
splitter rules, reserve separation, FEC semantics (CONTRACTS §5.2, A0-9/A0-10).

Expected values are the brief's literals (plan §5/§8 derived) — never taken
from the implementation's output. Pure cores are hammered directly; the
wrapper runs on in-memory scenarios (no YAML).
"""

from __future__ import annotations

import math

import pytest

from optical_engineering.budget import (
    fec_effective_db,
    physical_loss_db,
    raw_margin_db,
    received_power_dbm,
    residual_margin_db,
    total_allocated_db,
)
from optical_engineering.errors import CalculationError, UnitError
from optical_engineering.models import attenuation
from optical_engineering.results import (
    STATUS_FEASIBLE,
    STATUS_INDETERMINATE,
    STATUS_INFEASIBLE,
)

from scenario_builders import make_edge, make_resolved, make_scenario

REL = 1e-9  # golden tolerance (brief: rel 1e-9, no rounding before compare)


# --- pure cores -------------------------------------------------------------------


def test_physical_loss_is_five_items_not_reserves():
    # reserves/aging are NEVER inside physical_loss_db
    assert physical_loss_db(2.4, 4.2, 1.2, 18.0, 0.0) == pytest.approx(25.8, rel=REL)
    with pytest.raises(UnitError):
        physical_loss_db(-1.0, 0.0, 0.0, 0.0, 0.0)


def test_total_allocated_includes_aging_and_reserves():
    # T2.3 P2: physical (17.5+1.4+2.4=21.3) + aging 2.5 + 3 + 1 + 1 = 28.8
    assert total_allocated_db(21.3, 2.5, 3.0, 1.0, 1.0) == pytest.approx(28.8, rel=REL)


def test_received_power_dbm_minus_db():
    # A0-9: PT − (physical + fiber aging); explicit dBm − dB → dBm
    # P2: −3 − (21.3 + 2.5) = −26.8
    assert received_power_dbm(-3.0, 21.3, 2.5) == pytest.approx(-26.8, rel=REL)
    assert received_power_dbm(0.0, 25.8, 0.0) == pytest.approx(-25.8, rel=REL)


def test_raw_and_residual_margin():
    assert raw_margin_db(-26.8, -38.0) == pytest.approx(11.2, rel=REL)
    # residual = raw − equipment − ISI − safety ± FEC
    assert residual_margin_db(11.2, 3.0, 1.0, 1.0, 0.0) == pytest.approx(6.2, rel=REL)
    assert residual_margin_db(4.2, 0.0, 0.0, 2.0, -2.0) == pytest.approx(0.2, rel=REL)
    assert residual_margin_db(4.2, 0.0, 0.0, 2.0, +2.0) == pytest.approx(4.2, rel=REL)


def test_fec_effective_signs():
    assert fec_effective_db(2.0, "coding_gain") == pytest.approx(2.0)
    assert fec_effective_db(2.0, "penalty") == pytest.approx(-2.0)
    with pytest.raises(CalculationError):
        fec_effective_db(2.0, "ambiguous")  # wrapper handles ambiguity, core rejects
    with pytest.raises(UnitError):
        fec_effective_db(-1.0, "penalty")  # negative FEC value is invalid


# --- splice policies (models/attenuation.py) ---------------------------------------


def test_splice_explicit_count():
    assert attenuation.splice_loss_explicit_count_db(6, 0.2) == pytest.approx(
        1.2, rel=REL
    )


def test_splice_course_reel_rate():
    # 0.1 dB per 5 km reel = 0.02 dB/km; P4: ×700 km = 14.0 dB
    rate = attenuation.splice_rate_db_per_km(0.1, 5.0)
    assert rate == pytest.approx(0.02, rel=REL)
    assert rate * 700.0 == pytest.approx(14.0, rel=REL)


def test_splice_discrete_reel_count():
    # T2.3 P2: ceil(50/2) − 1 = 24 splices → 2.4 dB
    count = attenuation.discrete_reel_splice_count(50.0, 2.0)
    assert count == 24
    n, loss = attenuation.discrete_reel_splice_loss_db(50.0, 2.0, 0.1)
    assert (n, loss) == (24, pytest.approx(2.4, rel=REL))
    # boundary: exact reel multiple and sub-reel route
    assert attenuation.discrete_reel_splice_count(10.0, 2.0) == 4
    assert attenuation.discrete_reel_splice_count(1.0, 2.0) == 0
    assert attenuation.discrete_reel_splice_count(0.0, 2.0) == 0


def test_splice_policies_differ():
    # The three policies must NOT agree on the same inputs (50 km, 2 km reels,
    # 0.1 dB/splice): discrete gives 24 splices; explicit count is independent
    # of length; reel rate is continuous.
    discrete = attenuation.discrete_reel_splice_loss_db(50.0, 2.0, 0.1)[1]
    explicit = attenuation.splice_loss_explicit_count_db(6, 0.2)
    continuous = attenuation.splice_rate_db_per_km(0.1, 2.0) * 50.0
    assert not math.isclose(discrete, explicit, rel_tol=REL)
    assert not math.isclose(discrete, continuous, rel_tol=REL)


# --- splitter rules ------------------------------------------------------------------


def test_splitter_explicit_loss_used_as_is(catalog):
    component = catalog.components["splitter-1x8-course"]
    loss, ideal_used = attenuation.splitter_output_loss_db(
        component.insertion_loss_db_per_output, component.split_ratio
    )
    assert loss == pytest.approx(9.0, rel=REL)  # AS-IS, not 10·log10(8)=9.03
    assert not ideal_used


def test_splitter_ideal_only_when_explicit_missing():
    loss, ideal_used = attenuation.splitter_output_loss_db(None, 8)
    assert loss == pytest.approx(10.0 * math.log10(8.0), rel=REL)
    assert ideal_used  # caller must emit splitter_ideal_loss_used warning


def test_splitter_without_any_loss_data_raises():
    with pytest.raises(CalculationError):
        attenuation.splitter_output_loss_db(None, None)


# --- wrapper: Exam B PON (6 km, 1300 nm, 1:8 splitter, ambiguous FEC) ---------------


def _pon_scenario(fec=None):
    return make_scenario(
        scenario_id="unit-pon",
        operating_point={
            "transmitter_power_dbm": 0.0,
            "receiver_sensitivity_dbm": -30.0,
            "wavelength_nm": 1300.0,
        },
        edges=(
            make_edge(length_km=6.0, resolved=make_resolved(attenuation_db_per_km=0.4)),
        ),
        connectors={
            "count": 7,
            "loss_db_each": 0.6,
            "component_profile_id": None,
            "assumed": False,
        },
        splices={
            "policy": "explicit_count",
            "count": 6,
            "loss_db_each": 0.2,
            "reel_length_km": None,
        },
        splitters=(
            {
                "node": "S1",
                "component_profile_id": "splitter-1x8-course",
                "selected_outputs": [1, 2],
            },
        ),
        reserves={"safety_margin_db": 2.0},
        fec=fec,
    )


def test_pon_decomposition(catalog):
    from optical_engineering.budget import calculate_power_budget

    result = calculate_power_budget(_pon_scenario(), catalog)
    assert result.fiber_loss_db == pytest.approx(2.4, rel=REL)  # 6 × 0.4
    assert result.connector_loss_db == pytest.approx(4.2, rel=REL)  # 7 × 0.6
    assert result.splice_loss_db == pytest.approx(1.2, rel=REL)  # 6 × 0.2
    assert result.splitter_loss_db == pytest.approx(18.0, rel=REL)  # 2 × 9.0 as-is
    assert result.physical_loss_db == pytest.approx(25.8, rel=REL)
    assert result.received_power_dbm == pytest.approx(-25.8, rel=REL)  # 0 − 25.8
    assert result.available_power_budget_db == pytest.approx(30.0, rel=REL)  # 0 − (−30)
    assert result.raw_margin_db == pytest.approx(4.2, rel=REL)
    # aging 0 → total allocated = physical + safety margin
    assert result.total_allocated_db == pytest.approx(27.8, rel=REL)


def test_pon_ambiguous_fec_reports_both_and_stays_indeterminate(catalog):
    from optical_engineering.budget import calculate_power_budget

    result = calculate_power_budget(
        _pon_scenario(fec={"value_db": 2.0, "treatment": "ambiguous"}), catalog
    )
    assert result.status == STATUS_INDETERMINATE
    assert result.fec_effective_db is None
    assert result.residual_margin_db is None
    assert result.fec_interpretations is not None
    by_treatment = {i.treatment: i for i in result.fec_interpretations}
    assert set(by_treatment) == {"coding_gain", "penalty"}
    # penalty: 4.2 − 2.0 (safety) − 2.0 = 0.2 ; gain: 4.2 − 2.0 + 2.0 = 4.2
    assert by_treatment["penalty"].residual_margin_db == pytest.approx(0.2, rel=REL)
    assert by_treatment["coding_gain"].residual_margin_db == pytest.approx(4.2, rel=REL)
    assert any("fec_treatment_ambiguous" in w for w in result.warnings)
    assert any("fec_treatment_ambiguous" in r for r in result.status_reasons)


def test_pon_defined_fec_penalty(catalog):
    from optical_engineering.budget import calculate_power_budget

    scenario = _pon_scenario(fec={"value_db": 2.0, "treatment": "penalty"})
    result = calculate_power_budget(scenario, catalog)
    # residual 0.2 dB >= 0 and every input evaluated -> feasible on power
    assert result.status == STATUS_FEASIBLE
    assert result.residual_margin_db == pytest.approx(0.2, rel=REL)
    assert result.fec_effective_db == pytest.approx(-2.0, rel=REL)


# --- wrapper: T2.3 P2 (50 km G.653, discrete reels, full reserves) ------------------


def _p2_scenario():
    return make_scenario(
        scenario_id="unit-p2",
        operating_point={
            "transmitter_power_dbm": -3.0,
            "receiver_sensitivity_dbm": -38.0,
            "wavelength_nm": 1550.0,
        },
        edges=(
            make_edge(
                length_km=50.0, resolved=make_resolved(attenuation_db_per_km=0.35)
            ),
        ),
        connectors={
            "count": 2,
            "loss_db_each": 0.7,
            "component_profile_id": None,
            "assumed": False,
        },
        splices={
            "policy": "discrete_reel_count",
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


def test_p2_full_budget(catalog):
    from optical_engineering.budget import calculate_power_budget

    result = calculate_power_budget(_p2_scenario(), catalog)
    assert result.fiber_loss_db == pytest.approx(17.5, rel=REL)  # 50 × 0.35
    assert result.fiber_aging_db == pytest.approx(2.5, rel=REL)  # 50 × 0.05
    assert result.connector_loss_db == pytest.approx(1.4, rel=REL)  # 2 × 0.7
    assert result.splice_loss_db == pytest.approx(2.4, rel=REL)  # 24 × 0.1
    assert result.total_allocated_db == pytest.approx(28.8, rel=REL)
    assert result.received_power_dbm == pytest.approx(-26.8, rel=REL)  # −3 − 23.8
    assert result.raw_margin_db == pytest.approx(11.2, rel=REL)
    assert result.residual_margin_db == pytest.approx(6.2, rel=REL)
    assert result.status == STATUS_FEASIBLE
    assert result.splice_policy == "discrete_reel_count"  # echoed, never switched


def test_p2_reserve_separation(catalog):
    from optical_engineering.budget import calculate_power_budget

    # reserves/aging are reported separately and NEVER inside physical loss
    result = calculate_power_budget(_p2_scenario(), catalog)
    assert result.physical_loss_db == pytest.approx(21.3, rel=REL)  # 17.5+1.4+2.4
    assert result.fiber_aging_db == pytest.approx(2.5, rel=REL)
    assert result.physical_loss_db != pytest.approx(result.total_allocated_db, rel=REL)


# --- wrapper: null semantics (A0-5) and policy echoes --------------------------------


def test_null_length_makes_length_dependent_terms_null(catalog):
    from optical_engineering.budget import calculate_power_budget

    scenario = make_scenario(
        operating_point={
            "transmitter_power_dbm": 0.0,
            "receiver_sensitivity_dbm": -30.0,
        },
        edges=(
            make_edge(
                length_km=None, resolved=make_resolved(attenuation_db_per_km=0.4)
            ),
        ),
        splices={
            "policy": "course_reel_rate",
            "count": 0,
            "loss_db_each": 0.1,
            "reel_length_km": 5.0,
        },
    )
    result = calculate_power_budget(scenario, catalog)
    assert result.fiber_loss_db is None  # null length → not provided, never zero
    assert result.fiber_aging_db is None
    assert result.splice_loss_db is None
    assert result.status == STATUS_INDETERMINATE
    assert any("A0-5" in r for r in result.status_reasons)


def test_negative_residual_is_infeasible(catalog):
    from optical_engineering.budget import calculate_power_budget

    scenario = make_scenario(
        operating_point={
            "transmitter_power_dbm": -30.0,
            "receiver_sensitivity_dbm": -20.0,
        },
        edges=(
            make_edge(
                length_km=50.0, resolved=make_resolved(attenuation_db_per_km=0.4)
            ),
        ),
    )
    result = calculate_power_budget(scenario, catalog)
    assert result.status == STATUS_INFEASIBLE
    assert result.residual_margin_db is not None and result.residual_margin_db < 0.0
    assert any("constraint_violated" in r for r in result.status_reasons)
