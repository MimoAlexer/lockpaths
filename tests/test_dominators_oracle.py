"""Check dominator reports by independently deleting each candidate package."""

import random
import unittest
from collections import deque

from lockpaths.dominators import dominators
from lockpaths.model import Lockfile, Package

INDEX = "registry+https://example.invalid/index"
# Numeric fixture labels are in canonical package order without using a model sort.
IDS = [
    ("app", "1.0.0", None),
    ("codec", "2.0.0", None),
    ("codec", "2.0.0", INDEX),
    ("codec", "2.0.0", "registry+https://mirror.invalid/index"),
    ("codec", "10.0.0", INDEX),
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


def distances(graph, omitted=None):
    depth = {0: 0}
    queue = deque([0])
    while queue:
        p = queue.popleft()
        for child in graph[p]:
            if child != omitted and child not in depth:
                depth[child] = depth[p] + 1
                queue.append(child)
    return depth


def removal_oracle(graph):
    depth = distances(graph)
    deps = set(depth) - {0}
    losses = {p: deps - distances(graph, p).keys() - {p} for p in deps}
    # Every strict dominator precedes the others below it on all shortest paths.
    ancestors = {
        p: [0, *sorted((q for q in deps if p in losses[q]), key=depth.get)]
        for p in deps
    }
    return depth, losses, ancestors


class DominatorOracleTests(unittest.TestCase):
    def check_graph(self, graph, target=None, limit=None):
        depth, losses, ancestors = removal_oracle(graph)
        ranked = sorted(losses, key=lambda p: (-len(losses[p]), p))
        data = dominators(lockfile(graph), Package(*IDS[0]), limit=limit,
                          target=Package(*IDS[target]) if target is not None else None)
        self.assertEqual(data["root"], record(0))
        self.assertEqual(data["dependencies"], len(ranked))
        self.assertEqual(data["with_losses"], sum(bool(s) for s in losses.values()))
        self.assertEqual(data["omitted"], len(ranked) - len(ranked[:limit]))
        self.assertEqual(data["rows"], [
            {"package": record(p), "immediate_dominator": record(ancestors[p][-1]),
             "disconnected": len(losses[p]), "distance": depth[p]}
            for p in ranked[:limit]
        ])
        if target is not None:
            self.assertEqual(data["target"], {
                "package": record(target),
                "ancestors": list(map(record, ancestors[target])),
                "disconnected": list(map(record, sorted(losses[target]))),
            })

    def test_longer_bypass_and_unreachable_incoming_edges(self):
        # 5->3->4->7 bypasses 6, though every shortest path to 7 passes through 6.
        graph = [[0, 5], [6, 5], [6, 2], [4], [6, 7], [2, 1, 3, 6],
                 [7, 5], [8, 6], [8], [0, 1, 5, 8]]
        for target in range(1, 9):
            with self.subTest(target=target):
                self.check_graph(graph, target=target)
        graph[4] = [6]
        self.check_graph(graph, target=8, limit=1)
        self.check_graph(graph, target=6, limit=2)
        self.check_graph([[0], [0]])

    def test_all_four_vertex_patterns_with_root_back_edges(self):
        # Root incoming edges and loops cannot change dominance. Vary every
        # remaining arc freely while also keeping these distracting edges.
        arcs = [(p, q) for p in range(4) for q in range(1, 4) if p != q]
        for mask in range(1 << len(arcs)):
            graph = [[0], [0, 1], [0, 2], [0, 3]]
            for bit, (p, q) in enumerate(arcs):
                if mask & (1 << bit):
                    graph[p].append(q)
            with self.subTest(mask=mask):
                self.check_graph(graph)

    def test_seeded_cyclic_graphs_and_focus(self):
        for seed in range(32):
            rng = random.Random(seed)
            graph = [[q for q in range(10) if rng.random() < 0.22] for _ in range(10)]
            reachable = sorted(distances(graph).keys() - {0})
            with self.subTest(seed=seed):
                self.check_graph(graph, target=rng.choice(reachable) if reachable else None, limit=3)
