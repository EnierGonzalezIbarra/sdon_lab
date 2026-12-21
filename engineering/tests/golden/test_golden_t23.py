"""Golden pytest — T2.3 course scenarios (TASK-LE-004, gate G4).

A5-owned. Every expected value comes from fixtures/golden/expected-values.json
(wave-1 independent derivation from plan §5/§8 + CONTRACTS §5) or from the
wave-2 re-derivations appended to DERIVATION.md. Expected values are NEVER
taken from implementation output. Tolerances come from the fixture, per value.

Field-name mapping (fixture -> engine; recorded in DERIVATION.md wave-2 §W2-1):
  dispersion_reach_km            -> DispersionResult.Lmax_dispersion_km
                                    == ReachResult.constraints[chromatic_dispersion].value_km
  max_bit_rate_gbps              -> DispersionResult.max_bit_rate_gbps
  attenuation_reach_km           -> ReachResult.constraints[attenuation].value_km
  total_allocated_db             -> PowerBudgetResult.total_allocated_db
  excess_margin_db               -> PowerBudgetResult.residual_margin_db
  fiber_loss_db (bundled 20.0)   -> fiber_loss_db + fiber_aging_db (A0-9 split)
  available_budget_db            -> PowerBudgetResult.available_power_budget_db (A0-10)
  usable_for_fiber_db            -> ReachResult.attenuation_detail: available_db - fixed_db
  splice_equivalent_attenuation_db_per_km -> models.attenuation.splice_rate_db_per_km
  total_attenuation_coefficient_db_per_km -> ReachResult.attenuation_detail.per_km_db
  pmd_delay_ps / pmd_feasibility -> PMDResult.pmd_delay_ps / .feasibility
"""

from __future__ import annotations

import pytest

from golden_support import (
    ALL_LANDED_SCENARIOS,
    SCENARIO_FILES,
    assert_fixture_value,
    catalog,
    constraint,
    fixture,
    scenario,
    with_edge_length,
)
from optical_engineering.budget import calculate_power_budget
from optical_engineering.compensation import calculate_compensation
from optical_engineering.models import attenuation as attenuation_model
from optical_engineering.models.chromatic_dispersion import (
    COURSE_REACH_COEFFICIENT,
    GAUSSIAN_FWHM_TO_SIGMA,
    calculate_dispersion,
    dispersion_reach_km,
)
from optical_engineering.models.pmd import calculate_pmd
from optical_engineering.reach import calculate_reach


# --- fixture <-> landed-file inventory completeness -----------------------------


def test_fixture_scenario_inventory_is_complete():
    """Every landed scenario file is mapped; every mapped file exists."""
    mapped = {path for paths in SCENARIO_FILES.values() for path in paths}
    assert mapped == set(ALL_LANDED_SCENARIOS), (
        "fixture->engine mapping and landed scenario inventory diverge"
    )
    for relpath in ALL_LANDED_SCENARIOS:
        assert scenario(relpath).scenario_id == relpath.rsplit("/", 1)[-1][:-5]


def test_every_fixture_scenario_has_a_mapping():
    for key in fixture()["scenarios"]:
        assert key in SCENARIO_FILES, f"fixture scenario {key!r} has no landed mapping"


# --- T2.3 P1a: dispersion reach, both wavelength windows (A0-1) ------------------


@pytest.mark.parametrize("window", ["1300", "1550"])
def test_t23_p1a_dispersion_reach(window):
    key = f"t23-p1a-{window}"
    scen = scenario(f"course/t23-p1a-{window}nm.yaml")
    disp = calculate_dispersion(scen, catalog())

    # Golden: 440/(0.155*3*|D|); 1300 nm -> 315.412 km, 1550 nm -> 47.312 km
    assert_fixture_value(disp.Lmax_dispersion_km, key, "dispersion_reach_km")

    # A0-5: null edge length -> accumulated dispersion/broadening not evaluated,
    # never invented; the length-free course reach form still computes.
    assert disp.D_total_ps_nm is None
    assert disp.sigma_chromatic_ps is None
    assert disp.max_bit_rate_gbps is None
    assert disp.status == "indeterminate"
    assert any("length_km" in reason for reason in disp.status_reasons)

    # Reach: only the dispersion constraint is evaluated (no power values, no
    # PMD threshold) -> max reach = dispersion reach; overall indeterminate.
    reach = calculate_reach(scen, catalog())
    assert_fixture_value(reach.max_unregenerated_reach_km, key, "dispersion_reach_km")
    assert reach.limiting_impairment == "chromatic_dispersion"
    assert reach.status == "indeterminate"
    assert constraint(reach, "attenuation").status == "not_evaluated"
    assert constraint(reach, "pmd").status == "not_evaluated"

    # A0-1/§9.8: the dispersion-only scenario provides no power values; the
    # power budget reports semantic nulls, never invented numbers.
    budget = calculate_power_budget(scen, catalog())
    assert budget.available_power_budget_db is None
    assert budget.physical_loss_db is None
    assert budget.status == "indeterminate"
    assert any("transmitter_power_dbm" in reason for reason in budget.status_reasons)


