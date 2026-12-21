"""Frozen capability-report interface for the simulator adapters (CONTRACTS §9).

Owned by A4 (TASK-LE-006). The ``CapabilityReport`` field names and the
``CapabilityDenied`` fail-closed exception are FROZEN contract; do not rename
or extend fields without an A0 ADR amendment.

Import discipline (CONTRACTS §1, plan §6.1): NOTHING in ``optical_engineering.
adapters`` imports gnpy / mnoptical / mininet / docker at module import time.
Capability assessment is pure data processing over the READ-ONLY pinned model
set (``models/gnpy/MANIFEST.json``, ``models/gnpy/eqpt_config.json``) and the
versioned profile/scenario catalogue. Any future execution path must
lazy-import a simulator INSIDE a function, behind ``require_mapping``.

Analytical results never carry simulator labels and vice versa (plan §12.5):
a ``CapabilityReport`` is simulator-capability evidence only; it is never
merged into, or labelled as, an analytical engine result (``results.py``
envelope) and the matrix artifact keeps the two evidence classes separate.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

__all__ = [
    "VERDICT_SUPPORTED",
    "VERDICT_APPROXIMATE",
    "VERDICT_UNSUPPORTED",
    "VERDICTS",
    "FIDELITY_EXACT",
    "FIDELITY_APPROXIMATE",
    "FIDELITY_DROPPED",
    "FIDELITY_UNSUPPORTED",
    "FIDELITIES",
    "SUITABILITY_QUANTITATIVE",
    "SUITABILITY_QUALITATIVE",
    "SUITABILITY_NEITHER",
    "SUITABILITIES",
    "ADAPTER_GNPY",
    "ADAPTER_MININET_OPTICAL",
    "ADAPTER_NAMES",
    "ADAPTER_VERSION_PINS",
    "MATERIAL_FIDELITY",
    "NON_MATERIAL_FIDELITIES",
    "CapabilityDenied",
    "CapabilityReport",
    "make_check",
    "aggregate_verdict",
    "suitability_for",
]

# --- frozen verdict vocabulary (CONTRACTS §9) ---------------------------------

VERDICT_SUPPORTED = "supported"
VERDICT_APPROXIMATE = "approximate"
VERDICT_UNSUPPORTED = "unsupported"
VERDICTS = frozenset({VERDICT_SUPPORTED, VERDICT_APPROXIMATE, VERDICT_UNSUPPORTED})

# Per-field fidelity of a mapping attempt (CONTRACTS §9 checks[] shape).
FIDELITY_EXACT = "exact"
FIDELITY_APPROXIMATE = "approximate"
FIDELITY_DROPPED = "dropped"
FIDELITY_UNSUPPORTED = "unsupported"
FIDELITIES = frozenset(
    {FIDELITY_EXACT, FIDELITY_APPROXIMATE, FIDELITY_DROPPED, FIDELITY_UNSUPPORTED}
)

# Suitability of the simulation for the scenario (plan §6.1 question 6).
SUITABILITY_QUANTITATIVE = "quantitative"
SUITABILITY_QUALITATIVE = "qualitative"
SUITABILITY_NEITHER = "neither"
SUITABILITIES = frozenset(
    {SUITABILITY_QUANTITATIVE, SUITABILITY_QUALITATIVE, SUITABILITY_NEITHER}
)

ADAPTER_GNPY = "gnpy"
ADAPTER_MININET_OPTICAL = "mininet-optical"
ADAPTER_NAMES = (ADAPTER_GNPY, ADAPTER_MININET_OPTICAL)

#: Contract-pinned adapter versions (CONTRACTS §9 — frozen; runtime evidence
#: cross-checks these against the pinned model set / pin sources, and a
#: mismatch is itself a material capability finding, never coerced away).
ADAPTER_VERSION_PINS = {
    ADAPTER_GNPY: "3.0.1",
    ADAPTER_MININET_OPTICAL: "7ba048f",
}

#: Fidelity values that are MATERIAL mismatches (CONTRACTS §9 fail-closed
#: rule: band, fiber properties, component fidelity) -> verdict != supported.
MATERIAL_FIDELITY = FIDELITY_UNSUPPORTED
#: Fidelity values that limit but do not by themselves void the mapping
#: (documented per check; e.g. PMD is "conditional" per plan §11).
NON_MATERIAL_FIDELITIES = frozenset({FIDELITY_APPROXIMATE, FIDELITY_DROPPED})


class CapabilityDenied(Exception):
    """Fail-closed denial: a mapping may NOT be built for this report.

    Raised by ``require_mapping`` whenever ``verdict != supported``. The
    denying report travels with the exception so callers (and the capability
    matrix) keep the full per-field explanation. Adapters NEVER coerce a
    material mismatch into a runnable mapping (CONTRACTS §9, plan §6.1).
    """

    def __init__(self, message: str, report: "CapabilityReport | None" = None):
        super().__init__(message)
        self.report = report


@dataclass(frozen=True)
class CapabilityReport:
    """Frozen capability report (CONTRACTS §9). JSON-serialisable via to_dict.

    ``verdict`` is never ``supported`` when any material mismatch exists;
    ``reasons`` is non-empty whenever the verdict is not ``supported``.
    """

    adapter: str  # "gnpy" | "mininet-optical"
    adapter_version: str  # pinned: gnpy "3.0.1"; mnoptical "7ba048f"
    scenario_id: str
    profile_id: str | None
    verdict: str  # "supported" | "unsupported" | "approximate"
    band_supported: bool | None
    checks: list[dict]  # {field, required, available, fidelity, note}
    reasons: list[str]  # non-empty when unsupported/approximate
    suitability: str  # "quantitative" | "qualitative" | "neither"
    evidence: dict  # manifest hashes, model file paths, version pins

    def to_dict(self) -> dict[str, Any]:
        """Plain-dict serialisation (frozen field names, contract order)."""
        return {
            "adapter": self.adapter,
            "adapter_version": self.adapter_version,
            "scenario_id": self.scenario_id,
            "profile_id": self.profile_id,
            "verdict": self.verdict,
            "band_supported": self.band_supported,
            "checks": [dict(c) for c in self.checks],
            "reasons": list(self.reasons),
            "suitability": self.suitability,
            "evidence": dict(self.evidence),
        }


def make_check(
    field: str,
    required: bool,
    available: bool,
    fidelity: str,
    note: str,
) -> dict:
    """One ``checks[]`` entry with exactly the frozen key set (CONTRACTS §9)."""
    if fidelity not in FIDELITIES:
        raise ValueError(
            f"invalid fidelity {fidelity!r}; expected one of {sorted(FIDELITIES)}"
        )
    return {
        "field": field,
        "required": bool(required),
        "available": bool(available),
        "fidelity": fidelity,
        "note": note,
    }


def aggregate_verdict(checks: list[dict]) -> str:
    """Two-tier verdict aggregation over a check list (shared by adapters).

    Only REQUIRED checks (a declared/needed dimension) affect the verdict:

    * any required check with material fidelity ``unsupported`` -> unsupported
      (CONTRACTS §9: band / fiber properties / component fidelity);
    * else any required check with non-material ``approximate``/``dropped``
      -> approximate;
    * else -> supported.

    Not-required checks never deny and never cap (nothing was declared to
    map); they still appear in the report for transparency.
    """
    for check in checks:
        if check["required"] and check["fidelity"] == MATERIAL_FIDELITY:
            return VERDICT_UNSUPPORTED
    for check in checks:
        if check["required"] and check["fidelity"] in NON_MATERIAL_FIDELITIES:
            return VERDICT_APPROXIMATE
    return VERDICT_SUPPORTED


def suitability_for(verdict: str, *, quantitative_allowed: bool = True) -> str:
    """Verdict -> suitability mapping, with an adapter-level ceiling.

    ``quantitative_allowed=False`` caps any report at ``qualitative`` (used by
    the Mininet-Optical adapter: the emulator has no QoT engine, so it can
    never claim quantitative suitability even if a mapping were supported).
    """
    if verdict == VERDICT_SUPPORTED:
        return (
            SUITABILITY_QUANTITATIVE
            if quantitative_allowed
            else SUITABILITY_QUALITATIVE
        )
    if verdict == VERDICT_APPROXIMATE:
        return SUITABILITY_QUALITATIVE
    return SUITABILITY_NEITHER
