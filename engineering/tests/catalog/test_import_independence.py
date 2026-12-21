"""The optical link-engineering subsystem must stay independent of the simulator stack.

Boundary rule (engineering/CONTRACTS.md §1, ADR-003): importing the engine must
NEVER pull gnpy / mnoptical / mininet / docker into ``sys.modules``. Simulator
reach lives only behind optional, capability-reported adapters (A4), which this
task does not import.
"""

from __future__ import annotations

import sys

FORBIDDEN = ("gnpy", "mnoptical", "mininet", "docker")


def test_importing_engine_pulls_no_simulator_stack():
    import optical_engineering  # noqa: F401
    from optical_engineering import (  # noqa: F401
        catalog,
        graph,
        provenance,
        profile,
        scenario,
    )

    leaked = [name for name in FORBIDDEN if name in sys.modules]
    assert not leaked, f"forbidden simulator imports leaked into sys.modules: {leaked}"


def test_engine_version_is_frozen():
    from optical_engineering import ENGINE_VERSION

    # errors.py / __init__.py are A0-owned and frozen (brief acceptance gate).
    assert ENGINE_VERSION == "1.0.0"