# --- T2.3 P1b: inverse bit rate; 50 km worked solution + 60 km discrepancy -------


def test_t23_p1b_max_bit_rate_50km_and_60km_variant():
    scen50 = scenario("course/t23-p1b-50km.yaml")
    disp50 = calculate_dispersion(scen50, catalog())

    # Golden: 440/(50*3*3) = 0.9777777777777777 Gbps (plan states 0.977, truncation)
    assert_fixture_value(disp50.max_bit_rate_gbps, "t23-p1b-50km", "max_bit_rate_gbps")
    # Independent re-derivation of the companion dispersion outputs at 50 km:
    # D_total = 3*50 = 150 ps/nm; sigma = 150*3/2.35 ps; reach = 440/(0.155*3*3).
    assert disp50.D_total_ps_nm == pytest.approx(150.0, rel=1e-9)
    assert disp50.sigma_chromatic_ps == pytest.approx(150.0 * 3.0 / 2.35, rel=1e-9)
    assert_fixture_value(
        disp50.Lmax_dispersion_km, "t23-p1a-1300", "dispersion_reach_km"
    )

    # SOURCE DISCREPANCY (plan §8 P1, §12.4): statement says 60 km, worked
    # solution uses 50 km. Both variants must be visible; never silently
    # corrected. The 60 km variant is exercised in-memory (A0-1: P1b is its
    # own scenario; the variant is a recorded calculation, not a second file).
    scen60 = with_edge_length(scen50, 60.0)
    disp60 = calculate_dispersion(scen60, catalog())
    assert_fixture_value(
        disp60.max_bit_rate_gbps, "t23-p1b-60km-variant", "max_bit_rate_gbps"
    )
    assumptions = " ".join(scen50.assumptions)
    assert "60 km" in assumptions and "50 km" in assumptions, (
        "the 50-vs-60 km discrepancy must be preserved in scenario assumptions"
    )


# --- T2.3 P2: 50 km G.653 STM-4 power budget + dispersion reach ------------------


def test_t23_p2_power_budget_a09_decomposition():
    scen = scenario("course/t23-p2-g653-50km.yaml")
    budget = calculate_power_budget(scen, catalog())

    # A0-9: the course's bundled "fiber loss 20.0 dB" is reported as the
    # SPLIT fiber_loss_db (alpha*L) + fiber_aging_db (aging*L); assert the
    # decomposition AND the sum — never the bundled figure as one engine field.
    assert_fixture_value(budget.fiber_loss_db, "t23-p2", "fiber_loss_without_aging_db")
    assert_fixture_value(budget.fiber_aging_db, "t23-p2", "fiber_aging_db")
    assert budget.fiber_loss_db + budget.fiber_aging_db == pytest.approx(
        value_of("t23-p2", "fiber_loss_db"), rel=1e-9
    )  # sum == the course's 20.0 dB

    # Splice policy pinned to discrete_reel_count (F-A5-3): 50/2 - 1 = 24
    # splices (exact count) -> 2.4 dB. The continuous course_reel_rate would
    # give 2.5 dB — the golden 28.8/6.2 is only reproducible under the
    # discrete policy; the engine must never switch silently.
    assert budget.splice_policy == "discrete_reel_count"
    assert attenuation_model.discrete_reel_splice_count(50.0, 2.0) == 24
    assert_fixture_value(budget.splice_loss_db, "t23-p2", "splice_loss_db")
    assert_fixture_value(budget.connector_loss_db, "t23-p2", "connector_loss_db")

    # Independent re-derivation (CONTRACTS §5.2 + A0-9): physical = 17.5 +
    # 2.4 + 1.4 = 21.3; received = -3 - (21.3 + 2.5) = -26.8; raw margin =
    # -26.8 - (-38) = 11.2; available = -3 - (-38) = 35.0 (A0-10).
    assert budget.physical_loss_db == pytest.approx(21.3, rel=1e-9)
    assert budget.received_power_dbm == pytest.approx(-26.8, rel=1e-9)
    assert budget.available_power_budget_db == pytest.approx(35.0, rel=1e-9)
    assert budget.raw_margin_db == pytest.approx(11.2, rel=1e-9)

    # Course goldens: total allocated 28.8 dB; excess (residual) margin 6.2 dB.
    assert_fixture_value(budget.total_allocated_db, "t23-p2", "total_allocated_db")
    assert_fixture_value(budget.residual_margin_db, "t23-p2", "excess_margin_db")
    assert budget.status == "feasible"


