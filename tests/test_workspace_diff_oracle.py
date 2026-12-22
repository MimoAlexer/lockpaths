"""Check multi-root changes by traversing each root separately."""

import random
import unittest
from collections import defaultdict, deque

from lockpaths.model import Lockfile, Package
from lockpaths.workspace_diff import workspace_diff

INDEX = "registry+https://example.invalid/index"
A, B = ("app", "1.0.0", None), ("worker", "1.0.0", None)
OLD, NEW = ("plugin", "1.0.0", None), ("plugin", "2.0.0", None)
LEFT, RIGHT = ("codec", "1.0.0", INDEX), ("codec", "1.0.0", "registry+https://mirror.invalid/index")
MOVE, SHARE, ROLE, MARK, VIA = (
    (n, "1.0.0", INDEX) for n in ("move", "share", "role", "mark", "via")
)


def identity(record):
    return record["name"], record["version"], record["source"]


def lockfile(graph, modified=()):
    def reference(p):
        return f"{p[0]} {p[1]} ({p[2]})" if p[2] else f"{p[0]} {p[1]}"

    return Lockfile({"version": 4, "package": [
        {"name": p[0], "version": p[1], "source": p[2],
         "checksum": ("b" if p in modified else "a") * 64,
         "dependencies": list(map(reference, children))}
        for p, children in graph.items()
    ]})


def traverse(graph, root):
    depth = {root: 0}
    pending = deque([root])
    edges = set()
    while pending:
        p = pending.popleft()
        for q in graph[p]:
            edges.add((p, q))
            if q not in depth:
                depth[q] = depth[p] + 1
                pending.append(q)
    return depth, edges


def state(a, b, checksum):
    if not a or not b:
        return "added" if b else "removed"
    if a.keys().isdisjoint(b):
        return "moved"
    if a.keys() != b.keys():
        return "coverage_changed"
    if a != b:
        return "role_changed"
    return "checksum_only" if checksum else None


def roles(users):
    return {key: sorted(i for i, role in users.items() if role == key)
            for key in ("direct_in", "transitive_in")}


class WorkspaceDiffOracleTests(unittest.TestCase):
    def check_pair(self, old, new, pairs, modified=()):
        selected = [(Package(*a), Package(*b)) for a, b in pairs]
        data = workspace_diff(lockfile(old), lockfile(new, modified), selected, limit=None)
        self.assertEqual(len(data["roots"]), len(pairs))
        usage = [defaultdict(dict), defaultdict(dict)]
        edges = [defaultdict(list), defaultdict(list)]
        any_change = False
        for i, (a, b) in enumerate(pairs):
            row = data["roots"][i]
            left, x = traverse(old, a)
            right, y = traverse(new, b)
            for side, (name, root, depth, arcs) in enumerate((
                ("before", a, left, x), ("after", b, right, y),
            )):
                self.assertEqual(identity(row[name]["root"]), root)
                self.assertEqual(row[name]["edges"], len(arcs))
                self.assertEqual(row[name]["direct"], sum(d == 1 for d in depth.values()))
                self.assertEqual(row[name]["transitive"], sum(d > 1 for d in depth.values()))
                for p, distance in depth.items():
                    if distance:
                        usage[side][p][i] = "direct_in" if distance == 1 else "transitive_in"
                for arc in arcs:
                    edges[side][arc].append(i)
            u, v = left.keys() - {a}, right.keys() - {b}
            counts = {
                "added": len(v - u), "removed": len(u - v),
                "role_changes": sum((left[p] == 1) != (right[p] == 1) for p in u & v),
                "edges_added": len(y - x), "edges_removed": len(x - y),
                "checksum_changes": len(left.keys() & right.keys() & set(modified)),
            }
            changed = a != b or any(counts.values())
            self.assertEqual(row["counts"], counts)
            self.assertIs(row["changed"], changed)
            any_change |= changed
        self.assertIs(data["changed"], any_change)

        before, after = usage
        expected = {}
        for p in before.keys() | after.keys():
            checksum = bool(before[p] and after[p] and p in modified)
            status = state(before[p], after[p], checksum)
            if status:
                expected[p] = status, checksum
        deps = data["dependencies"]
        self.assertEqual((deps["total"], deps["omitted"]), (len(expected), 0))
        self.assertCountEqual((identity(r["package"]) for r in deps["rows"]), expected.keys())
        for row in deps["rows"]:
            p = identity(row["package"])
            self.assertEqual((row["state"], row["checksum_changed"]), expected[p])
            self.assertEqual(row["before"], roles(before[p]))
            self.assertEqual(row["after"], roles(after[p]))

        first, last = edges
        changed_edges = {arc for arc in first.keys() | last.keys() if first[arc] != last[arc]}
        section = data["edges"]
        self.assertEqual((section["total"], section["omitted"]), (len(changed_edges), 0))
        self.assertCountEqual(
            [(identity(r["from"]), identity(r["to"]), r["before"], r["after"])
             for r in section["rows"]],
            [(p, q, first[p, q], last[p, q]) for p, q in changed_edges],
        )
        return {status for status, _ in expected.values()}

    def test_all_states_and_changed_root_without_dependencies(self):
        common = {MARK: [MARK], VIA: [ROLE], ROLE: [], MOVE: [], SHARE: []}
        old = {**common, A: [A, LEFT, MOVE, SHARE, ROLE, MARK, VIA], B: [MARK], OLD: [], LEFT: []}
        new = {**common, A: [A, RIGHT, SHARE, MARK, VIA],
               B: [MARK, MOVE, SHARE], NEW: [], RIGHT: []}
        pairs = [(B, B), (OLD, NEW), (A, A)]
        states = self.check_pair(old, new, pairs, {A, MOVE, MARK, LEFT, RIGHT})
        self.assertEqual(states, {
            "added", "removed", "moved", "coverage_changed", "role_changed", "checksum_only",
        })
        self.check_pair(old, old, [(B, B), (A, A)])

    def test_root_only_changes_with_empty_dependency_unions(self):
        old, new = {A: [], OLD: []}, {A: [], NEW: []}
        self.check_pair(old, new, [(OLD, NEW), (A, A)])
        self.check_pair(old, old, [(OLD, OLD), (A, A)], {A})

    def test_seeded_overlapping_closures(self):
        nodes = [A, B, OLD, LEFT, RIGHT, MOVE, SHARE, ROLE, MARK, VIA]
        for seed in range(24):
            rng = random.Random(seed)
            old = {p: [q for q in nodes if rng.random() < 0.20] for p in nodes}
            new = {p: list(deps) for p, deps in old.items()}
            for p in rng.sample(nodes, 3):
                new[p] = [q for q in nodes if rng.random() < 0.20]
            roots = rng.sample(nodes[:3], 2 + seed % 2)
            with self.subTest(seed=seed):
                self.check_pair(old, new, [(p, p) for p in roots], set(rng.sample(nodes, 2)))
