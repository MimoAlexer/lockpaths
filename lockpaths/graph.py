"""Shared graph traversal, filtering, and deterministic record conversion."""

from __future__ import annotations

from collections import defaultdict, deque
from decimal import Decimal
from typing import Iterable, Iterator, Mapping, Protocol

from .model import InputError, Lockfile, Package, ordered


Adjacency = Mapping[Package, tuple[Package, ...]]
Edge = tuple[Package, Package]


class DirectedGraph(Protocol):
    """Read-only adjacency interface for original and derived graph views."""

    @property
    def dependencies(self) -> Adjacency: ...

    @property
    def parents(self) -> Adjacency: ...


def decimal_count(value: int) -> str:
    """A lossless JSON string even for counts with thousands of digits."""
    return format(Decimal(value), "f")


def distances(
    start: Package, edges: Adjacency, allowed: set[Package] | None = None, *,
    parents: dict[Package, Package] | None = None
) -> dict[Package, int]:
    """Breadth first traversal, including start and excluding unreachable IDs."""
    if allowed is not None and start not in allowed:
        return {}
    if parents is not None:
        parents[start] = start
    depth = {start: 0}
    queue = deque([start])
    while queue:
        package = queue.popleft()
        for neighbor in edges[package]:
            if neighbor not in depth and (allowed is None or neighbor in allowed):
                depth[neighbor] = depth[package] + 1
                if parents is not None:
                    parents[neighbor] = package
                queue.append(neighbor)
    return depth


def shortest_suffixes(
    edges: Adjacency, remaining: dict[Package, int], *,
    depth: dict[Package, int] | None = None, length: int | None = None
) -> dict[Package, int]:
    """Count paths to the target for every reachable starting point.

    Reverse BFS inserts vertices in increasing distance to the target.
    A single-source query can restrict work to its own shortest-path DAG.
    """
    counts = {}
    for p, distance in remaining.items():
        if depth is not None and depth[p] + distance != length:
            continue
        counts[p] = 1 if distance == 0 else sum(
            counts[q] for q in edges[p] if remaining.get(q) == distance - 1
        )
    return counts


def shortest_paths(
    root: Package, target: Package, edges: Adjacency, remaining: dict[Package, int],
    *, suffixes: dict[Package, int] | None = None, offset: int = 0,
) -> Iterator[list[Package]]:
    """Enumerate only paths that reduce reverse distance at every step.

    Iterators hold the traversal stack. Long chains never consume Python's
    recursion budget, and a caller can stop before expanding later branches.
    """
    if root not in remaining or (suffixes is not None and offset >= suffixes[root]):
        return
    if offset and suffixes is None:
        raise ValueError("nonzero offset requires suffix counts")
    if root == target:
        yield [root]
        return
    path = [root]
    stack = [iter(edges[root])]
    while stack:
        child = next(stack[-1], None)
        if child is None:
            stack.pop()
            path.pop()
        elif remaining.get(child) == remaining[path[-1]] - 1:
            if offset and suffixes is not None and offset >= suffixes[child]:
                offset -= suffixes[child]
                continue
            if child == target:
                yield [*path, child]
            else:
                path.append(child)
                stack.append(iter(edges[child]))


def records(packages: Iterable[Package]) -> list[dict]:
    return [p.record() for p in ordered(packages)]


def project(
    graph: DirectedGraph, skipped: set[Package], blocked: set[Edge], scope: Iterable[Package]
) -> tuple[Adjacency, Adjacency]:
    """Return a filtered graph without mutating the original lockfile."""
    if not skipped and not blocked:
        return graph.dependencies, graph.parents
    outside = (skipped | {node for edge in blocked for node in edge}).difference(scope)
    if outside:
        raise InputError(f"outside the selected root: {ordered(outside)[0].selector}")
    for parent, child in sorted(blocked, key=lambda e: (e[0].order(), e[1].order())):
        if child not in graph.dependencies[parent]:
            raise InputError(f"no edge from {parent.selector} to {child.selector}")
    forward = {
        p: tuple(child for child in neighbors if child not in skipped and (p, child) not in blocked)
        for p, neighbors in graph.dependencies.items() if p not in skipped
    }
    reverse = {
        p: tuple(parent for parent in parents if parent not in skipped and (parent, p) not in blocked)
        for p, parents in graph.parents.items() if p not in skipped
    }
    return forward, reverse


def scope_of(graph: Lockfile, root: Package | None) -> set[Package]:
    return set(graph.dependencies if root is None else distances(root, graph.dependencies))


def edge_records(edges: set[Edge]) -> list[dict]:
    pairs = sorted(edges, key=lambda e: (e[0].order(), e[1].order()))
    return [{"from": parent.record(), "to": child.record()} for parent, child in pairs]


def version_sets(scope: set[Package]) -> dict[str, set[str]]:
    result: dict[str, set[str]] = defaultdict(set)
    for p in scope:
        result[p.name].add(p.version)
    return result


def path_records(
    root: Package, target: Package, parents: dict[Package, Package]
) -> list[dict]:
    """Expand a single shortest witness from a BFS predecessor tree."""
    chain = [target.record()]
    while target != root:
        target = parents[target]
        chain.append(target.record())
    chain.reverse()
    return chain


def strong_components(graph: Lockfile, scope: set[Package]) -> Iterator[set[Package]]:
    """Yield SCCs in source-to-sink order with two iterative Kosaraju passes."""
    finished = []
    seen = set()
    for start in scope:
        if start in seen:
            continue
        seen.add(start)
        stack = [(start, iter(graph.dependencies[start]))]
        while stack:
            node, pending = stack[-1]
            child = next(pending, None)
            if child is None:
                finished.append(node)
                stack.pop()
            elif child in scope and child not in seen:
                seen.add(child)
                stack.append((child, iter(graph.dependencies[child])))

    remaining = set(scope)
    for start in reversed(finished):
        if start not in remaining:
            continue
        remaining.remove(start)
        component = {start}
        pending = [start]
        while pending:
            for parent in graph.parents[pending.pop()]:
                if parent in remaining:
                    component.add(parent)
                    remaining.remove(parent)
                    pending.append(parent)
        yield component


def bit_indices(mask: int) -> Iterator[int]:
    """Yield just the set bits in ascending order."""
    while mask:
        bit = mask & -mask
        yield bit.bit_length() - 1
        mask ^= bit


def branch_masks(
    graph: Lockfile, scope: set[Package], branches: tuple[Package | None, ...],
) -> dict[Package, int]:
    # No branch can acquire the other branches by cycling back through the root.
    # Each component has the union of its own direct edges and its predecessors'.
    # A missing side of an aligned branch occupies a bit but has no seed.
    seeds = {branch: 1 << i for i, branch in enumerate(branches) if branch is not None}
    owners = {}
    for component in strong_components(graph, scope):
        mask = 0
        for member in component:
            mask |= seeds.get(member, 0)
            for parent in graph.parents[member]:
                mask |= owners.get(parent, 0)
        for member in component:
            owners[member] = mask
    return owners
