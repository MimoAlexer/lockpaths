"""Bounded, deterministic enumeration of simple paths in increasing length order."""

from __future__ import annotations

from bisect import insort
from collections import deque

from .graph import Adjacency
from .model import Package, ordered

Path = tuple[int, ...]
# Number of vertices, path, index of the last fixed vertex, forbidden next hops.
Candidate = tuple[int, Path, int, frozenset[int]]


def _deviation(
    path: Path, position: dict[int, int], pivot: int, banned: frozenset[int],
    edges: list[tuple[int, ...]], remaining: list[int], bound: int,
) -> Path | None:
    """Find the first shortest suffix disjoint from the fixed prefix."""
    start, target = path[pivot], path[-1]
    if len(edges[start]) <= 1:
        return None
    parents = {start: start}
    queue = deque([(start, pivot)])
    while queue:
        node, depth = queue.popleft()
        for child in edges[node]:
            if node == start and child in banned:
                continue
            if child in parents or position.get(child, pivot) < pivot:
                continue
            # Original reverse distances remain lower bounds after cuts.
            if depth + 1 + remaining[child] > bound:
                continue
            parents[child] = node
            if child == target:
                tail = [child]
                while parents[tail[-1]] != start:
                    tail.append(parents[tail[-1]])
                return path[:pivot + 1] + tuple(reversed(tail))
            queue.append((child, depth + 1))
    return None


def ranked_paths(
    first: list[Package], forward: Adjacency, remaining: dict[Package, int],
    want: int, max_extra_hops: int | None,
) -> list[list[Package]]:
    """Partition each accepted path's subproblem at every possible first deviation.

    Children agree with the accepted path up to the pivot, then differ at
    the next hop. They are disjoint, so keeping only the best remaining
    'want - emitted' subproblems is safe. Each already has a distinct path
    that ranks ahead of the first path in any discarded subproblem.
    """
    vertices = ordered(remaining)
    rank = {p: i for i, p in enumerate(vertices)}
    edges = [tuple(rank[q] for q in forward[p] if q in rank) for p in vertices]
    distance = [remaining[p] for p in vertices]
    maximum = len(vertices) - 1
    if max_extra_hops is not None:
        maximum = min(maximum, len(first) - 1 + max_extra_hops)
    start = tuple(rank[p] for p in first)
    pending: list[Candidate] = [(len(start), start, 0, frozenset())]
    result = []
    while pending and len(result) < want:
        _, path, fixed, forbidden = pending.pop(0)
        result.append([vertices[n] for n in path])
        needed = want - len(result)
        if not needed:
            break
        position = {v: i for i, v in enumerate(path)}
        for pivot in range(fixed, len(path) - 1):
            # Only a split at the same pivot inherits the prior exclusions.
            # Later splits already commit to a permitted next hop.
            banned = frozenset((path[pivot + 1],))
            if pivot == fixed:
                banned |= forbidden
            bound = maximum
            if len(pending) == needed:
                bound = min(bound, pending[-1][0] - 1)
            sibling = _deviation(path, position, pivot, banned, edges, distance, bound)
            if sibling is not None:
                insort(pending, (len(sibling), sibling, pivot, banned))
                if len(pending) > needed:
                    pending.pop()
    return result
