"""Independent source accounting on exact package IDs and directed edges."""

import random
import unittest
from collections import Counter

from lockpaths.model import Lockfile, Package
from lockpaths.sources import sources

REGISTRY = "registry+https://example.invalid/index"
SPARSE = "sparse+https://example.invalid/index/"
GIT = "git+https://example.invalid/tools?branch=main"
GIT_A, GIT_B = GIT + "#" + "a" * 40, GIT + "#" + "b" * 40
OTHER = "custom+file:///synthetic/offline"
KINDS = {None: "local", REGISTRY: "registry", SPARSE: "sparse",
         GIT_A: "git", GIT_B: "git", OTHER: "other"}

IDS = {
    "app": ("app", "1.0.0", None),
    "local": ("codec", "1.0.0", None),
    "reg": ("codec", "1.0.0", REGISTRY),
    "next": ("codec", "2.0.0", REGISTRY),
    "sparse": ("codec", "2.0.0", SPARSE),
    "util": ("parser", "1.0.0", SPARSE),
    "util2": ("parser", "2.0.0", SPARSE),
    "git-a": ("builder", "1.0.0", GIT_A),
    "git-b": ("builder", "1.0.0", GIT_B),
    "vendor": ("vendor", "1.0.0", GIT_A),
    "other": ("asset", "1.0.0", OTHER),
    "island": ("parser", "1.0.0", REGISTRY),
}
FIXTURE = {
    "app": ["local", "reg", "git-a", "sparse"],
    "local": ["reg", "next"], "reg": ["app", "sparse", "next", "git-a"],
    "next": ["util"], "sparse": ["reg", "util"], "util": ["local", "vendor", "util2"],
    "util2": [], "git-a": ["git-b", "vendor", "reg"], "git-b": ["local"],
    "vendor": ["other"], "other": [], "island": ["app", "reg"],
}


def reference(label):
    name, version, source = IDS[label]
    if label == "vendor":
        source = GIT  # An unambiguous reference may omit the precise revision.
    return f"{name} {version}" + (f" ({source})" if source else "")


def lockfile(graph):
    rows = []
    for label, children in graph.items():
        name, version, source = IDS[label]
        rows.append({"name": name, "version": version, "source": source,
                     "dependencies": list(map(reference, children))})
    return Lockfile({"version": 4, "package": rows})


def identity(record):
    return record["name"], record["version"], record["source"]


class SourceOracleTests(unittest.TestCase):
    def check_scope(self, graph, root):
        lock = lockfile(graph)
        scope = {root} if root else set(graph)
        while additions := {q for p in scope for q in graph[p]} - scope:
            scope.update(additions)
        edges = {(p, q) for p in scope for q in graph[p]}
        origins = {p: IDS[p][2] for p in scope}
        flows = Counter((origins[p], origins[q]) for p, q in edges)
        direct = set(graph[root]) - {root} if root else set()
        by_name = {}
        for p in scope:
            by_name.setdefault(IDS[p][0], set()).add(origins[p])
        split = {n for n, distinct in by_name.items() if len(distinct) >= 2}

        for summary in (False, True):
            report = sources(lock, Package(*IDS[root]) if root else None, summary=summary)
            self.assertEqual(report["package_count"], len(scope))
            self.assertEqual(report["edge_count"], len(edges))
            self.assertCountEqual(
                [(r["from_source"], r["to_source"], r["edge_count"]) for r in report["links"]],
                [(a, b, n) for (a, b), n in flows.items() if a != b],
            )
            groups = report["groups"]
            self.assertCountEqual((g["source"] for g in groups), set(origins.values()))
            for group in groups:
                src = group["source"]
                members = {p for p in scope if origins[p] == src}
                incoming = sum(n for (a, b), n in flows.items() if a != b and b == src)
                outgoing = sum(n for (a, b), n in flows.items() if a != b and a == src)
                self.assertEqual(group["kind"], KINDS[src])
                self.assertEqual(group["package_count"], len(members))
                self.assertEqual(group["internal_edges"], flows[src, src])
                self.assertEqual(group["incoming_edges"], incoming)
                self.assertEqual(group["outgoing_edges"], outgoing)
                self.assertEqual(group["direct"], len(members & direct) if root else None)
                transitive = len(members - direct - {root}) if root else None
                self.assertEqual(group["transitive"], transitive)
                self.check_members(group, members, summary)

            self.assertCountEqual((s["name"] for s in report["split_names"]), split)
            for row in report["split_names"]:
                members = {p for p in scope if IDS[p][0] == row["name"]}
                self.check_members(row, members, summary)

    def check_members(self, group, members, summary):
        if summary:
            self.assertNotIn("packages", group)
        else:
            self.assertCountEqual(map(identity, group["packages"]), [IDS[p] for p in members])

    def test_twins_revisions_cross_source_cycles_and_island(self):
        for root in (None, "app", "git-a", "other"):
            with self.subTest(root=root):
                self.check_scope(FIXTURE, root)

    def test_seeded_source_flows(self):
        for seed in range(20):
            rng = random.Random(seed)
            graph = {p: [q for q in IDS if q != p and rng.random() < 0.18] for p in IDS}
            for root in (None, rng.choice(list(IDS))):
                with self.subTest(seed=seed, root=root):
                    self.check_scope(graph, root)
