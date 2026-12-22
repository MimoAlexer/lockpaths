"""Scoped graph topology, degree rankings, and concrete cycle witnesses."""

from __future__ import annotations

from collections import Counter
from itertools import chain

from .graph import distances, path_records, strong_components, version_sets
from .model import Lockfile, Package, ordered


def _weak_count(graph: Lockfile, scope: set[Package]) -> int:
    remaining = set(scope)
    count = 0
    while remaining:
        count += 1
        pending = [remaining.pop()]
        while pending:
            p = pending.pop()
            for q in chain(graph.dependencies[p], graph.parents[p]):
                if q in remaining:
                    remaining.remove(q)
                    pending.append(q)
    return count


def is_cyclic(graph: Lockfile, group: set[Package]) -> bool:
    first = next(iter(group))
    return len(group) > 1 or first in graph.dependencies[first]


def cycle_witness(graph: Lockfile, group: set[Package], anchor: Package) -> list[dict]:
    # Reverse BFS gives a next hop back to the chosen anchor. Close a shortest
    # cycle through that anchor with its nearest outgoing in-group neighbor.
    toward = {}
    depth = distances(anchor, graph.parents, group, parents=toward)
    first = min((p for p in graph.dependencies[anchor] if p in group), key=depth.get)
    witness = [anchor.record(), first.record()]
    while first != anchor:
        first = toward[first]
        witness.append(first.record())
    return witness


def cycle_group(graph: Lockfile, group: set[Package], incoming: dict[Package, int]) -> dict:
    members = ordered(group)
    witness = cycle_witness(graph, group, members[0])
    internal = sum(q in group for p in group for q in graph.dependencies[p])
    return {
        "members": [p.record() for p in members],
        "witness": witness, "internal_edges": internal,
        "incoming_edges": sum(incoming[p] for p in group) - internal,
        "outgoing_edges": sum(len(graph.dependencies[p]) for p in group) - internal,
    }


def stats(graph: Lockfile, root: Package | None = None, *, top: int = 5) -> dict:
    parents = {}
    depth = distances(root, graph.dependencies, parents=parents) if root else None
    scope = set(depth if depth is not None else graph.dependencies)
    nodes = ordered(scope)
    incoming = {p: sum(q in scope for q in graph.parents[p]) for p in nodes}
    outgoing = {p: len(graph.dependencies[p]) for p in nodes}
    versions = version_sets(scope)
    strong_count = 0
    cyclic = []
    for group in strong_components(graph, scope):
        strong_count += 1
        if is_cyclic(graph, group):
            cyclic.append(group)
    cyclic.sort(key=lambda group: min(p.order() for p in group))

    def leaders(values: dict[Package, int]) -> list[dict]:
        ranking = sorted((p for p in nodes if values[p]), key=lambda p: -values[p])
        return [{"package": p.record(), "count": values[p]} for p in ranking[:top]]

    depths = farthest = None
    if depth is not None:
        levels = Counter(depth.values())
        depths = [{"depth": d, "packages": levels[d]} for d in sorted(levels)]
        farthest = path_records(root, max(nodes, key=depth.get), parents)
    return {
        "root": root.record() if root else None,
        "package_count": len(nodes), "name_count": len(versions),
        "edge_count": sum(outgoing.values()), "source_count": len({p.source for p in nodes}),
        "duplicate_names": sum(len(v) > 1 for v in versions.values()),
        "entry_count": sum(n == 0 for n in incoming.values()),
        "leaf_count": sum(n == 0 for n in outgoing.values()),
        "weak_components": _weak_count(graph, scope), "strong_components": strong_count,
        "cycle_count": len(cyclic), "cyclic_packages": sum(map(len, cyclic)),
        "cycles": [cycle_group(graph, group, incoming) for group in cyclic],
        "top_dependencies": leaders(incoming), "top_consumers": leaders(outgoing),
        "depths": depths, "farthest_path": farthest,
    }