def test_t23_p2_dispersion_and_reach():
    scen = scenario("course/t23-p2-g653-50km.yaml")
    disp = calculate_dispersion(scen, catalog())

    # Golden: 440/(0.622*2*3) = 117.89924973204715 km (plan ≈117.9)
    assert_fixture_value(disp.Lmax_dispersion_km, "t23-p2", "dispersion_reach_km")

    reach = calculate_reach(scen, catalog())
    # A0-6: discrete_reel_count -> attenuation reach not_evaluated (piecewise);
    # only the dispersion constraint is evaluated -> max reach = dispersion.
    atten = constraint(reach, "attenuation")
    assert atten.status == "not_evaluated"
    assert atten.missing_input is not None and "discrete" in atten.missing_input
    assert_fixture_value(
        reach.max_unregenerated_reach_km, "t23-p2", "dispersion_reach_km"
    )
    assert reach.limiting_impairment == "chromatic_dispersion"
    assert reach.status == "indeterminate"


def test_t23_p2_continuous_policy_contrast():
    """Policy discrimination anchor (F-A5-3): continuous rate != discrete count.

    At 50 km / 2 km reels the continuous course_reel_rate gives
    (0.1/2)*50 = 2.5 dB while the discrete policy gives 24*0.1 = 2.4 dB.
    """
    scen = scenario("course/t23-p2-g653-50km.yaml")
    assert_fixture_value(
        attenuation_model.splice_rate_db_per_km(0.1, 2.0) * 50.0,
        "t23-p2",
        "continuous_rate_splice_loss_db_contrast",
    )
    from golden_support import with_splice_policy

    continuous = calculate_power_budget(
        with_splice_policy(scen, "course_reel_rate"), catalog()
    )
    assert continuous.splice_policy == "course_reel_rate"
    assert continuous.splice_loss_db == pytest.approx(2.5, rel=1e-9)
    assert continuous.splice_loss_db != pytest.approx(
        value_of("t23-p2", "splice_loss_db"), rel=1e-9
    )


def value_of(scenario_key: str, value_name: str) -> float:
    return float(fixture()["scenarios"][scenario_key]["values"][value_name]["expected"])


# --- T2.3 P3: same link raised to 2.5 Gbps ---------------------------------------


def test_t23_p3_dispersion_infeasibility_and_laser_recalculation():
    scen = scenario("course/t23-p3-g653-2p5g.yaml")
    disp = calculate_dispersion(scen, catalog())

    # Golden: 440/(2.5*2*3) = 29.333333333333332 km (plan ≈29.3)
    assert_fixture_value(disp.Lmax_dispersion_km, "t23-p3", "dispersion_reach_km")
    # 50 km segment NOT feasible on dispersion: reach 29.333 < 50 -> the
    # feasibility predicate (reach >= segment length) is False (fixture).
    assert disp.Lmax_dispersion_km < 50.0
    assert_fixture_value(
        disp.Lmax_dispersion_km >= 50.0, "t23-p3", "feasible_50km_on_dispersion"
    )

    # Narrower-laser alternative — recalculated (plan §8 P3 forbids asserting
    # sufficiency from slide text alone): Δλ_max for 50 km = 440/(50*2.5*3)
    # = 1.1733 nm; at Δλ = 1 nm the reach = 440/(2.5*1*3) = 58.667 km >= 50.
    assert value_of("t23-p3", "delta_lambda_max_for_50km_nm") == pytest.approx(
        440.0 / (50.0 * 2.5 * 3.0), rel=1e-9
    )
    assert_fixture_value(
        dispersion_reach_km(2.5, 1.0, 3.0), "t23-p3", "dispersion_reach_at_1nm_km"
    )
    assert 1.0 <= value_of("t23-p3", "delta_lambda_max_for_50km_nm")


