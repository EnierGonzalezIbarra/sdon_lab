"""Simulator capability adapters (A4, TASK-LE-006) — CONTRACTS §9, plan §6.

Optional adapters answering "can the target simulator represent this scenario
with the pinned version?" as machine-readable, fail-closed capability reports.

Import discipline (CONTRACTS §1, plan §6.1): importing THIS package must never
pull gnpy / mnoptical / mininet / docker / ONOS into ``sys.modules``. Nothing
in this subtree imports a simulator at all: capability assessment is pure data
processing over the READ-ONLY pinned model set (``models/gnpy/MANIFEST.json``,
``models/gnpy/eqpt_config.json``) and the versioned scenario/profile catalogue.
Any future execution path must lazy-import a simulator INSIDE a function,
behind ``require_mapping`` (which raises ``CapabilityDenied`` fail-closed).

Evidence-class discipline (plan §12.5): these adapters produce simulator
CAPABILITY evidence only. They never produce, label or merge analytical engine
results, and they never label analytical results as simulation results.

Frozen surface (do not rename without an A0 ADR):
  * ``CapabilityReport`` / ``CapabilityDenied`` (interfaces.py, CONTRACTS §9);
  * adapter version pins: gnpy "3.0.1", mininet-optical "7ba048f";
  * the matrix artifact shape (matrix.py).
"""

from __future__ import annotations

from .gnpy import GNPyAdapter
from .interfaces import (
    ADAPTER_GNPY,
    ADAPTER_MININET_OPTICAL,
    ADAPTER_NAMES,
    ADAPTER_VERSION_PINS,
    VERDICTS,
    CapabilityDenied,
    CapabilityReport,
)
from .matrix import build_capability_matrix, write_capability_matrix
from .mininet_optical import MininetOpticalAdapter

__all__ = [
    "ADAPTER_GNPY",
    "ADAPTER_MININET_OPTICAL",
    "ADAPTER_NAMES",
    "ADAPTER_VERSION_PINS",
    "VERDICTS",
    "CapabilityDenied",
    "CapabilityReport",
    "GNPyAdapter",
    "MininetOpticalAdapter",
    "build_capability_matrix",
    "write_capability_matrix",
    "get_adapter",
]

#: Adapter registry (name -> class). Both classes are import-safe with zero
#: simulators present; instantiation loads the pinned model set read-only.
ADAPTERS = {
    ADAPTER_GNPY: GNPyAdapter,
    ADAPTER_MININET_OPTICAL: MininetOpticalAdapter,
}


def get_adapter(name: str):
    """Return an instantiated adapter by contract name ("gnpy" | "mininet-optical")."""
    if name not in ADAPTERS:
        raise ValueError(f"unknown adapter {name!r}; available: {sorted(ADAPTERS)}")
    return ADAPTERS[name]()
