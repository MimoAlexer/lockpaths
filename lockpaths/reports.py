"""Deterministic graph reports shared by the human and JSON interfaces."""

from __future__ import annotations

from itertools import islice
from typing import Iterable

from .alternatives import ranked_paths
from .comparison import diff as diff
from .consumer_routes import ConsumerRoutes
from .duplicates import duplicates as duplicates
from .first_hop import branch_counts, restrict_first_hop
from .graph import (
    DirectedGraph, Edge, distances, edge_records, project, records, scope_of, shortest_paths, shortest_suffixes,
)
from .graph import decimal_count as decimal_count
from .model import InputError, Lockfile, Package, ordered
from .routes import mandatory_on_path


def roots(graph: Lockfile) -> dict:
    inferred = graph.inferred_root()
    return {
        "lock_version": graph.version,
        "package_count": len(graph.dependencies),
        "inferred": inferred.record() if inferred else None,
        "local": [
            {**p.record(), "required_by": len(graph.parents[p])}
            for p in ordered(graph.dependencies) if p.source is None
        ],
    }


def deps(graph: Lockfile, root: Package) -> dict:
    depth = distances(root, graph.dependencies)
    return {
        "root": root.record(),
        "direct": records(p for p, d in depth.items() if d == 1),
        "transitive": [
            {**p.record(), "distance": depth[p]}
            for p in ordered(p for p, d in depth.items() if d > 1)
        ],
        "outside_scope": len(graph.dependencies) - len(depth),
    }


def why(
    graph: DirectedGraph, root: Package, target: Package, limit: int, *,
    avoid: Iterable[Package] = (), avoid_edges: Iterable[Edge] = (), mandatory: bool = False,
    count: bool = False, offset: int | None = None,
    branches: bool = False, via: Package | None = None,
    alternatives: bool = False, max_extra_hops: int | None = None,
) -> dict:
    if alternatives and offset is not None:
        raise InputError("--offset is available only for shortest-path pages")
    if max_extra_hops is not None and (not alternatives or max_extra_hops < 0):
        raise InputError("--max-extra-hops needs --alternatives and a nonnegative bound")
    if offset is not None and offset < 0:
        raise InputError("--offset must be nonnegative")
    skipped, blocked = set(avoid), set(avoid_edges)
    if root in skipped or target in skipped:
        raise InputError("cannot exclude a route endpoint (root or target)")
    if via is not None:
        if via == root or via not in graph.dependencies[root]:
            raise InputError("--via must select a direct dependency other than the root")
        if target == root:
            raise InputError("a route to the root itself has no first hop")
    baseline = distances(root, graph.dependencies) if skipped or blocked else {}
    forward, reverse = project(graph, skipped, blocked, baseline)
    depth = distances(root, forward)
    selection = {}
    if branches:
        selection["branches"] = branch_counts(root, target, forward, reverse, depth)
    if via is not None:
        selection.update(via=via.record(), unrestricted_distance=depth.get(target))
        forward, reverse = restrict_first_hop(root, via, forward, reverse)
        depth = distances(root, forward)
    scope = set(depth)
    remaining = distances(target, reverse, scope)
    suffixes = None
    if count or branches or alternatives or offset is not None:
        suffixes = shortest_suffixes(forward, remaining, depth=depth, length=remaining.get(root))
    start = offset or 0
    paths = shortest_paths(root, target, forward, remaining, suffixes=suffixes, offset=start)
    total = suffixes.get(root, 0) if suffixes is not None else None
    if alternatives and total and total <= limit and max_extra_hops != 0:
        found = ranked_paths(next(paths), forward, remaining, limit + 1, max_extra_hops)
    else:
        # A full page of shortest paths with at least one shortest path left
        # needs no deviation searches, even for exponentially many ties.
        found = list(islice(paths, limit if suffixes is not None else limit + 1))
    result = {
        "root": root.record(),
        "target": target.record(),
        "distance": remaining.get(root),
        "required_by": records(p for p in reverse[target] if p in scope),
        "paths": [[p.record() for p in path] for path in found[:limit]],
        "truncated": len(found) > limit,
        **selection,
    }
    if alternatives:
        result.update(alternatives=True, max_extra_hops=max_extra_hops,
                      shortest_count=decimal_count(total),
                      truncated=len(found) > limit or total > limit)
    elif total is not None:
        end = start + len(found)
        result.update(shortest_count=decimal_count(total), offset=decimal_count(start),
                      next_offset=decimal_count(end) if end < total else None,
                      truncated=end < total)
    if skipped or blocked:
        result.update(
            excluded_packages=records(skipped), excluded_edges=edge_records(blocked),
            baseline_distance=baseline.get(target),
        )
    if mandatory:
        result["mandatory"] = None
        if root in remaining:
            # Mandatory components describe the graph, even on an empty page.
            witness = found[0] if found else next(shortest_paths(root, target, forward, remaining))
            vertices, edges = mandatory_on_path(forward, witness)
            result["mandatory"] = {
                "packages": [p.record() for p in vertices],
                "edges": [{"from": p.record(), "to": q.record()} for p, q in edges],
            }
    return result


def impact(
    graph: Lockfile, root: Package | None, target: Package, limit: int, *,
    routes: str | None = None, selected: Iterable[Package] = (),
    offset: int | None = None, paths_only: bool = False,
) -> dict:
    """Reverse consumers plus canonical local examples or a tied route page."""
    scope = scope_of(graph, root)
    remaining = distances(target, graph.parents, scope)
    consumers = sorted(
        (p for p in remaining if p != target), key=lambda p: (remaining[p], p.order())
    )
    local = [p for p in consumers if p.source is None]
    result = {
        "root": root.record() if root else None, "target": target.record(),
        "target_in_scope": target in scope, "local_count": len(local),
    }
    selected = list(selected)
    page = None
    if routes is not None or selected or offset is not None or paths_only:
        page = ConsumerRoutes(graph, scope, target, remaining, consumers, routes, selected)
        result.update(page.page(offset or 0, limit))
        direct = sum(remaining[p] == 1 for p in consumers)
        result.update(direct_count=direct, transitive_count=len(consumers) - direct)
        if paths_only:
            return result
    # Every consumer has at least one outgoing edge that reduces its distance.
    # Store just the first (canonical) next hop. No path enumeration is needed.
    next_hop = {
        p: next(child for child in graph.dependencies[p] if remaining.get(child) == remaining[p] - 1)
        for p in consumers
    }

    def record(p: Package) -> dict:
        row = {**p.record(), "distance": remaining[p], "next_hop": next_hop[p].record()}
        if page is not None:
            row.update(page.describe(p))
        return row

    def path(p: Package) -> list[dict]:
        answer = [p.record()]
        while p != target:
            p = next_hop[p]
            answer.append(p.record())
        return answer

    result.update(direct=[record(p) for p in consumers if remaining[p] == 1],
                  transitive=[record(p) for p in consumers if remaining[p] > 1])
    if page is None:
        result.update(paths=[path(p) for p in local[:limit]], truncated=len(local) > limit,
                      omitted=max(len(local) - limit, 0))
    return result