# --- T2.3 P4 / Exam V P2: 700 km G.655 backbone (BOTH landed mirrors) -------------


@pytest.mark.parametrize(
    "relpath",
    ["course/t23-p4-g655-700km.yaml", "exams/exam-v-g655-700km.yaml"],
)
def test_t23_p4_coefficients_and_reaches(relpath):
    key = "t23-p4-exam-v-p2"
    scen = scenario(relpath)
    reach = calculate_reach(scen, catalog())

    # Course splice-equivalent rate 0.1/2 = 0.05 dB/km; total coefficient
    # 0.35 + 0.05 + 0.05 = 0.45 dB/km (engine per-km detail).
    assert attenuation_model.splice_rate_db_per_km(0.1, 2.0) == pytest.approx(
        value_of(key, "splice_equivalent_attenuation_db_per_km"), rel=1e-9
    )
    detail = reach.attenuation_detail
    assert detail is not None
    assert detail["per_km_db"] == pytest.approx(
        value_of(key, "total_attenuation_coefficient_db_per_km"), rel=1e-9
    )
    # A0-6 intermediate: available_db = 35 - 3 - 1 - 1 = 30.0; fixed = 2*0.7
    # = 1.4; usable = 30.0 - 1.4 = 28.6 dB.
    assert detail["available_db"] == pytest.approx(30.0, rel=1e-9)
    assert detail["fixed_db"] == pytest.approx(1.4, rel=1e-9)
    assert detail["available_db"] - detail["fixed_db"] == pytest.approx(
        value_of(key, "usable_for_fiber_db"), rel=1e-9
    )

    # Golden reaches: attenuation (28.6/0.45) = 63.5556 km; dispersion
    # 440/(2.5*0.1*5) = 352 km; limiting = attenuation.
    assert_fixture_value(
        constraint(reach, "attenuation").value_km, key, "attenuation_reach_km"
    )
    assert_fixture_value(
        constraint(reach, "chromatic_dispersion").value_km, key, "dispersion_reach_km"
    )
    assert_fixture_value(reach.limiting_impairment, key, "limiting_impairment")

    # FROZEN SEMANTICS (A0 ruling): PMD is NEVER evaluable in v1 (no scenario
    # declares allowable_delay_ps, plan §12.4) -> overall status is
    # 'indeterminate', conservatively. Assert reach + limiting + constraint
    # values; do NOT assert overall status == feasible.
    assert reach.max_unregenerated_reach_km == pytest.approx(
        value_of(key, "attenuation_reach_km"), rel=1e-9
    )
    assert reach.status == "indeterminate"
    pmd_c = constraint(reach, "pmd")
    assert pmd_c.status == "not_evaluated"
    assert (
        pmd_c.missing_input is not None and "allowable_delay_ps" in pmd_c.missing_input
    )
    assert_fixture_value(pmd_c.status, key, "pmd_feasibility")

    # A0-11: the backbone scenario uses the 0.35 dB/km profile, NOT the
    # Exam B 0.3 dB/km profile — the two must never be conflated.
    edge = scen.edges[0]
    assert edge.fiber_profile_id == "course-g655-1550"
    assert edge.resolved is not None
    assert edge.resolved.attenuation_db_per_km == pytest.approx(0.35, rel=1e-9)


