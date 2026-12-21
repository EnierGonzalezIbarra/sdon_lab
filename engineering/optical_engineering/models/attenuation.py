"""Passive-loss accumulation: fiber, connector, splice, splitter, other (plan §5.2/§5.3).

Pure core (numbers/policies in -> values out); the scenario wrappers live in
``budget.py`` / ``reach.py``. All losses are in dB; lengths in km; the
per-km splice rate in dB/km. Reserves/aging are NEVER part of the physical
path loss (CONTRACTS.md §5.2: physical_loss_db = the five physical items).

Model conventions (documented, frozen — plan §5.3/§5.2, CONTRACTS §4.4):

* ``explicit_count``:  splice_loss_db = count × loss_db_each.
* ``course_reel_rate``: alpha_splice_db_per_km = loss_db_each / reel_length_km
  — the course's continuous average method; added to the per-km coefficient
  (reproduces Exam B P2: 0.1/5 = 0.02 dB/km).
* ``discrete_reel_count``: reels = ceil(L_km / reel_length_km);
  splices = max(0, reels − 1); splice_loss_db = splices × loss_db_each
  (T2.3 P2 golden: 50/2 − 1 = 24 splices -> 2.4 dB).
* Splitter: an explicit stated insertion loss is used AS-IS; the ideal split
  loss 10·log10(N) is NEVER added on top when an explicit loss exists. Only
  when a splitter profile LACKS an explicit loss, the ideal split loss is used
  and warning ``splitter_ideal_loss_used`` is emitted (CONTRACTS §4.4/§5.2,
  plan §4.4; Exam B PON: 2 × 9.0 = 18.0 dB, ideal 9.03 dB never added).
"""

from __future__ import annotations

import math
from typing import Iterable

from ..errors import CalculationError, UnitError
from ..units import check_number, linear_to_db

__all__ = [
    "FORMULA_ID",
    "FORMULA_IDS",
    "MODEL_VERSION",
    "CONVENTIONS",
    "fiber_loss_db",
    "connector_loss_db",
    "splice_loss_explicit_count_db",
    "splice_rate_db_per_km",
    "discrete_reel_splice_count",
    "discrete_reel_splice_loss_db",
    "splitter_output_loss_db",
    "other_passive_loss_db",
    "physical_loss_db",
]

FORMULA_ID = "course-passive-loss-accumulation-v1"
FORMULA_IDS = (FORMULA_ID,)
MODEL_VERSION = "1.0.0"

CONVENTIONS: dict = {
    "formula_id": FORMULA_ID,
    "model_version": MODEL_VERSION,
    "units": "losses dB; lengths km; per-km rates dB/km; counts dimensionless integers",
    "physical_loss": "fiber + connector + splice + splitter + other_passive; aging/"
    "reserves are NOT physical (CONTRACTS §5.2)",
    "splice_explicit_count": "count × loss_db_each (scenario supplies integer count)",
    "splice_course_reel_rate": "alpha_db_per_km = loss_db_each / reel_length_km — "
    "course continuous average method, added to the per-km coefficient",
    "splice_discrete_reel_count": "reels = ceil(L/reel_length); splices = max(0, reels−1); "
    "loss = splices × loss_db_each (plan §5.3)",
    "splitter_explicit_loss_used_as_is": "explicit insertion_loss_db_per_output is used as-is; "
    "ideal 10·log10(N) is NEVER added on top (plan §4.4)",
    "splitter_ideal_fallback": "10·log10(split_ratio) per selected output, ONLY when the "
    "profile lacks an explicit loss; then warning splitter_ideal_loss_used",
    "no_fiber_identity_branches": "formulas consume resolved numbers + declared policies only "
    "(CONTRACTS §10.3)",
}


