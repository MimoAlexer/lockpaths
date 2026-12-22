"""Compute complete membership vectors independently of the streaming history report."""

from collections import Counter
from itertools import groupby, pairwise, product
import unittest

from lockpaths.history import history
from lockpaths.model import Lockfile, Package


ROOT, GATE, TOOL = (Package(name, "1.0.0") for name in ("app", "gate", "tool"))
INDEX = "registry+https://index.invalid/"
V1 = Package("codec", "1.0.0", INDEX)
V2 = Package("codec", "2.0.0", INDEX)
MIRROR = Package("codec", "2.0.0", "registry+https://mirror.invalid/")
STATES = ("persistent", "interrupted", "transient", "introduced", "retired")


def lockfile(graph):
    def reference(p):
        return f"{p.name} {p.version} ({p.source})" if p.source else p.name

    return Lockfile({"version": 4, "package": [
        dict(p.record(), dependencies=[reference(q) for q in children])
        for p, children in graph.items()
    ]})


def observe(graph, rooted, names):
    scope = {ROOT} if rooted else set(graph)
    pending = [ROOT] if rooted else []
    while pending:
        for q in graph[pending.pop()]:
            if q not in scope:
                scope.add(q)
                pending.append(q)
    return {
        "packages": {(p,) for p in scope if not names or p.name in names},
        "edges": {(p, q) for p in scope for q in graph[p]
                  if not names or p.name in names or q.name in names},
    }


def timeline(bits):
    spans = []
    for active, run in groupby(enumerate(bits, 1), key=lambda item: item[1]):
        if active:
            indexes = [i for i, _ in run]
            spans.append({"first": indexes[0], "last": indexes[-1]})
    state = {(True, True): "interrupted", (True, False): "retired",
             (False, True): "introduced", (False, False): "transient"}[bits[0], bits[-1]]
    return {
        "state": "persistent" if all(bits) else state,
        "spans": spans, "present": sum(bits), "reintroduced": len(spans) > 1,
        "additions": sum(not a and b for a, b in pairwise(bits)),
        "removals": sum(a and not b for a, b in pairwise(bits)),
    }


class LifetimeOracleTests(unittest.TestCase):
    def check_sequence(self, builds, root=None, names=()):
        observations = [observe(g, root is not None, names) for g in builds]
        report = history(map(lockfile, builds), root, lifetimes=True, names=names, limit=None)
        for section, fields in (("packages", ("package",)), ("edges", ("from", "to"))):
            actual = report["lifetimes"][section]
            snapshots = [snap[section] for snap in observations]
            expected = []
            for key in set.union(*snapshots):
                row = timeline([key in snapshot for snapshot in snapshots])
                row.update({field: p.record() for field, p in zip(fields, key)})
                expected.append(row)
            self.assertEqual((actual["total"], actual["omitted"]), (len(expected), 0))
            self.assertCountEqual(actual["rows"], expected)
            counts = Counter(row["state"] for row in expected)
            self.assertEqual(actual["counts"], {state: counts[state] for state in STATES})
            for metric in ("additions", "removals", "reintroduced"):
                self.assertEqual(actual[metric], sum(row[metric] for row in expected))

    def test_all_nonempty_five_snapshot_timelines(self):
        builds = [{ROOT: [ROOT]} for _ in range(5)]
        for index, bits in enumerate(product((False, True), repeat=5)):
            lib = Package(f"lib{index}", "1.0.0")
            for build, present in zip(builds, bits):
                if present:
                    build[ROOT].append(lib)
                    build[lib] = [ROOT]
        self.check_sequence(builds, root="app")

    def test_source_and_version_changes_with_interruptions_and_filters(self):
        builds = []
        variants = [(V1,), (V1, V2), (MIRROR,), (V2, MIRROR), (), (V1, MIRROR), (V2,)]
        for i, active in enumerate(variants):
            # Cutting the entry edge hides a cycle even though it remains in the file.
            graph = {ROOT: [] if i in (1, 5) else [GATE], GATE: list(active), TOOL: [GATE]}
            for package in active:
                graph[package] = [GATE, ROOT]
            builds.append(graph)
        for root in (None, "app"):
            for names in ((), ("codec",), ("tool",), ("app", "codec")):
                with self.subTest(root=root, names=names):
                    self.check_sequence(builds, root, names)
