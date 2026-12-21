"""Route-graph primitives: node/edge validation and simple-path enumeration.

v1 policy (CONTRACTS.md §4.3, brief step 6): chains and splitter branches
only — cycles are rejected anywhere in the graph, and the source→destination
route must have exactly one simple path. Validation collects ALL rule-class
errors and raises the frozen ``RouteError`` (never a new exception name).

Amendment A0-5 destination rule: the destination MAY be a splitter node when
``components.splitters[].selected_outputs`` declares the tapped outputs at
that node (the caller passes those nodes in; PON scenarios rely on it).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable

from .errors import RouteError
from .profile import ResolvedFiberProperties

NODE_KINDS = frozenset({"terminal", "junction", "splitter"})


@dataclass(frozen=True)
class RouteEdge:
    id: str
    from_node: str
    to_node: str
    fiber_profile_id: str | None  # None only on non-fiber edges (v1: none exist)
    length_km: float | None  # null per amendment A0-5
    resolved: ResolvedFiberProperties | None = None  # resolved at load time


def _collect_errors(
    nodes: Iterable[dict], edges: Iterable[dict], source: str, destination: str
) -> tuple[list[str], set[str], dict[str, list[dict]]]:
    errors: list[str] = []
    node_ids: set[str] = set()
    node_list = list(nodes)
    edge_list = list(edges)

    for index, node in enumerate(node_list):
        if not isinstance(node, dict):
            errors.append(f"dangling_node: nodes[{index}] must be a mapping")
            continue
        node_id = node.get("id")
        if not isinstance(node_id, str) or not node_id:
            errors.append(f"dangling_node: nodes[{index}] has no valid id")
            continue
        if node_id in node_ids:
            errors.append(f"duplicate_id: duplicate route node id {node_id!r}")
        node_ids.add(node_id)
        if node.get("kind") not in NODE_KINDS:
            errors.append(
                f"invalid_type: node {node_id!r} kind={node.get('kind')!r} is not one of {sorted(NODE_KINDS)}"
            )

    adjacency: dict[str, list[dict]] = {node_id: [] for node_id in node_ids}
    edge_ids: set[str] = set()
    for index, edge in enumerate(edge_list):
        if not isinstance(edge, dict):
            errors.append(f"duplicate_edge: edges[{index}] must be a mapping")
            continue
        edge_id = edge.get("id")
        if not isinstance(edge_id, str) or not edge_id:
            errors.append(f"duplicate_edge: edges[{index}] has no valid id")
            continue
        if edge_id in edge_ids:
            errors.append(f"duplicate_edge: duplicate edge id {edge_id!r}")
        edge_ids.add(edge_id)
        origin = edge.get("from")
        target = edge.get("to")
        if origin not in node_ids:
            errors.append(
                f"dangling_node: edge {edge_id!r} origin {origin!r} is not a declared node"
            )
        if target not in node_ids:
            errors.append(
                f"dangling_node: edge {edge_id!r} target {target!r} is not a declared node"
            )
        if origin in node_ids and target in node_ids:
            adjacency[origin].append(edge)

    if source not in node_ids:
        errors.append(f"endpoint_mismatch: source {source!r} is not a declared node")
    if destination not in node_ids:
        errors.append(
            f"endpoint_mismatch: destination {destination!r} is not a declared node"
        )
    return errors, node_ids, adjacency


def validate_route(
    nodes: Iterable[dict],
    edges: Iterable[dict],
    source: str,
    destination: str,
    splitter_destination_nodes: frozenset[str] = frozenset(),
) -> None:
    """Raise ``RouteError`` with every rule-class violation found (collect-all)."""
    errors, node_ids, adjacency = _collect_errors(nodes, edges, source, destination)

    if not errors:
        # Cycle detection (DFS colouring); v1 disallows cycles in the graph.
        color: dict[str, int] = {node_id: 0 for node_id in node_ids}

        def visit(node_id: str) -> bool:
            color[node_id] = 1
            for edge in sorted(adjacency.get(node_id, []), key=lambda item: item["id"]):
                neighbour = edge["to"]
                if color.get(neighbour) == 1:
                    errors.append(
                        f"cycle_not_allowed: edge {edge['id']!r} closes a cycle ({node_id} -> {neighbour})"
                    )
                    return True
                if color.get(neighbour) == 0 and visit(neighbour):
                    return True
            color[node_id] = 2
            return False

        for node_id in sorted(node_ids):
            if color[node_id] == 0 and visit(node_id):
                break

    if not errors:
        paths = enumerate_simple_paths(edges, source, destination)
        if not paths:
            errors.append(
                f"route_disconnected: no simple path connects source {source!r} to destination {destination!r}"
            )
        elif len(paths) > 1:
            rendered = "; ".join(
                "[" + ", ".join(edge["id"] for edge in path) + "]" for path in paths
            )
            errors.append(
                f"route_disconnected: v1 requires exactly one simple source->destination path, found {len(paths)}: {rendered}"
            )

    if not errors:
        kinds = {
            node["id"]: node.get("kind")
            for node in nodes
            if isinstance(node, dict) and isinstance(node.get("id"), str)
        }
        if (
            kinds.get(destination) == "splitter"
            and destination not in splitter_destination_nodes
        ):
            errors.append(
                f"endpoint_mismatch: destination {destination!r} is a splitter node; amendment A0-5 "
                "allows this only when components.splitters[].selected_outputs declares its tapped outputs"
            )

    if errors:
        raise RouteError("invalid route graph: " + "; ".join(errors))


def enumerate_simple_paths(
    edges: Iterable[dict], source: str, destination: str
) -> list[list[dict]]:
    """Every simple source->destination path, ordered deterministically by edge id."""
    adjacency: dict[str, list[dict]] = {}
    for edge in edges:
        if not isinstance(edge, dict):
            continue
        adjacency.setdefault(edge.get("from"), []).append(edge)
    for bucket in adjacency.values():
        bucket.sort(key=lambda item: str(item.get("id")))

    paths: list[list[dict]] = []

    def walk(node_id: Any, path: list[dict], visited: set) -> None:
        if node_id == destination:
            paths.append(list(path))
            return
        visited.add(node_id)
        for edge in adjacency.get(node_id, []):
            if edge.get("to") in visited:
                continue
            path.append(edge)
            walk(edge.get("to"), path, visited)
            path.pop()
        visited.remove(node_id)

    walk(source, [], set())
    paths.sort(key=lambda path: tuple(str(edge.get("id")) for edge in path))
    return paths


def enumerate_paths(scenario: Any) -> list[tuple[RouteEdge, ...]]:
    """Simple paths of a ``ValidatedScenario`` as tuples of ``RouteEdge`` (v1)."""
    raw_edges = [
        {
            "id": edge.id,
            "from": edge.from_node,
            "to": edge.to_node,
        }
        for edge in scenario.edges
    ]
    by_id = {edge.id: edge for edge in scenario.edges}
    return [
        tuple(by_id[raw["id"]] for raw in path)
        for path in enumerate_simple_paths(
            raw_edges, scenario.source, scenario.destination
        )
    ]
