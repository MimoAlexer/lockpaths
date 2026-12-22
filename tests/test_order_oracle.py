"""Exhaustive dependency order checks using every maximal condensed chain."""

from itertools import product
import unittest

from lockpaths.model import Lockfile, Package


# The labels follow package order, including source twins and 2 before 10.
IDS = (
    Package("adapter", "2.0.0", "registry+https://a.invalid/"),
    Package("adapter", "2.0.0", "registry+https://b.invalid/"),
    Package("adapter", "10.0.0"),
    *(Package(name, "1.0.0") for name in "bcdefgh"),
)


def lockfile(graph):
    def reference(p):
        return f"{p.name} {p.version}" + (f" ({p.source})" if p.source else "")

    return Lockfile({"version": 4, "package": [
        dict(IDS[i].record(), dependencies=[reference(IDS[j]) for j in graph[i]])
        for i in reversed(range(len(graph)))
    ]})


def components(graph, root):
    reaches = {}
    for p in range(len(graph)):
        seen, todo = {p}, [p]
        while todo:
            for q in graph[todo.pop()]:
                if q not in seen:
                    seen.add(q)
                    todo.append(q)
        reaches[p] = seen
    scope = set(reaches) if root is None else reaches[root]
    return sorted({frozenset(q for q in reaches[p] if p in reaches[q]) for p in scope}, key=min)


def maximal_chains(ids, links):
    # Links point toward prerequisites. Walk from leaves toward consumers.
    pending = [(v,) for v in ids if not any(p == v for p, _ in links)]
    while pending:
        chain = pending.pop()
        next_ids = [p for p, q in links if q == chain[-1]]
        if not next_ids:
            yield chain
        pending.extend((*chain, p) for p in next_ids)


class OrderOracleTests(unittest.TestCase):
    def check_graph(self, graph):
        from lockpaths.order import dependency_order

        lock = lockfile(graph)
        for root in (None, *range(len(graph))):
            with self.subTest(root=root):
                report = dependency_order(lock, IDS[root] if root is not None else None)
                parts = components(graph, root)
                rows = sorted(report["groups"], key=lambda r: r["group_id"])
                ids = [r["group_id"] for r in rows]
                self.assertEqual(len(rows), len(parts))
                self.assertEqual(len(set(ids)), len(parts))
                self.assertTrue(all(type(i) is int and i > 0 for i in ids))
                group = {p: i for i, part in zip(ids, parts) for p in part}
                links = {(group[p], group[q]) for p in group for q in graph[p] if group[p] != group[q]}
                chains = list(maximal_chains(ids, links))
                height = max(map(len, chains))
                longest = [path for path in chains if len(path) == height]
                self.assertEqual(report["group_count"], len(parts))
                self.assertEqual(report["group_edge_count"], len(links))
                self.assertEqual(report["layer_count"], height)
                self.assertEqual(report["longest_count"], str(len(longest)))
                self.assertIn(tuple(report["longest_chain"]), longest)

                cycles = critical = mandatory = 0
                for row, part in zip(rows, parts):
                    v = row["group_id"]
                    self.assertCountEqual(row["members"], [IDS[p].record() for p in part])
                    cyclic = len(part) > 1 or min(part) in graph[min(part)]
                    self.assertIs(row["cyclic"], cyclic)
                    self.assertCountEqual(row["dependencies"], [q for p, q in links if p == v])
                    self.assertCountEqual(row["consumers"], [p for p, q in links if q == v])
                    containing = [path for path in chains if v in path]
                    earliest = 1 + max(path.index(v) for path in containing)
                    latest = height - max(path[::-1].index(v) for path in containing)
                    through = sum(v in path for path in longest)
                    self.assertEqual(row["layer"], earliest)
                    self.assertEqual(row["latest_layer"], latest)
                    self.assertEqual(row["slack"], latest - earliest)
                    self.assertEqual(row["longest_through"], str(through))
                    self.assertIs(row["critical"], through > 0)
                    self.assertIs(row["mandatory"], through == len(longest))
                    cycles += cyclic
                    critical += through > 0
                    mandatory += through == len(longest)
                self.assertEqual(report["cyclic_group_count"], cycles)
                self.assertEqual(report["critical_group_count"], critical)
                self.assertEqual(report["mandatory_group_count"], mandatory)

    def test_every_three_node_graph_and_root(self):
        links = list(product(range(3), repeat=2))
        for mask in range(1 << len(links)):
            graph = [[], [], []]
            for i, (p, q) in enumerate(links):
                if mask & (1 << i):
                    graph[p].append(q)
            with self.subTest(mask=mask):
                self.check_graph(graph)

    def test_parallel_links_multiple_longest_paths_and_slack(self):
        # 1 and 2 form one group with parallel dependencies on 3 and 4.
        # 7 and 8 form a common prerequisite. The isolated loop 9 has slack.
        self.check_graph([(1, 2, 3, 6), (2, 3, 4), (1, 3, 4), (5, 6), (5, 6),
                          (7, 8), (7,), (8,), (7,), (9,)])
