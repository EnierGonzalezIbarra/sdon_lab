"""§7.3 routing + spectrum allocation policies.

Declared algorithm set (small and comparable, plan §7.3):

Routing
  - ``shortest_path`` (baseline): fewest fibre spans; QoT admission after route
    selection. Deterministic tie-break (slot, then ROADM sequence).
  - ``qot_aware_k`` (default): evaluate up to K loop-free candidate paths and
    select among the feasible candidates with the DECLARED cost function below.

Spectrum allocation
  - ``first_fit``: the lowest-frequency (lowest 1-based index) slot that is free
    on EVERY link of the path (spectrum continuity) and satisfies the declared
    guard-band policy. Fixed grid, one slot per lightpath (plan §7.4).

Declared cost function (config.cost_formula_documentation — this is the formula
that would make anything called "least congested" legitimate):

    cost = hop_count
         + W_OCC * occupancy_fraction
         + margin_term

    occupancy_fraction = max over the path's links of reserved_slots/GRID_SLOT_COUNT
    margin_term        = W_QOT * (1 - margin_normalized)
    margin_normalized  = clamp(q_margin_db/10, 0, 1)   for detailed_rx modes
                       = clamp(osnr_db/20, 0, 1)        for OSNR-only modes
    If NEITHER metric is present the margin_term is 0 (neutral — nulls-semantic).
    W_OCC = W_QOT = 1.0.  Lower cost is better.

Guard-band policy (config.GUARD_BAND_POLICY): contiguous 50 GHz raster, NO extra
guard band beyond the raster spacing; occupied bandwidth 36.8 GHz <= one 50 GHz
slot. A slot is free iff unreserved on every link of the path (adjacent-slot
usage on a shared link is allowed — declared once, implemented consistently).

Nulls-semantic: the margin term never fabricates a metric. OSNR-only modes have
no q_margin (null), so the term falls back to osnr_db; if neither is present the
term is neutral (0). See qot/contract.py nulls-semantic.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from . import config
from .topology_model import CandidatePath, TopologyModel


@dataclass
class CandidateEntry:
    """One feasible (path, mode, slot, qot_result) candidate for selection."""

    path: CandidatePath
    mode: str  # '<trx_type>/<trx_mode>'
    slot: int
    center_frequency_hz: float
    qot_result: dict  # QoT response (qot.contract)
    provisionable: bool


def enumerate_candidates(topo: TopologyModel, source: str, destination: str, k: int):
    """Return (candidates, info). candidates = up to K loop-free paths (fewest
    hops first). info records K semantics for the run manifest: K_config, the
    loop-free available count, and the provisionable (adapter-realizable) count.
    """
    all_paths = topo.candidate_paths(
        source, destination, k=max(k, config.GRID_SLOT_COUNT) + 4
    )
    candidates = all_paths[:k]
    provisionable = [c for c in candidates if c.is_provisionable()]
    info = {
        "K_config": k,
        "loop_free_available": len(all_paths),
        "candidates_considered": len(candidates),
        "provisionable_available": len(provisionable),
        "K_effective": min(k, len(provisionable)) if provisionable else 0,
        "K_semantics": "min(K_config, available_provisionable); loop-free set may be larger",
    }
    return candidates, info


def first_fit_slot(topo: TopologyModel, store, path: CandidatePath) -> Optional[int]:
    """Lowest 1-based slot free on every link of the path (continuity + the
    declared guard-band policy). None if no slot on the grid is free."""
    for slot in range(1, config.GRID_SLOT_COUNT + 1):
        if store.is_slot_free_on_links(path.links, slot):
            return slot
    return None


def _occupancy_fraction(store, path: CandidatePath) -> float:
    """Max over the path's links of reserved_slots / GRID_SLOT_COUNT."""
    live = store.list_live_reservations()
    per_link: dict[str, set[int]] = {}
    for r in live:
        per_link.setdefault(r["link_id"], set()).add(r["slot_index"])
    if not per_link:
        return 0.0
    worst = 0
    for link in path.links:
        frac = len(per_link.get(link, ())) / config.GRID_SLOT_COUNT
        worst = max(worst, frac)
    return worst


def _margin_normalized(qot_result: dict, detailed_rx: bool):
    """Normalised margin in [0,1] (higher = better), or None when the worker
    produced NO margin metric at all. Nulls-semantic (never fabricate):
    detailed_rx -> q_margin_db; else fall back to osnr_db; else None."""
    if detailed_rx:
        q = qot_result.get("q_margin_db")
        if q is not None:
            return max(0.0, min(1.0, q / config.COST_Q_MARGIN_REF_DB))
    osnr = qot_result.get("osnr_db")
    if osnr is not None:
        return max(0.0, min(1.0, osnr / config.COST_OSNR_REF_DB))
    return None


def _margin_term(qot_result: dict, detailed_rx: bool) -> float:
    """The QoT margin contribution to the cost: W_QOT * (1 - margin_normalized).
    Nulls-semantic: if NEITHER q_margin nor osnr is present the term is 0.0
    (neutral — the route is neither rewarded nor penalised on a metric the
    worker could not produce; it has already passed feasibility/policy)."""
    norm = _margin_normalized(qot_result, detailed_rx)
    if norm is None:
        return 0.0
    return config.COST_W_QOT * (1.0 - norm)


def cost(
    store, path: CandidatePath, slot: int, qot_result: dict, detailed_rx: bool
) -> float:
    """The declared cost function (lower is better). See module docstring."""
    return (
        path.hop_count
        + config.COST_W_OCC * _occupancy_fraction(store, path)
        + _margin_term(qot_result, detailed_rx)
    )


def select(
    entries: list[CandidateEntry], policy: str, store=None
) -> Optional[CandidateEntry]:
    """Apply the declared routing policy to the feasible candidates and return
    the selected entry (or None). Provisionability is a hard constraint: only
    adapter-realizable entries are selectable.

    - shortest_path: fewest spans (tie-break slot, then ROADM sequence).
    - qot_aware_k:   lowest declared cost (requires ``store`` for the occupancy
      term; the margin term is nulls-semantic via routing._margin_normalized).
    """
    selectable = [e for e in entries if e.provisionable]
    if not selectable:
        return None
    if policy == config.ROUTING_SHORTEST_PATH:
        return min(selectable, key=lambda e: (e.path.hop_count, e.slot, e.path.roadms))
    if policy == config.ROUTING_QOT_AWARE_K:
        if store is None:
            raise ValueError(
                "qot_aware_k selection requires the store (occupancy term)"
            )

        def _cost(e: CandidateEntry) -> float:
            detailed_rx = config.MODE_ALLOWLIST[e.mode.partition("/")[2]]["detailed_rx"]
            return cost(store, e.path, e.slot, e.qot_result, detailed_rx)

        return min(selectable, key=_cost)
    raise ValueError(f"unknown routing policy {policy}")
