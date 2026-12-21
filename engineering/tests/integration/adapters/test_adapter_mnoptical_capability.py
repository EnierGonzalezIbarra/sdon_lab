"""Mininet-Optical adapter capability tests (pinned 7ba048f, CONTRACTS §9).

Covers: the contract version pin; exam fibers outside the emulator's
upstream-fixed set are unsupported with reasons; the PON splitter ruling
(plan §6.3 — the emulator does NOT validate the splitter budget); suitability
honesty (the emulator has no QoT engine — never quantitative, plan §12.5);
``CapabilityDenied`` on a forced mapping.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from optical_engineering.adapters.interfaces import (
    FIDELITY_EXACT,
    FIDELITY_UNSUPPORTED,
    SUITABILITY_NEITHER,
    SUITABILITY_QUALITATIVE,
    VERDICT_APPROXIMATE,
    VERDICT_SUPPORTED,
    VERDICT_UNSUPPORTED,
    CapabilityDenied,
    suitability_for,
)
from optical_engineering.adapters.mininet_optical import (
    SPLITTER_NOT_VALIDATED_REASON,
    MininetOpticalAdapter,
    load_pinned_emulator_facts,
)
from optical_engineering.scenario import load_scenario

REPO_ROOT = Path(__file__).resolve().parents[4]
PON_B = REPO_ROOT / "engineering/scenarios/exams/exam-b-pon-6km.yaml"
G655_EXAM_B = REPO_ROOT / "engineering/scenarios/exams/exam-b-10g-g655-1550.yaml"
ENV_EXAMPLE = REPO_ROOT / ".env.example"


@pytest.fixture(scope="module")
def adapter():
    return MininetOpticalAdapter()


def test_pinned_version_string_and_source(adapter):
    assert adapter.adapter_version == "7ba048f"  # contract pin (CONTRACTS §9)
    facts = load_pinned_emulator_facts()
    # Data-driven pin cross-check against the repo's own pin source.
    expected_commit = None
    if ENV_EXAMPLE.is_file():
        for line in ENV_EXAMPLE.read_text(encoding="utf-8").splitlines():
            if line.strip().startswith("MININET_OPTICAL_COMMIT="):
                expected_commit = line.split("=", 1)[1].strip()
                break
    if expected_commit is not None:
        assert facts.pin_commit == expected_commit
        assert facts.pin_commit.startswith("7ba048f")
    version_check = next(
        c
        for c in adapter.assess(
            load_scenario(G655_EXAM_B), "course-g655-1550-exam-b"
        ).checks
        if c["field"] == "adapter_version_pin"
    )
    assert version_check["fidelity"] == FIDELITY_EXACT


def test_pon_splitter_is_unsupported_with_verbatim_ruling(adapter):
    scenario = load_scenario(PON_B)
    report = adapter.assess(scenario, "course-g652")

    assert report.verdict == VERDICT_UNSUPPORTED
    splitter_checks = [c for c in report.checks if c["field"] == "splitter"]
    assert splitter_checks, "PON scenario must produce a splitter check"
    assert splitter_checks[0]["fidelity"] == FIDELITY_UNSUPPORTED
    assert SPLITTER_NOT_VALIDATED_REASON in report.reasons
    assert "does not validate the splitter budget" in SPLITTER_NOT_VALIDATED_REASON
    # Suitability honesty: no quantitative PON power validation is ever claimed.
    assert report.suitability == SUITABILITY_NEITHER


def test_exam_fibers_not_in_emulator_set_are_unsupported(adapter):
    scenario = load_scenario(G655_EXAM_B)
    report = adapter.assess(scenario, "course-g655-1550-exam-b")

    assert report.verdict in (VERDICT_UNSUPPORTED, VERDICT_APPROXIMATE)
    assert report.verdict != VERDICT_SUPPORTED
    assert report.reasons
    fidelity_by_field = {c["field"]: c["fidelity"] for c in report.checks}
    # Upstream-fixed SMF model (16.7 ps/nm/km) vs declared 5.0: unsupported.
    assert fidelity_by_field["fiber_physics[course-g655-1550-exam-b]"] == (
        FIDELITY_UNSUPPORTED
    )
    # Delivered artifact format carries no attenuation parameter.
    assert fidelity_by_field["fiber_attenuation[course-g655-1550-exam-b]"] == (
        FIDELITY_UNSUPPORTED
    )


def test_suitability_is_never_quantitative_for_emulator(adapter):
    # Hard ceiling (plan §12.5): even a supported mapping is qualitative.
    assert suitability_for(VERDICT_SUPPORTED, quantitative_allowed=False) == (
        SUITABILITY_QUALITATIVE
    )
    assert suitability_for(VERDICT_APPROXIMATE) == SUITABILITY_QUALITATIVE
    assert suitability_for(VERDICT_UNSUPPORTED) == SUITABILITY_NEITHER

    from optical_engineering.adapters import build_capability_matrix

    matrix = build_capability_matrix()
    mnopt_reports = [r for r in matrix["reports"] if r["adapter"] == "mininet-optical"]
    assert mnopt_reports
    for entry in mnopt_reports:
        assert entry["suitability"] != "quantitative"


def test_forced_mapping_raises_capability_denied(adapter):
    scenario = load_scenario(G655_EXAM_B)
    report = adapter.assess(scenario, "course-g655-1550-exam-b")
    with pytest.raises(CapabilityDenied) as excinfo:
        adapter.require_mapping(report)
    assert excinfo.value.report is report


def test_evidence_records_pins_and_artifact_hashes(adapter):
    report = adapter.assess(load_scenario(G655_EXAM_B), "course-g655-1550-exam-b")
    evidence = report.evidence
    assert evidence["adapter_version_pin"] == "7ba048f"
    assert evidence["emulator_image"] == "sdon-lab/optical-emulator:local"
    assert evidence["generated_graph_sha256"]  # delivered artifact hashed
    assert evidence["reference_topology_sha256"]
    assert "upstream-fixed" in evidence["span_physics"]
    # Evidence-class separation (plan §12.5): simulator capability evidence.
    assert "simulator" in evidence["evidence_class"]
