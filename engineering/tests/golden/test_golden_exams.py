"""Golden pytest — exam scenarios (TASK-LE-004, gate G4).

A5-owned. Expected values from fixtures/golden/expected-values.json (wave-1
independent derivation) + wave-2 re-derivations in DERIVATION.md. Covers:

* Exam B / Exam V Problem 1 — 6 km PON, ambiguous FEC dual interpretation
  (A0-10: available_power_budget_db 30.0 vs raw_margin_db 4.2, never conflated).
* Exam B Problem 2 — 10 Gbps G.652B@1310 vs G.655@1550, with the A0-11
  dedicated profile course-g655-1550-exam-b (0.3 dB/km) — NOT the 0.35
  backbone profile — and the connector-count sensitivity sweep (0/2/4).
* Exam V Problem 2 mirror coverage lives in golden_t23.py (same fixture key).
"""

from __future__ import annotations

import pytest

from golden_support import (
    assert_fixture_value,
    catalog,
    constraint,
    fec_interpretation,
    scenario,
    value,
    with_connectors,
)
from optical_engineering.budget import calculate_power_budget
from optical_engineering.models.chromatic_dispersion import calculate_dispersion
from optical_engineering.models.pmd import calculate_pmd, pmd_delay_ps
from optical_engineering.reach import calculate_reach


# --- Exam B / Exam V Problem 1: 6 km PON with ambiguous FEC ----------------------


@pytest.mark.parametrize(
    "relpath",
    ["exams/exam-b-pon-6km.yaml", "exams/exam-v-pon-6km.yaml"],
)
def test_pon_power_budget_physical_loss_chain(relpath):
    key = "exam-b-v-p1-pon-6km"
    scen = scenario(relpath)
    budget = calculate_power_budget(scen, catalog())

    # Physical-loss chain (independently derived; fixture MATCH):
    # fiber 6*0.4 = 2.4; connectors 7*0.6 = 4.2; splices 6*0.2 = 1.2;
    # splitters 2*9.0 = 18.0 (explicit loss AS-IS); total 25.8 dB.
    assert_fixture_value(budget.fiber_loss_db, key, "fiber_loss_db")
    assert_fixture_value(budget.connector_loss_db, key, "connector_loss_db")
    assert_fixture_value(budget.splice_loss_db, key, "splice_loss_db")
    assert_fixture_value(budget.splitter_loss_db, key, "splitter_loss_db")
    assert_fixture_value(budget.physical_loss_db, key, "physical_loss_total_db")

    # A0-9: received = PT - (physical + fiber aging) = 0 - 25.8 = -25.8 dBm.
    assert_fixture_value(budget.received_power_dbm, key, "received_power_dbm")
    assert budget.fiber_aging_db == pytest.approx(0.0, abs=1e-9)

    # A0-10: available_power_budget_db (PT - sensitivity = 30.0, the plan's
    # "raw power budget") is DISTINCT from raw_margin_db (after physical
    # loss: -25.8 - (-30) = 4.2). Both present; neither null; never conflated.
    assert_fixture_value(
        budget.available_power_budget_db, key, "raw_power_budget_available_db"
    )
    assert_fixture_value(budget.raw_margin_db, key, "raw_receiver_margin_db")
    assert budget.available_power_budget_db is not None
    assert budget.raw_margin_db is not None
    assert budget.available_power_budget_db != budget.raw_margin_db

    # Independent re-derivation: total_allocated = 25.8 + 0 + 0 + 0 + 2 (system
    # margin is the safety reserve) = 27.8 dB.
    assert budget.total_allocated_db == pytest.approx(27.8, rel=1e-9)

    # Splitter rule: explicit 9.0 dB per output used AS-IS; the ideal
    # 10*log10(8) split loss is NEVER added on top (no fallback warning).
    assert not any(w.startswith("splitter_ideal_loss_used") for w in budget.warnings)

    # Connector count is explicit in the exam (7) — no assumed-connector
    # warning may fire.
    assert not any(w.startswith("assumed_connector_count") for w in scen.warnings)


@pytest.mark.parametrize(
    "relpath",
    ["exams/exam-b-pon-6km.yaml", "exams/exam-v-pon-6km.yaml"],
)
def test_pon_fec_ambiguous_dual_interpretation(relpath):
    key = "exam-b-v-p1-pon-6km"
    budget = calculate_power_budget(scenario(relpath), catalog())

    # Ambiguous FEC: BOTH interpretations computed; the engine never picks
    # one; top-level fec_effective/residual stay semantic null; warning
    # fec_treatment_ambiguous; overall status indeterminate (CONTRACTS §5.2).
    assert_fixture_value(budget.status, key, "overall_status")
    assert budget.fec_effective_db is None
    assert budget.residual_margin_db is None
    assert any(w.startswith("fec_treatment_ambiguous") for w in budget.warnings)

    gain = fec_interpretation(budget, "coding_gain")
    penalty = fec_interpretation(budget, "penalty")
    assert gain.fec_effective_db == pytest.approx(2.0, rel=1e-9)
    assert penalty.fec_effective_db == pytest.approx(-2.0, rel=1e-9)
    # penalty: 30 - 25.8 - 2 (system margin) - 2 (FEC penalty) = 0.2 dB
    assert_fixture_value(
        gain.residual_margin_db, key, "residual_margin_fec_as_coding_gain_db"
    )
    assert_fixture_value(
        penalty.residual_margin_db, key, "residual_margin_fec_as_penalty_db"
    )


