"""Directed route analysis without enumeration of every possible path."""

from __future__ import annotations

from typing import Hashable, Mapping, Sequence, TypeVar

Vertex = TypeVar("Vertex", bound=Hashable)


def mandatory_on_path(
    edges: Mapping[Vertex, Sequence[Vertex]], path: Sequence[Vertex]
) -> tuple[list[Vertex], list[tuple[Vertex, Vertex]]]:
    """Find intermediate vertices and edges shared by *every* route.

    The caller supplies one simple directed path. Any detour leaving this path
    at i and rejoining at j>i bypasses all vertices strictly between them, and
    all edges from i through j-1. Scan origins in order, fully draining each
    off-path search before advancing. An off-path vertex is therefore visited
    from its earliest origin, whose bypass interval contains those from later
    origins. The furthest reentry seen so far is enough for both decisions.
    """
    index = {vertex: i for i, vertex in enumerate(path)}
    seen: set[Vertex] = set()
    packages, required_edges = [], []
    furthest = 0
    for i, start in enumerate(path[:-1]):
        # A detour starting exactly here cannot bypass this vertex.
        if i and furthest <= i:
            packages.append(start)
        stack = [start]
        while stack:
            current = stack.pop()
            for child in edges[current]:
                if current == start and child == path[i + 1]:
                    continue  # The chosen edge itself is not a detour.
                if child in index:
                    furthest = max(furthest, index[child])
                elif child not in seen:
                    seen.add(child)
                    stack.append(child)
        # A detour starting here *can* bypass this outgoing edge.
        if furthest <= i:
            required_edges.append((start, path[i + 1]))
    return packages, required_edges
