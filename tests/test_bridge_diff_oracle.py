"""Check bridge changes by removing every scoped edge in each synthetic build."""

from collections import Counter
import random
import unittest

from lockpaths.comparison import diff
from lockpaths.model import Lockfile, Package

INDEX = "registry+https://example.invalid/index"
IDS = [
    ("app", "1.0.0", None), ("app", "2.0.0", None),
    ("bridge", "1.0.0", INDEX), ("bridge", "1.0.0", "registry+https://mirror.invalid/index"),
    *[(n, "1.0.0", INDEX) for n in ("helper", "gate", "slow", "tail", "outside")],
    ("runner", "1.0.0", None),
]
NAMES = sorted({p[0] for p in IDS})
STATES = ("added", "removed", "became_bridge", "bypassed", "expanded", "reduced", "mixed", "unchanged")
BASE = [[0, 2, 3, 4], [0], [5, 6], [7], [], [2], [0], [7, 3], [6], [0]]


def record(i):
    return dict(zip(("name", "version", "source"), IDS[i]))


def link(arc):
    return None if arc is None else {"from": record(arc[0]), "to": record(arc[1])}


def lockfile(graph):
    def reference(i):
        name, version, source = IDS[i]
        return f"{name} {version}" + (f" ({source})" if source else "")

    return Lockfile({"version": 4, "package": [
        dict(record(i), dependencies=list(map(reference, graph[i])))
        for i in reversed(range(len(graph)))
    ]})


def side(graph, root):
    def walk(blocked=None):
        seen, pending = {root}, [root]
        while pending:
            p = pending.pop()
            for q in graph[p]:
                if (p, q) != blocked and q not in seen:
                    seen.add(q)
                    pending.append(q)
        return seen

    scope = walk()
    losses = {}
    for p in scope:
        for q in graph[p]:
            # Normalize only for matching. Keep original IDs for reporting.
            key = tuple(-1 if v == root else v for v in (p, q))
            losses[key] = ((p, q), scope - walk((p, q)))
    return scope - {root}, losses


def classify(old, new, a, b):
    if old is None or new is None:
        return "added" if old is None else "removed"
    if not a or not b:
        return "became_bridge" if not a else "bypassed"
    if a == b:
        return "unchanged"
    return "expanded" if a < b else "reduced" if b < a else "mixed"


class BridgeDiffOracleTests(unittest.TestCase):
    def check_pair(self, old, new, roots=(0, 0), trace=NAMES):
        first, last = roots
        left, before = side(old, first)
        right, after = side(new, last)
        report = diff(lockfile(old), lockfile(new), Package(*IDS[first]), Package(*IDS[last]),
                      bridges=True, trace=trace, limit=None)["bridges"]
        self.assertEqual(report["before"], sum(bool(s) for _, s in before.values()))
        self.assertEqual(report["after"], sum(bool(s) for _, s in after.values()))
        counts, changes, examples = Counter(), [], []
        for key in before.keys() | after.keys():
            prior, a = before.get(key, (None, set()))
            later, b = after.get(key, (None, set()))
            if not a and not b:
                continue
            state = classify(prior, later, a, b)
            counts[state] += 1
            if state == "unchanged":
                continue
            links = {"before_link": link(prior), "after_link": link(later)}
            groups = {
                "left_scope": (a - b) - right, "escaped": (a - b) & right,
                "entered_scope": (b - a) - left, "newly_dependent": (b - a) & left,
            }
            changes.append({
                **links, "state": state, "before": len(a) if prior else None,
                "after": len(b) if later else None, "lost_in_both": len(a & b),
                "before_only": len(a - b), "after_only": len(b - a),
                **{name: len(ids) for name, ids in groups.items()},
            })
            if any(IDS[p][0] in trace for arc in (prior, later) if arc for p in arc):
                examples.extend({**links, "affected": record(p), "state": label}
                                for label, ids in groups.items() for p in ids)
        self.assertEqual(report["counts"], {s: counts[s] for s in STATES})
        for section, expected in (("changes", changes), ("examples", examples)):
            self.assertEqual((report[section]["total"], report[section]["omitted"]), (len(expected), 0))
            self.assertCountEqual(report[section]["rows"], expected)

    def test_same_size_swaps_and_longer_bypass(self):
        swap = [*BASE[:2], [5, 7], [6], *BASE[4:]]
        bypass = [*BASE[:4], [8], *BASE[5:]]  # 0->4->8->6 bypasses 2->6
        self.check_pair(BASE, swap)
        self.check_pair(BASE, bypass, trace=["bridge"])
        self.check_pair(bypass, BASE)
        self.check_pair(BASE, BASE)

    def test_remap_root_but_preserve_former_root_as_dependency(self):
        for target, names in ((1, NAMES), (9, ["app"]), (9, ["runner"])):
            new = BASE.copy()
            new[0], new[target] = [0], [target, 2, 3, 4]
            self.check_pair(BASE, new, roots=(0, target), trace=names)

    def test_seeded_cyclic_pairs(self):
        for seed in range(24):
            rng = random.Random(seed)
            nodes = range(len(IDS))
            old = [[q for q in nodes if rng.random() < 0.17] for _ in nodes]
            new = old.copy()
            for p in rng.sample(nodes, 3):
                new[p] = [q for q in nodes if rng.random() < 0.17]
            with self.subTest(seed=seed):
                self.check_pair(old, new, roots=(0, seed % 2))
