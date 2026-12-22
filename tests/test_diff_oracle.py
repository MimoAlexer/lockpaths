"""Scoped diff and trace oracles using only raw identities and simple paths."""

import random
import unittest
from collections import defaultdict

from lockpaths import reports
from lockpaths.model import Lockfile

INDEX = "registry+https://example.invalid/index"
MIRROR = "registry+https://mirror.invalid/index"
APP = ("app", "1.0.0", None)
LEFT, RIGHT = ("left", "1.0.0", INDEX), ("right", "1.0.0", INDEX)
OLD, NEW = ("worker", "1.0.0", INDEX), ("worker", "2.0.0", INDEX)
LIB1, LIB2 = ("lib", "1.0.0", INDEX), ("lib", "2.0.0", INDEX)
COPY = ("lib", "1.0.0", MIRROR)


def identity(record):
    return record["name"], record["version"], record["source"]


def reference(node):
    name, version, source = node
    return f"{name} {version} ({source})" if source else name


class Snapshot:
    def __init__(self, graph, checksums=None):
        self.graph = graph
        self.checksums = checksums or {}
        # Exhaustive walks retain all ties and shortcuts in these tiny graphs.
        self.paths = defaultdict(list)
        pending = [(APP,)]
        while pending:
            path = pending.pop()
            self.paths[path[-1]].append(path)
            for child in graph[path[-1]]:
                if child not in path:
                    pending.append((*path, child))
        self.scope = set(self.paths)
        self.edges = {(p, q) for p in self.scope for q in graph[p]}
        self.versions = defaultdict(set)
        for name, version, _ in self.scope:
            self.versions[name].add(version)

    def lockfile(self):
        rows = []
        for node, children in self.graph.items():
            name, version, source = node
            row = {"name": name, "version": version, "source": source,
                   "dependencies": list(map(reference, children))}
            if node in self.checksums:
                row["checksum"] = self.checksums[node]
            rows.append(row)
        return Lockfile({"version": 4, "package": rows})

    def depth(self, node):
        return min(map(len, self.paths[node])) - 1

    def consumed(self, node):
        return {q for p, q in self.edges if p == node and q[0] == "lib"}


def generated_snapshot(seed):
    rng = random.Random(seed)
    nodes = [APP, LEFT, RIGHT, rng.choice((OLD, NEW))]
    nodes.extend(node for node in (LIB1, LIB2, COPY) if rng.random() < 0.8)
    graph = {
        p: [q for q in nodes if q != p and rng.random() < 0.30]
        for p in nodes
    }
    checksums = {p: rng.choice("ab") * 64 for p in nodes[1:] if rng.random() < 0.6}
    return Snapshot(graph, checksums)


def expected_counts(old, new):
    common = old.scope & new.scope
    return {
        "added": len(new.scope - old.scope),
        "removed": len(old.scope - new.scope),
        "version_changes": sum(
            old.versions[n] != new.versions[n] for n in old.versions.keys() & new.versions.keys()
        ),
        "role_changes": sum((old.depth(p) == 1) != (new.depth(p) == 1) for p in common),
        "checksum_changes": sum(old.checksums.get(p) != new.checksums.get(p) for p in common),
        "edges_added": len(new.edges - old.edges),
        "edges_removed": len(old.edges - new.edges),
    }


class DiffOracleTests(unittest.TestCase):
    def check_side(self, side, snapshot):
        known = {p for p in snapshot.graph if p[0] == "lib"}
        active = known & snapshot.scope
        state = "present" if active else "outside_scope" if known else "absent"
        self.assertEqual(side["state"], state)
        self.assertCountEqual(map(identity, side["outside_scope"]), known - active)
        self.assertCountEqual(map(identity, side["packages"]), active)
        for package in side["packages"]:
            node = identity(package)
            depth = snapshot.depth(node)
            self.assertEqual(package["role"], "direct" if depth == 1 else "transitive")
            self.assertEqual(package["distance"], depth)
            path = tuple(map(identity, package["path"]))
            self.assertEqual(len(path), depth + 1)
            self.assertIn(path, snapshot.paths[node])
            parents = [p for p, q in snapshot.edges if q == node]
            self.assertCountEqual(map(identity, package["required_by"]), parents)
            self.assertCountEqual(map(identity, package["dependencies"]), snapshot.graph[node])
            self.assertEqual(package["checksum"], snapshot.checksums.get(node))

    def check_pair(self, old, new):
        before, after = old.lockfile(), new.lockfile()
        args = before, after, before.select("app"), after.select("app")
        summary = reports.diff(*args, summary=True, trace=["lib"])
        counts = expected_counts(old, new)
        self.assertEqual(summary["counts"], counts)
        self.assertTrue(counts.keys().isdisjoint(summary))
        self.assertIs(summary["changed"], any(counts.values()))
        details = reports.diff(*args)
        self.assertEqual({k: len(details[k]) for k in counts}, counts)

        trace, = summary["traces"]
        self.assertEqual(trace["name"], "lib")
        self.check_side(trace["before"], old)
        self.check_side(trace["after"], new)
        changed = {
            p for p in old.scope | new.scope if old.consumed(p) != new.consumed(p)
        }
        consumers = trace["consumer_changes"]
        self.assertCountEqual((identity(c["consumer"]) for c in consumers), changed)
        for change in consumers:
            node = identity(change["consumer"])
            self.assertCountEqual(map(identity, change["before"]), old.consumed(node))
            self.assertCountEqual(map(identity, change["after"]), new.consumed(node))

    def test_tied_routes_consumer_upgrades_and_cycles(self):
        old = Snapshot({
            APP: [LEFT, OLD, LIB1], LEFT: [RIGHT, LIB1], RIGHT: [LIB1],
            OLD: [LIB1], LIB1: [LEFT], LIB2: [LIB1],
        }, {LIB1: "a" * 64})
        new = Snapshot({
            APP: [LEFT, RIGHT, NEW], LEFT: [LIB1, LIB2], RIGHT: [LIB1],
            NEW: [LIB2], LIB1: [LEFT], LIB2: [LIB1],
        }, {LIB1: "b" * 64})
        self.check_pair(old, new)

    def test_source_switch_with_same_version(self):
        self.check_pair(
            Snapshot({APP: [LEFT], LEFT: [LIB1], LIB1: [], COPY: []}),
            Snapshot({APP: [LEFT], LEFT: [COPY], LIB1: [], COPY: []}),
        )

    def test_absent_disconnected_and_visible(self):
        absent = Snapshot({APP: []})
        outside = Snapshot({APP: [], LEFT: [LIB1], LIB1: []})
        visible = Snapshot({APP: [LEFT], LEFT: [LIB1], LIB1: []})
        self.check_pair(absent, outside)
        self.check_pair(outside, visible)
        self.check_pair(visible, absent)

    def test_seeded_pairs(self):
        for seed in range(0, 48, 2):
            with self.subTest(seed=seed):
                self.check_pair(generated_snapshot(seed), generated_snapshot(seed + 1))