@pytest.mark.parametrize(
    "relpath",
    ["course/t23-p4-g655-700km.yaml", "exams/exam-v-g655-700km.yaml"],
)
def test_t23_p4_unamplified_budget_infeasible(relpath):
    """Independent re-derivation (CONTRACTS §5.2 + A0-9/A0-10):

    fiber 0.35*700 = 245.0; splice rate 0.05*700 = 35.0; connectors 1.4 ->
    physical 281.4; aging 0.05*700 = 35.0; allocated 281.4+35+3+1+1 = 321.4;
    received 0 - (281.4+35) = -316.4; raw = -316.4+35 = -281.4; residual =
    -281.4-5 = -286.4 dB -> infeasible (unamplified 700 km cannot close).
    """
    budget = calculate_power_budget(scenario(relpath), catalog())
    assert budget.fiber_loss_db == pytest.approx(245.0, rel=1e-9)
    assert budget.fiber_aging_db == pytest.approx(35.0, rel=1e-9)
    assert budget.splice_loss_db == pytest.approx(35.0, rel=1e-9)
    assert budget.physical_loss_db == pytest.approx(281.4, rel=1e-9)
    assert budget.total_allocated_db == pytest.approx(321.4, rel=1e-9)
    assert budget.available_power_budget_db == pytest.approx(35.0, rel=1e-9)
    assert budget.received_power_dbm == pytest.approx(-316.4, rel=1e-9)
    assert budget.raw_margin_db == pytest.approx(-281.4, rel=1e-9)
    assert budget.residual_margin_db == pytest.approx(-286.4, rel=1e-9)
    assert budget.status == "infeasible"
    assert any("residual margin" in reason for reason in budget.status_reasons)


@pytest.mark.parametrize(
    "relpath",
    ["course/t23-p4-g655-700km.yaml", "exams/exam-v-g655-700km.yaml"],
)
def test_t23_p4_repeater_plan_1359_flagged_claim(relpath):
    """A0-7 dual reporting + F-A5-1: the course-stated 135.9 dB requirement is
    a FLAGGED course claim (UNRECONCILABLE — DERIVATION.md §4a), the proposed
    set sums to 135.0 dB, shortfall vs the claim is 0.9 dB, and the engine
    must NEVER mark the proposed set sufficient.
    """
    from optical_engineering.repeaters import calculate_repeater_plan

    scen = scenario(relpath)
    plan = calculate_repeater_plan(scen, catalog())

    # Declared course claim (from the scenario, A0-7) + proposed set sum.
    assert_fixture_value(
        plan.course_required_gain_db,
        "t23-p4-exam-v-p2",
        "half_route_gain_requirement_db_course_claim",
    )
    assert_fixture_value(
        plan.proposed_gain_db_sum, "t23-p4-exam-v-p2", "proposed_amplifier_total_db"
    )

    # Shortfall 0.9 dB against the course-stated claim ONLY; status infeasible;
    # the proposed combination is never marked sufficient.
    assert_fixture_value(
        plan.shortfall_db, "t23-p4-exam-v-p2", "shortfall_vs_course_claim_db"
    )
    assert plan.status == "infeasible"
    assert plan.status != "feasible"

    # The landed P4 repeater entries are unanchored (no route node): v1 cannot
    # segment them, so the ENGINE requirement is a semantic null with the
    # missing input named — never invented, and never substituted for the
    # course-declared claim. Divergence is therefore not evaluable.
    assert plan.engine_required_gain_db is None
    assert plan.requirement_divergence_db is None
    assert any(
        "unanchored" in reason or "no route node" in reason
        for reason in plan.status_reasons
    )

    # evidence_class is frozen: a textbook gain-budget estimate, never QoT.
    assert plan.evidence_class == "gain_budget_estimate"

    # The 135.9 claim stays UNRECONCILABLE: the engine reports candidates as
    # course material, and the fixture-only candidate anchors (151.1 continuous,
    # 116.2 discrete) are arithmetic records — asserted here from the fixture
    # with their documented derivations (DERIVATION.md §4a/§4b).
    assert_fixture_value(
        plan.course_required_gain_db,
        "t23-p4-exam-v-p2",
        "half_route_gain_requirement_db_course_claim",
    )
    assert value_of(
        "t23-p4-exam-v-p2", "gain_candidate_continuous_db"
    ) == pytest.approx(350.0 * 0.45 - 1.4 - 5.0, rel=1e-9)
    assert attenuation_model.discrete_reel_splice_count(350.0, 2.0) == 174
    assert value_of("t23-p4-exam-v-p2", "gain_candidate_discrete_db") == pytest.approx(
        350.0 * 0.40 - 174 * 0.1 - 1.4 - 5.0, rel=1e-9
    )
    assert value_of(
        "t23-p4-exam-v-p2", "shortfall_vs_continuous_candidate_db"
    ) == pytest.approx((350.0 * 0.45 - 1.4 - 5.0) - 135.0, rel=1e-9)


