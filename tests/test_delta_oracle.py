"""Graph diff oracle with hand-labeled changes and independent scope checks."""

import unittest
from math import inf

from lockpaths.delta import graph_diff
from lockpaths.model import Lockfile

INDEX = "registry+https://example.invalid/index"
MIRROR = "registry+https://mirror.invalid/index"
BASE = {
    "app": ["engine", "alpha"], "engine": ["app", "beta"],
    "alpha": ["left", "beta", "next"], "beta": ["right", "next"],
    "left": ["core"], "right": ["core"], "next": ["core"],
    "core": ["tail"], "tail": ["core"],
    "outside": ["left"], "orphan": [],
}


def identity(label):
    if label in ("left", "right"):
        return "codec", "1.0.0", INDEX if label == "left" else MIRROR
    return label, "1.0.0", None if label in ("app", "engine") else INDEX


def reference(label):
    name, version, source = identity(label)
    return f"{name} {version} ({source})" if source else name


def lockfile(graph, modified):
    rows = []
    for p, children in graph.items():
        name, version, source = identity(p)
        row = {"name": name, "version": version, "source": source,
               "dependencies": list(map(reference, children))}
        if source:
            row["checksum"] = ("b" if p in modified else "a") * 64
        rows.append(row)
    return Lockfile({"version": 4, "package": rows})


def scoped(graph, root):
    nodes = {root} if root else set(graph)
    while extra := {q for p in nodes for q in graph[p]} - nodes:
        nodes.update(extra)
    return nodes, {(p, q) for p in nodes for q in graph[p]}


def distances(nodes, edges):
    matrix = {(p, q): 0 if p == q else 1 if (p, q) in edges or (q, p) in edges else inf
              for p in nodes for q in nodes}
    for via in nodes:
        for p, q in matrix:
            matrix[p, q] = min(matrix[p, q], matrix[p, via] + matrix[via, q])
    return matrix


def status(item, before, after):
    return "added" if item not in before else "removed" if item not in after else "unchanged"


class GraphDiffOracleTests(unittest.TestCase):
    def check_delta(self, old, new, seeds, *, roots=("app", "app"), modified=(), roles=()):
        before, after = lockfile(old, ()), lockfile(new, modified)
        left, right = roots
        a, old_edges = scoped(old, left)
        b, new_edges = scoped(new, right)
        nodes, edges = a | b, old_edges | new_edges
        names = {identity(p): p for p in nodes}
        distances_to = distances(nodes, edges)
        for context in (0, 1, 2, None):
            with self.subTest(context=context, roots=roots, seeds=seeds):
                data = graph_diff(before, after, before.select(left) if left else None,
                                  after.select(right) if right else None, context=context)
                visible = {
                    q for q in nodes
                    if context is None or any(distances_to[p, q] <= context for p in seeds)
                }
                induced = {(p, q) for p, q in edges if p in visible and q in visible}
                self.assertIs(data["changed"], bool(seeds))
                self.assertEqual(data["omitted_packages"], len(nodes - visible))
                self.assertEqual(data["omitted_edges"], len(edges - induced))
                labels = {}
                for node in data["nodes"]:
                    key = node["id"]
                    self.assertIsInstance(key, str)
                    self.assertNotIn(key, labels)
                    p = names[node["name"], node["version"], node["source"]]
                    labels[key] = p
                    self.assertEqual(node["state"], status(p, a, b))
                    self.assertIs(node["checksum_changed"], p in modified and p in a and p in b)
                    self.assertIs(node["role_changed"], p in roles)
                self.assertCountEqual(labels.values(), visible)
                actual = []
                for edge in data["edges"]:
                    arc = labels[edge["from"]], labels[edge["to"]]
                    self.assertEqual(edge["state"], status(arc, old_edges, new_edges))
                    actual.append(arc)
                self.assertCountEqual(actual, induced)

    def test_checksums_and_disconnected_changes(self):
        self.check_delta(BASE, BASE, set())
        self.check_delta(BASE, BASE, {"core"}, modified=["core"])
        self.check_delta(BASE, BASE, set(), modified=["orphan"])
        self.check_delta(BASE, BASE, {"orphan"}, roots=(None, None), modified=["orphan"])
        replacement = {p: deps for p, deps in BASE.items() if p != "orphan"}
        replacement["new-orphan"] = []
        self.check_delta(BASE, replacement, {"orphan", "new-orphan"}, roots=(None, None))

    def test_rewired_source_twins_roles_and_changed_roots(self):
        swapped = {**BASE, "alpha": ["right", "beta", "next"], "beta": ["left", "next"]}
        self.check_delta(BASE, swapped, {"left", "right", "alpha", "beta"})
        shortcut = {**BASE, "app": ["engine", "alpha", "core"]}
        self.check_delta(BASE, shortcut, {"app", "core"}, roles=["core"])
        self.check_delta(BASE, BASE, {"app", "engine", "alpha", "beta"},
                         roots=("app", "engine"), roles=["alpha", "beta"])
        cycle = {"app": ["engine"], "engine": ["app"], "orphan": []}
        self.check_delta(cycle, cycle, {"app", "engine"}, roots=("app", "engine"))

    def test_replaced_branch_with_old_package_still_in_unrelated_scope(self):
        # The old codec still exists in the file, but only outside the new root closure.
        new = {**BASE, "alpha": ["adapter", "beta", "next"], "adapter": ["core"]}
        self.check_delta(BASE, new, {"alpha", "left", "adapter", "core"})
        self.check_delta(BASE, new, {"alpha", "left", "adapter", "core"}, roots=(None, None))
