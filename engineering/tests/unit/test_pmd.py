"""Unit tests: PMD — sqrt-law delay, declared RSS combination, threshold gating
(CONTRACTS §5.5, plan §12.4).

Core rules under test:
* PMD is NEVER pass/fail without an explicit allowable_delay_ps threshold;
* the arithmetic sum of mixed coefficients must NOT appear anywhere;
* mixed coefficients without a declared combination rule → null + reason.
"""

from __future__ import annotations

import math

import pytest

from optical_engineering.errors import UnitError
from optical_engineering.models import pmd
from optical_engineering.results import (
    EVALUATED,
    NOT_EVALUATED,
    STATUS_FEASIBLE,
    STATUS_INDETERMINATE,
    STATUS_INFEASIBLE,
)

from scenario_builders import make_edge, make_resolved, make_scenario

REL = 1e-9


# --- pure core: sqrt law ------------------------------------------------------------


def test_uniform_sqrt_law():
    # 0.2 ps/√km over a 6 km fixture span
    assert pmd.pmd_delay_ps(0.2, 6.0) == pytest.approx(0.4898979485566356, rel=REL)
    # exam G.652B at its attenuation reach (33.19148936170213 km)
    reach_652b = 15.6 / 0.47
    assert pmd.pmd_delay_ps(0.2, reach_652b) == pytest.approx(
        1.1522411095200888, rel=REL
    )
    # exam G.655 at its attenuation reach (42.16216216216216 km)
    reach_655 = 15.6 / 0.37
    assert pmd.pmd_delay_ps(0.1, reach_655) == pytest.approx(
        0.6493239727760108, rel=REL
    )


def test_delay_monotone_in_length_and_coefficient():
    assert pmd.pmd_delay_ps(0.2, 20.0) > pmd.pmd_delay_ps(0.2, 6.0)
    assert pmd.pmd_delay_ps(0.2, 6.0) > pmd.pmd_delay_ps(0.1, 6.0)


def test_sqrt_law_rejects_invalid():
    with pytest.raises(UnitError):
        pmd.pmd_delay_ps(-0.1, 6.0)  # negative coefficient
    with pytest.raises(UnitError):
        pmd.pmd_delay_ps(0.2, -6.0)  # negative length
    with pytest.raises(UnitError):
        pmd.pmd_delay_ps(float("inf"), 6.0)


# --- declared RSS combination --------------------------------------------------------


def test_rss_declared_mixed():
    # sqrt(0.2²×10 + 0.1²×20) — declared independent-span approximation
    expected = math.sqrt(0.2**2 * 10.0 + 0.1**2 * 20.0)
    assert pmd.rss_pmd_delay_ps([0.2, 0.1], [10.0, 20.0]) == pytest.approx(
        expected, rel=REL
    )
    # RSS is strictly smaller than the arithmetic sum of coefficient×length terms
    arithmetic = 0.2 * 10.0 + 0.1 * 20.0
    assert pmd.rss_pmd_delay_ps([0.2, 0.1], [10.0, 20.0]) < arithmetic


def test_rss_rejects_mismatched_lengths():
    with pytest.raises(UnitError):
        pmd.rss_pmd_delay_ps([0.2, 0.1], [10.0])


# --- wrapper: threshold gating and mixed-coefficient policy ---------------------------


def _mixed_pmd_scenario(combination_rule=None, allowable=None):
    return make_scenario(
        edges=(
            make_edge(
                "span-1",
                "TX",
                "J",
                length_km=10.0,
                resolved=make_resolved(pmd_coefficient_ps_sqrt_km=0.2),
            ),
            make_edge(
                "span-2",
                "J",
                "RX",
                length_km=20.0,
                resolved=make_resolved(pmd_coefficient_ps_sqrt_km=0.1),
            ),
        ),
        nodes=(
            {"id": "TX", "kind": "terminal"},
            {"id": "J", "kind": "junction"},
            {"id": "RX", "kind": "terminal"},
        ),
        pmd={"combination_rule": combination_rule, "allowable_delay_ps": allowable},
    )


