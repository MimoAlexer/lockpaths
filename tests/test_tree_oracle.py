"""Check displayed tree edges against independent simple-path enumeration."""

import unittest
from collections import defaultdict

from lockpaths.model import Lockfile
from lockpaths.tree import tree

GRAPH = {
    "app": ["alpha", "beta", "lib 1.0.0", "lib 2.0.0"],
    "alpha": ["bridge"],
    "bridge": ["alpha", "join", "lib 1.0.0"],
    "beta": ["join"],
    "join": ["app", "leaf"],
    "lib 1.0.0": ["leaf"],
    "lib 2.0.0": ["leaf"],
    "leaf": ["leaf"],
    "outside": ["join"],
    "isolated": [],
}


def identity(label):
    name, _, version = label.partition(" ")
    local = label in ("app", "outside", "isolated")
    return name, version or "1.0.0", None if local else "registry+https://example.invalid/index"


LABELS = {identity(label): label for label in GRAPH}


def label(record):
    return LABELS[record["name"], record["version"], record["source"]]


def best_paths(graph, start):
    # All simple paths are short here. Among shortest ties, package names
    # and the two numeric lib versions in this fixture follow lexical order.
    choices = defaultdict(list)
    pending = [(start,)]
    while pending:
        path = pending.pop()
        choices[path[-1]].append(path)
        for child in graph[path[-1]]:
            if child not in path:
                pending.append((*path, child))
    return {p: min(routes, key=lambda r: (len(r), r)) for p, routes in choices.items()}


class TreeOracleTests(unittest.TestCase):
    def setUp(self):
        rows = []
        for node, children in GRAPH.items():
            name, version, source = identity(node)
            rows.append({"name": name, "version": version, "source": source,
                         "dependencies": children})
        self.lock = Lockfile({"version": 4, "package": rows})

    def check_tree(self, root, invert=None, depth=None, limit=None):
        select = self.lock.select
        data = tree(self.lock, select(root) if root else None,
                    invert=select(invert) if invert else None, depth=depth, limit=limit)
        scope = set(best_paths(GRAPH, root)) if root else set(GRAPH)
        graph = GRAPH
        if invert:
            graph = {q: [p for p in scope if q in GRAPH[p]] for q in scope}
        start = invert or root
        paths = best_paths(graph, start)
        edges = {(p, q) for p in paths for q in graph[p]}
        eligible = {(p, q) for p, q in edges if depth is None or len(paths[p]) <= depth}
        rows = data["rows"]
        size = 1 + len(eligible)
        self.assertEqual(len(rows), min(size, limit) if limit else size)
        self.assertEqual(data["package_count"], len(paths))
        self.assertEqual(data["edge_count"], len(edges))

        ancestors = ()
        seen, expanded, shown = set(), set(), set()
        endings = defaultdict(list)
        for i, row in enumerate(rows):
            node, level = label(row["package"]), row["depth"]
            self.assertIsInstance(row["last"], bool)
            if i == 0:
                self.assertEqual((node, level, row["parent"]), (start, 0, None))
                kind = "root"
            else:
                self.assertTrue(1 <= level <= len(ancestors))
                ancestors = ancestors[:level]
                parent = ancestors[-1]
                self.assertEqual(label(row["parent"]), parent)
                self.assertIn((parent, node), eligible)
                self.assertNotIn((parent, node), shown)
                shown.add((parent, node))
                endings[parent].append(row["last"])
                if node in ancestors:
                    kind = "cycle"
                elif (*ancestors, node) == paths[node]:
                    kind = "package"
                else:
                    kind = "shared"
            self.assertEqual(row["kind"], kind, node)
            seen.add(node)
            if kind in ("root", "package"):
                self.assertNotIn(node, expanded)
                expanded.add(node)
                ancestors = (*ancestors, node)
            if limit is None:
                hidden = len(graph[node]) if level == depth and kind in ("root", "package") else 0
                self.assertEqual(row["hidden_children"], hidden, node)

        if len(rows) == size:
            self.assertEqual(shown, eligible)
            for flags in endings.values():
                self.assertEqual(flags, [False] * (len(flags) - 1) + [True])
            self.assertEqual(expanded, {p for p in paths if depth is None or len(paths[p]) <= depth + 1})
        self.assertEqual(data["omitted_packages"], len(paths.keys() - seen))
        self.assertEqual(data["omitted_edges"], len(edges - shown))
        self.assertIs(data["truncated"], bool(edges - shown))

    def test_forward_cycles_shared_packages_and_shorter_late_routes(self):
        for root in ("app", "outside", "isolated", "leaf"):
            with self.subTest(root=root):
                self.check_tree(root)

    def test_reverse_scope_filters_external_consumers(self):
        for root in (None, "app"):
            for target in ("join", "leaf", "app"):
                with self.subTest(root=root, target=target):
                    self.check_tree(root, target)

    def test_depth_and_row_limits(self):
        for root, invert in (("app", None), ("app", "leaf"), (None, "join")):
            for depth, limit in ((0, None), (1, None), (2, None), (None, 1),
                                 (None, 6), (2, 4), (2, 100), (None, 100)):
                with self.subTest(root=root, invert=invert, depth=depth, limit=limit):
                    self.check_tree(root, invert, depth, limit)
