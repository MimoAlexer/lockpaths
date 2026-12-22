"""Change impact checked by exhaustive simple paths in small synthetic graphs."""

import random
import unittest

from lockpaths.model import Lockfile, Package
from lockpaths.reports import diff

INDEX = "registry+https://example.invalid/index"
MIRROR = "registry+https://mirror.invalid/index"
ROOT = ("app", "1.0.0", None)
LEFT, RIGHT = ("bridge", "1.0.0", INDEX), ("bridge", "1.0.0", MIRROR)
OLD, NEW = ("codec", "1.0.0", INDEX), ("codec", "2.0.0", INDEX)
LOW, HIGH, BACK, LEAF, OUTSIDE = (
    (n, "1.0.0", INDEX) for n in ("a-site", "z-site", "back", "leaf", "outside")
)


def fixture(codec):
    # The first bridge in package order leads to the *later* terminal site.
    return {
        ROOT: [RIGHT, LEFT, BACK], LEFT: [HIGH], RIGHT: [LOW], BACK: [ROOT],
        LOW: [HIGH], HIGH: [LOW, codec], codec: [LEAF], LEAF: [], OUTSIDE: [ROOT],
    }


def lockfile(graph, modified):
    def reference(p):
        return f"{p[0]} {p[1]} ({p[2]})" if p[2] else p[0]

    rows = []
    for p, children in graph.items():
        row = {"name": p[0], "version": p[1], "source": p[2],
               "dependencies": list(map(reference, children))}
        if p[2]:
            row["checksum"] = ("b" if p in modified else "a") * 64
        rows.append(row)
    return Lockfile({"version": 4, "package": rows})


def identity(record):
    return record["name"], record["version"], record["source"]


def scope(graph, root):
    nodes = {root} if root else set(graph)
    while new := {q for p in nodes for q in graph[p]} - nodes:
        nodes.update(new)
    return nodes


def best_route(graph, start, sites, root):
    pending = [(start,)]
    candidates = []
    while pending:
        path = pending.pop()
        if path[-1] in sites:
            candidates.append(path)
        else:
            for q in graph[path[-1]]:
                if q not in path and q != root:
                    pending.append((*path, q))
    return min(candidates, key=lambda path: (len(path), path), default=None)


class ChangeImpactOracleTests(unittest.TestCase):
    def check_pair(self, old, new, modified=()):
        before, after = lockfile(old, ()), lockfile(new, modified)
        for root in (ROOT, None):
            selected = Package(*root) if root else None
            result = diff(before, after, selected, selected, impact=True, limit=None)["impact"]
            a, b = scope(old, root), scope(new, root)
            for side, graph, members, other in (("before", old, a, b), ("after", new, b, a)):
                with self.subTest(side=side, root=root):
                    sites = {}
                    for p in members - other:
                        if side == "before":
                            sites[p] = ["left_scope" if p in new else "removed"]
                        else:
                            sites[p] = ["entered_scope" if p in old else "added"]
                    for p in members & other:
                        reasons = []
                        if p in modified:
                            reasons.append("checksum")
                        if set(old[p]) != set(new[p]):
                            reasons.append("dependencies")
                        if reasons:
                            sites[p] = reasons

                    consumers = {}
                    for p in members - sites.keys():
                        path = best_route(graph, p, sites, root)
                        if path:
                            consumers[p] = len(path) - 1, path[1], path[-1]
                    report = result[side]
                    self.assertEqual(report["unaffected"], len(members) - len(sites) - len(consumers))
                    for key, wanted in (("sites", sites), ("consumers", consumers)):
                        section = report[key]
                        self.assertEqual((section["total"], section["omitted"]), (len(wanted), 0))
                        self.assertCountEqual((identity(r["package"]) for r in section["rows"]),
                                              wanted.keys())
                        for row in section["rows"]:
                            expected = wanted[identity(row["package"])]
                            if key == "sites":
                                self.assertEqual(row["reasons"], expected)
                            else:
                                actual = row["distance"], identity(row["next"]), identity(row["site"])
                                self.assertEqual(actual, expected)

    def test_tie_breaks_site_cycles_and_root_barrier(self):
        old = fixture(OLD)
        self.check_pair(old, fixture(NEW), modified={LOW, HIGH})
        self.check_pair(old, {**old, ROOT: [LEFT, RIGHT, BACK, LEAF]})
        self.check_pair(old, {**old, ROOT: [LEFT, BACK, OUTSIDE]})
        self.check_pair(old, {**old, OUTSIDE: []})
        self.check_pair(old, old)

    def test_seeded_local_edits(self):
        for seed in range(20):
            rng = random.Random(seed)
            nodes = list(fixture(OLD))
            old = {p: [q for q in nodes if rng.random() < 0.23] for p in nodes}
            new = {p: list(reversed(children)) for p, children in old.items()}
            for p in rng.sample(nodes, 2):
                q = rng.choice(nodes)
                if q in new[p]:
                    new[p].remove(q)
                else:
                    new[p].append(q)
            with self.subTest(seed=seed):
                self.check_pair(old, new, modified={rng.choice(nodes[1:])})