@pytest.mark.parametrize(
    "relpath",
    ["exams/exam-b-pon-6km.yaml", "exams/exam-v-pon-6km.yaml"],
)
def test_pon_missing_spectral_width_semantic_null(relpath):
    """Missing spectral width -> sigma + reach null with not_evaluated reason."""
    scen = scenario(relpath)
    disp = calculate_dispersion(scen, catalog())

    # D_total is computable (edge length 6.0 known, D(1300) = 3 resolved):
    # 3*6 = 18 ps/nm. But spectral_width_nm is null -> sigma and every
    # Δλ-dependent reach form are semantic nulls (never invented).
    assert disp.D_total_ps_nm == pytest.approx(18.0, rel=1e-9)
    assert disp.sigma_chromatic_ps is None
    assert disp.Lmax_dispersion_km is None
    assert disp.max_bit_rate_gbps is None
    assert any("spectral_width_nm" in reason for reason in disp.status_reasons)
    assert disp.status == "indeterminate"

    # Reach: no constraint can be evaluated (ambiguous FEC blocks attenuation;
    # null Δλ/bit rate block dispersion; no PMD threshold) -> null reach,
    # null limiting impairment, indeterminate — never feasible, never invented.
    reach = calculate_reach(scen, catalog())
    assert reach.max_unregenerated_reach_km is None
    assert reach.limiting_impairment is None
    assert reach.status == "indeterminate"
    assert constraint(reach, "attenuation").status == "not_evaluated"
    assert constraint(reach, "chromatic_dispersion").status == "not_evaluated"
    assert constraint(reach, "pmd").status == "not_evaluated"

    # PMD: the G.652 course profile carries no PMD coefficient and no
    # threshold exists -> delay null, feasibility not_evaluated (never pass).
    pmd = calculate_pmd(scen, catalog())
    assert pmd.pmd_delay_ps is None
    assert pmd.feasibility == "not_evaluated"


# --- Exam B Problem 2: 10 Gbps reach comparison (two arms, A0-1) ------------------


@pytest.mark.parametrize(
    "relpath,key",
    [
        ("exams/exam-b-10g-g652b-1310.yaml", "exam-b-p2-g652b-1310"),
        ("exams/exam-b-10g-g655-1550.yaml", "exam-b-p2-g655-1550"),
    ],
)
def test_exam_b_10g_profile_resolution_a011(relpath, key):
    """A0-11: conflicting G.655 sources stay separate.

    The Exam B arm must resolve to the dedicated exam-b profile (0.3 dB/km),
    NEVER the 0.35 backbone profile; the backbone scenarios (golden_t23.py)
    use 0.35. Assert the resolved profile identity + values on both arms.
    """
    scen = scenario(relpath)
    edge = scen.edges[0]
    assert edge.resolved is not None
    if key == "exam-b-p2-g655-1550":
        assert edge.fiber_profile_id == "course-g655-1550-exam-b"
        assert edge.resolved.attenuation_db_per_km == pytest.approx(0.3, rel=1e-9)
        assert edge.resolved.chromatic_dispersion_ps_nm_km == pytest.approx(
            5.0, rel=1e-9
        )
        assert edge.resolved.pmd_coefficient_ps_sqrt_km == pytest.approx(0.1, rel=1e-9)
    else:
        assert edge.fiber_profile_id == "course-g652b-1310"
        assert edge.resolved.attenuation_db_per_km == pytest.approx(0.4, rel=1e-9)
        assert edge.resolved.chromatic_dispersion_ps_nm_km == pytest.approx(
            2.0, rel=1e-9
        )
        assert edge.resolved.pmd_coefficient_ps_sqrt_km == pytest.approx(0.2, rel=1e-9)

    # The catalogue carries BOTH G.655@1550 profiles with different values —
    # they must never be conflated.
    cat = catalog()
    backbone = cat.fibers["course-g655-1550"]
    exam_b = cat.fibers["course-g655-1550-exam-b"]
    assert backbone.profile_id != exam_b.profile_id
    assert backbone.attenuation[0].value == pytest.approx(0.35, rel=1e-9)
    assert exam_b.attenuation[0].value == pytest.approx(0.3, rel=1e-9)


