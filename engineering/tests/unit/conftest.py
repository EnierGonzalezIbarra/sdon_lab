"""Shared pytest setup for the A2 unit suite (TASK-LE-003).

Builders live in ``scenario_builders.py`` (plain module, imported by the test
modules); this conftest only exposes the convenience ``scenario_factory``
fixture. sys.path is handled by the parent ``engineering/tests/conftest.py``.
"""

from __future__ import annotations

import pytest

from scenario_builders import make_scenario


@pytest.fixture
def scenario_factory():
    """Callable fixture: ``scenario_factory(**overrides)`` -> ValidatedScenario."""
    return make_scenario
