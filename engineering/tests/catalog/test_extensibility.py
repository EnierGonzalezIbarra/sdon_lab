"""G2 keystone: adding a profile is DATA + tests only — zero code changes.

A brand-new fiber profile (synthetic G.655 variant at 0.32 dB/km / D 4.5, values
differing from every existing profile) is written into an isolated catalogue and
must load and resolve using ONLY existing schema fields.
"""

from __future__ import annotations

from optical_engineering.profile import resolve_fiber_properties

NEW_PROFILE = """\
fiber_profile_schema_version: 1
profile_id: synthetic-g655-variant
display_name: "Synthetic G.655 variant (extensibility proof)"
standard:
  organization: ITU-T
  recommendation: G.655
  variant: null
fiber_class: single-mode
wavelength_coverage_nm: [1530.0, 1570.0]
spectral_properties:
  interpolation: linear
  attenuation_db_per_km:
    - {wavelength_nm: 1540.0, value: 0.32, basis: course_input}
    - {wavelength_nm: 1560.0, value: 0.34, basis: course_input}
  chromatic_dispersion_ps_nm_km:
    - {wavelength_nm: 1550.0, value: 4.5, basis: course_input}
provenance:
  - id: prov-ext
    source_type: synthetic
    title: "Synthetic extensibility proof profile"
    extraction_note: "invented study values; proves data-only profile addition"
    access_date: "2026-12-21"
limitations:
  - "synthetic; data-only addition proof; not normative"
"""


def test_new_profile_loads_and_resolves_with_zero_code_changes(tmp_catalog):
    catalog = tmp_catalog({"fibers/synthetic-g655-variant.yaml": NEW_PROFILE})
    profile = catalog.fibers["synthetic-g655-variant"]

    # exact point at 1550 nm dispersion
    resolved = resolve_fiber_properties(profile, 1550.0)
    assert resolved.chromatic_dispersion_ps_nm_km == 4.5
    # attenuation bracketed at 1550 (1540/1560) with declared linear interpolation
    assert resolved.resolution["attenuation"].method == "linear_interpolation"
    assert resolved.attenuation_db_per_km == 0.33  # midpoint of 0.32 and 0.34


def test_new_profile_values_differ_from_every_real_profile(tmp_catalog, catalog):
    isolated = tmp_catalog({"fibers/synthetic-g655-variant.yaml": NEW_PROFILE})
    new = isolated.fibers["synthetic-g655-variant"]
    new_values = {point.value for point in new.attenuation} | {
        point.value for point in new.chromatic_dispersion
    }
    real_values = set()
    for fiber in catalog.fibers.values():
        real_values |= {point.value for point in fiber.attenuation}
        real_values |= {point.value for point in fiber.chromatic_dispersion}
    # 0.32 / 0.34 / 4.5 appear in no existing profile
    assert not (new_values & real_values)
