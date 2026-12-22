"""Compare pages and mandatory dependencies against all simple routes."""

import random
import unittest
from itertools import pairwise

from lockpaths.model import Lockfile, Package
from lockpaths.reports import why

INDEX = "registry+https://example.invalid/index"
MIRROR = "registry+https://mirror.invalid/index"
ROOT = ("app", "1.0.0", None)
A, B, C = ("codec", "1.0.0", INDEX), ("codec", "1.0.0", MIRROR), ("codec", "2.0.0", INDEX)
GATE, X, Y, Z, SINK, SLOW, HOP, EXTRA, ISLAND = (
    (name, "1.0.0", INDEX)
    for name in ("gate", "x", "y", "z", "sink", "slow", "hop", "extra", "island")
)
GRAPH = {
    ROOT: [GATE], GATE: [SLOW, C, B, A],
    A: [Z, Y, X], B: [Y, X], C: [X],
    X: [A, SINK], Y: [GATE, SINK], Z: [SINK],
    SLOW: [HOP], HOP: [EXTRA], EXTRA: [SINK], SINK: [ROOT], ISLAND: [SINK],
}


def record(node):
    return dict(zip(("name", "version", "source"), node))


def reference(node):
    return f"{node[0]} {node[1]} ({node[2]})" if node[2] else node[0]


def all_routes(graph, target, avoid, cuts):
    pending = [(ROOT,)]
    routes = []
    while pending:
        path = pending.pop()
        if path[-1] == target:
            routes.append(path)
            continue
        for q in graph[path[-1]]:
            if q not in path and q not in avoid and (path[-1], q) not in cuts:
                pending.append((*path, q))
    return sorted(routes, key=lambda path: (len(path), path))


def mandatory(routes):
    if not routes:
        return None
    nodes = set.intersection(*(set(path[1:-1]) for path in routes))
    arcs = set.intersection(*(set(pairwise(path)) for path in routes))
    return {
        "packages": [record(p) for p in routes[0] if p in nodes],
        "edges": [{"from": record(p), "to": record(q)}
                  for p, q in pairwise(routes[0]) if (p, q) in arcs],
    }


class PathPagesOracleTests(unittest.TestCase):
    def check_pages(self, graph, target=SINK, avoid=(), cuts=()):
        lock = Lockfile({"version": 4, "package": [
            dict(record(p), dependencies=list(map(reference, children)))
            for p, children in graph.items()
        ]})
        routes = all_routes(graph, target, avoid, cuts)
        required = mandatory(routes)
        distance = len(routes[0]) - 1 if routes else None
        shortest = [list(map(record, path)) for path in routes if len(path) - 1 == distance]
        count = len(shortest)
        for limit in (1, 2, 4):
            for offset in range(count + 2):
                result = why(
                    lock, Package(*ROOT), Package(*target), limit,
                    count=True, offset=offset, mandatory=True,
                    avoid=[Package(*p) for p in avoid],
                    avoid_edges=[(Package(*p), Package(*q)) for p, q in cuts],
                )
                end = offset + limit
                self.assertEqual(result["distance"], distance)
                self.assertEqual(result["shortest_count"], str(count))
                self.assertEqual(result["offset"], str(offset))
                self.assertEqual(result["paths"], shortest[offset:end])
                self.assertEqual(result["next_offset"], str(end) if end < count else None)
                self.assertIs(result["truncated"], end < count)
                self.assertEqual(result["mandatory"], required)

    def test_uneven_branch_sizes_cycles_and_endpoint_cases(self):
        # The three codec IDs contribute 3, 2, and 1 shortest routes respectively.
        self.check_pages(GRAPH)
        self.check_pages(GRAPH, target=ROOT)
        self.check_pages(GRAPH, target=ISLAND)
        self.check_pages(GRAPH, avoid=[A], cuts=[(B, X)])
        self.check_pages(GRAPH, avoid=[X, Y, Z])
        self.check_pages(GRAPH, cuts=[(ROOT, GATE)])

    def test_seeded_small_graphs(self):
        nodes = [ROOT, A, B, C, X, Y, SINK]
        for seed in range(20):
            rng = random.Random(seed)
            graph = {p: [q for q in nodes if rng.random() < 0.30] for p in nodes}
            with self.subTest(seed=seed):
                self.check_pages(graph)
