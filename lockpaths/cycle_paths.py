"""Explain nonempty cycles through one exact package identity."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from .disjoint import disjoint
from .graph import Edge, scope_of
from .model import InputError, Lockfile, Package
from .reports import why


@dataclass(frozen=True, slots=True)
class _Departure(Package):
    """Separate graph vertex with the original package's spelling and order.

    Dataclass equality is type-sensitive, so the departure and the original
    return vertex differ internally. Both emit the same package record.
    """


class SplitAnchor:
    """Turn simple cycles into ordinary simple paths between distinct endpoints."""

    def __init__(self, graph: Lockfile, anchor: Package):
        start = self.start = _Departure(anchor.name, anchor.version, anchor.source, _rank=anchor._rank)
        self.anchor = anchor
        self.dependencies = graph.dependencies.copy()
        self.parents = graph.parents.copy()
        self.dependencies[anchor] = ()
        self.dependencies[start] = graph.dependencies[anchor]
        self.parents[start] = ()
        # Every outgoing link leaves the new vertex. Incoming links stay on
        # the original vertex, so a self-loop becomes a one-step path.
        for q in self.dependencies[start]:
            self.parents[q] = tuple(start if p == anchor else p for p in graph.parents[q])

    def edge(self, edge: Edge) -> Edge:
        p, q = edge
        return (self.start if p == self.anchor else p), q


def _prepare(
    graph: Lockfile, anchor: Package, root: Package | None, avoid: Iterable[Package],
    avoid_edges: Iterable[Edge],
) -> tuple[SplitAnchor, set[Package], set[Edge]]:
    if anchor not in graph.dependencies or (root is not None and anchor not in scope_of(graph, root)):
        raise InputError("cycle anchor is outside the selected scope")
    skipped, blocked = set(avoid), set(avoid_edges)
    if anchor in skipped:
        raise InputError("cannot exclude the cycle anchor")
    if skipped or blocked:
        excluded = skipped | {p for edge in blocked for p in edge}
        if not excluded <= scope_of(graph, anchor):
            raise InputError("exclusion is outside the cycle anchor's reachable graph")
        # Validate the original endpoints before splitting. The return vertex
        # itself is unreachable from the departure when the anchor is acyclic.
        for p, q in sorted(blocked, key=lambda edge: (edge[0].order(), edge[1].order())):
            if q not in graph.dependencies[p]:
                raise InputError(f"no edge from {p.selector} to {q.selector}")
    split = SplitAnchor(graph, anchor)
    return split, skipped, blocked


def cycle_cuts(
    graph: Lockfile, anchor: Package, *, root: Package | None = None,
    mode: str = "edges", limit: int | None = 10, avoid: Iterable[Package] = (),
    avoid_edges: Iterable[Edge] = (),
) -> dict:
    """Maximize independent closed paths and certify a smallest local cut."""
    if limit is not None and limit < 1:
        raise InputError("cycle cut limit must be positive")
    split, skipped, blocked = _prepare(graph, anchor, root, avoid, avoid_edges)
    result = disjoint(split, split.start, anchor, mode=mode, limit=limit,
                      avoid=skipped, avoid_edges=map(split.edge, blocked))
    result["anchor"] = result.pop("target")
    result["root"] = root.record() if root else None
    result["self_loop"] = result.pop("direct")
    return result


def cycle_paths(
    graph: Lockfile, anchor: Package, *, root: Package | None = None,
    limit: int = 10, offset: int = 0, via: Package | None = None,
    mandatory: bool = False, branches: bool = False, alternatives: bool = False,
    max_extra_hops: int | None = None, avoid: Iterable[Package] = (),
    avoid_edges: Iterable[Edge] = (),
) -> dict:
    """Find cycles starting and ending at anchor, which must be in scope."""
    if not 1 <= limit <= 1000:
        raise InputError("cycle path limit must be between 1 and 1000")
    if alternatives and offset:
        raise InputError("--offset is available only for shortest cycles")
    split, skipped, blocked = _prepare(graph, anchor, root, avoid, avoid_edges)
    if via is not None and via not in graph.dependencies[anchor]:
        raise InputError("--via must select a direct dependency of the cycle anchor")
    result = why(split, split.start, anchor, limit, count=True, mandatory=mandatory,
                 branches=branches, via=via, alternatives=alternatives,
                 max_extra_hops=max_extra_hops, offset=None if alternatives else offset,
                 avoid=skipped, avoid_edges=map(split.edge, blocked))
    result["anchor"] = result.pop("target")
    result["root"] = root.record() if root else None
    result["returning"] = result.pop("required_by")
    return result
