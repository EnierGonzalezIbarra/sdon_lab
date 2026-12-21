"""In-memory ValidatedScenario builders for A2 unit tests.

The brief's test rule: wrapper tests build in-memory ``ValidatedScenario``
instances directly from A1's frozen dataclasses — NO YAML loading. The REAL
catalogue fixture (parent conftest) backs component/profile-hash lookups;
edges carry ``fiber_profile_id=None`` where fiber identity is irrelevant to
the formula under test (the engine never branches on fiber identity anyway).

Plain module (not conftest): pytest puts this directory on sys.path, so test
modules import it as ``from scenario_builders import ...``.
"""

from __future__ import annotations

from typing import Any

from optical_engineering.graph import RouteEdge
from optical_engineering.profile import ResolvedFiberProperties
from optical_engineering.scenario import ValidatedScenario


def make_resolved(
    *,
    wavelength_nm: float = 1550.0,
    attenuation_db_per_km: float | None = None,
    chromatic_dispersion_ps_nm_km: float | None = None,
    pmd_coefficient_ps_sqrt_km: float | None = None,
) -> ResolvedFiberProperties:
    """Resolved fiber properties at a wavelength (empty resolution traces)."""
    return ResolvedFiberProperties(
        wavelength_nm=wavelength_nm,
        attenuation_db_per_km=attenuation_db_per_km,
        chromatic_dispersion_ps_nm_km=chromatic_dispersion_ps_nm_km,
        pmd_coefficient_ps_sqrt_km=pmd_coefficient_ps_sqrt_km,
        resolution={},
    )


def make_edge(
    edge_id: str = "span-1",
    from_node: str = "TX",
    to_node: str = "RX",
    *,
    length_km: float | None = 50.0,
    resolved: ResolvedFiberProperties | None = None,
    fiber_profile_id: str | None = None,
) -> RouteEdge:
    return RouteEdge(
        id=edge_id,
        from_node=from_node,
        to_node=to_node,
        fiber_profile_id=fiber_profile_id,
        length_km=length_km,
        resolved=resolved,
    )


def make_scenario(**overrides: Any) -> ValidatedScenario:
    """Build a minimal valid in-memory scenario; override any field."""
    fields: dict[str, Any] = {
        "scenario_schema_version": 1,
        "scenario_id": "unit-test-scenario",
        "purpose": "A2 unit-test in-memory scenario",
        "description": "Built directly from A1's frozen dataclasses (no YAML).",
        "provenance": (),
        "operating_point": {
            "transmitter_power_dbm": None,
            "wavelength_nm": 1550.0,
            "spectral_width_nm": None,
            "bit_rate_gbps": None,
            "bit_rate_bps": None,
            "receiver_sensitivity_dbm": None,
            "required_ber": None,
        },
        "source": "TX",
        "destination": "RX",
        "nodes": ({"id": "TX", "kind": "terminal"}, {"id": "RX", "kind": "terminal"}),
        "edges": (make_edge(),),
        "connectors": {
            "count": 0,
            "loss_db_each": 0.0,
            "component_profile_id": None,
            "assumed": False,
        },
        "splices": {
            "policy": "explicit_count",
            "count": 0,
            "loss_db_each": 0.0,
            "reel_length_km": None,
        },
        "splitters": (),
        "other_passive": (),
        "reserves": {
            "fiber_aging_db_per_km": 0.0,
            "equipment_aging_db": 0.0,
            "isi_penalty_db": 0.0,
            "safety_margin_db": 0.0,
        },
        "fec": None,
        "calculation_policy": "course_compatible",
        "dispersion_budget": {
            "max_pulse_broadening_ps": None,
            "max_residual_dispersion_ps_nm": None,
        },
        "pmd": {"combination_rule": "uniform", "allowable_delay_ps": None},
        "repeaters": (),
        "assumptions": (),
        "warnings": (),
        "scenario_sha256": "0" * 64,
        "profile_sha256": {},
        "compensation": None,
    }
    operating_point = dict(fields["operating_point"])
    operating_point.update(overrides.pop("operating_point", {}))
    fields["operating_point"] = operating_point
    reserves = dict(fields["reserves"])
    reserves.update(overrides.pop("reserves", {}))
    fields["reserves"] = reserves
    fields.update(overrides)
    return ValidatedScenario(**fields)


