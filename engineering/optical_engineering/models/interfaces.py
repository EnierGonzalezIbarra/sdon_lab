"""Model interface protocol — the extension seam for future physics (plan §3.4).

Minimal v1. The v1 calculation modules (``attenuation``, ``chromatic_dispersion``,
``pmd``) expose PURE functions plus metadata constants (``FORMULA_ID``/
``FORMULA_IDS``, ``MODEL_VERSION``, ``CONVENTIONS``); they do NOT need to
implement ``ModelProtocol``. Future physics modules (nonlinear impairment,
second-order PMD, ...) implement ``evaluate`` and join the registry in
``models/__init__.py`` without touching any calculator.

Contract for any implementation (frozen):

* pure and deterministic — identical inputs, byte-identical outputs;
* rejects NaN/±inf/bool-as-number via ``units.py`` rules BEFORE any arithmetic;
* never invents a missing input (null = "not provided", reported, never zero);
* carries NO fiber-identity branches (no profile_id / fiber_class / variant
  checks — CONTRACTS.md §10.3); formulas consume resolved numbers + declared
  policies only.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

__all__ = ["ModelProtocol"]


@runtime_checkable
class ModelProtocol(Protocol):
    """Interface every future physics model module implements (plan §3.4)."""

    FORMULA_ID: str
    MODEL_VERSION: str
    CONVENTIONS: dict

    def evaluate(self, inputs: dict) -> dict:
        """Pure evaluation: named numeric inputs -> named numeric outputs.

        Missing inputs are reported as ``None`` outputs (semantic nulls),
        never defaulted; unit violations raise the frozen ``UnitError``.
        """
        ...