@pytest.mark.parametrize(
    "relpath",
    ["course/t23-p4-g655-700km.yaml", "exams/exam-v-g655-700km.yaml"],
)
def test_t23_p4_dispersion_outputs(relpath):
    scen = scenario(relpath)
    disp = calculate_dispersion(scen, catalog())
    # Independent re-derivation: D_total = 5*700 = 3500 ps/nm; sigma =
    # 3500*0.1/2.35 ps (course Gaussian convention; no declared budget ->
    # feasibility not_evaluated).
    assert disp.D_total_ps_nm == pytest.approx(3500.0, rel=1e-9)
    assert disp.sigma_chromatic_ps == pytest.approx(3500.0 * 0.1 / 2.35, rel=1e-9)
    assert disp.status == "indeterminate"
    assert any("max_pulse_broadening_ps" in reason for reason in disp.status_reasons)

    pmd = calculate_pmd(scen, catalog())
    # No PMD coefficient in the backbone profile and no threshold: delay and
    # feasibility are semantic nulls / not_evaluated — never pass/fail.
    assert pmd.pmd_delay_ps is None
    assert pmd.feasibility == "not_evaluated"
    assert pmd.status == "indeterminate"


# --- T2.3 P5: SMF + DCF signed compensation ---------------------------------------


def test_t23_p5_compensation_signed_cancellation():
    scen = scenario("course/t23-p5-smf-dcf.yaml")
    comp = calculate_compensation(scen, catalog())

    assert_fixture_value(comp.bit_period_ps, "t23-p5", "bit_period_ps")
    assert_fixture_value(
        comp.permitted_broadening_ps, "t23-p5", "permitted_broadening_ps"
    )
    assert_fixture_value(comp.L_smf_km, "t23-p5", "smf_length_km_algebraic")
    assert_fixture_value(comp.L_dcf_km, "t23-p5", "dcf_length_km_zero_residual")

    # Signed accumulation cancels (per-segment abs would give 587.5 — the
    # forbidden convention; fixture tolerance abs 1e-9 detects it).
    assert_fixture_value(
        comp.residual_dispersion_ps_nm, "t23-p5", "residual_signed_dispersion_ps_nm"
    )
    assert comp.residual_broadening_ps == pytest.approx(0.0, abs=1e-9)
    assert comp.status == "feasible"
    assert comp.mode == "solve_smf_then_dcf_zero_residual"

    # Slide's rounded design (20 km SMF) stays distinct from the algebraic
    # 17.28 km (A3 presentation concern; recorded here as fixture anchors):
    # uncompensated 20 km broadens to 17*20*0.2/2.35 = 28.94 ps > 25 ps;
    # DCF at 20 km SMF = 17*20/80 = 4.25 km.
    assert value_of("t23-p5", "smf_length_slide_rounded_design_km") == 20.0
    assert comp.L_smf_km != pytest.approx(20.0, rel=1e-9)
    assert value_of("t23-p5", "dcf_length_at_20km_smf_km") == pytest.approx(
        17.0 * 20.0 / 80.0, rel=1e-9
    )
    from optical_engineering.models.chromatic_dispersion import gaussian_broadening_ps

    assert_fixture_value(
        gaussian_broadening_ps(17.0 * 20.0, 0.2),
        "t23-p5",
        "uncompensated_20km_broadening_ps",
    )


def test_t23_p5_nonuniform_dispersion_and_no_power():
    scen = scenario("course/t23-p5-smf-dcf.yaml")
    disp = calculate_dispersion(scen, catalog())
    # Non-uniform D (SMF +17, DCF -80): the single-D course reach form does
    # not apply -> null with reason (uniform-D rule); lengths null -> D_total
    # null (A0-5). Never invents a reach.
    assert disp.Lmax_dispersion_km is None
    assert disp.D_total_ps_nm is None
    assert any("non-uniform" in reason for reason in disp.status_reasons)

    budget = calculate_power_budget(scen, catalog())
    assert budget.available_power_budget_db is None
    assert budget.status == "indeterminate"


# --- course convention constants (plan §12.3: documented, never "universal") -----


def test_course_conventions_are_documented_constants():
    from optical_engineering.models.chromatic_dispersion import CONVENTIONS

    assert COURSE_REACH_COEFFICIENT == 440.0
    assert GAUSSIAN_FWHM_TO_SIGMA == 2.35
    conventions_text = " ".join(str(v) for v in CONVENTIONS.values()).lower()
    assert (
        "not a universal constant" in conventions_text or "course" in conventions_text
    )
