"""Check branch membership by separate walks and exclusivity by edge removal."""

import random
import unittest

from lockpaths.footprint import footprint
from lockpaths.model import Lockfile

ROOT = "app"
INDEX = "registry+https://example.invalid/index"
MIRROR = "registry+https://mirror.invalid/index"


def identity(label):
    name = "codec" if label in ("left", "right") else label
    source = None if label == ROOT else MIRROR if label == "right" else INDEX
    return name, "1.0.0", source


def package_id(record):
    return record["name"], record["version"], record["source"]


def reference(label):
    name, version, source = identity(label)
    return f"{name} {version} ({source})" if source else name


def lockfile(graph):
    rows = []
    for label, children in graph.items():
        name, version, source = identity(label)
        rows.append({"name": name, "version": version, "source": source,
                     "dependencies": list(map(reference, children))})
    return Lockfile({"version": 4, "package": rows})


def reachable(graph, start, *, block_root=False, cut=None):
    seen, pending = set(), [start]
    while pending:
        p = pending.pop()
        if p in seen or (block_root and p == ROOT):
            continue
        seen.add(p)
        pending.extend(q for q in graph[p] if (p, q) != cut)
    return seen


class FootprintOracleTests(unittest.TestCase):
    def check_graph(self, graph):
        lock = lockfile(graph)
        dependencies = reachable(graph, ROOT) - {ROOT}
        branches = {b: reachable(graph, b, block_root=True) for b in graph[ROOT]}
        owners = {p: {b for b, members in branches.items() if p in members} for p in dependencies}
        expected = {}
        for b, members in branches.items():
            after = reachable(graph, ROOT, cut=(ROOT, b))
            lost = dependencies - after
            self.assertEqual(lost, {p for p in dependencies if owners[p] == {b}})
            expected[identity(b)] = (len(members), len(lost), len(members - lost), b in after)

        for summary in (False, True):
            report = footprint(lock, lock.select(ROOT), summary=summary)
            self.assertEqual(package_id(report["root"]), identity(ROOT))
            self.assertEqual(report["dependencies"], len(dependencies))
            self.assertEqual(report["exclusive"], sum(len(v) == 1 for v in owners.values()))
            self.assertEqual(report["shared"], sum(len(v) > 1 for v in owners.values()))
            self.assertCountEqual((package_id(r["branch"]) for r in report["branches"]), expected.keys())
            for row in report["branches"]:
                total, exclusive, shared, retained = expected[package_id(row["branch"])]
                self.assertEqual((row["total"], row["exclusive"], row["shared"]),
                                 (total, exclusive, shared))
                self.assertIs(row["retained"], retained)
            if summary:
                self.assertNotIn("packages", report)
            else:
                memberships = {identity(p): list(map(identity, bs)) for p, bs in owners.items()}
                self.assertCountEqual((package_id(r["package"]) for r in report["packages"]),
                                      memberships.keys())
                for row in report["packages"]:
                    self.assertCountEqual(map(package_id, row["branches"]),
                                          memberships[package_id(row["package"])])

    def test_self_edge_cycles_source_twins_and_islands(self):
        self.check_graph({
            ROOT: [ROOT, "loop", "left", "right", "plugin"],
            "loop": [ROOT, "tail"], "tail": ["loop"],
            "left": ["wire"], "right": ["wire"], "wire": ["wire"],
            "plugin": ["left"], "island": ["right"],
        })
        self.check_graph({ROOT: [], "island": [ROOT]})
        self.check_graph({ROOT: [ROOT]})

    def test_more_than_one_machine_word_of_branches(self):
        names = [f"branch-{i:02d}" for i in range(70)]
        graph = {b: ["pool"] for b in names}
        graph.update({ROOT: names, "pool": [ROOT], "leaf": []})
        graph[names[-1]].extend([names[0], "leaf"])
        self.check_graph(graph)

    def test_small_seeded_graphs(self):
        names = [ROOT, "left", "right", "a", "b", "c", "d"]
        for seed in range(16):
            rng = random.Random(seed)
            graph = {p: [q for q in names if rng.random() < 0.32] for p in names}
            with self.subTest(seed=seed):
                self.check_graph(graph)
