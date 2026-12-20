"""§7.3 routing + spectrum allocation policies.

Declared algorithm set (small and comparable, plan §7.3):

Routing
  - ``shortest_path`` (baseline): fewest fibre spans; QoT admission after route
    selection. Deterministic tie-break (slot, then ROADM sequence).
  - ``qot_aware_k`` (default): evaluate up to K loop-free candidate paths and
    select among the feasible candidates with the DECLARED cost function below.
    ``rank()`` exposes the full ranked feasible list (rank 0 = selection).

Spectrum allocation
  - ``first_fit`` (DEFAULT): the lowest-frequency (lowest 1-based index) slot
    that is free on EVERY link of the path (spectrum continuity) and satisfies
    the declared guard-band policy. Fixed grid, one slot per lightpath (§7.4).
  - ``least_loaded`` (BD-1, TASK-A5-003): among the candidate slots of the
    path, pick the slot maximising the MINIMUM contiguous free-run length over
    the path's links (declared formula: config.py SLOT_LEAST_LOADED block).
    Deterministic tie-break: equal score -> lower slot frequency first
    (= first_fit order); links scanned in fixture order. No RNG, no clock.

Route preferences (BD-2, TASK-A5-003)
  Admission may carry an OPTIONAL route preference (config.ROUTE_PREFERENCES:
  "via-r2" = canonical adapter route, "via-r3" = adapter route variant). It
  FILTERS the candidate set; it never changes a policy's ordering rule. With
  no preference (null), qot_aware_k evaluates BOTH declared candidate routes
  and ranks them under the existing policy ordering — via-r3 entries are
  selectable via their adapter route variant (K_effective counts them).
  Declared boundary: shortest_path with no route preference keeps the
  pre-BD-2 canonical-only selectable set (decisions byte-identical by
  construction); an explicit preference applies under either policy.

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
    # BD-2 (TASK-A5-003): the adapter route parameter realising this entry's
    # path — None = canonical (POST /paths payload unchanged), "via-r3" = the
    # adapter route variant. Feeds admission's submit_path(route=...).
    route_variant: Optional[str] = None


def enumerate_candidates(
    topo: TopologyModel,
    source: str,
    destination: str,
    k: int,
    include_variants: bool = False,
):
    """Return (candidates, info). candidates = up to K loop-free paths (fewest
    hops first). info records K semantics for the run manifest: K_config, the
    loop-free available count, and the provisionable (adapter-realizable) count.

    ``include_variants`` (BD-2, TASK-A5-003): count as provisionable every path
    the adapter can realise under ANY declared route variant (canonical OR a
    route-table variant suffix), so K_effective becomes real when a variant
    route exists. Default False keeps the Phase 7/8 canonical-only semantics
    (restoration's recompute records unchanged).
    """
    all_paths = topo.candidate_paths(
        source, destination, k=max(k, config.GRID_SLOT_COUNT) + 4
    )
    candidates = all_paths[:k]
    if include_variants:
        provisionable = [c for c in candidates if c.provisionable_route()]
        k_semantics = (
            "min(K_config, available_provisionable); provisionable counts "
            "adapter route variants (BD-2); loop-free set may be larger"
        )
    else:
        provisionable = [c for c in candidates if c.is_provisionable()]
        k_semantics = (
            "min(K_config, available_provisionable); loop-free set may be larger"
        )
    info = {
        "K_config": k,
        "loop_free_available": len(all_paths),
        "candidates_considered": len(candidates),
        "provisionable_available": len(provisionable),
        "K_effective": min(k, len(provisionable)) if provisionable else 0,
        "K_semantics": k_semantics,
    }
    return candidates, info


def first_fit_slot(topo: TopologyModel, store, path: CandidatePath) -> Optional[int]:
    """Lowest 1-based slot free on every link of the path (continuity + the
    declared guard-band policy). None if no slot on the grid is free."""
    for slot in range(1, config.GRID_SLOT_COUNT + 1):
        if store.is_slot_free_on_links(path.links, slot):
            return slot
    return None


def _free_run_length(store, link_id: str, slot: int) -> int:
    """Length of the maximal contiguous run of free slots on ``link_id`` that
    contains ``slot`` (BD-1 least_loaded formula component)."""
    length = 0
    s = slot
    while s >= 1 and store.is_slot_free_on_links([link_id], s):
        length += 1
        s -= 1
    s = slot + 1
    while s <= config.GRID_SLOT_COUNT and store.is_slot_free_on_links([link_id], s):
        length += 1
        s += 1
    return length


def least_loaded_slot(topo: TopologyModel, store, path: CandidatePath) -> Optional[int]:
    """BD-1 (TASK-A5-003): the slot maximising the MINIMUM contiguous free-run
    length over the path's links (declared formula: config.py). Deterministic
    tie-break: equal score -> lower slot frequency first (first_fit order);
    links scanned in fixture order. No RNG, no clock. None if no slot on the
    grid is free on every link (same spectrum-continuity domain as first_fit).
    """
    best_slot: Optional[int] = None
    best_score = -1
    for slot in range(1, config.GRID_SLOT_COUNT + 1):
        if not store.is_slot_free_on_links(path.links, slot):
            continue  # continuity: a candidate slot is free on EVERY path link
        runs = [_free_run_length(store, link, slot) for link in path.links]
        score = min(runs)
        if score > best_score:  # strict >: ties keep the lower frequency first
            best_score = score
            best_slot = slot
    return best_slot


def candidate_matches_route_preference(
    cand: CandidatePath, route: Optional[str]
) -> bool:
    """BD-2 (TASK-A5-003): does ``cand`` satisfy an optional route preference?
    None = no preference (every candidate passes). A preference keeps only the
    candidates the adapter realises under it: "via-r2" (canonical parameter)
    keeps canonically-provisionable paths; a variant preference keeps paths
    whose ADAPTER_ROUTES variant suffix matches."""
    if route is None:
        return True
    adapter_param = config.ROUTE_PREFERENCES[
        route
    ]  # KeyError impossible: validated in step 1
    if adapter_param is None:
        return cand.is_provisionable()
    return cand.route_variant() == adapter_param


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


def rank(
    entries: list[CandidateEntry], policy: str, store=None
) -> list[CandidateEntry]:
    """Apply the declared routing policy to the feasible candidates and return
    the RANKED list (rank 0 = selection; empty when nothing is selectable).
    Provisionability is a hard constraint: only adapter-realizable entries are
    ranked (BD-2: a via-r3 entry is adapter-realizable under its route variant
    — CandidateEntry.provisionable carries that decision).

    - shortest_path: fewest spans (tie-break slot, then ROADM sequence) —
      unchanged semantics. Admission's declared boundary (TASK-A5-003): with
      no route preference this policy keeps the pre-BD-2 canonical-only
      selectable set, so its decisions are byte-identical by construction.
    - qot_aware_k:   lowest declared cost (requires ``store`` for the occupancy
      term; the margin term is nulls-semantic via routing._margin_normalized).
      Stable sort: equal cost keeps the candidate-list (enumeration) order —
      the canonical route ranks ahead of a variant route on a tie, which is
      what keeps route=null decisions identical to pre-BD-2 on clean ledgers.
    """
    selectable = [e for e in entries if e.provisionable]
    if not selectable:
        return []
    if policy == config.ROUTING_SHORTEST_PATH:
        return sorted(
            selectable, key=lambda e: (e.path.hop_count, e.slot, e.path.roadms)
        )
    if policy == config.ROUTING_QOT_AWARE_K:
        if store is None:
            raise ValueError(
                "qot_aware_k selection requires the store (occupancy term)"
            )

        def _cost(e: CandidateEntry) -> float:
            detailed_rx = config.MODE_ALLOWLIST[e.mode.partition("/")[2]]["detailed_rx"]
            return cost(store, e.path, e.slot, e.qot_result, detailed_rx)

        return sorted(selectable, key=_cost)
    raise ValueError(f"unknown routing policy {policy}")


def select(
    entries: list[CandidateEntry], policy: str, store=None
) -> Optional[CandidateEntry]:
    """rank()[0] — the selected entry (or None). Kept as the selection seam."""
    ranked = rank(entries, policy, store)
    return ranked[0] if ranked else None