@pytest.mark.parametrize(
    "relpath,key",
    [
        ("exams/exam-b-10g-g652b-1310.yaml", "exam-b-p2-g652b-1310"),
        ("exams/exam-b-10g-g655-1550.yaml", "exam-b-p2-g655-1550"),
    ],
)
def test_exam_b_10g_reach_comparison(relpath, key):
    scen = scenario(relpath)

    # A0-6 attenuation reach: available_db = (-3 - (-25)) - 3 - 1 - 1 = 17.0;
    # fixed = 2*0.7 = 1.4; per_km = alpha + 0.05 aging + 0.1/5 splice rate.
    # 652B: 0.47 dB/km -> 15.6/0.47 = 33.1915 km; 655(exam-b): 0.37 -> 42.1622.
    reach = calculate_reach(scen, catalog())
    detail = reach.attenuation_detail
    assert detail is not None
    assert detail["available_db"] == pytest.approx(17.0, rel=1e-9)
    assert detail["fixed_db"] == pytest.approx(1.4, rel=1e-9)
    coeff_key = "total_attenuation_coefficient_db_per_km"
    assert detail["per_km_db"] == pytest.approx(value(key, coeff_key), rel=1e-9)
    assert_fixture_value(
        constraint(reach, "attenuation").value_km, key, "attenuation_reach_km"
    )
    # Splice-equivalent rate 0.1/5 = 0.02 dB/km (both fibers).
    from optical_engineering.models.attenuation import splice_rate_db_per_km

    assert splice_rate_db_per_km(0.1, 5.0) == pytest.approx(
        value(key, "splice_equivalent_attenuation_db_per_km"), rel=1e-9
    )

    # Chromatic dispersion reach: 440/(10*0.1*|D|) -> 220 km / 88 km.
    assert_fixture_value(
        constraint(reach, "chromatic_dispersion").value_km, key, "dispersion_reach_km"
    )

    # Limiting impairment = attenuation (33.19 < 220; 42.16 < 88).
    assert_fixture_value(reach.limiting_impairment, key, "limiting_impairment")
    assert_fixture_value(reach.max_unregenerated_reach_km, key, "attenuation_reach_km")

    # PMD: coefficients exist but NO allowable threshold in any source ->
    # feasibility not_evaluated, never pass/fail (plan §12.4). Edge lengths
    # are null (A0-5) -> route delay is a semantic null.
    pmd_c = constraint(reach, "pmd")
    assert pmd_c.status == "not_evaluated"
    assert_fixture_value(pmd_c.status, key, "pmd_feasibility")
    pmd = calculate_pmd(scen, catalog())
    assert pmd.pmd_delay_ps is None
    assert pmd.feasibility == "not_evaluated"

    # Informational PMD delay AT the attenuation reach (task requirement):
    # coeff * sqrt(reach) — pure-core evaluation at the golden reach.
    assert_fixture_value(
        pmd_delay_ps(
            0.2 if key.endswith("g652b-1310") else 0.1,
            float(value(key, "attenuation_reach_km")),
        ),
        key,
        "pmd_delay_at_attenuation_reach_ps",
    )

    # Assumed connector count must carry the load-time warning (plan §12.4).
    assert any(w.startswith("assumed_connector_count") for w in scen.warnings)
    assert scen.connectors["assumed"] is True

    # A0-5: null edge lengths -> budget fiber/physical losses are semantic
    # nulls; the length-independent available budget (A0-10) still computes:
    # -3 - (-25) = 22.0 dB.
    budget = calculate_power_budget(scen, catalog())
    assert budget.available_power_budget_db == pytest.approx(22.0, rel=1e-9)
    assert budget.fiber_loss_db is None
    assert budget.physical_loss_db is None
    assert budget.status == "indeterminate"
    assert any("length_km" in reason for reason in budget.status_reasons)


@pytest.mark.parametrize(
    "relpath,key",
    [
        ("exams/exam-b-10g-g652b-1310.yaml", "exam-b-p2-g652b-1310"),
        ("exams/exam-b-10g-g655-1550.yaml", "exam-b-p2-g655-1550"),
    ],
)
def test_exam_b_10g_connector_sensitivity_sweep(relpath, key):
    """Plan §8 P2 requirement: sensitivity at 0 and 4 connectors.

    Monotone decreasing reach as the (unspecified) connector count grows;
    the limiting impairment stays attenuation under all three counts.
    """
    scen = scenario(relpath)
    reaches = {}
    for count in (0, 2, 4):
        variant = scen if count == 2 else with_connectors(scen, count)
        reach = calculate_reach(variant, catalog())
        reaches[count] = constraint(reach, "attenuation").value_km
        assert reach.limiting_impairment == "attenuation"
        assert reach.status == "indeterminate"  # PMD never evaluated (no threshold)

    # Golden sweep values (independently derived):
    # 0 connectors: (22 - 0 - 5)/coeff; 4 connectors: (22 - 4*0.7 - 5)/coeff.
    assert reaches[0] == pytest.approx(
        float(value(key, "attenuation_reach_at_0_connectors_km")), rel=1e-9
    )
    assert reaches[2] == pytest.approx(
        float(value(key, "attenuation_reach_km")), rel=1e-9
    )
    assert reaches[4] == pytest.approx(
        float(value(key, "attenuation_reach_at_4_connectors_km")), rel=1e-9
    )
    # Monotonicity anchor (DERIVATION.md §8): strictly decreasing.
    assert reaches[0] > reaches[2] > reaches[4]
