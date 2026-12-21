"""GNPy adapter capability tests (fail-closed semantics, CONTRACTS §9).

Covers the frozen rulings: G.652B@1310 → ``unsupported`` with the verbatim
O-band reason; ``CapabilityDenied`` on a forced mapping; C-band verdicts
NEVER silently ``supported``; evidence carries the pinned MANIFEST/eqpt_config
hashes; the logic is data-driven (identical numbers ⇒ identical verdicts under
different profile ids — no fiber-name branching, plan §3.4 extensibility).
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from optical_engineering.adapters.gnpy import (
    O_BAND_UNSUPPORTED_REASON,
    GNPyAdapter,
    load_pinned_model_set,
    wavelength_nm_to_hz,
)
from optical_engineering.adapters.interfaces import (
    FIDELITY_APPROXIMATE,
    FIDELITY_DROPPED,
    FIDELITY_EXACT,
    FIDELITY_UNSUPPORTED,
    VERDICT_APPROXIMATE,
    VERDICT_SUPPORTED,
    VERDICT_UNSUPPORTED,
    CapabilityDenied,
    CapabilityReport,
    aggregate_verdict,
    make_check,
)
from optical_engineering.graph import RouteEdge
from optical_engineering.provenance import sha256_file
from optical_engineering.profile import ResolvedFiberProperties
from optical_engineering.scenario import load_scenario

REPO_ROOT = Path(__file__).resolve().parents[4]
EXAM_G652B_1310 = REPO_ROOT / "engineering/scenarios/exams/exam-b-10g-g652b-1310.yaml"
EXAM_G655_1550 = REPO_ROOT / "engineering/scenarios/exams/exam-b-10g-g655-1550.yaml"
MANIFEST_PATH = REPO_ROOT / "models/gnpy/MANIFEST.json"
EQPT_CONFIG_PATH = REPO_ROOT / "models/gnpy/eqpt_config.json"


# --- synthetic scenario helper (data-driven / extensibility tests) ------------


def synthetic_scenario(
    scenario_id: str,
    profile_id: str,
    *,
    wavelength_nm: float = 1550.0,
    attenuation_db_per_km: float | None = 0.35,
    dispersion_ps_nm_km: float | None = 5.0,
    pmd_ps_sqrt_km: float | None = None,
):
    """Minimal ValidatedScenario carrying ONLY the fields the adapter reads.

    Built directly (frozen dataclass) so extensibility tests can vary profile
    ids / numbers without touching any protected file.
    """
    from optical_engineering.scenario import ValidatedScenario

    resolved = ResolvedFiberProperties(
        wavelength_nm=wavelength_nm,
        attenuation_db_per_km=attenuation_db_per_km,
        chromatic_dispersion_ps_nm_km=dispersion_ps_nm_km,
        pmd_coefficient_ps_sqrt_km=pmd_ps_sqrt_km,
        resolution={},
    )
    return ValidatedScenario(
        scenario_schema_version=1,
        scenario_id=scenario_id,
        purpose="synthetic test",
        description="synthetic test scenario (adapter capability tests only)",
        provenance=(),
        operating_point={
            "transmitter_power_dbm": 0.0,
            "wavelength_nm": wavelength_nm,
            "spectral_width_nm": None,
            "bit_rate_gbps": 10.0,
            "bit_rate_bps": 10.0e9,
            "receiver_sensitivity_dbm": -25.0,
            "required_ber": None,
        },
        source="TX",
        destination="RX",
        nodes=({"id": "TX", "kind": "terminal"}, {"id": "RX", "kind": "terminal"}),
        edges=(
            RouteEdge(
                id="span-1",
                from_node="TX",
                to_node="RX",
                fiber_profile_id=profile_id,
                length_km=None,
                resolved=resolved,
            ),
        ),
        connectors={
            "count": 0,
            "loss_db_each": 0.0,
            "component_profile_id": None,
            "assumed": False,
        },
        splices={
            "policy": "explicit_count",
            "count": 0,
            "loss_db_each": 0.0,
            "reel_length_km": None,
        },
        splitters=(),
        other_passive=(),
        reserves={
            "fiber_aging_db_per_km": 0.0,
            "equipment_aging_db": 0.0,
            "isi_penalty_db": 0.0,
            "safety_margin_db": 0.0,
        },
        fec=None,
        calculation_policy="course_compatible",
        dispersion_budget=None,
        pmd={"combination_rule": None, "allowable_delay_ps": None},
        repeaters=(),
        assumptions=(),
        warnings=(),
        scenario_sha256="0" * 64,
        profile_sha256={},
    )


@pytest.fixture(scope="module")
def adapter():
    return GNPyAdapter()


# --- the frozen O-band ruling --------------------------------------------------


def test_g652b_1310_is_unsupported_with_verbatim_reason(adapter):
    scenario = load_scenario(EXAM_G652B_1310)
    report = adapter.assess(scenario, "course-g652b-1310")

    assert report.verdict == VERDICT_UNSUPPORTED
    assert report.band_supported is False
    assert report.reasons, "unsupported verdict must carry reasons"
    assert O_BAND_UNSUPPORTED_REASON in report.reasons
    assert O_BAND_UNSUPPORTED_REASON == (
        "no proven O-band model path in the pinned GNPy 3.0.1 set"
    )
    # Suitability honesty: an unsupported O-band mapping is neither.
    assert report.suitability == "neither"


def test_forced_mapping_on_g652b_1310_raises_capability_denied(adapter):
    scenario = load_scenario(EXAM_G652B_1310)
    report = adapter.assess(scenario, "course-g652b-1310")

    with pytest.raises(CapabilityDenied) as excinfo:
        adapter.require_mapping(report)
    assert excinfo.value.report is report
    assert "mapping denied" in str(excinfo.value)
    # Fail-closed: the denial text names the verdict and the reasons.
    for reason in report.reasons:
        assert reason in str(excinfo.value)


# --- C-band: never silently supported ------------------------------------------


def test_cband_g655_verdict_reflects_pinned_set_not_silently_supported(adapter):
    scenario = load_scenario(EXAM_G655_1550)
    report = adapter.assess(scenario, "course-g655-1550-exam-b")

    # The mapping is NOT demonstrated (attenuation field absent from the pinned
    # Fiber model; receiver model mismatch) => must not be 'supported'.
    assert report.verdict != VERDICT_SUPPORTED
    assert report.verdict in (VERDICT_UNSUPPORTED, VERDICT_APPROXIMATE)
    assert report.reasons, "non-supported verdict must carry reasons"
    assert report.band_supported is True  # 1550 nm IS inside the C-band windows
    fidelity_by_field = {c["field"]: c["fidelity"] for c in report.checks}
    assert fidelity_by_field["transceiver_receiver"] == FIDELITY_UNSUPPORTED
    assert fidelity_by_field["fiber_attenuation[course-g655-1550-exam-b]"] == (
        FIDELITY_UNSUPPORTED
    )


def test_evidence_carries_pinned_manifest_and_eqpt_hashes(adapter):
    report = adapter.assess(load_scenario(EXAM_G655_1550), "course-g655-1550-exam-b")
    evidence = report.evidence

    assert report.adapter_version == "3.0.1"  # contract pin (CONTRACTS §9)
    assert evidence["manifest_sha256"] == sha256_file(MANIFEST_PATH)
    assert evidence["eqpt_config_sha256"] == sha256_file(EQPT_CONFIG_PATH)
    # Cross-check against the MANIFEST's own declaration (data-driven).
    import json

    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    declared = {entry["path"]: entry["sha256"] for entry in manifest["files"]}
    assert evidence["eqpt_config_sha256"] == declared["models/gnpy/eqpt_config.json"]
    assert evidence["gnpy_version_manifest"] == "3.0.1"
    assert evidence["gnpy_git_tag"] == "v3.0.1"
    assert evidence["gnpy_commit"].startswith("fd32bf5")


# --- every delivered report denies coercion ------------------------------------


def test_require_mapping_denies_every_delivered_gnpy_report():
    from optical_engineering.adapters import build_capability_matrix

    matrix = build_capability_matrix()
    gnpy_reports = [r for r in matrix["reports"] if r["adapter"] == "gnpy"]
    assert gnpy_reports, "matrix must cover delivered scenarios"
    adapter = GNPyAdapter()
    for entry in gnpy_reports:
        report = CapabilityReport(**entry)
        with pytest.raises(CapabilityDenied):
            adapter.require_mapping(report)


# --- verdict aggregation is pure, tested logic ---------------------------------


def _check(field, required, available, fidelity):
    return make_check(field, required, available, fidelity, "note")


def test_aggregate_verdict_two_tier_rules():
    # Material: a required check with fidelity 'unsupported' => unsupported.
    assert (
        aggregate_verdict(
            [
                _check("band", True, True, FIDELITY_EXACT),
                _check("receiver", True, False, FIDELITY_UNSUPPORTED),
            ]
        )
        == VERDICT_UNSUPPORTED
    )
    # Non-material limitations only => approximate.
    assert (
        aggregate_verdict(
            [
                _check("band", True, True, FIDELITY_EXACT),
                _check("pmd", True, False, FIDELITY_DROPPED),
                _check("amp", True, True, FIDELITY_APPROXIMATE),
            ]
        )
        == VERDICT_APPROXIMATE
    )
    # Clean => supported.
    assert (
        aggregate_verdict([_check("band", True, True, FIDELITY_EXACT)])
        == VERDICT_SUPPORTED
    )
    # Not-required checks neither deny nor cap (nothing was declared to map).
    assert (
        aggregate_verdict(
            [
                _check("band", True, True, FIDELITY_EXACT),
                _check("pmd", False, False, FIDELITY_DROPPED),
            ]
        )
        == VERDICT_SUPPORTED
    )


def test_make_check_rejects_invalid_fidelity():
    with pytest.raises(ValueError):
        make_check("x", True, True, "sometimes", "note")


# --- data-driven, not name-driven (extensibility, plan §3.4) --------------------


def test_identical_numbers_different_profile_ids_give_identical_assessments(adapter):
    """A new profile using the same physical models needs NO adapter change:
    verdict + per-check fidelity depend only on the NUMBERS, not the names."""
    scenario_a = synthetic_scenario("synthetic-a", "fiber-alpha")
    scenario_b = synthetic_scenario("synthetic-b", "fiber-beta")

    report_a = adapter.assess(scenario_a, "fiber-alpha")
    report_b = adapter.assess(scenario_b, "fiber-beta")

    assert report_a.verdict == report_b.verdict
    fidelities_a = [
        (c["required"], c["available"], c["fidelity"]) for c in report_a.checks
    ]
    fidelities_b = [
        (c["required"], c["available"], c["fidelity"]) for c in report_b.checks
    ]
    assert fidelities_a == fidelities_b
    # Field names differ ONLY in the bracketed profile id (subject labelling).
    fields_a = [re.sub(r"\[.*\]", "[*]", c["field"]) for c in report_a.checks]
    fields_b = [re.sub(r"\[.*\]", "[*]", c["field"]) for c in report_b.checks]
    assert fields_a == fields_b


def test_assess_rejects_profile_not_in_scenario(adapter):
    scenario = synthetic_scenario("synthetic-x", "fiber-xyz")
    with pytest.raises(ValueError, match="not referenced"):
        adapter.assess(scenario, "fiber-other")


# --- no fiber-identity branches in adapter logic -------------------------------
# Capability decisions must never compare a profile/fiber identifier against a
# LITERAL identity (e.g. ``profile_id == "course-g652b-1310"``,
# ``fiber_class == "G.652B"``). Variable-to-variable comparisons (an edge's
# profile id against the assessment subject) are data plumbing, not branches.

IDENTITY_LITERAL_COMPARISONS = (
    re.compile(
        r"""(?:profile_id|fiber_class|fiber_profile_id|fiber_type)\s*==\s*["']"""
    ),
    re.compile(
        r"""["']\s*==\s*(?:profile_id|fiber_class|fiber_profile_id|fiber_type)"""
    ),
)


