"""Optical link-engineering subsystem (TASK-LE plan, gate G1).

Standalone, profile-driven analytical link engineering for the SDON lab:
power budgets, attenuation/dispersion/PMD reach, signed SMF+DCF compensation
and repeater planning. Fiber standards, vendor variants and components are
DATA (versioned YAML profiles under ``engineering/profiles/``); the engine
resolves profile properties at the requested wavelength and applies generic
formulas — never fiber-specific branches.

Boundary rules (engineering/CONTRACTS.md §1, ADR-003):
  * This package NEVER imports gnpy / mnoptical / mininet / docker at module
    import time. Simulator reach exists only inside ``optical_engineering.
    adapters`` (optional, capability-reported, fail-closed).
  * Analytical results are never labelled simulator results and vice versa.
  * Course/exam numbers carry ``course_input`` basis + ``course_material``
    provenance; they are exercise values, not normative standard limits.

This ``__init__`` is A0-owned and frozen: it exposes only the engine version.
Public API lives in the submodules (CONTRACTS.md §7):
``profile``, ``catalog``, ``scenario``, ``budget``, ``reach``, ``compensation``,
``repeaters``, ``results``, ``models.*``; CLI in ``cli``; reports in ``report``.
"""

from __future__ import annotations

#: Engine version — bump only via A0 (ADR amendment). Embedded in every result.
ENGINE_VERSION = "1.0.0"

__all__ = ["ENGINE_VERSION"]
