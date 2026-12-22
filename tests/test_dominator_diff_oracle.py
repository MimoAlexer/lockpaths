"""Compare omission effects by retraversing two raw graphs independently."""

import random
import unittest
from collections import Counter

from lockpaths.comparison import diff
from lockpaths.model import Lockfile, Package

INDEX = "registry+https://example.invalid/index"
# Numeric labels are in package order, including source twins and 2 before 10.
IDS = [
    ("app", "1.0.0", None), ("app", "2.0.0", None), ("base", "1.0.0", None),
    ("codec", "2.0.0", INDEX), ("codec", "2.0.0", "registry+https://mirror.invalid/index"),
    ("codec", "10.0.0", INDEX),
    *[(name, "1.0.0", INDEX) for name in ("delta", "echo", "foil", "other")],
]
NAMES = sorted({p[0] for p in IDS})
STATES = ("added", "removed", "mixed", "expanded", "reduced", "unchanged")
BASE = [[0, 1, 2, 3, 4], [0], [5, 7], [6], [8], [2], [0], [], [], [2]]


def record(i):
    return dict(zip(("name", "version", "source"), IDS[i]))


def index(row):
    return IDS.index((row["name"], row["version"], row["source"]))


def lockfile(graph):
    def reference(i):
        name, version, source = IDS[i]
        return f"{name} {version}" + (f" ({source})" if source else "")

    return Lockfile({"version": 4, "package": [
        dict(record(i), dependencies=list(map(reference, graph[i])))
        for i in reversed(range(len(graph)))
    ]})


def losses(graph, root):
    def dependencies(omit):
        seen, pending = {root}, [root]
        while pending:
            for child in graph[pending.pop()]:
                if child not in seen and child != omit:
                    seen.add(child)
                    pending.append(child)
        return seen - {root}

    scope = dependencies(None)
    return {p: scope - dependencies(p) - {p} for p in scope}


def expected_changes(old, new, names):
    counts, rows, examples = Counter(), [], set()
    for p in sorted(old.keys() | new.keys()):
        a, b = old.get(p, set()), new.get(p, set())
        left, right = a - b, b - a
        if p not in old or p not in new:
            state = "added" if p in new else "removed"
        elif left and right:
            state = "mixed"
        else:
            state = "expanded" if right else "reduced" if left else "unchanged"
        counts[state] += 1
        if state == "unchanged":
            continue
        groups = {
            "left_scope": left - new.keys(), "escaped": left & new.keys(),
            "entered_scope": right - old.keys(), "newly_dependent": right & old.keys(),
        }
        rows.append({
            "package": record(p), "state": state,
            "before": len(a) if p in old else None, "after": len(b) if p in new else None,
            "lost_in_both": len(a & b), "before_only": len(left), "after_only": len(right),
            **{k: len(v) for k, v in groups.items()},
        })
        if IDS[p][0] in names:
            examples.update((p, q, label) for label, ids in groups.items() for q in ids)
    return {k: counts[k] for k in STATES}, rows, examples


class DominatorDiffOracleTests(unittest.TestCase):
    def check_pair(self, old, new, roots=(0, 0), names=NAMES, limit=None):
        first, last = roots
        a, b = losses(old, first), losses(new, last)
        counts, rows, examples = expected_changes(a, b, names)
        result = diff(lockfile(old), lockfile(new), Package(*IDS[first]), Package(*IDS[last]),
                      dominators=True, trace=names, limit=limit)["dominators"]
        self.assertEqual((result["before"], result["after"]), (len(a), len(b)))
        self.assertEqual(result["limit"], limit)
        self.assertEqual(result["counts"], counts)
        for key, expected in (("changes", rows), ("examples", examples)):
            section = result[key]
            shown = len(expected) if limit is None else min(limit, len(expected))
            self.assertEqual(section["total"], len(expected))
            self.assertEqual(section["omitted"], len(expected) - shown)
            self.assertEqual(len(section["rows"]), shown)
        self.assertEqual(result["changes"]["rows"], rows[:limit])
        actual = [(index(r["package"]), index(r["affected"]), r["state"])
                  for r in result["examples"]["rows"]]
        self.assertEqual(len(actual), len(set(actual)))
        self.assertLessEqual(set(actual), examples)

    def test_equal_size_swaps_root_remapping_and_limits(self):
        swap = [*BASE[:2], [5, 6], [7], *BASE[4:]]
        churn = [*BASE[:2], [5], [6, 9], *BASE[4:9], []]
        self.check_pair(BASE, swap)
        self.check_pair(BASE, swap, names=["codec"])
        self.check_pair(BASE, churn)
        self.check_pair(BASE, churn, roots=(0, 1))
        self.check_pair(BASE, churn, roots=(0, 1), limit=2)
        self.check_pair(BASE, BASE, roots=(1, 0))
        self.check_pair(BASE, BASE)

    def test_seeded_small_digraphs(self):
        for seed in range(24):
            rng = random.Random(seed)
            nodes = range(len(IDS))
            old = [[q for q in nodes if rng.random() < 0.2] for _ in nodes]
            new = old.copy()
            for p in rng.sample(nodes, 3):
                new[p] = [q for q in nodes if rng.random() < 0.2]
            with self.subTest(seed=seed):
                self.check_pair(old, new, roots=(0, seed % 2))
