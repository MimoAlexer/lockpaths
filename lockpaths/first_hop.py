"""Shortest route statistics and selection for one direct dependency."""

from __future__ import annotations

from .graph import Adjacency, decimal_count, distances, shortest_suffixes
from .model import InputError, Lockfile, Package


def select_via(graph: Lockfile, root: Package, selector: str) -> Package:
    candidates = set(graph.dependencies[root]) - {root}
    branch = graph.select(selector, candidates)
    if branch not in candidates:
        raise InputError("--via must select a direct dependency other than the root")
    return branch


def restrict_first_hop(root: Package, via: Package, forward: Adjacency,
                       reverse: Adjacency) -> tuple[Adjacency, Adjacency]:
    """Retain sibling packages and all of their non-root incoming edges."""
    if via not in forward[root]:
        raise InputError("cannot exclude the selected --via package or its direct edge")
    following, parents = dict(forward), dict(reverse)
    for child in forward[root]:
        if child != via:
            parents[child] = tuple(p for p in parents[child] if p != root)
    following[root] = (via,)
    return following, parents


def branch_counts(root: Package, target: Package, forward: Adjacency,
                  reverse: Adjacency, depth: dict[Package, int]) -> dict:
    """One reverse traversal, without reentering the original root."""
    first = [p for p in forward[root] if p != root]
    remaining = distances(target, reverse, depth.keys() - {root})
    suffixes = shortest_suffixes(forward, remaining)
    reaching = [p for p in first if p in remaining]
    # Stable sort preserves the canonical child order within a distance group.
    reaching.sort(key=remaining.get)
    rows = [{
        "branch": p.record(), "distance": 1 + remaining[p],
        "shortest_count": decimal_count(suffixes[p]),
        "extra_hops": 1 + remaining[p] - depth[target],
    } for p in reaching]
    return {"total": len(first), "reaching": len(rows), "rows": rows}
