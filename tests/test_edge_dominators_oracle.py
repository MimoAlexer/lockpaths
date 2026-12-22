"""Verify ranked critical edges by removing each directed link and walking again."""

from collections import deque
from itertools import pairwise, product
import random
import unittest

from lockpaths.dominators import dominators
from lockpaths.model import Lockfile, Package

INDEX = "registry+https://example.invalid/index"
# Fixture integers are already in package order, including source and SemVer ties.
IDS = [
    ("app", "1.0.0", None),
    ("builder", "2.0.0", None),
    ("builder", "2.0.0", INDEX),
    ("builder", "2.0.0", "registry+https://mirror.invalid/index"),
    ("builder", "10.0.0", INDEX),
    *[(n, "1.0.0", INDEX) for n in ("gate", "hub", "join", "leaf", "outside")],
]


def record(i):
    return dict(zip(("name", "version", "source"), IDS[i]))


def lockfile(graph):
    def reference(i):
        name, version, source = IDS[i]
        return f"{name} {version}" + (f" ({source})" if source else "")

    return Lockfile({"version": 4, "package": [
        dict(record(i), dependencies=list(map(reference, graph[i])))
        for i in reversed(range(len(graph)))
    ]})


def distances(graph, removed=None):
    depth = {0: 0}
    pending = deque([0])
    while pending:
        p = pending.popleft()
        for q in graph[p]:
            if (p, q) != removed and q not in depth:
                depth[q] = depth[p] + 1
                pending.append(q)
    return depth


class EdgeDominatorOracleTests(unittest.TestCase):
    def check_graph(self, graph, focus=None, limit=None):
        before = distances(graph)
        edges = {(p, q) for p in before for q in graph[p]}
        after = {arc: distances(graph, arc) for arc in edges}
        lost = {arc: before.keys() - dist.keys() for arc, dist in after.items()}
        order = sorted(edges, key=lambda arc: (-len(lost[arc]), arc))
        args = {"edges": True} if focus is None else {"edge": tuple(Package(*IDS[i]) for i in focus)}
        data = dominators(lockfile(graph), Package(*IDS[0]), limit=limit, **args)
        self.assertEqual(data["root"], record(0))
        self.assertEqual(data["mode"], "edges")
        self.assertEqual(data["dependencies"], len(before) - 1)
        self.assertEqual(data["edges"], len(edges))
        self.assertEqual(data["with_losses"], sum(bool(ids) for ids in lost.values()))
        self.assertEqual(data["omitted"], len(order) - len(order[:limit]))
        self.assertEqual(data["rows"], [
            {"from": record(p), "to": record(q), "disconnected": len(lost[p, q])}
            for p, q in order[:limit]
        ])
        if focus is None:
            return

        p, q = focus
        detail = data["edge"]
        self.assertEqual((detail["from"], detail["to"]), (record(p), record(q)))
        self.assertEqual(detail["before_distance"], before[q])
        self.assertEqual(detail["after_distance"], after[focus].get(q))
        self.assertEqual(detail["disconnected"], list(map(record, sorted(lost[focus]))))
        if q not in after[focus]:
            self.assertIsNone(detail["alternate"])
        else:
            route = [IDS.index((r["name"], r["version"], r["source"])) for r in detail["alternate"]]
            self.assertEqual(len(route), after[focus][q] + 1)
            self.assertEqual((route[0], route[-1]), (0, q))
            self.assertEqual(len(route), len(set(route)))
            self.assertLessEqual(set(pairwise(route)), edges - {focus})

    def test_cycle_entry_longer_bypasses_and_unreachable_parents(self):
        # Only 0->5 enters this component from the root. Other predecessors
        # of 5 are dominated descendants or unreachable from 0.
        graph = [[0, 5], [3, 7], [3, 7], [5, 1, 2, 6], [5, 1, 2, 7],
                 [6, 3, 4], [5, 7], [0, 8], [8, 5], [5, 6, 7]]
        for p in distances(graph):
            for q in graph[p]:
                with self.subTest(focus=(p, q)):
                    self.check_graph(graph, focus=(p, q))
        self.check_graph(graph, focus=(5, 3), limit=1)

    def test_all_three_vertex_digraphs(self):
        arcs = list(product(range(3), repeat=2))
        for mask in range(1 << len(arcs)):
            graph = [[], [], []]
            for bit, (p, q) in enumerate(arcs):
                if mask & (1 << bit):
                    graph[p].append(q)
            with self.subTest(mask=mask):
                self.check_graph(graph)

    def test_seeded_graphs(self):
        for seed in range(24):
            rng = random.Random(seed)
            graph = [[q for q in range(10) if rng.random() < 0.24] for _ in range(10)]
            edges = [(p, q) for p in distances(graph) for q in graph[p]]
            with self.subTest(seed=seed):
                self.check_graph(graph, focus=rng.choice(edges) if edges else None)