def _check_count(value: object, where: str) -> int:
    """Integer count >= 0 (bool rejected before int, house rule)."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise UnitError(
            f"invalid_type: {where} must be an integer count, got {value!r}"
        )
    if value < 0:
        raise UnitError(f"non_physical_value: {where} must be >= 0, got {value!r}")
    return value


def fiber_loss_db(length_km: float, attenuation_db_per_km: float) -> float:
    """One span: length_km × attenuation_db_per_km (dB)."""
    length = check_number(length_km, "length_km", minimum=0.0)
    attenuation = check_number(
        attenuation_db_per_km, "attenuation_db_per_km", minimum=0.0
    )
    return length * attenuation


def connector_loss_db(count: int, loss_db_each: float) -> float:
    """Connector block: count × loss_db_each (dB)."""
    return _check_count(count, "connectors.count") * check_number(
        loss_db_each, "connectors.loss_db_each", minimum=0.0
    )


def splice_loss_explicit_count_db(count: int, loss_db_each: float) -> float:
    """``explicit_count`` policy: count × loss_db_each (dB)."""
    return _check_count(count, "splices.count") * check_number(
        loss_db_each, "splices.loss_db_each", minimum=0.0
    )


def splice_rate_db_per_km(loss_db_each: float, reel_length_km: float) -> float:
    """``course_reel_rate`` policy: loss_db_each / reel_length_km (dB/km).

    Requires a strictly positive reel length (division); the course value for
    Exam B P2 is 0.1/5 = 0.02 dB/km.
    """
    loss = check_number(loss_db_each, "splices.loss_db_each", minimum=0.0)
    reel = check_number(
        reel_length_km,
        "splices.reel_length_km",
        minimum=0.0,
        exclusive_min=True,
    )
    return loss / reel


def discrete_reel_splice_count(total_length_km: float, reel_length_km: float) -> int:
    """``discrete_reel_count`` policy splice count over a total route length.

    reels = ceil(L / reel_length); splices = max(0, reels − 1) (plan §5.3).
    T2.3 P2 golden: ceil(50/2) − 1 = 24.
    """
    length = check_number(total_length_km, "total_length_km", minimum=0.0)
    reel = check_number(
        reel_length_km,
        "splices.reel_length_km",
        minimum=0.0,
        exclusive_min=True,
    )
    reels = math.ceil(length / reel)
    return max(0, reels - 1)


def discrete_reel_splice_loss_db(
    total_length_km: float, reel_length_km: float, loss_db_each: float
) -> tuple[int, float]:
    """Discrete policy: (splice count, splice loss dB) over the total length."""
    count = discrete_reel_splice_count(total_length_km, reel_length_km)
    loss = check_number(loss_db_each, "splices.loss_db_each", minimum=0.0)
    return count, count * loss


def splitter_output_loss_db(
    explicit_loss_db: float | None, split_ratio: int | None
) -> tuple[float, bool]:
    """Loss (dB) of ONE selected splitter output: (loss_db, ideal_loss_used).

    Explicit stated insertion loss is used AS-IS (``ideal_loss_used`` False).
    Only when no explicit loss exists, the ideal split loss 10·log10(N) is
    returned (``ideal_loss_used`` True — the caller must emit warning
    ``splitter_ideal_loss_used``). The ideal loss is NEVER added on top of an
    explicit loss (CONTRACTS §4.4/§5.2, plan §4.4).
    """
    if explicit_loss_db is not None:
        return (
            check_number(
                explicit_loss_db, "splitters.insertion_loss_db_per_output", minimum=0.0
            ),
            False,
        )
    if split_ratio is None:
        raise CalculationError(
            "missing_required_input: splitter has neither an explicit insertion loss "
            "nor a split_ratio — splitter loss cannot be computed and is never invented"
        )
    if (
        isinstance(split_ratio, bool)
        or not isinstance(split_ratio, int)
        or split_ratio < 2
    ):
        raise UnitError(
            f"invalid_type: splitters.split_ratio must be an integer >= 2, got {split_ratio!r}"
        )
    return linear_to_db(split_ratio), True


def other_passive_loss_db(losses_db: Iterable[float]) -> float:
    """Sum of declared other-passive losses (dB)."""
    total = 0.0
    for index, loss in enumerate(losses_db):
        total += check_number(loss, f"other_passive[{index}].loss_db", minimum=0.0)
    return total


def physical_loss_db(
    fiber_loss_db_: float,
    connector_loss_db_: float,
    splice_loss_db_: float,
    splitter_loss_db_: float,
    other_passive_db: float,
) -> float:
    """The five physical path-loss items (dB). Aging/reserves are NOT included."""
    return (
        check_number(fiber_loss_db_, "fiber_loss_db", minimum=0.0)
        + check_number(connector_loss_db_, "connector_loss_db", minimum=0.0)
        + check_number(splice_loss_db_, "splice_loss_db", minimum=0.0)
        + check_number(splitter_loss_db_, "splitter_loss_db", minimum=0.0)
        + check_number(other_passive_db, "other_passive_db", minimum=0.0)
    )
