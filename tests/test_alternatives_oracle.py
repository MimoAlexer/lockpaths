"""Verify bounded alternative routes by exhaustive simple-path enumeration."""

import random
import unittest

from lockpaths.model import Lockfile, Package
from lockpaths.reports import why

INDEX = "registry+https://example.invalid/index"
# Hand-numbered in package order, including source twins and 2 before 10.
IDS = [
    ("app", "1.0.0", None),
    ("bridge", "2.0.0", INDEX),
    ("bridge", "2.0.0", "registry+https://mirror.invalid/index"),
    ("bridge", "10.0.0", INDEX),
    ("join", "1.0.0", INDEX),
    ("middle", "1.0.0", INDEX),
    ("sink", "1.0.0", INDEX),
    ("unused", "1.0.0", None),
]
GRAPH = {
    0: [3, 2, 1, 0], 1: [5, 2, 4, 0], 2: [5, 4, 1], 3: [5, 2],
    4: [6, 2], 5: [6, 4], 6: [0], 7: [6],
}


def record(i):
    return dict(zip(("name", "version", "source"), IDS[i]))


def lockfile(graph):
    def reference(i):
        name, version, source = IDS[i]
        return f"{name} {version} ({source})" if source else name

    return Lockfile({"version": 4, "package": [
        dict(record(i), dependencies=list(map(reference, graph[i]))) for i in reversed(graph)
    ]})


def enumerate_paths(graph, target, via, avoid, cuts):
    pending, complete = [(0,)], []
    while pending:
        path = pending.pop()
        if path[-1] == target:
            complete.append(path)
            continue
        for q in graph[path[-1]]:
            if len(path) == 1 and via is not None and q != via:
                continue
            if q not in path and q not in avoid and (path[-1], q) not in cuts:
                pending.append((*path, q))
    return sorted(complete, key=lambda p: (len(p), p))


class AlternativesOracleTests(unittest.TestCase):
    def check_graph(self, graph, target=6, via=None, avoid=(), cuts=()):
        lock = lockfile(graph)
        paths = enumerate_paths(graph, target, via, avoid, cuts)
        distance = len(paths[0]) - 1 if paths else None
        shortest = sum(len(p) - 1 == distance for p in paths)
        for extra in (None, 0, 1, 2):
            eligible = [p for p in paths if extra is None or len(p) - 1 <= distance + extra]
            size = len(eligible)
            for limit in sorted({1, 3, max(1, size - 1), max(1, size)}):
                with self.subTest(target=target, via=via, extra=extra, limit=limit):
                    data = why(
                        lock, Package(*IDS[0]), Package(*IDS[target]), limit,
                        alternatives=True, max_extra_hops=extra,
                        via=Package(*IDS[via]) if via is not None else None,
                        avoid=[Package(*IDS[p]) for p in avoid],
                        avoid_edges=[(Package(*IDS[p]), Package(*IDS[q])) for p, q in cuts],
                    )
                    expected = [list(map(record, p)) for p in eligible[:limit]]
                    self.assertEqual(data["paths"], expected)
                    self.assertEqual(data["distance"], distance)
                    self.assertEqual(data["shortest_count"], str(shortest))
                    self.assertIs(data["truncated"], size > limit)

    def test_shared_prefixes_back_edges_and_boundaries(self):
        self.check_graph(GRAPH)
        self.check_graph(GRAPH, target=0)
        self.check_graph(GRAPH, target=7)
        self.check_graph(GRAPH, via=3, cuts=[(3, 5)])
        self.check_graph(GRAPH, avoid=[2], cuts=[(4, 6)])
        self.check_graph({**GRAPH, 0: [6, *GRAPH[0]]})

    def test_seeded_small_graphs(self):
        for seed in range(20):
            rng = random.Random(seed)
            graph = {p: [q for q in range(7) if rng.random() < 0.32] for p in range(7)}
            with self.subTest(seed=seed):
                self.check_graph(graph)
