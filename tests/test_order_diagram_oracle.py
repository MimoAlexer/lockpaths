"""Count group and link participation by explicitly listing maximal DAG chains."""

from collections import Counter
from itertools import pairwise, product
import unittest

from lockpaths.model import Lockfile, Package
from tests.test_order_oracle import IDS
from tests.test_order_pages_oracle import enumerate_order, fanout


# Reuse the canonical source twins and version variants, extending their order.
PACKAGES = IDS + tuple(Package(name, "1.0.0") for name in "ijklmn")


def lockfile(graph):
    def reference(p):
        return f"{p.name} {p.version}" + (f" ({p.source})" if p.source else "")

    return Lockfile({"version": 4, "package": [
        dict(PACKAGES[p].record(), dependencies=[reference(PACKAGES[q]) for q in sorted(graph[p])])
        for p in reversed(range(len(graph)))
    ]})


def labels(parts, paths, graph):
    height = max(map(len, paths))
    result = {}
    for key, part in parts.items():
        containing = [path for path in paths if key in path]
        layer = 1 + max(path.index(key) for path in containing)
        latest = height - max(path[::-1].index(key) for path in containing)
        result[key] = {
            "id": f"g{key}", "members": [PACKAGES[p].record() for p in sorted(part)],
            "layer": layer, "slack": latest - layer,
            "cyclic": len(part) > 1 or min(part) in graph[min(part)],
        }
    return result


class OrderDiagramOracleTests(unittest.TestCase):
    def assert_membership(self, row, count, total):
        self.assertEqual(row["chain_count"], str(count))
        self.assertIs(row["selected"], count > 0)
        self.assertIs(row["every_chain"], count == total)

    def check_graph(self, graph, targets, root=None):
        from lockpaths.order_diagram import order_diagram

        lock = lockfile(graph)
        parts, owner, paths = enumerate_order(graph, root)
        nodes = labels(parts, paths, graph)
        links = Counter((owner[q], owner[p]) for p in owner for q in graph[p] if owner[p] != owner[q])
        for target in targets:
            eligible = [p for p in paths if target is None or owner[target] in p]
            length = max(map(len, eligible))
            chains = [p for p in eligible if len(p) == length]
            node_counts = Counter(v for path in chains for v in path)
            link_counts = Counter(e for path in chains for e in pairwise(path))
            for hide in (False, True):
                with self.subTest(root=root, target=target, hide=hide):
                    data = order_diagram(
                        lock, PACKAGES[root] if root is not None else None,
                        target=PACKAGES[target] if target is not None else None, hide_context=hide,
                    )
                    self.assertEqual(data["chain_count"], str(len(chains)))
                    self.assertEqual(data["chain_length"], length)
                    visible = set(node_counts if hide else parts)
                    self.assertCountEqual([r["group_id"] for r in data["nodes"]], visible)
                    for row in data["nodes"]:
                        key = row["group_id"]
                        self.assertEqual({k: row[k] for k in nodes[key]}, nodes[key])
                        self.assert_membership(row, node_counts[key], len(chains))

                    shown = {(f"g{u}", f"g{v}"): (u, v) for u, v in (link_counts if hide else links)}
                    self.assertCountEqual([(r["from"], r["to"]) for r in data["edges"]], shown.keys())
                    for row in data["edges"]:
                        edge = shown[row["from"], row["to"]]
                        self.assertEqual(row["package_links"], links[edge])
                        self.assert_membership(row, link_counts[edge], len(chains))

    def test_every_three_package_graph(self):
        links = list(product(range(3), repeat=2))
        for mask in range(1 << len(links)):
            graph = [set() for _ in range(3)]
            for i, (p, q) in enumerate(links):
                if mask & (1 << i):
                    graph[p].add(q)
            with self.subTest(mask=mask):
                self.check_graph(graph, (None, mask % 3))

    def test_shortcuts_between_mandatory_groups(self):
        # 6 -> 0 is a direct diagram edge between mandatory groups, but it
        # appears in no longest chain. Crossings from the 1/2 cycle coalesce.
        graph = [(1, 2, 5, 6), (2, 3, 4), (1, 3, 4), (5,), (5,), (6,), (6,), (3,), ()]
        self.check_graph(graph, (None, 1, 2, 7, 8))
        self.check_graph(graph, (None, 0, 3, 4), root=0)

    def test_dense_fanout_and_targets_with_slack(self):
        graph = fanout()
        self.check_graph(graph, (None, 6, 8, 10, 15))
        self.check_graph(graph, (None, 6, 10), root=14)
        # Four fully connected layers produce 256 distinct longest chains.
        dense = [range(p // 4 * 4 - 4, p // 4 * 4) if p >= 4 else () for p in range(16)]
        self.check_graph(dense, (None, 1, 7, 11, 15))
