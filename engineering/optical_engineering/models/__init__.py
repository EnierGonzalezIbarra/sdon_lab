"""Model registry: ``formula_id`` -> model module. NO physics lives here.

Contract (CONTRACTS.md §1/§2): every model module declares ``FORMULA_ID``/
``FORMULA_IDS``, ``MODEL_VERSION`` and a documented ``CONVENTIONS`` dict (the
440 reach coefficient, the 2.35 Gaussian factor, unit assumptions). The
registry maps every declared formula id to its module so results, CLI and
future physics (plan §3.4, via ``models.interfaces.ModelProtocol``) can look
up a formula without importing each module by hand.

The registry is built at import of THIS module only; importing
``optical_engineering`` never pulls it (no heavy imports at package import
time, CONTRACTS.md §1).
"""

from __future__ import annotations

from types import ModuleType

from ..errors import CalculationError

__all__ = ["FORMULA_REGISTRY", "get_formula_module", "describe_formulas"]


def _build_registry() -> dict[str, ModuleType]:
    from . import attenuation, chromatic_dispersion, pmd

    registry: dict[str, ModuleType] = {}
    for module in (attenuation, chromatic_dispersion, pmd):
        for formula_id in module.FORMULA_IDS:
            registry[formula_id] = module
    return registry


#: Frozen formula registry {formula_id: module} — no physics here.
FORMULA_REGISTRY: dict[str, ModuleType] = _build_registry()


def get_formula_module(formula_id: str) -> ModuleType:
    """Return the module declaring *formula_id*; typed error when unknown."""
    module = FORMULA_REGISTRY.get(formula_id)
    if module is None:
        raise CalculationError(
            "missing_required_input: formula id "
            f"{formula_id!r} is not registered (known: {sorted(FORMULA_REGISTRY)})"
        )
    return module


def describe_formulas() -> tuple[dict, ...]:
    """Deterministic (formula_id, model_version) listing of the registry."""
    return tuple(
        {"formula_id": formula_id, "model_version": module.MODEL_VERSION}
        for formula_id, module in sorted(FORMULA_REGISTRY.items())
    )
