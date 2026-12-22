"""Branch accounting via simple paths and manually chosen upgrade alignments."""

import random
import unittest
from collections import Counter, defaultdict

from lockpaths.model import Lockfile, Package
from lockpaths.reports import diff

INDEX = "registry+https://example.invalid/index"
MIRROR = "registry+https://mirror.invalid/index"
ROOT = ("app", "1.0.0", None)
KEEP, OLD, NEW = ("keep", "1.0.0", INDEX), ("worker", "1.0.0", INDEX), ("worker", "2.0.0", INDEX)
A, B, C = ("codec", "1.0.0", INDEX), ("codec", "1.0.0", MIRROR), ("codec", "2.0.0", INDEX)
STABLE, ASSET, SHIFT, MOVE, COMMON, OUTSIDE = (
    (n, "1.0.0", INDEX) for n in ("stable", "asset", "shift", "move", "common", "outside")
)
STATES = ("added", "removed", "unchanged", "identity_only", "moved", "coverage_changed")


def fixture(after):
    worker, other = (NEW, C) if after else (OLD, B)
    return {
        ROOT: [ROOT, KEEP, worker, A, other], KEEP: [STABLE, SHIFT], STABLE: [KEEP],
        worker: [ASSET, SHIFT] if after else [ASSET], ASSET: [ROOT], SHIFT: [],
        A: [COMMON], other: [MOVE, COMMON], MOVE: [], COMMON: [COMMON], OUTSIDE: [A],
    }


def lockfile(graph):
    def reference(p):
        return f"{p[0]} {p[1]} ({p[2]})" if p[2] else p[0]

    return Lockfile({"version": 4, "package": [
        {"name": n, "version": v, "source": s, "dependencies": list(map(reference, children))}
        for (n, v, s), children in graph.items()
    ]})


def identity(record):
    return None if record is None else (record["name"], record["version"], record["source"])


def first_hops(graph):
    result = defaultdict(set)
    pending = [(ROOT,)]
    while pending:
        path = pending.pop()
        for child in graph[path[-1]]:
            if child not in path:
                route = (*path, child)
                result[child].add(route[1])
                pending.append(route)
    return dict(result)


def classify(before, after, upgrades):
    if not before or not after:
        return "added" if after else "removed"
    if before == after:
        return "unchanged"
    aligned = {upgrades.get(p, p) for p in before}
    if aligned == after:
        return "identity_only"
    return "moved" if aligned.isdisjoint(after) else "coverage_changed"


class BranchDiffOracleTests(unittest.TestCase):
    def check_pair(self, old, new, upgrades):
        root = Package(*ROOT)
        data = diff(lockfile(old), lockfile(new), root, root, by_branch=True, limit=None)["by_branch"]
        before, after = first_hops(old), first_hops(new)
        left, right = set(old[ROOT]) - {ROOT}, set(new[ROOT]) - {ROOT}
        pairs = {(p, p): "exact" for p in left & right}
        pairs.update({(p, q): "unique_name" for p, q in upgrades.items()})
        pairs.update({(p, None): "removed" for p in left - right - upgrades.keys()})
        pairs.update({(None, q): "added" for q in right - left - set(upgrades.values())})
        seen = []
        for row in data["branches"]:
            p, q = identity(row["before"]), identity(row["after"])
            seen.append((p, q))
            self.assertEqual(row["match"], pairs[p, q])
            a = {node for node, hops in before.items() if p in hops}
            b = {node for node, hops in after.items() if q in hops}
            self.assertEqual((row["before_total"], row["after_total"]), (len(a), len(b)))
            self.assertEqual((row["gained"], row["lost"]), (len(b - a), len(a - b)))
            self.assertEqual(row["before_exclusive"], sum(before[n] == {p} for n in a))
            self.assertEqual(row["after_exclusive"], sum(after[n] == {q} for n in b))
        self.assertCountEqual(seen, pairs.keys())

        states = {p: classify(before.get(p), after.get(p), upgrades) for p in before.keys() | after.keys()}
        counts = Counter(states.values())
        self.assertEqual(data["counts"], {s: counts[s] for s in STATES})
        changed = {p for p, s in states.items() if s != "unchanged"}
        changes = data["changes"]
        self.assertEqual((changes["total"], changes["omitted"]), (len(changed), 0))
        self.assertCountEqual((identity(row["package"]) for row in changes["rows"]), changed)
        for row in changes["rows"]:
            p = identity(row["package"])
            self.assertEqual(row["state"], states[p])
            self.assertCountEqual(map(identity, row["before"]), before.get(p, ()))
            self.assertCountEqual(map(identity, row["after"]), after.get(p, ()))
        return set(states.values())

    def test_exact_matches_do_not_make_remaining_twins_unique(self):
        a, b = fixture(False), fixture(True)
        self.assertEqual(self.check_pair(a, b, {OLD: NEW}), set(STATES))
        self.check_pair(b, a, {NEW: OLD})
        self.check_pair(a, a, {})

    def test_source_switch_and_asymmetric_name_ambiguity(self):
        a = {ROOT: [A], A: [ASSET], ASSET: [ROOT]}
        b = {ROOT: [B], B: [ASSET], ASSET: [ROOT]}
        self.check_pair(a, b, {A: B})
        self.check_pair(a, {**b, ROOT: [B, C], C: []}, {})

    def test_seeded_first_hop_sets(self):
        for seed in range(16):
            rng = random.Random(seed)
            a, b = fixture(False), fixture(True)
            for graph in (a, b):
                for p in graph:
                    if p != ROOT:
                        graph[p] = [q for q in graph if rng.random() < 0.2]
            with self.subTest(seed=seed):
                self.check_pair(a, b, {OLD: NEW})
