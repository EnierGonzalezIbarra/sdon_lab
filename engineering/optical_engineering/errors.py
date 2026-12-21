"""Frozen error taxonomy for the optical link-engineering subsystem.

A0-owned contract file (engineering/CONTRACTS.md §8). Specialists import from
here and NEVER edit it. House rule (topology/converters/canonical.py style):
every exception message is prefixed with its rule class so negative tests can
assert the class that fired, e.g.::

    raise ProfileSchemaError("bad_units: attenuation unit must be dB/km")

CLI mapping (CONTRACTS.md §8): input/schema/route/unit/profile errors exit 2;
``indeterminate`` engineering outcomes exit 0 (status in output — a computation
error is NOT an engineering infeasibility); unexpected internal errors exit 1.
"""

from __future__ import annotations


class OpticalEngineeringError(Exception):
    """Base class for every engineering-subsystem error."""


# --- profile / catalogue ----------------------------------------------------


class ProfileError(OpticalEngineeringError):
    """Fiber/component profile load, schema or resolution failure."""


class ProfileNotFoundError(ProfileError):
    """Requested profile_id does not exist in the catalogue."""


class ProfileSchemaError(ProfileError):
    """Profile document violates the profile schema.

    Rule-class prefixes: bad_units, impossible_range, duplicate_point,
    non_monotonic_samples, unsupported_schema_version, missing_field, ...
    """


class ProvenanceError(ProfileError):
    """Provenance record missing, invalid category, or missing citation fields.

    Rule-class prefixes: missing_source, invalid_source_category,
    missing_revision, missing_url, synthetic_without_note, ...
    """


class WavelengthRangeError(ProfileError):
    """Requested wavelength outside declared coverage; never extrapolated.

    Rule-class prefixes: wavelength_out_of_coverage, interpolation_undeclared.
    """


# --- scenario ---------------------------------------------------------------


class ScenarioError(OpticalEngineeringError):
    """Scenario document validation failure."""


class ScenarioSchemaError(ScenarioError):
    """Scenario violates the scenario schema.

    Rule-class prefixes: unsupported_schema_version, missing_field,
    invalid_policy, fec_ambiguous_unhandled, ...
    """


class RouteError(ScenarioError):
    """Route graph invalid (dangling endpoint, duplicate edge, disconnected).

    Rule-class prefixes: dangling_node, duplicate_edge, endpoint_mismatch,
    route_disconnected, cycle_not_allowed, ...
    """


class UnknownProfileReferenceError(ScenarioError):
    """Scenario references a fiber/component profile that is not in the catalogue.

    Rule-class prefixes: unknown_fiber_profile, unknown_component_profile.
    """


# --- units ------------------------------------------------------------------


class UnitError(OpticalEngineeringError):
    """Invalid numeric input or unit handling failure.

    Rule-class prefixes: nan_value, infinity_value, bool_as_number,
    negative_length, unknown_unit, non_physical_value, ...
    """


# --- calculation ------------------------------------------------------------


class CalculationError(OpticalEngineeringError):
    """A calculation was requested with structurally missing/invalid inputs.

    NOTE: a missing *physical* impairment input (e.g. no PMD threshold) is NOT
    this error — it produces a ``not_evaluated`` status in the result
    (CONTRACTS.md §5.1). This error is for malformed calculation requests.

    Rule-class prefixes: missing_required_input, invalid_solver_input, ...
    """


__all__ = [
    "OpticalEngineeringError",
    "ProfileError",
    "ProfileNotFoundError",
    "ProfileSchemaError",
    "ProvenanceError",
    "WavelengthRangeError",
    "ScenarioError",
    "ScenarioSchemaError",
    "RouteError",
    "UnknownProfileReferenceError",
    "UnitError",
    "CalculationError",
]
