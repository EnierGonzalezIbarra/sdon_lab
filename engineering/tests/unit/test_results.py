"""Unit tests: result envelope, canonical serialisation, determinism
(CONTRACTS §5.9/§10.2).

Every result carries the §5.9 provenance envelope; identical computations
yield byte-identical canonical JSON except the declared ``timestamp_utc``
field. Rounding is presentation-only (A3) — these tests compare full floats.
"""

from __future__ import annotations

import dataclasses
import json

import pytest

from optical_engineering.budget import calculate_power_budget
from optical_engineering.compensation import calculate_compensation
from optical_engineering.models.chromatic_dispersion import calculate_dispersion
from optical_engineering.models.pmd import calculate_pmd
from optical_engineering.reach import calculate_reach
from optical_engineering.repeaters import calculate_repeater_plan
from optical_engineering.results import (
    canonical_result_json,
    result_to_dict,
)

from scenario_builders import make_edge, make_resolved, make_scenario

ENVELOPE_KEYS = {
    "engine_version",
    "scenario_id",
    "scenario_sha256",
    "profile_ids",
    "profile_sha256",
    "models",
    "resolved_inputs",
    "assumptions",
    "warnings",
    "timestamp_utc",
    "units",
}

#: Every frozen result type the six public calculators can return.
RESULT_TYPES = (
    "PowerBudgetResult",
    "DispersionResult",
    "PMDResult",
    "ReachResult",
    "CompensationResult",
    "RepeaterPlan",
)


def _full_scenario():
    """A scenario that exercises every calculator without raising."""
    return make_scenario(
        scenario_id="unit-envelope",
        operating_point={
            "transmitter_power_dbm": -3.0,
            "receiver_sensitivity_dbm": -38.0,
            "wavelength_nm": 1550.0,
            "spectral_width_nm": 2.0,
            "bit_rate_gbps": 0.622,
            "bit_rate_bps": 0.622e9,
        },
        edges=(
            make_edge(
                "span-1",
                "TX",
                "RX",
                length_km=50.0,
                resolved=make_resolved(
                    attenuation_db_per_km=0.35,
                    chromatic_dispersion_ps_nm_km=3.0,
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
        pmd={"combination_rule": "uniform", "allowable_delay_ps": 1.0},
    )


def _compensation_scenario():
    scenario = _full_scenario()
    return make_scenario(
        **{
            **scenario.__dict__,
            "edges": (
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
            "nodes": (
                {"id": "TX", "kind": "terminal"},
                {"id": "J", "kind": "junction"},
                {"id": "RX", "kind": "terminal"},
            ),
            "dispersion_budget": {
                "max_pulse_broadening_ps": 25.0,
                "max_residual_dispersion_ps_nm": None,
            },
            "compensation": {"mode": "solve_smf_then_dcf_zero_residual"},
        }
    )


def _repeater_scenario():
    scenario = _full_scenario()
    return make_scenario(
        **{
            **scenario.__dict__,
            "repeaters": (
                {
                    "kind": "edfa",
                    "node": None,
                    "component_profile_id": "edfa-course-example",
                    "proposed_gain_db": (25.0,),
                    "course_required_gain_db": 21.0,
                    "course_required_gain_provenance": "unit test claim",
                },
            ),
        }
    )


def _all_results(catalog):
    return {
        "PowerBudgetResult": calculate_power_budget(_full_scenario(), catalog),
        "DispersionResult": calculate_dispersion(_full_scenario(), catalog),
        "PMDResult": calculate_pmd(_full_scenario(), catalog),
        "ReachResult": calculate_reach(_full_scenario(), catalog),
        "CompensationResult": calculate_compensation(_compensation_scenario(), catalog),
        "RepeaterPlan": calculate_repeater_plan(_repeater_scenario(), catalog),
    }


def test_every_result_type_is_covered(catalog):
    results = _all_results(catalog)
    assert sorted(results) == sorted(RESULT_TYPES)


def test_result_to_dict_is_canonical_json_safe(catalog):
    for name, result in _all_results(catalog).items():
        as_dict = result_to_dict(result)
        assert isinstance(as_dict, dict)
        # canonical house serialisation must succeed on the output
        text = json.dumps(
            as_dict, sort_keys=True, separators=(",", ":"), ensure_ascii=True
        )
        assert json.loads(text) == as_dict


def test_every_result_carries_the_section_5_9_envelope(catalog):
    for name, result in _all_results(catalog).items():
        provenance = result.provenance
        missing = ENVELOPE_KEYS - set(provenance)
        assert not missing, f"{name} provenance missing {missing}"
        assert provenance["engine_version"] == "1.0.0"
        assert provenance["scenario_id"] == result.scenario_id
        assert isinstance(provenance["models"], list) and provenance["models"]
        for model in provenance["models"]:
            assert set(model) == {"formula_id", "model_version"}
        assert provenance["units"]  # canonical unit map present


def test_determinism_except_timestamp(catalog):
    # identical inputs → byte-identical canonical JSON except provenance.timestamp_utc
    first = _all_results(catalog)
    second = _all_results(catalog)
    for name in RESULT_TYPES:
        a = result_to_dict(first[name])
        b = result_to_dict(second[name])
        ts_a = a["provenance"].pop("timestamp_utc")
        ts_b = b["provenance"].pop("timestamp_utc")
        assert a == b, f"{name} is not deterministic"
        # byte-identity of the canonical serialisation, modulo the timestamp
        ja = canonical_result_json(first[name]).replace(ts_a, "")
        jb = canonical_result_json(second[name]).replace(ts_b, "")
        assert ja == jb, f"{name} canonical JSON is not byte-identical"


def test_result_to_dict_rejects_non_results():
    with pytest.raises(TypeError):
        result_to_dict({"not": "a result"})
    with pytest.raises(TypeError):
        result_to_dict(42)


def test_results_are_frozen_dataclasses():
    from optical_engineering import results as results_module

    for name in RESULT_TYPES:
        cls = getattr(results_module, name)
        assert dataclasses.is_dataclass(cls)
        assert cls.__dataclass_params__.frozen, f"{name} must be frozen"
        fields = {f.name for f in dataclasses.fields(cls)}
        assert "status" in fields and "scenario_id" in fields
