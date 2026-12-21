"""Capability-matrix builder — one frozen CapabilityReport per delivered
scenario × referenced fiber profile × adapter (plan §6.1, brief rule 4).

This is the artifact that makes "simulator support an explicit capability, not
an assumption" (plan final principle): ``simulator-capability-matrix.json``.

Evidence-class discipline (plan §12.5): this artifact carries SIMULATOR
capability evidence only. Analytical engine results (``results.py`` envelope,
produced by the optical_engineering core) are a separate evidence class and
are NEVER labelled simulator results; the wrapper states the separation
explicitly and no report here contains analytical result fields.

Determinism (CONTRACTS §10.2): reports are built in sorted order, the wrapper
carries NO timestamp, and re-building twice yields byte-identical JSON.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ..scenario import load_scenario
from .gnpy import GNPyAdapter
from .interfaces import (
    ADAPTER_GNPY,
    ADAPTER_MININET_OPTICAL,
    ADAPTER_NAMES,
    ADAPTER_VERSION_PINS,
    VERDICTS,
    CapabilityReport,
)
from .mininet_optical import MininetOpticalAdapter

__all__ = [
    "MATRIX_SCHEMA_VERSION",
    "delivered_scenario_paths",
    "build_capability_matrix",
    "write_capability_matrix",
]

#: Engineering scenario directory (house rule: resolve from module location).
SCENARIOS_DIR = Path(__file__).resolve().parents[2] / "scenarios"

MATRIX_SCHEMA_VERSION = 1

#: Frozen CapabilityReport field names (CONTRACTS §9) — used by the shape
#: guard below so a drifting report can never reach the artifact silently.
FROZEN_REPORT_FIELDS = frozenset(
    {
        "adapter",
        "adapter_version",
        "scenario_id",
        "profile_id",
        "verdict",
        "band_supported",
        "checks",
        "reasons",
        "suitability",
        "evidence",
    }
)


def delivered_scenario_paths(scenarios_dir: Path | None = None) -> list[Path]:
    """Every delivered engineering scenario YAML, deterministically sorted."""
    root = SCENARIOS_DIR if scenarios_dir is None else Path(scenarios_dir)
    if not root.is_dir():
        raise FileNotFoundError(f"scenarios directory not found: {root}")
    return sorted(path for path in root.rglob("*.yaml") if path.is_file())


def build_capability_matrix(*, scenarios_dir: Path | None = None) -> dict[str, Any]:
    """Build the full simulator-capability matrix over delivered scenarios.

    One frozen CapabilityReport per (scenario, referenced fiber profile,
    adapter). Pure read-only processing: loads the pinned model set / emulator
    facts once per adapter, never imports a simulator, never edits anything.
    """
    gnpy = GNPyAdapter()
    mnoptical = MininetOpticalAdapter()
    adapters = {ADAPTER_GNPY: gnpy, ADAPTER_MININET_OPTICAL: mnoptical}

    reports: list[dict[str, Any]] = []
    for path in delivered_scenario_paths(scenarios_dir):
        scenario = load_scenario(path)
        profile_ids = sorted(
            {edge.fiber_profile_id for edge in scenario.edges if edge.fiber_profile_id}
        )
        for profile_id in profile_ids:
            for adapter_name in ADAPTER_NAMES:
                report: CapabilityReport = adapters[adapter_name].assess(
                    scenario, profile_id
                )
                _guard_report_shape(report)
                reports.append(report.to_dict())

    # Deterministic order: scenario, profile, adapter.
    reports.sort(key=lambda r: (r["scenario_id"], r["profile_id"] or "", r["adapter"]))

    summary = {
        "total_reports": len(reports),
        "scenarios": len(delivered_scenario_paths(scenarios_dir)),
        "by_adapter": {
            name: sum(1 for r in reports if r["adapter"] == name)
            for name in ADAPTER_NAMES
        },
        "by_verdict": {
            verdict: sum(1 for r in reports if r["verdict"] == verdict)
            for verdict in sorted(VERDICTS)
        },
        "by_suitability": {
            suitability: sum(1 for r in reports if r["suitability"] == suitability)
            for suitability in sorted({r["suitability"] for r in reports})
        },
    }

    return {
        "artifact": "simulator-capability-matrix",
        "schema_version": MATRIX_SCHEMA_VERSION,
        "generated_by": "optical_engineering.adapters (A4, TASK-LE-006)",
        "evidence_class_policy": (
            "SIMULATOR capability evidence only. Analytical engine results are a "
            "separate evidence class and are never labelled simulator results; "
            "simulator capability reports are never labelled analytical results "
            "(plan §12.5, CONTRACTS §9)."
        ),
        "pinned": {
            ADAPTER_GNPY: {
                "adapter_version_pin": ADAPTER_VERSION_PINS[ADAPTER_GNPY],
                "model_manifest_path": "models/gnpy/MANIFEST.json",
                "model_manifest_sha256": gnpy.pinned.manifest_sha256,
                "eqpt_config_path": "models/gnpy/eqpt_config.json",
                "eqpt_config_sha256": gnpy.pinned.eqpt_sha256,
                "gnpy_version_manifest": gnpy.pinned.gnpy_version,
                "gnpy_git_tag": gnpy.pinned.manifest.get("gnpy", {}).get("git_tag"),
                "gnpy_commit": gnpy.pinned.manifest.get("gnpy", {}).get("commit"),
            },
            ADAPTER_MININET_OPTICAL: {
                "adapter_version_pin": ADAPTER_VERSION_PINS[ADAPTER_MININET_OPTICAL],
                "pinned_commit": mnoptical.facts.pin_commit,
                "pin_source": mnoptical.facts.pin_source,
                "emulator_image": "sdon-lab/optical-emulator:local",
                "reference_topology_path": "topology/reference-diamond.yaml",
                "reference_topology_sha256": mnoptical.facts.reference_topology_sha256,
                "generated_graph_path": (
                    "topology/generated/mininet-optical/reference-diamond-graph.json"
                ),
                "generated_graph_sha256": mnoptical.facts.generated_graph_sha256,
            },
        },
        "reports": reports,
        "summary": summary,
    }


def _guard_report_shape(report: CapabilityReport) -> None:
    """Fail loudly if a report ever drifts from the frozen CONTRACTS §9 shape."""
    d = report.to_dict()
    if set(d) != FROZEN_REPORT_FIELDS:
        raise AssertionError(
            f"CapabilityReport shape drift: {sorted(set(d) ^ FROZEN_REPORT_FIELDS)}"
        )
    if report.verdict not in VERDICTS:
        raise AssertionError(f"invalid verdict {report.verdict!r}")
    if report.verdict != "supported" and not report.reasons:
        raise AssertionError(
            f"contract violation: verdict {report.verdict!r} with empty reasons"
        )
    for check in report.checks:
        if set(check) != {"field", "required", "available", "fidelity", "note"}:
            raise AssertionError(f"check shape drift: {sorted(set(check))}")


def write_capability_matrix(path: Path, *, scenarios_dir: Path | None = None) -> dict:
    """Build the matrix and write it as deterministic canonical-ish JSON.

    Returns the same dict that was written (callers/tests can compare).
    """
    matrix = build_capability_matrix(scenarios_dir=scenarios_dir)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(matrix, indent=2, sort_keys=True, ensure_ascii=True) + "\n",
        encoding="utf-8",
    )
    return matrix
