"""Cross-check graph cuts by enumerating all simple routes on small fixtures."""

import random
import unittest
from collections import defaultdict

from lockpaths.model import Lockfile
from lockpaths.simulation import simulate

ROOT = "app"
REGISTRY = "registry+https://example.invalid/index"


def identity(label):
    return label, "1.0.0", None if label == ROOT else REGISTRY


def package_id(record):
    return record["name"], record["version"], record["source"]


def lockfile(graph):
    rows = []
    for label, children in graph.items():
        name, version, source = identity(label)
        rows.append({"name": name, "version": version, "source": source,
                     "dependencies": list(children)})
    return Lockfile({"version": 4, "package": rows})


class Projection:
    def __init__(self, graph, removed=(), cuts=()):
        adj = {
            p: [q for q in children if q not in removed and (p, q) not in cuts]
            for p, children in graph.items() if p not in removed
        }
        self.routes = defaultdict(list)
        pending = [(ROOT,)]
        while pending:
            path = pending.pop()
            self.routes[path[-1]].append(path)
            for child in adj[path[-1]]:
                if child not in path:
                    pending.append((*path, child))
        self.nodes = set(self.routes)
        self.depth = {p: min(map(len, routes)) - 1 for p, routes in self.routes.items()}
        # Include back edges even if no simple path contains them.
        self.parents = {p: {q for q in self.nodes if p in adj[q]} for p in self.nodes}
        self.counts = {
            "packages": len(self.nodes),
            "edges": sum(map(len, self.parents.values())),
            "direct": sum(d == 1 for d in self.depth.values()),
            "transitive": sum(d > 1 for d in self.depth.values()),
        }


def seeded_cuts(seed):
    rng = random.Random(seed)
    nodes = [ROOT, "a", "b", "c", "d", "e", "f"]
    graph = {p: [q for q in nodes if q != p and rng.random() < 0.25] for p in nodes}
    # Plant a rooted tree to keep all candidate cuts in scope.
    for i, child in enumerate(nodes[1:], 1):
        parent = rng.choice(nodes[:i])
        if child not in graph[parent]:
            graph[parent].append(child)
    graph["island"] = [ROOT, "b"]
    edges = [(p, q) for p in nodes for q in graph[p]]
    removed = rng.choice(nodes[1:])
    disjoint = [edge for edge in edges if removed not in edge]
    return graph, [
        ([removed], [], 1),
        ([], rng.sample(edges, 2), 2),
        ([removed], rng.sample(disjoint, min(2, len(disjoint))), 20),
    ]


class SimulationOracleTests(unittest.TestCase):
    def check_cut(self, graph, removed, cuts, limit):
        lock = lockfile(graph)
        result = simulate(
            lock, lock.select(ROOT),
            avoid=[lock.select(p) for p in removed],
            avoid_edges=[(lock.select(p), lock.select(q)) for p, q in cuts],
            limit=limit,
        )
        before, after = Projection(graph), Projection(graph, removed, cuts)
        for key, view in (("before", before), ("after", after)):
            self.assertEqual({k: result[key][k] for k in view.counts}, view.counts)

        self.assertCountEqual(
            [(package_id(p), p["reason"]) for p in result["lost"]],
            [(identity(p), "excluded" if p in removed else "disconnected")
             for p in before.nodes - after.nodes],
        )
        retained = {
            p for p in after.nodes - {ROOT} if before.parents[p] - after.parents[p]
        }
        self.assertCountEqual(map(package_id, result["retained"]), map(identity, retained))
        for record in result["retained"]:
            p = record["name"]
            lost_parents = before.parents[p] - after.parents[p]
            self.assertCountEqual(map(package_id, record["lost_parents"]), map(identity, lost_parents))
        self.assertCountEqual(
            [(package_id(c["package"]), c["before"], c["after"])
             for c in result["depth_changes"]],
            [(identity(p), before.depth[p], after.depth[p])
             for p in after.nodes if after.depth[p] > before.depth[p]],
        )

        shown = min(limit, len(retained))
        self.assertIs(result["truncated"], shown < len(retained))
        self.assertEqual(len(result["paths"]), shown)
        destinations = set()
        for path in result["paths"]:
            self.assertTrue(path)
            p = path[-1]["name"]
            self.assertIn(p, retained)
            self.assertEqual(len(path), after.depth[p] + 1)
            self.assertIn(tuple(map(package_id, path)),
                          [tuple(map(identity, route)) for route in after.routes[p]])
            destinations.add(p)
        self.assertEqual(len(destinations), shown)

    def test_mixed_cut_with_ties_lost_parents_and_longer_descendant_routes(self):
        graph = {
            ROOT: ["fast", "slow", "view"],
            "fast": ["parser", "cache", "plugin"], "plugin": ["cache", "parser"],
            "slow": ["bridge", "fallback"], "bridge": ["parser", "cache"],
            "fallback": ["cache"], "parser": ["view", ROOT], "view": [],
            "cache": ["child"], "child": [], "island": ["cache"],
        }
        for limit in (2, 3):
            with self.subTest(limit=limit):
                self.check_cut(graph, ["fast"], [(ROOT, "view")], limit)
        self.check_cut(graph, [], [("parser", ROOT)], 1)
        self.check_cut(graph, [], [(ROOT, q) for q in graph[ROOT]], 1)

    def test_seeded_node_edge_and_combined_cuts(self):
        for seed in range(32):
            graph, scenarios = seeded_cuts(seed)
            for removed, cuts, limit in scenarios:
                with self.subTest(seed=seed, removed=removed, cuts=cuts):
                    self.check_cut(graph, removed, cuts, limit)
