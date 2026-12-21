"""Canonical units, conversions and numeric validation (CONTRACTS.md §3).

House rules (frozen):

* dBm (absolute power) and dB (dimensionless ratio) are DIFFERENT quantities.
  No function here adds a dBm and a dB as though they were the same quantity;
  ``dBm - dB = dBm`` exists only as explicit named operations in the
  calculators (e.g. ``budget.received_power_dbm``).
* Conversions keep full float precision; rounding happens ONLY in presentation
  (``report.py``, A3).
* Wavelength <-> frequency uses ``f = c / lambda`` with lambda in metres
  (nm / 1e9) and ``c = 299792458.0 m/s`` EXACTLY.
* Rejections are typed ``UnitError`` with rule-class prefixes so negative
  tests assert the class that fired: ``nan_value``, ``infinity_value``,
  ``bool_as_number``, ``negative_length``, ``non_physical_value``,
  ``unknown_unit``, ``invalid_type``. ``bool`` is checked BEFORE any
  int/float check (house rule, shared with scenario.py/profile.py).

Every unit-bearing quantity keeps its unit in the NAME (``*_dbm``, ``*_db``,
``*_db_per_km``, ``*_km``, ``*_nm``, ``*_ps``, ``*_ps_nm_km``,
``*_ps_sqrt_km``, ``*_bps``, ``*_hz``). dB, dBm, mW, km, nm, ps,
ps/(nm·km), ps/√km, Gbps and Hz stay dimensionally distinct.
"""

from __future__ import annotations

import math
from typing import Iterable

from .errors import UnitError

__all__ = [
    "SPEED_OF_LIGHT_M_PER_S",
    "check_number",
    "dbm_to_mw",
    "mw_to_dbm",
    "db_to_linear",
    "linear_to_db",
    "wavelength_nm_to_frequency_hz",
    "frequency_hz_to_wavelength_nm",
    "gbps_to_bps",
    "mbps_to_bps",
    "bps_to_gbps",
    "km_to_m",
    "m_to_km",
    "hz_to_thz",
    "validate_unit",
]

#: Exact speed of light in m/s (CONTRACTS.md §3 — frozen, never rounded).
SPEED_OF_LIGHT_M_PER_S = 299792458.0

NM_PER_METRE = 1.0e9
METRES_PER_NM = 1.0e-9
BIT_RATE_GIPS_TO_BPS = 1.0e9
BIT_RATE_MBPS_TO_BPS = 1.0e6
HZ_PER_THZ = 1.0e12


def check_number(
    value: object,
    where: str,
    *,
    minimum: float | None = None,
    exclusive_min: bool = False,
    below_prefix: str = "negative_length",
) -> float:
    """Validate *value* as a finite number and return it as ``float``.

    Raises the frozen ``UnitError`` with the rule-class prefix for the first
    violation found. ``bool`` is rejected BEFORE any int/float handling.

    * *minimum* / *exclusive_min*: lower-bound check (``>=`` / ``>``).
    * *below_prefix*: rule prefix for lower-bound violations —
      ``"negative_length"`` for lengths, ``"non_physical_value"`` for
      absolute powers and rates.
    """
    if isinstance(value, bool):
        raise UnitError(
            f"bool_as_number: {where} must be a number, got a boolean ({value!r})"
        )
    if not isinstance(value, (int, float)):
        raise UnitError(
            f"invalid_type: {where} must be a number, got {type(value).__name__}"
        )
    number = float(value)
    if math.isnan(number):
        raise UnitError(f"nan_value: {where} must be a finite number, got NaN")
    if math.isinf(number):
        raise UnitError(
            f"infinity_value: {where} must be a finite number, got {value!r}"
        )
    if minimum is not None:
        if exclusive_min and number <= minimum:
            raise UnitError(
                f"{below_prefix}: {where} must be > {minimum}, got {value!r}"
            )
        if not exclusive_min and number < minimum:
            raise UnitError(
                f"{below_prefix}: {where} must be >= {minimum}, got {value!r}"
            )
    return number


def dbm_to_mw(dbm: float) -> float:
    """Absolute power dBm -> milliwatts. 0 dBm = 1.0 mW exactly.

    Negative dBm is physically valid (below 1 mW); the result is always > 0 mW.
    """
    value = check_number(dbm, "dbm")
    return 10.0 ** (value / 10.0)


