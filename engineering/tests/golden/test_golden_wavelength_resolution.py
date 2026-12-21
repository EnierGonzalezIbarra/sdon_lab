"""Golden pytest — wavelength resolution behaviour (TASK-LE-004, gate G4).

A5-owned read-only use of A1's resolver through the scenario loader:

* every landed scenario resolves its edges at the declared exercise wavelength
  to EXACTLY the course/exam values (no interpolation occurs anywhere in the
  landed set — plan §12: course profiles declare exactly the exercise
  wavelengths as points);
* a scenario requesting a wavelength OUTSIDE a referenced profile's coverage
  is REJECTED with the frozen WavelengthRangeError (never extrapolated, never
  substituted with another fiber/window);
* interpolation is only ever possible where a profile DECLARES
  ``interpolation: linear`` AND the request is bracketed by declared points;
  an in-coverage request with no supporting data resolves 'absent' (None),
  never a silent carry-over of a far-away point (amendment A0-2).

Negative wavelength tests against synthetic profiles belong to A1's catalog
suite; this module only pins the golden-side resolution contract.
"""

from __future__ import annotations

import pytest

from golden_support import ALL_LANDED_SCENARIOS, _SCENARIOS_DIR, scenario
from optical_engineering.errors import WavelengthRangeError
from optical_engineering.profile import resolve_fiber_properties

#: declared exercise values per landed scenario (file -> expected resolution)
EXPECTED_RESOLUTION = {
    "course/t23-p1a-1300nm.yaml": (1300.0, None, 3.0),
    "course/t23-p1a-1550nm.yaml": (1550.0, None, 20.0),
    "course/t23-p1b-50km.yaml": (1300.0, None, 3.0),
    "course/t23-p2-g653-50km.yaml": (1550.0, 0.35, 3.0),
    "course/t23-p3-g653-2p5g.yaml": (1550.0, 0.35, 3.0),
    "course/t23-p4-g655-700km.yaml": (1550.0, 0.35, 5.0),
    "exams/exam-v-g655-700km.yaml": (1550.0, 0.35, 5.0),
    "exams/exam-b-pon-6km.yaml": (1300.0, 0.4, 3.0),
    "exams/exam-v-pon-6km.yaml": (1300.0, 0.4, 3.0),
    "exams/exam-b-10g-g652b-1310.yaml": (1310.0, 0.4, 2.0),
    "exams/exam-b-10g-g655-1550.yaml": (1550.0, 0.3, 5.0),
    # T2.3 P5: SMF +17 / DCF -80 signed pair; BOTH profiles carry NO
    # attenuation (amendment A0-2 'absent') — checked per edge below.
    "course/t23-p5-smf-dcf.yaml": (1550.0, None, None),
}

#: P5 signed per-edge dispersion (A0-11-style separate profiles; per-segment
#: abs summation is forbidden downstream — pinned in golden_property_anchors.py)
P5_EDGE_DISPERSION = {0: 17.0, 1: -80.0}


@pytest.mark.parametrize("relpath", sorted(EXPECTED_RESOLUTION))
def test_landed_scenarios_resolve_exact_exercise_points(relpath):
    """Resolution is exact-point at the declared exercise wavelength for
    every landed scenario (A0-2: attenuation may be absent, dispersion
    present; never substituted)."""
    scen = scenario(relpath)
    wavelength = scen.operating_point["wavelength_nm"]
    for index, edge in enumerate(scen.edges):
        assert edge.resolved is not None
        assert edge.resolved.wavelength_nm == wavelength
        if relpath == "course/t23-p5-smf-dcf.yaml":
            assert edge.resolved.chromatic_dispersion_ps_nm_km == pytest.approx(
                P5_EDGE_DISPERSION[index], rel=1e-9
            )
            assert edge.resolved.attenuation_db_per_km is None  # absent (A0-2)
            continue
        _, expected_atten, expected_disp = EXPECTED_RESOLUTION[relpath]
        if expected_atten is not None:
            assert edge.resolved.attenuation_db_per_km == pytest.approx(
                expected_atten, rel=1e-9
            )
        if expected_disp is not None:
            assert edge.resolved.chromatic_dispersion_ps_nm_km == pytest.approx(
                expected_disp, rel=1e-9
            )