def test_no_fiber_identity_literal_branches_in_adapter_sources():
    offenders = []
    for path in sorted(
        (REPO_ROOT / "engineering/optical_engineering/adapters").rglob("*.py")
    ):
        text = path.read_text(encoding="utf-8")
        for pattern in IDENTITY_LITERAL_COMPARISONS:
            if pattern.search(text):
                offenders.append(f"{path.name}: {pattern.pattern}")
    assert not offenders, f"fiber-identity literal branches found: {offenders}"


def test_wavelength_frequency_conversion_is_exact_si():
    # c = 2.99792458e8 m/s exactly; 1550 nm => 193.41 THz (C band).
    assert wavelength_nm_to_hz(1550.0) == pytest.approx(193.414e12, rel=1e-3)
    assert wavelength_nm_to_hz(1310.0) == pytest.approx(228.849e12, rel=1e-3)


def test_pinned_model_set_is_cband_only_data_driven():
    """The pinned set's equipment windows are C-band only — the data fact
    behind the O-band ruling (never loosened to admit O-band, plan §12.1)."""
    pinned = load_pinned_model_set()
    windows = pinned.transceiver_windows_hz
    assert windows, "pinned set must declare transceiver windows"
    for lo, hi in windows:
        # Every window inside 190–197 THz (C band); no O-band (~220–237 THz).
        assert 190e12 <= lo <= hi <= 197e12
