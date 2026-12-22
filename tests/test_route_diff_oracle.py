"""Check route comparisons by explicit shortest-path set differences."""

import random
import unittest
from collections import Counter, defaultdict

from lockpaths.model import Lockfile, Package
from lockpaths.reports import diff

INDEX = "registry+https://example.invalid/index"
MIRROR = "registry+https://mirror.invalid/index"
OLD, NEW = ("app", "1.0.0", None), ("app", "2.0.0", None)
GATE = ("gate", "1.0.0", INDEX)
A, B, C = ("via", "1.0.0", INDEX), ("via", "1.0.0", MIRROR), ("via", "2.0.0", INDEX)
SWAP, END, GROW, SHRINK, LONG, SHORT, GONE, FRESH = (
    (n, "1.0.0", INDEX) for n in ("swap", "end", "grow", "shrink", "long", "short", "gone", "new")
)
STATES = ("shorter", "longer", "rerouted", "expanded", "reduced", "added", "removed", "unchanged")


def fixture(root, after):
    variant, direct = (FRESH, SHORT) if after else (GONE, LONG)
    return {
        root: [GATE, variant, direct], GATE: [C, B, A],
        A: [SWAP, GROW, SHRINK, LONG, SHORT],
        B: [LONG, SHORT, GROW] if after else [LONG, SHORT, SWAP, SHRINK],
        C: [SWAP] if after else [],
        SWAP: [END, root], END: [SWAP], GROW: [], SHRINK: [], LONG: [], SHORT: [], variant: [],
    }


def record(p):
    return {"name": p[0], "version": p[1], "source": p[2]}


def lockfile(graph):
    def reference(p):
        return f"{p[0]} {p[1]} ({p[2]})" if p[2] else f"{p[0]} {p[1]}"

    return Lockfile({"version": 4, "package": [
        dict(record(p), dependencies=list(map(reference, children)))
        for p, children in graph.items()
    ]})


def shortest(graph, root):
    # Enumerate before dropping the initial root, so no cycle can re-enter it.
    candidates = defaultdict(set)
    pending = [(root,)]
    while pending:
        path = pending.pop()
        for q in graph[path[-1]]:
            if q not in path:
                pending.append((*path, q))
                candidates[q].add((*path[1:], q))
    result = {}
    for p, paths in candidates.items():
        depth = min(map(len, paths))
        result[p] = {path for path in paths if len(path) == depth}
    return result


def status(a, b):
    if not a or not b:
        return "added" if b else "removed"
    left, right = len(min(a)), len(min(b))
    if left != right:
        return "shorter" if right < left else "longer"
    if a == b:
        return "unchanged"
    return "expanded" if a < b else "reduced" if b < a else "rerouted"


class RouteDiffOracleTests(unittest.TestCase):
    def check_pair(self, old, new, first=OLD, last=NEW):
        names = sorted({p[0] for p in old.keys() | new.keys()})
        report = diff(lockfile(old), lockfile(new), Package(*first), Package(*last),
                      routes=True, limit=None, trace=names)["routes"]
        before, after = shortest(old, first), shortest(new, last)
        self.assertEqual((report["before"], report["after"]), (len(before), len(after)))
        states = {p: status(before.get(p), after.get(p)) for p in before.keys() | after.keys()}
        counts = Counter(states.values())
        self.assertEqual(report["counts"], {s: counts[s] for s in STATES})
        changed = {p for p, state in states.items() if state != "unchanged"}
        for key in ("changes", "witnesses"):
            section = report[key]
            self.assertEqual((section["total"], section["omitted"]), (len(changed), 0))
            self.assertCountEqual([row["package"] for row in section["rows"]], list(map(record, changed)))
            for row in section["rows"]:
                item = row["package"]
                p = item["name"], item["version"], item["source"]
                a, b = before.get(p, set()), after.get(p, set())
                if key == "changes":
                    self.assertEqual(row["state"], states[p])
                    for side, paths in (("before", a), ("after", b)):
                        self.assertEqual(row[side]["distance"], len(min(paths)) if paths else None)
                        self.assertEqual(row[side]["count"], str(len(paths)))
                    for field, paths in (("lost", a - b), ("retained", a & b), ("gained", b - a)):
                        self.assertEqual(row[field], str(len(paths)))
                else:
                    for field, root, paths in (("lost", first, a - b), ("gained", last, b - a)):
                        witness = [record(root), *map(record, min(paths))] if paths else None
                        self.assertEqual(row[field], witness)
        return set(states.values())

    def test_equal_count_swap_and_shared_prefixes(self):
        # Both swap and end keep an A route while replacing their B route with C.
        self.assertEqual(self.check_pair(fixture(OLD, False), fixture(NEW, True)), set(STATES))
        self.assertEqual(self.check_pair(fixture(OLD, False), fixture(NEW, False)), {"unchanged"})

    def test_each_root_is_a_dependency_of_the_other(self):
        graph = {OLD: [NEW, GATE], NEW: [OLD, GATE], GATE: [A], A: []}
        self.assertEqual(self.check_pair(graph, graph), {"added", "removed", "unchanged"})

    def test_seeded_cyclic_pairs(self):
        for seed in range(24):
            rng = random.Random(seed)
            nodes = [OLD, A, B, C, SWAP, END, GROW]
            old = {p: [q for q in nodes if rng.random() < 0.30] for p in nodes}
            new = old.copy()
            for p in rng.sample(nodes, 2):
                new[p] = [q for q in nodes if rng.random() < 0.30]
            with self.subTest(seed=seed):
                self.check_pair(old, new, OLD, OLD)
