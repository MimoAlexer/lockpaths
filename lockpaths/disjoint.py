"""Maximum disjoint root-to-target paths and a matching minimum separator."""

from __future__ import annotations

from collections import deque
from typing import Iterable, Iterator

from .graph import Adjacency, DirectedGraph, Edge, distances, edge_records, project, records
from .model import InputError, Package, ordered

MODES = ("edges", "packages")


class _Network:
    """Integer-capacity Dinic flow with paired arc indexes and iterative walks."""

    def __init__(self, size: int):
        self.adj: list[list[int]] = [[] for _ in range(size)]
        self.to: list[int] = []
        self.room: list[int] = []

    def add(self, a: int, b: int, capacity: int) -> int:
        # Each real directed arc gets a separate residual reverse arc, including
        # when the opposite dependency also exists as a real link.
        index = len(self.to)
        self.adj[a].append(index)
        self.adj[b].append(index + 1)
        self.to.extend((b, a))
        self.room.extend((capacity, 0))
        return index

    def _levels(self, source: int) -> list[int]:
        levels = [-1] * len(self.adj)
        levels[source] = 0
        pending = deque([source])
        while pending:
            p = pending.popleft()
            for arc in self.adj[p]:
                q = self.to[arc]
                if self.room[arc] and levels[q] < 0:
                    levels[q] = levels[p] + 1
                    pending.append(q)
        return levels

    def solve(self, source: int, sink: int) -> tuple[int, set[int]]:
        value = 0
        while True:
            level = self._levels(source)
            if level[sink] < 0:
                return value, {i for i, n in enumerate(level) if n >= 0}
            # Drain all shortest augmenting paths before finding new levels.
            # Exhausted arcs and dead ends stay exhausted within this phase.
            cursor = [0] * len(level)
            path: list[int] = []
            p = source
            while True:
                if p == sink:
                    amount = min(self.room[a] for a in path)
                    for arc in path:
                        self.room[arc] -= amount
                        self.room[arc ^ 1] += amount
                    value += amount
                    path.clear()
                    p = source
                while cursor[p] < len(self.adj[p]):
                    arc = self.adj[p][cursor[p]]
                    q = self.to[arc]
                    if self.room[arc] and level[q] == level[p] + 1:
                        path.append(arc)
                        p = q
                        break
                    cursor[p] += 1
                else:
                    if not path:
                        break
                    p = self.to[path.pop() ^ 1]
                    cursor[p] += 1


def _unpack(flow: dict[Package, list[Package]], root: Package,
            target: Package) -> Iterator[list[Package]]:
    """Consume each used edge at most once. Erase circulation as it appears."""
    while flow[root]:
        path = [root]
        seen = {root}
        while path[-1] != target:
            node = flow[path[-1]].pop()
            if node in seen:
                while path[-1] != node:
                    seen.remove(path.pop())
            else:
                seen.add(node)
                path.append(node)
        yield path


def _solve(
    forward: Adjacency, nodes: list[Package], root: Package, target: Package, mode: str,
) -> tuple[int, list[list[Package]], set[Package], set[Edge]]:
    # In package mode each intermediate has a single unit edge between its
    # entry and exit. High-capacity original links cannot define a minimum cut.
    entry = {p: i for i, p in enumerate(nodes)}
    leave = dict(entry)
    if mode == "packages":
        for i, p in enumerate(nodes, len(nodes)):
            if p != root and p != target:
                leave[p] = i
    network = _Network(2 * len(nodes) if mode == "packages" else len(nodes))
    for p in nodes:
        if entry[p] != leave[p]:
            network.add(entry[p], leave[p], 1)

    arcs: dict[Edge, int] = {}
    for p in nodes:
        if p == target:
            continue
        for q in forward[p]:
            if q not in entry or q == p or q == root:
                continue
            # A direct route has no intermediate. Give this one link capacity
            # one in both modes, recording it explicitly in a package cut.
            direct = p == root and q == target
            capacity = 1 if mode == "edges" or direct else len(nodes) + 1
            arcs[p, q] = network.add(leave[p], entry[q], capacity)

    maximum, reached = network.solve(leave[root], entry[target])
    packages = {p for p in nodes if entry[p] in reached and leave[p] not in reached}
    links = {(p, q) for p, q in arcs if leave[p] in reached and entry[q] not in reached}

    # Every original link carries at most one unit. A non-direct link in
    # package mode touches a capacity-one intermediate at one of its ends.
    flow = {p: [] for p in nodes}
    for (p, q), arc in reversed(arcs.items()):
        if network.room[arc ^ 1]:
            flow[p].append(q)
    paths = list(_unpack(flow, root, target))
    paths.sort(key=lambda path: (len(path), tuple(entry[p] for p in path)))
    if len(paths) != maximum or len(packages) + len(links) != maximum:
        raise RuntimeError("route and separator sizes disagree")
    return maximum, paths, packages, links


def disjoint(
    graph: DirectedGraph, root: Package, target: Package, *, mode: str = "edges",
    limit: int | None = 20, avoid: Iterable[Package] = (), avoid_edges: Iterable[Edge] = (),
) -> dict:
    if mode not in MODES:
        raise InputError("--mode must be edges or packages")
    if root == target:
        raise InputError("disjoint routes require distinct root and target packages")
    skipped, blocked = set(avoid), set(avoid_edges)
    if root in skipped or target in skipped:
        raise InputError("cannot exclude a route endpoint (root or target)")
    baseline = distances(root, graph.dependencies) if skipped or blocked else {}
    forward, reverse = project(graph, skipped, blocked, baseline)
    depth = distances(root, forward)
    if target in depth:
        relevant = ordered(distances(target, reverse, set(depth)))
        maximum, paths, packages, links = _solve(forward, relevant, root, target, mode)
    else:
        maximum, paths, packages, links = 0, [], set(), set()
    direct = target in forward[root]
    visible = paths[:limit]
    result = {
        "root": root.record(), "target": target.record(), "mode": mode,
        "distance": depth.get(target), "direct": direct, "maximum": maximum,
        "paths": [[p.record() for p in path] for path in visible],
        "omitted": maximum - len(visible),
        "cut": {"size": maximum, "packages": records(packages), "edges": edge_records(links)},
    }
    if skipped or blocked:
        result.update(excluded_packages=records(skipped), excluded_edges=edge_records(blocked),
                      baseline_distance=baseline.get(target))
    return result