def mw_to_dbm(mw: float) -> float:
    """Milliwatts -> absolute power dBm. Requires strictly positive mW."""
    value = check_number(
        mw,
        "mw",
        minimum=0.0,
        exclusive_min=True,
        below_prefix="non_physical_value",
    )
    return 10.0 * math.log10(value)


def db_to_linear(db: float) -> float:
    """Power ratio in dB -> linear ratio. 10 dB = 10.0 exactly."""
    value = check_number(db, "db")
    return 10.0 ** (value / 10.0)


def linear_to_db(linear: float) -> float:
    """Linear power ratio -> dB. Requires a strictly positive ratio."""
    value = check_number(
        linear,
        "linear",
        minimum=0.0,
        exclusive_min=True,
        below_prefix="non_physical_value",
    )
    return 10.0 * math.log10(value)


def wavelength_nm_to_frequency_hz(wavelength_nm: float) -> float:
    """Wavelength (nm) -> frequency (Hz): f = c / lambda, lambda in metres.

    c = 299792458.0 m/s exactly (CONTRACTS.md §3).
    """
    nm = check_number(
        wavelength_nm,
        "wavelength_nm",
        minimum=0.0,
        exclusive_min=True,
        below_prefix="non_physical_value",
    )
    return SPEED_OF_LIGHT_M_PER_S / (nm * METRES_PER_NM)


def frequency_hz_to_wavelength_nm(frequency_hz: float) -> float:
    """Frequency (Hz) -> wavelength (nm). Requires strictly positive Hz."""
    hz = check_number(
        frequency_hz,
        "frequency_hz",
        minimum=0.0,
        exclusive_min=True,
        below_prefix="non_physical_value",
    )
    return SPEED_OF_LIGHT_M_PER_S / hz * NM_PER_METRE


def gbps_to_bps(bit_rate_gbps: float) -> float:
    """Gbps -> bit/s (loader-time conversion; scenarios carry bit_rate_gbps)."""
    value = check_number(
        bit_rate_gbps,
        "bit_rate_gbps",
        minimum=0.0,
        below_prefix="non_physical_value",
    )
    return value * BIT_RATE_GIPS_TO_BPS


def mbps_to_bps(bit_rate_mbps: float) -> float:
    """Mbps -> bit/s."""
    value = check_number(
        bit_rate_mbps,
        "bit_rate_mbps",
        minimum=0.0,
        below_prefix="non_physical_value",
    )
    return value * BIT_RATE_MBPS_TO_BPS


def bps_to_gbps(bit_rate_bps: float) -> float:
    """bit/s -> Gbps."""
    value = check_number(
        bit_rate_bps,
        "bit_rate_bps",
        minimum=0.0,
        below_prefix="non_physical_value",
    )
    return value / BIT_RATE_GIPS_TO_BPS


def km_to_m(length_km: float) -> float:
    """Kilometres -> metres. Negative lengths are rejected."""
    value = check_number(length_km, "length_km", minimum=0.0)
    return value * 1.0e3


def m_to_km(length_m: float) -> float:
    """Metres -> kilometres. Negative lengths are rejected."""
    value = check_number(length_m, "length_m", minimum=0.0)
    return value / 1.0e3


def hz_to_thz(frequency_hz: float) -> float:
    """Hz -> THz. Requires strictly positive frequency."""
    value = check_number(
        frequency_hz,
        "frequency_hz",
        minimum=0.0,
        exclusive_min=True,
        below_prefix="non_physical_value",
    )
    return value / HZ_PER_THZ


def validate_unit(unit: object, allowed: Iterable[str]) -> str:
    """Return *unit* when it is one of *allowed*; else raise ``UnitError``.

    Rule prefix: ``unknown_unit``. Used wherever a profile/scenario string
    names a unit (e.g. ``ps/sqrt-km``) so invalid units are typed errors,
    never silent coercions.
    """
    allowed_set = frozenset(allowed)
    if not isinstance(unit, str):
        raise UnitError(
            f"invalid_type: unit must be a string, got {type(unit).__name__}"
        )
    if unit not in allowed_set:
        raise UnitError(f"unknown_unit: {unit!r} is not one of {sorted(allowed_set)}")
    return unit
