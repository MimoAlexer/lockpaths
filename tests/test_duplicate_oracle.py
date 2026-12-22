"""Check duplicate explanations against every simple route from a root."""

import random
import unittest
from collections import defaultdict

from lockpaths.model import Lockfile, Package
from lockpaths.reports import duplicates

INDEX = "registry+https://example.invalid/index"
MIRROR = "registry+https://mirror.invalid/index"
ROOT, COMPAT = ("app", "1.0.0", None), ("app", "1.0.0", INDEX)
LEFT, RIGHT = ("left", "1.0.0", INDEX), ("right", "1.0.0", INDEX)
ONE, TWIN = ("codec", "1.0.0", INDEX), ("codec", "1.0.0", MIRROR)
TWO, OUTSIDE = ("codec", "2.0.0", INDEX), ("codec", "3.0.0", INDEX)
WIRE, COPY = ("wire", "1.0.0", INDEX), ("wire", "1.0.0", MIRROR)
FIXTURE = {
    ROOT: [ROOT, LEFT, RIGHT, ONE], COMPAT: [ROOT],
    LEFT: [ONE, TWIN, TWO, COMPAT], RIGHT: [TWO, COMPAT],
    ONE: [WIRE], TWIN: [ONE], TWO: [COPY], WIRE: [ROOT], COPY: [], OUTSIDE: [LEFT],
}


def reference(node):
    name, version, source = node
    return f"{name} {version}" + (f" ({source})" if source else "")


def identity(record):
    return record["name"], record["version"], record["source"]


def all_routes(graph):
    paths = defaultdict(list)
    pending = [(ROOT,)]
    while pending:
        path = pending.pop()
        paths[path[-1]].append(path)
        pending.extend((*path, q) for q in graph[path[-1]] if q not in path)
    return paths


class DuplicateOracleTests(unittest.TestCase):
    def check_graph(self, graph, limit):
        lock = Lockfile({"version": 4, "package": [
            {"name": name, "version": version, "source": source,
             "dependencies": list(map(reference, children))}
            for (name, version, source), children in graph.items()
        ]})
        report = duplicates(lock, Package(*ROOT), explain=True, limit=limit)
        paths = all_routes(graph)
        hops = {p: {r[1] for r in routes if len(r) > 1} for p, routes in paths.items()}
        groups = defaultdict(set)
        for p in paths:
            groups[p[0]].add(p)
        expected = {n: ids for n, ids in groups.items() if len(ids) >= 2}
        versions = {n: {p[1] for p in ids} for n, ids in expected.items()}
        self.assertCountEqual([g["name"] for g in report["duplicates"]],
                              [n for n, vs in versions.items() if len(vs) > 1])
        self.assertCountEqual(
            [(g["name"], g["version"]) for g in report["source_variants"]],
            [(n, v) for n, vs in versions.items() for v in vs
             if sum(p[1] == v for p in expected[n]) > 1],
        )
        self.assertCountEqual([g["name"] for g in report["explanations"]], expected.keys())
        shown = 0
        for group in report["explanations"]:
            ids = expected[group["name"]]
            self.assertCountEqual(map(identity, group["packages"]), ids)
            for row in group["packages"]:
                p = identity(row)
                depth = min(map(len, paths[p])) - 1
                self.assertEqual(row["distance"], depth)
                self.assertEqual(row["role"], "root" if not depth else "direct" if depth == 1 else "transitive")
                self.assertCountEqual(map(identity, row["branches"]), hops[p])
                if row["path"] is not None:
                    route = tuple(map(identity, row["path"]))
                    self.assertIn(route, paths[p])
                    self.assertEqual(len(route), depth + 1)
                    shown += 1

            carried = {b: [p[1] for p in ids if b in hops[p]] for b in graph[ROOT]}
            self.assertCountEqual((identity(r["branch"]) for r in group["overlaps"]),
                                  [b for b, vs in carried.items() if len(vs) >= 2])
            for row in group["overlaps"]:
                vs = carried[identity(row["branch"])]
                self.assertCountEqual(row["versions"], set(vs))
                self.assertCountEqual(row["source_variant_versions"], {v for v in vs if vs.count(v) > 1})
        total = sum(map(len, expected.values()))
        self.assertEqual(shown, min(total, limit))
        self.assertEqual(report["omitted_paths"], total - shown)

    def test_cycles_root_source_collision_and_disconnected_version(self):
        self.check_graph(FIXTURE, 2)
        self.check_graph(FIXTURE, 20)
        self.check_graph({ROOT: [ROOT], OUTSIDE: []}, 2)

    def test_seeded_branch_overlaps(self):
        nodes = [p for p in FIXTURE if p != OUTSIDE]
        for seed in range(24):
            rng = random.Random(seed)
            graph = {p: [q for q in nodes if rng.random() < 0.24] for p in FIXTURE}
            for limit in (2, 20):
                with self.subTest(seed=seed, limit=limit):
                    self.check_graph(graph, limit)
