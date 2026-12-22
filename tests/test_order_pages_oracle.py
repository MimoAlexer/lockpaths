"""Page independently enumerated component chains, in numeric dependency-first order."""

from itertools import product
from random import Random
import unittest

from lockpaths.model import Lockfile, Package
from lockpaths.order import dependency_order
from tests.test_order_oracle import components, maximal_chains


def fanout():
    # IDs 2 and 9 sort before 10 numerically. Groups 6 and 8 (zero-based
    # package labels) coalesce and contribute only one choice to each chain.
    graph = [set() for _ in range(16)]
    layers = ((1, 9, 11), (2, 6, 8, 12), (4, 7, 13), (0, 14))
    for lower, upper in zip(layers, layers[1:]):
        for p in upper:
            graph[p].update(lower)
    graph[6].add(8)
    graph[8].add(6)
    graph[10].update(layers[0])
    for p in layers[-1]:
        graph[p].add(10)  # A shorter route, still tied on both sides of the target.
    graph[3].add(5)
    graph[15].add(15)
    return graph


def enumerate_order(graph, root):
    parts = dict(enumerate(components(graph, root), 1))
    owner = {p: group for group, part in parts.items() for p in part}
    links = {(owner[p], owner[q]) for p in owner for q in graph[p] if owner[p] != owner[q]}
    paths = sorted(maximal_chains(parts, links))
    return parts, owner, paths


class OrderPagesOracleTests(unittest.TestCase):
    def check_graph(self, graph, root=None, targets=(None,), detailed=False):
        ids = [Package(f"pkg{i:02d}", "1.0.0") for i in range(len(graph))]
        lock = Lockfile({"version": 4, "package": [
            dict(ids[p].record(), dependencies=[ids[q].name for q in sorted(graph[p], reverse=True)])
            for p in reversed(range(len(graph)))
        ]})
        parts, owner, paths = enumerate_order(graph, root)
        for target in targets:
            eligible = [p for p in paths if target is None or owner[target] in p]
            size = max(map(len, eligible))
            longest = [list(p) for p in eligible if len(p) == size]
            count = len(longest)
            pages = [(0, 1), (1, 2)]
            if detailed:
                pages += [(0, 100), (count // 2, 3), (count - 1, 1), (count, 2), (count + 5, 3)]
            for offset, limit in pages:
                with self.subTest(root=root, target=target, offset=offset, limit=limit):
                    data = dependency_order(
                        lock, ids[root] if root is not None else None,
                        target=ids[target] if target is not None else None,
                        chains=True, offset=offset, limit=limit,
                    )
                    end = offset + limit
                    page = longest[offset:end]
                    self.assertEqual(data["chains"], page)
                    self.assertEqual(data["chain_count"], str(count))
                    self.assertEqual(data["chain_length"], size)
                    self.assertEqual(data["offset"], str(offset))
                    self.assertEqual(data["next_offset"], str(end) if end < count else None)
                    visible = {v for path in page for v in path}
                    self.assertCountEqual([r["group_id"] for r in data["chain_groups"]], visible)
                    for row in data["chain_groups"]:
                        key = row["group_id"]
                        part = parts[key]
                        self.assertEqual(row["members"], [ids[p].record() for p in sorted(part)])
                        self.assertIs(row["cyclic"], len(part) > 1 or min(part) in graph[min(part)])
                        self.assertEqual(row["layer"], 1 + max(p.index(key) for p in paths if key in p))

    def test_all_three_node_graphs(self):
        links = list(product(range(3), repeat=2))
        for mask in range(1 << len(links)):
            graph = [set() for _ in range(3)]
            for bit, (p, q) in enumerate(links):
                if mask & (1 << bit):
                    graph[p].add(q)
            with self.subTest(mask=mask):
                self.check_graph(graph, targets=(None, mask % 3))

    def test_tied_fanout_cycles_and_shorter_target_paths(self):
        graph = fanout()
        self.check_graph(graph, targets=(None, 6, 8, 10, 15), detailed=True)
        self.check_graph(graph, root=0, targets=(None, 0, 8, 10), detailed=True)
        self.check_graph(graph, root=8, targets=(None, 6), detailed=True)

    def test_seeded_fanout_variations(self):
        rng = Random(163)
        for trial in range(10):
            graph = fanout()
            for edges in graph:
                edges.difference_update([p for p in sorted(edges) if rng.random() < 0.24])
            with self.subTest(trial=trial):
                self.check_graph(graph, targets=(None, rng.randrange(len(graph))), detailed=True)
