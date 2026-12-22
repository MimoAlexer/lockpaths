"""Independent route packing and minimum-cut checks on tiny directed graphs."""

import random
import unittest
from itertools import combinations, pairwise

from lockpaths.disjoint import disjoint
from lockpaths.model import Lockfile, Package


def all_paths(graph, avoid, cuts):
    pending = [(0,)]
    complete = set()
    while pending:
        path = pending.pop()
        if path[-1] == len(graph) - 1:
            complete.add(path)
            continue
        for v in graph[path[-1]]:
            if v not in path and v not in avoid and (path[-1], v) not in cuts:
                pending.append((*path, v))
    return complete


def resources(path, mode):
    # The direct edge has no intermediate package. Treat it as a separate unit.
    if mode == "edges" or len(path) == 2:
        return set(pairwise(path))
    return set(path[1:-1])


def minimum_cut(routes):
    universe = set().union(*routes)
    for size in range(len(universe) + 1):
        for cut in combinations(universe, size):
            if all(not r.isdisjoint(cut) for r in routes):
                return size
    raise AssertionError("cut search exhausted")


class DisjointOracleTests(unittest.TestCase):
    def check_graph(self, graph, avoid=(), cuts=()):
        ids = [Package(f"n{i}", "1.0.0") for i in range(len(graph))]
        lock = Lockfile({"version": 4, "package": [
            {"name": ids[i].name, "version": "1.0.0",
             "dependencies": [ids[v].name for v in children]}
            for i, children in enumerate(graph)
        ]})
        labels = {(p.name, p.version, p.source): i for i, p in enumerate(ids)}

        def index(row):
            return labels[row["name"], row["version"], row["source"]]

        valid = all_paths(graph, avoid, cuts)
        direct = (0, len(ids) - 1)
        for mode in ("edges", "packages"):
            with self.subTest(mode=mode, avoid=avoid, cuts=cuts):
                result = disjoint(
                    lock, ids[0], ids[-1], mode=mode, limit=None,
                    avoid=[ids[v] for v in avoid],
                    avoid_edges=[(ids[u], ids[v]) for u, v in cuts],
                )
                routes = [resources(path, mode) for path in valid]
                expected = minimum_cut(routes)
                self.assertEqual(result["maximum"], expected)
                self.assertEqual(result["omitted"], 0)
                self.assertIs(result["direct"], direct in valid)

                paths = [tuple(map(index, p)) for p in result["paths"]]
                self.assertEqual(len(paths), expected)
                self.assertEqual(len(set(paths)), expected)
                self.assertLessEqual(set(paths), valid)
                used = set()
                for path in paths:
                    units = resources(path, mode)
                    self.assertTrue(used.isdisjoint(units))
                    used.update(units)

                cut = result["cut"]
                vertices = list(map(index, cut["packages"]))
                edges = [(index(e["from"]), index(e["to"])) for e in cut["edges"]]
                if mode == "edges":
                    self.assertEqual(vertices, [])
                else:
                    self.assertEqual(edges, [direct] if direct in valid else [])
                units = set(vertices + edges)
                self.assertEqual(cut["size"], expected)
                self.assertEqual(len(vertices) + len(edges), expected)
                self.assertEqual(len(units), expected)
                self.assertLessEqual(units, set().union(*routes))
                self.assertTrue(all(not route.isdisjoint(units) for route in routes))

    def test_unique_shortest_route_must_be_rerouted(self):
        # 0-1-3-7 prevents either longer path. The two longer paths fit together.
        self.check_graph([[1, 2], [3, 4], [5], [7], [6], [3], [7], []])

    def test_shared_hub_direct_edge_and_exclusions(self):
        graph = [[1, 2, 6], [3], [3], [1, 4, 5], [6], [6], [0]]
        self.check_graph(graph)
        self.check_graph(graph, avoid=[1], cuts=[(0, 6)])
        self.check_graph(graph, avoid=[3])
        self.check_graph(graph, avoid=[3], cuts=[(0, 6)])

    def test_every_four_node_route_pattern(self):
        # The seven edges that can appear on simple 0-to-3 paths vary freely.
        arcs = [(0, 1), (0, 2), (0, 3), (1, 2), (2, 1), (1, 3), (2, 3)]
        for mask in range(1 << len(arcs)):
            graph = [[0], [0], [2], [0, 1, 2]]
            for i, (u, v) in enumerate(arcs):
                if mask & (1 << i):
                    graph[u].append(v)
            with self.subTest(mask=mask):
                self.check_graph(graph)

    def test_seeded_cyclic_graphs(self):
        for seed in range(24):
            rng = random.Random(seed)
            graph = [[v for v in range(6) if rng.random() < 0.35] for _ in range(6)]
            with self.subTest(seed=seed):
                self.check_graph(graph)
