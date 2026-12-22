"""Verify workspace overlap from an independent transitive closure table."""

import random
import unittest
from collections import Counter

from lockpaths.model import Lockfile, Package
from lockpaths.workspace import workspace

INDEX = "registry+https://example.invalid/index"
MIRROR = "registry+https://mirror.invalid/index"
ALPHA, BETA, GAMMA, EMPTY = ROOTS = [
    (name, "1.0.0", None) for name in ("alpha", "beta", "gamma", "empty")
]
CODEC_A = ("codec", "1.0.0", INDEX)
CODEC_B = ("codec", "1.0.0", MIRROR)
WIRE = ("wire", "1.0.0", INDEX)
PART = ("part", "1.0.0", INDEX)
OLD, NEW = ("private", "1.0.0", INDEX), ("private", "2.0.0", INDEX)
ISLAND = ("island", "1.0.0", None)
GRAPH = {
    ALPHA: [BETA, CODEC_A, WIRE], BETA: [ALPHA, PART],
    GAMMA: [CODEC_B, OLD, NEW], EMPTY: [],
    CODEC_A: [WIRE], CODEC_B: [WIRE], WIRE: [], PART: [],
    OLD: [], NEW: [], ISLAND: [ALPHA],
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


def closure_table(graph, roots):
    # Warshall's algorithm on sets. Drop only the row's own root after closure.
    reachable = {p: set(children) for p, children in graph.items()}
    for via in graph:
        for parent in graph:
            if via in reachable[parent]:
                reachable[parent].update(reachable[via])
    return [reachable[root] - {root} for root in roots]


def variants(rows):
    names = {p[0] for row in rows for p in row}
    result = set()
    for name in names:
        signatures = {frozenset(p for p in row if p[0] == name) for row in rows}
        signatures.discard(frozenset())
        if len(signatures) > 1:
            result.add(name)
    return result


class WorkspaceOracleTests(unittest.TestCase):
    def check_workspace(self, graph, roots):
        lock = lockfile(graph)
        selected = [Package(*p) for p in roots]
        rows = closure_table(graph, roots)
        direct = [set(graph[root]) - {root} for root in roots]
        frequency = Counter(p for row in rows for p in row)
        outside = set(graph) - set(frequency) - set(roots)
        split = variants(rows)
        expected = []
        for p, n in frequency.items():
            sharing = "exclusive" if n == 1 else "common" if n == len(rows) else "partial"
            first = tuple(i for i, deps in enumerate(direct) if p in deps)
            later = tuple(i for i, row in enumerate(rows) if p in row and i not in first)
            expected.append((p, sharing, first, later))
        totals = Counter(status for _, status, _, _ in expected)
        counts = {
            "dependencies": len(frequency), "outside": len(outside),
            "exclusive": totals["exclusive"], "partial": totals["partial"],
            "common": totals["common"], "variant_names": len(split),
            "mixed_roles": sum(bool(a and b) for _, _, a, b in expected),
        }
        expected_roots = [
            (root, len(direct[i]), len(rows[i] - direct[i]),
             sum(frequency[p] == 1 for p in rows[i]))
            for i, root in enumerate(roots)
        ]
        for summary in (False, True):
            report = workspace(lock, selected, summary=summary)
            self.assertEqual(report["counts"], counts)
            self.assertCountEqual(report["variant_names"], split)
            actual_roots = [
                (identity(r["root"]), r["direct"], r["transitive"], r["exclusive"])
                for r in report["roots"]
            ]
            self.assertEqual(actual_roots, expected_roots)
            if summary:
                self.assertNotIn("dependencies", report)
                self.assertNotIn("outside", report)
            else:
                self.assertCountEqual(map(identity, report["outside"]), outside)
                actual = [
                    (identity(r["package"]), r["sharing"], tuple(sorted(r["direct_in"])),
                     tuple(sorted(r["transitive_in"])))
                    for r in report["dependencies"]
                ]
                self.assertCountEqual(actual, expected)

    def test_cycle_shared_roles_and_nonempty_variant_sets(self):
        for roots in ([GAMMA, ALPHA, BETA], [BETA, ALPHA], [GAMMA, EMPTY], ROOTS):
            with self.subTest(roots=roots):
                self.check_workspace(GRAPH, roots)
        # One nonempty set is a proper subset of the other. Then both are equal.
        for codecs in ([CODEC_A, CODEC_B], [CODEC_A]):
            with self.subTest(codecs=codecs):
                graph = {**GRAPH, GAMMA: [*codecs, OLD, NEW]}
                self.check_workspace(graph, [ALPHA, GAMMA, BETA])

    def test_seeded_closures_preserve_root_order(self):
        for seed in range(30):
            rng = random.Random(seed)
            roots = rng.sample(ROOTS, 2 + seed % 3)
            density = rng.uniform(0.08, 0.27)
            graph = {p: [q for q in GRAPH if rng.random() < density] for p in GRAPH}
            with self.subTest(seed=seed):
                self.check_workspace(graph, roots)
