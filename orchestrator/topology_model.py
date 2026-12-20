"""Reference-diamond topology model: graph, candidate paths, fixed-grid maths.

Source of truth: ``topology/reference-diamond.yaml`` (canonical fixture, sha
``f639873f…``) — loaded here, not re-typed, so the orchestrator cannot drift
from the fixture. The ONOS-facing port reference is the generated inventory
(``topology/generated/onos/reference-diamond-inventory.json``, sha ``c484360f…``).

Responsibilities (plan §7.2 steps 2-4, §7.4):
  - the ROADM graph + terminal->node mapping;
  - loop-free candidate path enumeration (simple paths, deterministic order);
  - the fixed-grid slot maths + GRID ENFORCEMENT (ADR-002 §14.7 item 2: the
    plan §6.3 example 193.1 THz lies outside the fixture grid and is rejected);
  - mapping a candidate path to (fibre links, QoT candidate_path uids);
  - the provisionability filter against the adapter's documented route table.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Optional

import yaml

from . import config

REPO_ROOT = Path(__file__).resolve().parent.parent
FIXTURE_PATH = REPO_ROOT / "topology" / "reference-diamond.yaml"
INVENTORY_PATH = (
    REPO_ROOT / "topology" / "generated" / "onos" / "reference-diamond-inventory.json"
)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


@dataclass
class Link:
    id: str
    end1: str
    end2: str
    length_km: float


@dataclass
class Terminal:
    id: str
    node: str


def route_variant_for(
    source: str, destination: str, roadms: list[str]
) -> Optional[str]:
    """BD-2 (TASK-A5-003): the adapter route-variant that realises the ROADM
    sequence ``roadms`` for the (source, destination) pair — the variant suffix
    of the matching ADAPTER_ROUTES 3-tuple key — or None when the canonical
    (variant-less) entry realises it. None is ALSO returned when no entry
    matches at all; combine with CandidatePath.is_provisionable() to tell the
    two apart (canonical-provisionable vs not-provisionable)."""
    for key, seq in config.ADAPTER_ROUTES.items():
        if key[0] == source and key[1] == destination and seq == roadms:
            return key[2] if len(key) == 3 else None
    return None


@dataclass
class CandidatePath:
    """One loop-free candidate route between a source and destination terminal."""

    source: str
    destination: str
    roadms: list[str]  # e.g. ["R1", "R2", "R4"]
    links: list[str]  # fibre link ids traversed, in order
    hop_count: int  # number of fibre spans

    def qot_candidate_path(self) -> list[str]:
        """QoT request candidate_path uids (EXACT topology element uids,
        ADR-002 §14.1 deviation 2): 'roadm R1', 'roadm R2', …"""
        return [f"roadm {n}" for n in self.roadms]

    def is_provisionable(self, variant: Optional[str] = None) -> bool:
        """True iff the adapter's route table realises this ROADM sequence for
        this (source, destination) pair (adapters/onos/README.md route table).
        ``variant`` (Phase 8b): route-variant suffix, e.g. "via-r3"."""
        key = (
            (self.source, self.destination, variant)
            if variant
            else (self.source, self.destination)
        )
        seq = config.ADAPTER_ROUTES.get(key)
        return seq is not None and seq == self.roadms

    def route_variant(self) -> Optional[str]:
        """BD-2 (TASK-A5-003): this path's adapter route parameter — the
        variant suffix realising its ROADM sequence (e.g. "via-r3"), or None
        for the canonical route. None is also returned for paths no adapter
        route realises (check is_provisionable() for that)."""
        return route_variant_for(self.source, self.destination, self.roadms)

    def provisionable_route(self) -> bool:
        """BD-2: provisionability under ANY declared route variant (canonical
        OR variant) — the BD-2 selectable-set predicate. Distinct from
        is_provisionable(), which keeps its Phase 7 canonical semantics."""
        return self.is_provisionable() or self.route_variant() is not None


class TopologyModel:
    """The reference diamond: graph, terminals, grid, candidate paths."""

    def __init__(self, fixture_path: Path = FIXTURE_PATH):
        self.fixture_path = fixture_path
        self.fixture_sha256 = sha256_file(fixture_path)
        with open(fixture_path, "r", encoding="utf-8") as f:
            doc = yaml.safe_load(f)
        self.topology_id: str = doc["topology_id"]

        # ROADM graph: node -> {neighbour: link_id}. Built from the fixture links.
        self.adjacency: dict[str, dict[str, str]] = {}
        self.links: dict[str, Link] = {}
        for link in doc["links"]:
            e1 = link["endpoints"][0]["node"]
            e2 = link["endpoints"][1]["node"]
            length = float(link["fiber"]["length_km"])
            self.links[link["id"]] = Link(link["id"], e1, e2, length)
            self.adjacency.setdefault(e1, {})[e2] = link["id"]
            self.adjacency.setdefault(e2, {})[e1] = link["id"]

        # Terminal -> node.
        self.terminals: dict[str, Terminal] = {
            t["id"]: Terminal(t["id"], t["node"]) for t in doc["terminals"]
        }
        self.nodes: list[str] = sorted(self.adjacency.keys())

        # Grid sanity: the fixture grid must match the declared config grid.
        sp = doc["spectrum"]
        assert int(sp["slot_count"]) == config.GRID_SLOT_COUNT, (
            "fixture slot_count drift"
        )
        assert int(sp["slot_width_hz"]) == config.GRID_SLOT_WIDTH_HZ, (
            "fixture slot_width drift"
        )
        assert int(sp["start_frequency_hz"]) == config.GRID_START_HZ, (
            "fixture start drift"
        )
        assert int(sp["slots_per_lightpath"]) == config.SLOTS_PER_LIGHTPATH

    # -- grid / slot maths (GRID ENFORCEMENT lives here) --------------------- #

    def slot_frequency_hz(self, slot: int) -> float:
        """1-based slot index -> centre frequency (Hz)."""
        if not 1 <= slot <= config.GRID_SLOT_COUNT:
            raise ValueError(
                f"slot {slot} outside fixed grid 1..{config.GRID_SLOT_COUNT}"
            )
        return config.GRID_START_HZ + (slot - 1) * config.GRID_SLOT_WIDTH_HZ

    def slot_from_frequency_hz(self, freq_hz: float) -> Optional[int]:
        """Centre frequency -> 1-based slot index, or None if OFF-GRID.

        This is the grid-enforcement primitive: a requested centre frequency
        that is not an exact fixture-grid position is rejected (the plan §6.3
        example 193.1 THz is outside 191.35-191.70 THz and returns None).
        """
        if config.GRID_SLOT_WIDTH_HZ <= 0:
            return None
        offset = freq_hz - config.GRID_START_HZ
        if offset < 0:
            return None
        idx_f = offset / config.GRID_SLOT_WIDTH_HZ  # 0-based raster position
        nearest = round(idx_f)
        if abs(idx_f - nearest) > 1e-6:
            return None  # not an exact raster position
        idx = nearest + 1  # 1-based slot index
        if not 1 <= idx <= config.GRID_SLOT_COUNT:
            return None
        return idx

    def validate_frequency_on_grid(self, freq_hz: float) -> tuple[bool, str]:
        """(ok, reason) for a requested centre frequency."""
        slot = self.slot_from_frequency_hz(freq_hz)
        if slot is None:
            return False, (
                f"center_frequency_hz {freq_hz} is off the fixed grid "
                f"({config.GRID_SLOT_COUNT} x {config.GRID_SLOT_WIDTH_HZ} Hz, "
                f"{config.GRID_START_HZ}-{config.GRID_LAST_HZ} Hz)"
            )
        return True, f"on grid at slot {slot}"

    # -- candidate paths ----------------------------------------------------- #

    def terminal_node(self, terminal_id: str) -> str:
        t = self.terminals.get(terminal_id)
        if t is None:
            raise ValueError(f"unknown terminal {terminal_id}")
        return t.node

    def trx_uid(self, terminal_id: str) -> str:
        """QoT source/destination uid for a terminal (EXACT topology element uid,
        ADR-002 §14.1 deviation 2). Terminal T-R1 sits on ROADM R1 and its
        transceiver is 'trx R1' in the generated artifact (verified against
        topology/generated/gnpy/reference-diamond.network.json)."""
        return f"trx {self.terminal_node(terminal_id)}"

    @lru_cache(maxsize=None)
    def _simple_paths(self, src: str, dst: str) -> tuple[tuple[str, ...], ...]:
        """All loop-free simple paths (node tuples) src->dst, deterministic
        order: fewest hops first, then lexicographic."""
        results: list[tuple[str, ...]] = []

        def dfs(node: str, visited: set[str], path: list[str]) -> None:
            if node == dst:
                results.append(tuple(path))
                return
            for nb in sorted(self.adjacency.get(node, {})):
                if nb not in visited:
                    dfs(nb, visited | {nb}, path + [nb])

        if src not in self.adjacency or dst not in self.adjacency:
            return ()
        dfs(src, {src}, [src])
        results.sort(key=lambda p: (len(p), p))
        return tuple(results)

    def candidate_paths(
        self, source_terminal: str, destination_terminal: str, k: int
    ) -> list[CandidatePath]:
        """Up to K loop-free candidate paths between two terminals.

        Enumeration is over the ROADM graph; the source/destination terminals
        anchor the endpoints. K semantics: min(K_config, available) — recorded
        by the caller (plan §7.2 step 3). Order: fewest hops first.
        """
        src_node = self.terminal_node(source_terminal)
        dst_node = self.terminal_node(destination_terminal)
        out: list[CandidatePath] = []
        for node_path in self._simple_paths(src_node, dst_node)[:k]:
            links = [
                self.adjacency[node_path[i]][node_path[i + 1]]
                for i in range(len(node_path) - 1)
            ]
            out.append(
                CandidatePath(
                    source=source_terminal,
                    destination=destination_terminal,
                    roadms=list(node_path),
                    links=links,
                    hop_count=len(links),
                )
            )
        return out

    def provisionable_candidates(
        self, source_terminal: str, destination_terminal: str, k: int
    ) -> list[CandidatePath]:
        """Candidate paths the adapter can actually provision (route-table
        match). For the current fixture this is the canonical via-R2 route per
        direction; the second principal route (via-R3) and the chord routes are
        loop-free but NOT adapter-provisionable (documented limitation)."""
        return [
            c
            for c in self.candidate_paths(source_terminal, destination_terminal, k)
            if c.is_provisionable()
        ]

    def path_total_length_km(self, path: CandidatePath) -> float:
        return sum(self.links[lid].length_km for lid in path.links)


@lru_cache(maxsize=1)
def get_topology() -> TopologyModel:
    return TopologyModel()
