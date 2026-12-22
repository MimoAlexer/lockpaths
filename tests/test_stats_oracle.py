"""Graph statistics checked against all-pairs shortest distance matrices."""

import random
import unittest
from collections import Counter
from itertools import pairwise
from math import inf

from lockpaths.model import Lockfile, Package
from lockpaths.stats import stats

INDEX = "registry+https://example.invalid/index"
MIRROR = "registry+https://mirror.invalid/index"
APP = ("app", "1.0.0", None)
CODEC_A = ("codec", "1.0.0", INDEX)
CODEC_B = ("codec", "1.0.0", MIRROR)
PARSE, RENDER, LOOP, LEAF, OUTSIDE, X, Y, SOLO = (
    (name, "1.0.0", INDEX)
    for name in ("parse", "render", "loop", "leaf", "outside", "x", "y", "solo")
)
FIXTURE = {
    APP: [CODEC_B, CODEC_A], CODEC_B: [CODEC_A, PARSE], CODEC_A: [CODEC_B, PARSE],
    PARSE: [RENDER], RENDER: [PARSE, LOOP], LOOP: [LOOP, LEAF], LEAF: [],
    OUTSIDE: [CODEC_A], X: [Y], Y: [X], SOLO: [],
}


def reference(package):
    name, version, source = package
    return f"{name} {version} ({source})" if source else name


def lockfile(graph):
    return Lockfile({"version": 4, "package": [
        {"name": name, "version": version, "source": source,
         "dependencies": list(map(reference, children))}
        for (name, version, source), children in graph.items()
    ]})


def identity(record):
    return record["name"], record["version"], record["source"]


def distances(nodes, edges):
    matrix = {(a, b): 0 if a == b else 1 if (a, b) in edges else inf
              for a in nodes for b in nodes}
    for via in nodes:
        for a in nodes:
            for b in nodes:
                matrix[a, b] = min(matrix[a, b], matrix[a, via] + matrix[via, b])
    return matrix


def components(scope, matrix):
    return {
        frozenset(b for b in scope if matrix[a, b] < inf and matrix[b, a] < inf)
        for a in scope
    }


class StatsOracleTests(unittest.TestCase):
    def check_stats(self, graph, root):
        report = stats(lockfile(graph), Package(*root) if root else None, top=len(graph))
        all_edges = {(p, q) for p, children in graph.items() for q in children}
        directed = distances(graph, all_edges)
        scope = {p for p in graph if root is None or directed[root, p] < inf}
        edges = {(p, q) for p, q in all_edges if p in scope and q in scope}
        undirected = distances(scope, edges | {(q, p) for p, q in edges})
        strong = components(scope, directed)
        cyclic = {c for c in strong if len(c) > 1 or any((p, p) in edges for p in c)}
        self.assertEqual(report["package_count"], len(scope))
        self.assertEqual(report["edge_count"], len(edges))
        self.assertEqual(report["strong_components"], len(strong))
        self.assertEqual(report["weak_components"], len(components(scope, undirected)))
        self.assertEqual(report["cycle_count"], len(cyclic))
        self.assertEqual(report["cyclic_packages"], sum(map(len, cyclic)))

        groups = report["cycles"]
        self.assertCountEqual((frozenset(map(identity, c["members"])) for c in groups), cyclic)
        for group in groups:
            members = set(map(identity, group["members"]))
            self.assertEqual(len(group["members"]), len(members))
            within = sum(a in members and b in members for a, b in edges)
            enters = sum(a not in members and b in members for a, b in edges)
            leaves = sum(a in members and b not in members for a, b in edges)
            self.assertEqual(group["internal_edges"], within)
            self.assertEqual(group["incoming_edges"], enters)
            self.assertEqual(group["outgoing_edges"], leaves)
            route = list(map(identity, group["witness"]))
            self.assertGreaterEqual(len(route), 2)
            self.assertEqual(route[0], min(members))
            self.assertEqual(route[-1], route[0])
            self.assertEqual(len(set(route[:-1])), len(route) - 1)
            self.assertLessEqual(set(route), members)
            self.assertLessEqual(set(pairwise(route)), edges)

        if root is None:
            self.assertIsNone(report["depths"])
        else:
            levels = Counter(directed[root, p] for p in scope)
            self.assertCountEqual(
                [(r["depth"], r["packages"]) for r in report["depths"]], levels.items()
            )
        for key, endpoint in (("top_consumers", 0), ("top_dependencies", 1)):
            degrees = Counter(edge[endpoint] for edge in edges)
            expected = sorted(degrees.items(), key=lambda item: (-item[1], item[0]))
            actual = [(identity(r["package"]), r["count"]) for r in report[key]]
            self.assertEqual(actual, expected)

    def test_linked_cycles_source_ties_and_isolated_vertices(self):
        for root in (None, APP, CODEC_B, LOOP, X, SOLO):
            with self.subTest(root=root):
                self.check_stats(FIXTURE, root)

    def test_seeded_graphs_with_self_loops(self):
        for seed in range(24):
            rng = random.Random(seed)
            density = rng.uniform(0.05, 0.32)
            graph = {p: [q for q in FIXTURE if rng.random() < density] for p in FIXTURE}
            for root in (None, rng.choice(list(graph))):
                with self.subTest(seed=seed, root=root):
                    self.check_stats(graph, root)