def test_mixed_without_declaration_is_null_not_summed(catalog):
    result = pmd.calculate_pmd(_mixed_pmd_scenario(combination_rule=None), catalog)
    assert result.pmd_delay_ps is None
    assert result.combination_rule is None
    assert result.feasibility == NOT_EVALUATED
    assert result.status == STATUS_INDETERMINATE
    # the arithmetic sum of coefficients (0.2 + 0.1) must NOT appear
    # as a delay: pmd_delay_ps is null above — that IS the guarantee.
    assert any("mixed" in r or "arithmetic" in r for r in result.status_reasons)


def test_mixed_with_uniform_rule_declared_is_rejected(catalog):
    # a declared 'uniform' rule on mixed coefficients is rejected, never combined
    result = pmd.calculate_pmd(_mixed_pmd_scenario(combination_rule="uniform"), catalog)
    assert result.pmd_delay_ps is None
    assert result.feasibility == NOT_EVALUATED
    assert any("rejected" in r or "mixed" in r for r in result.status_reasons)


def test_mixed_with_rss_declared_computes(catalog):
    result = pmd.calculate_pmd(
        _mixed_pmd_scenario(combination_rule="rss_independent", allowable=5.0), catalog
    )
    expected = math.sqrt(0.2**2 * 10.0 + 0.1**2 * 20.0)
    assert result.pmd_delay_ps == pytest.approx(expected, rel=REL)
    assert result.combination_rule == "rss_independent"
    assert result.feasibility == EVALUATED
    assert result.status == STATUS_FEASIBLE  # 0.49 ps ≤ 5 ps


def test_no_threshold_never_pass(catalog):
    # uniform coefficients but NO allowable_delay_ps → feasibility not_evaluated,
    # status indeterminate — never pass (plan §12.4)
    scenario = make_scenario(
        edges=(
            make_edge(
                length_km=6.0, resolved=make_resolved(pmd_coefficient_ps_sqrt_km=0.2)
            ),
        ),
        pmd={"combination_rule": "uniform", "allowable_delay_ps": None},
    )
    result = pmd.calculate_pmd(scenario, catalog)
    assert result.pmd_delay_ps == pytest.approx(0.4898979485566356, rel=REL)
    assert result.combination_rule == "uniform"
    assert result.allowable_delay_ps is None
    assert result.feasibility == NOT_EVALUATED
    assert result.status == STATUS_INDETERMINATE
    assert any("threshold" in r for r in result.status_reasons)


def test_threshold_feasible_and_infeasible(catalog):
    scenario = make_scenario(
        edges=(
            make_edge(
                length_km=6.0, resolved=make_resolved(pmd_coefficient_ps_sqrt_km=0.2)
            ),
        ),
        pmd={"combination_rule": "uniform", "allowable_delay_ps": 1.0},
    )
    result = pmd.calculate_pmd(scenario, catalog)
    assert result.feasibility == EVALUATED
    assert result.status == STATUS_FEASIBLE

    tight = make_scenario(
        edges=(
            make_edge(
                length_km=6.0, resolved=make_resolved(pmd_coefficient_ps_sqrt_km=0.2)
            ),
        ),
        pmd={"combination_rule": "uniform", "allowable_delay_ps": 0.1},
    )
    result_tight = pmd.calculate_pmd(tight, catalog)
    assert result_tight.status == STATUS_INFEASIBLE
    assert any("constraint_violated" in r for r in result_tight.status_reasons)


def test_boundary_delay_equals_threshold_is_feasible(catalog):
    # sigma/delay <= allowable → feasible (boundary inclusive)
    scenario = make_scenario(
        edges=(
            make_edge(
                length_km=25.0, resolved=make_resolved(pmd_coefficient_ps_sqrt_km=0.2)
            ),
        ),
        pmd={"combination_rule": "uniform", "allowable_delay_ps": 1.0},
    )
    result = pmd.calculate_pmd(scenario, catalog)
    assert result.pmd_delay_ps == pytest.approx(1.0, rel=REL)
    assert result.status == STATUS_FEASIBLE


def test_missing_coefficient_is_not_evaluated(catalog):
    scenario = make_scenario(
        edges=(
            make_edge(
                length_km=6.0, resolved=make_resolved(pmd_coefficient_ps_sqrt_km=None)
            ),
        ),
    )
    result = pmd.calculate_pmd(scenario, catalog)
    assert result.pmd_delay_ps is None
    assert result.feasibility == NOT_EVALUATED
    assert result.status == STATUS_INDETERMINATE