def test_no_landed_scenario_needs_interpolation():
    """Plan §12: course profiles declare exactly the exercise wavelengths;
    no landed scenario requests an intermediate wavelength, so no trace in
    the landed set may carry linear_interpolation."""
    for relpath in ALL_LANDED_SCENARIOS:
        scen = scenario(relpath)
        for edge in scen.edges:
            assert edge.resolved is not None
            resolution = edge.resolved.resolution  # dict: attenuation|dispersion|pmd
            for trace_name in ("attenuation", "dispersion", "pmd"):
                trace = resolution.get(trace_name)
                if trace is not None:
                    assert trace.method != "linear_interpolation", (
                        f"{relpath}: interpolation leaked into a landed scenario"
                    )


def test_out_of_coverage_wavelength_is_rejected(tmp_path):
    """A scenario asking for G.652B@1310 profile (coverage [1280, 1340]) at
    1550 nm must raise WavelengthRangeError — never extrapolate, never
    substitute another window/fiber (CONTRACTS §6).

    The probe document is the landed exam-b-10g-g652b-1310.yaml with ONLY the
    operating wavelength changed (text edit of the real file; the temporary
    probe is written to tmp_path, never into engineering/scenarios/).
    """
    from optical_engineering.scenario import load_scenario

    source = (_SCENARIOS_DIR / "exams" / "exam-b-10g-g652b-1310.yaml").read_text(
        encoding="utf-8"
    )
    assert "wavelength_nm: 1310.0" in source
    probe_text = source.replace("wavelength_nm: 1310.0", "wavelength_nm: 1550.0")
    probe_text = probe_text.replace(
        "scenario_id: exam-b-10g-g652b-1310",
        "scenario_id: golden-oob-wavelength-probe",
    )

    path = tmp_path / "golden-oob-wavelength-probe.yaml"
    path.write_text(probe_text, encoding="utf-8")
    with pytest.raises(WavelengthRangeError) as excinfo:
        load_scenario(path)
    assert str(excinfo.value).startswith("wavelength_out_of_coverage:")
    assert "1550.0" in str(excinfo.value)


def test_interpolation_only_when_declared_and_bracketed():
    """course-g652 declares interpolation: linear with dispersion points at
    1300/1550 nm. A bracketed request interpolates linearly (D(1425) =
    (3+20)/2 = 11.5); its single-point attenuation data (1300 nm only) does
    NOT bracket 1425, so attenuation resolves 'absent' (None) — never a
    silent carry-over of the 1300 value (amendment A0-2; profile.py
    _resolve_property trailing branch)."""
    from golden_support import catalog

    profile = catalog().fibers["course-g652"]
    resolved = resolve_fiber_properties(profile, 1425.0)
    assert resolved.chromatic_dispersion_ps_nm_km == pytest.approx(11.5, rel=1e-9)
    assert resolved.resolution["dispersion"].method == "linear_interpolation"
    assert resolved.attenuation_db_per_km is None
    assert resolved.resolution["attenuation"].method == "absent"

    # Single-point profiles: exact at the declared point, 'absent' (None)
    # in-coverage but unsupported — never a silent carry-over of the point —
    # and WavelengthRangeError outside coverage (course-g655-1550-exam-b,
    # coverage [1530, 1570], points only at 1550).
    exam_b = catalog().fibers["course-g655-1550-exam-b"]
    assert exam_b.interpolation is None  # points only — interpolation undeclared
    exact = resolve_fiber_properties(exam_b, 1550.0)
    assert exact.attenuation_db_per_km == pytest.approx(0.3, rel=1e-9)
    assert exact.resolution["attenuation"].method == "exact"
    unsupported = resolve_fiber_properties(exam_b, 1560.0)  # in coverage, no data
    assert unsupported.attenuation_db_per_km is None
    assert unsupported.resolution["attenuation"].method == "absent"
    with pytest.raises(WavelengthRangeError) as excinfo:
        resolve_fiber_properties(exam_b, 1580.0)  # outside [1530, 1570]
    assert str(excinfo.value).startswith("wavelength_out_of_coverage:")
