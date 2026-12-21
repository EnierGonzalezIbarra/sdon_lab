"""Wavelength-aware resolution: exact / declared-linear / absent; never extrapolate."""

from __future__ import annotations

import pytest
import yaml

from optical_engineering.errors import ProfileSchemaError, WavelengthRangeError
from optical_engineering.profile import parse_fiber_profile, resolve_fiber_properties


def test_exact_point(catalog):
    profile = catalog.fibers["course-g652"]
    resolved = resolve_fiber_properties(profile, 1300.0)
    assert resolved.attenuation_db_per_km == 0.4
    assert resolved.chromatic_dispersion_ps_nm_km == 3.0
    assert resolved.resolution["attenuation"].method == "exact"
    assert resolved.resolution["dispersion"].method == "exact"
    # source points preserved in the trace
    assert (
        resolved.resolution["attenuation"].contributing_points[0].wavelength_nm
        == 1300.0
    )


def test_declared_linear_interpolation_between_bracketing_points(catalog):
    # course-g652: D = 3.0@1300, 20.0@1550, interpolation: linear.
    profile = catalog.fibers["course-g652"]
    resolved = resolve_fiber_properties(profile, 1425.0)  # exact midpoint
    assert resolved.resolution["dispersion"].method == "linear_interpolation"
    assert resolved.chromatic_dispersion_ps_nm_km == pytest.approx(11.5)
    # per-property resolution (A0-2): attenuation has only a 1300 nm point, so at
    # 1425 nm there is no bracket -> 'absent', NOT an error and NOT interpolated.
    assert resolved.attenuation_db_per_km is None
    assert resolved.resolution["attenuation"].method == "absent"


def test_out_of_coverage_raises(catalog):
    profile = catalog.fibers["course-g652b-1310"]  # coverage [1280, 1340]
    with pytest.raises(WavelengthRangeError) as excinfo:
        resolve_fiber_properties(profile, 1550.0)
    assert "wavelength_out_of_coverage" in str(excinfo.value)


def test_no_extrapolation_beyond_coverage_even_with_interpolation(catalog):
    profile = catalog.fibers[
        "course-g652"
    ]  # coverage [1280,1580], interpolation linear
    with pytest.raises(WavelengthRangeError) as excinfo:
        resolve_fiber_properties(profile, 1600.0)  # beyond coverage
    assert "wavelength_out_of_coverage" in str(excinfo.value)


def test_absent_property_resolves_absent(catalog):
    profile = catalog.fibers["course-smf-1550"]  # carries no attenuation data
    resolved = resolve_fiber_properties(profile, 1550.0)
    assert resolved.attenuation_db_per_km is None
    assert resolved.resolution["attenuation"].method == "absent"
    assert resolved.chromatic_dispersion_ps_nm_km == 17.0  # dispersion IS present


def test_in_coverage_without_supporting_point_is_absent(catalog):
    # course-g652 attenuation is declared only at 1300 nm. 1550 nm is INSIDE the
    # declared coverage but has no point and no bracketing pair. Per amendment
    # A0-2 WavelengthRangeError fires ONLY outside coverage, so this resolves
    # 'absent' (value None) rather than extrapolating or failing. This is exactly
    # the t23-p1a-1550nm dispersion-only scenario case.
    profile = catalog.fibers["course-g652"]
    resolved = resolve_fiber_properties(profile, 1550.0)
    assert resolved.attenuation_db_per_km is None
    assert resolved.resolution["attenuation"].method == "absent"
    assert resolved.chromatic_dispersion_ps_nm_km == 20.0  # exact at 1550


def test_scalar_pmd_resolves_to_its_value(catalog):
    profile = catalog.fibers["course-g652b-1310"]  # pmd_coefficient 0.2 ps/sqrt-km
    resolved = resolve_fiber_properties(profile, 1310.0)
    assert resolved.pmd_coefficient_ps_sqrt_km == 0.2
    assert resolved.resolution["pmd"].source_value == 0.2


def test_non_monotonic_fixture_rejected(fixture_text):
    doc = yaml.safe_load(fixture_text("non-monotonic-samples-fiber.yaml"))
    with pytest.raises(ProfileSchemaError) as excinfo:
        parse_fiber_profile(doc)
    assert "non_monotonic_samples" in str(excinfo.value)


def test_duplicate_wavelength_fixture_rejected(fixture_text):
    doc = yaml.safe_load(fixture_text("duplicate-point-fiber.yaml"))
    with pytest.raises(ProfileSchemaError) as excinfo:
        parse_fiber_profile(doc)
    assert "duplicate_point" in str(excinfo.value)


def test_undeclared_interpolation_with_bracketing_points_rejected(fixture_text):
    profile = parse_fiber_profile(
        yaml.safe_load(fixture_text("interpolation-undeclared-fiber.yaml"))
    )
    with pytest.raises(WavelengthRangeError) as excinfo:
        resolve_fiber_properties(
            profile, 1400.0
        )  # bracketed 1300/1550, interpolation null
    assert "interpolation_undeclared" in str(excinfo.value)
