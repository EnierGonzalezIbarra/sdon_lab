"""Golden pytest — cross-scenario property anchors (TASK-LE-004, gate G4).

A5-owned. The anchors below are recorded in fixtures/golden/expected-values.json
(`cross_scenario_property_anchors`) and DERIVATION.md §8. They assert the
invariants the course goldens imply — higher loss cannot increase
power-limited reach; increased dispersion / spectral width / bit rate cannot
improve chromatic reach; signed DCF cancels where per-segment abs would not.

All values are evaluated through A2's real engines (scenario wrappers and
pure cores) on the landed scenario data; expected anchors are the fixture's
independently derived numbers.
"""

from __future__ import annotations

import pytest

from golden_support import catalog, constraint, scenario, value
from optical_engineering.compensation import calculate_compensation
from optical_engineering.models.chromatic_dispersion import dispersion_reach_km
from optical_engineering.reach import calculate_reach


def test_higher_loss_cannot_increase_power_limited_reach():
    """Exam B P2: identical power budget, higher total coefficient -> shorter
    attenuation reach. 0.47 dB/km (G.652B) vs 0.37 dB/km (G.655 exam-b):
    33.19 km < 42.16 km (fixture anchors)."""
    g652b = calculate_reach(scenario("exams/exam-b-10g-g652b-1310.yaml"), catalog())
    g655 = calculate_reach(scenario("exams/exam-b-10g-g655-1550.yaml"), catalog())
    reach_652b = constraint(g652b, "attenuation").value_km
    reach_655 = constraint(g655, "attenuation").value_km
    assert reach_652b == pytest.approx(
        float(value("exam-b-p2-g652b-1310", "attenuation_reach_km")), rel=1e-9
    )
    assert reach_655 == pytest.approx(
        float(value("exam-b-p2-g655-1550", "attenuation_reach_km")), rel=1e-9
    )
    # Same available/fixed budget on both arms (A0-6 detail):
    assert g652b.attenuation_detail["available_db"] == pytest.approx(
        g655.attenuation_detail["available_db"], rel=1e-9
    )
    assert g652b.attenuation_detail["fixed_db"] == pytest.approx(
        g655.attenuation_detail["fixed_db"], rel=1e-9
    )
    # Higher coefficient -> strictly shorter reach:
    assert g652b.attenuation_detail["per_km_db"] > g655.attenuation_detail["per_km_db"]
    assert reach_652b < reach_655


def test_increased_bit_rate_cannot_improve_chromatic_reach():
    """P2 -> P3: bit rate 0.622 -> 2.5 Gbps at fixed Δλ = 2 nm, |D| = 3 dropped
    the dispersion reach from 117.90 km to 29.33 km (fixture anchors)."""
    p2 = calculate_reach(scenario("course/t23-p2-g653-50km.yaml"), catalog())
    p3 = calculate_reach(scenario("course/t23-p3-g653-2p5g.yaml"), catalog())
    reach_p2 = constraint(p2, "chromatic_dispersion").value_km
    reach_p3 = constraint(p3, "chromatic_dispersion").value_km
    assert reach_p2 == pytest.approx(
        float(value("t23-p2", "dispersion_reach_km")), rel=1e-9
    )
    assert reach_p3 == pytest.approx(
        float(value("t23-p3", "dispersion_reach_km")), rel=1e-9
    )
    assert reach_p3 < reach_p2


def test_increased_dispersion_cannot_improve_chromatic_reach():
    """Exam B P2: |D| 2 -> 5 ps/(nm·km) at 10 Gbps, Δλ = 0.1 dropped reach
    220 -> 88 km (fixture anchors)."""
    g652b = calculate_reach(scenario("exams/exam-b-10g-g652b-1310.yaml"), catalog())
    g655 = calculate_reach(scenario("exams/exam-b-10g-g655-1550.yaml"), catalog())
    assert constraint(g652b, "chromatic_dispersion").value_km == pytest.approx(
        float(value("exam-b-p2-g652b-1310", "dispersion_reach_km")), rel=1e-9
    )
    assert constraint(g655, "chromatic_dispersion").value_km == pytest.approx(
        float(value("exam-b-p2-g655-1550", "dispersion_reach_km")), rel=1e-9
    )
    assert (
        constraint(g655, "chromatic_dispersion").value_km
        < constraint(g652b, "chromatic_dispersion").value_km
    )


def test_increased_spectral_width_cannot_improve_chromatic_reach():
    """Reach ∝ 1/Δλ at fixed B, D: 440/(2.5*0.1*5) = 352 km vs
    440/(2.5*0.2*5) = 176 km — widening the laser spectrum strictly shortens
    the chromatic reach (pure-core evaluation of the frozen course form)."""
    assert dispersion_reach_km(2.5, 0.1, 5.0) == pytest.approx(352.0, rel=1e-9)
    assert dispersion_reach_km(2.5, 0.2, 5.0) == pytest.approx(176.0, rel=1e-9)
    assert dispersion_reach_km(2.5, 0.2, 5.0) < dispersion_reach_km(2.5, 0.1, 5.0)


def test_signed_dcf_cancels_where_per_segment_abs_would_not():
    """T2.3 P5: signed accumulation gives residual exactly 0.0 (fixture abs
    1e-9); a per-segment-abs implementation would give |293.75| + |-293.75|
    = 587.5 ps·nm/km — the forbidden convention (plan §5.4)."""
    comp = calculate_compensation(scenario("course/t23-p5-smf-dcf.yaml"), catalog())
    residual = comp.residual_dispersion_ps_nm
    assert residual == pytest.approx(
        float(value("t23-p5", "residual_signed_dispersion_ps_nm")), abs=1e-9
    )
    assert abs(residual) < 1.0  # nowhere near the 587.5 abs-per-segment artifact
    per_segment_abs_artifact = abs(17.0 * comp.L_smf_km) + abs(-80.0 * comp.L_dcf_km)
    assert per_segment_abs_artifact == pytest.approx(587.5, rel=1e-9)
