"""Find all minimum root-edge selections by brute force, without component analysis."""

from collections import Counter, deque
from itertools import combinations, pairwise, product
from random import Random
import unittest

from lockpaths.model import Lockfile, Package


# Numeric labels follow canonical order, including registry and version ties.
IDS = (
    Package("app", "1.0.0"),
    Package("bridge", "2.0.0", "registry+https://a.invalid/"),
    Package("bridge", "2.0.0", "registry+https://b.invalid/"),
    Package("bridge", "10.0.0"),
    *(Package(name, "1.0.0") for name in ("gate", "helper", "remote", "sink", "unused", "worker")),
)
RECORDS = [p.record() for p in IDS]


def lockfile(graph):
    def reference(p):
        return f"{p.name} {p.version}" + (f" ({p.source})" if p.source else "")

    return Lockfile({"version": 4, "package": [
        dict(RECORDS[p], dependencies=[reference(IDS[q]) for q in sorted(graph[p], reverse=True)])
        for p in reversed(range(len(graph)))
    ]})


class PlanOracle:
    def __init__(self, graph, root):
        self.graph, self.root = graph, root
        self.direct = set(graph[root])
        self.scope = set(self.distances(self.direct))

    def distances(self, selected):
        levels, pending = {self.root: 0}, deque([self.root])
        while pending:
            p = pending.popleft()
            for q in selected if p == self.root else self.graph[p]:
                if q not in levels:
                    levels[q] = levels[p] + 1
                    pending.append(q)
        return levels

    def minima(self, keep=(), exclude=()):
        fixed, banned = set(keep), set(exclude)
        if fixed & banned or not fixed <= self.direct:
            return []
        free = sorted(self.direct - fixed - banned)
        for size in range(len(free) + 1):
            candidates = [fixed.union(rest) for rest in combinations(free, size)]
            feasible = [s for s in candidates if self.distances(s).keys() == self.scope]
            if feasible:
                return feasible
        return []


class CoverOracleTests(unittest.TestCase):
    def check_path(self, model, plan, target, records):
        path = list(map(RECORDS.index, records))
        levels = model.distances(plan)
        self.assertEqual(levels.keys(), model.scope)
        self.assertEqual((path[0], path[-1]), (model.root, target))
        self.assertEqual(len(path) - 1, levels[target])
        for p, q in pairwise(path):
            self.assertIn(q, plan if p == model.root else model.graph[p])

    def check_graph(self, graph, root=0, summary=False):
        from lockpaths.cover import cover

        lock = lockfile(graph)
        model = PlanOracle(graph, root)
        plans = model.minima()
        uses = Counter(p for plan in plans for p in plan)
        kinds = {p: "required" if uses[p] == len(plans) else "choice" if uses[p] else "covered"
                 for p in model.direct}
        result = cover(lock, IDS[root])
        self.assertEqual(result["root"], RECORDS[root])
        self.assertEqual(result["dependencies"], len(model.scope) - 1)
        self.assertEqual(result["direct"], len(model.direct))
        self.assertEqual(result["minimum"], len(plans[0]))
        self.assertEqual(result["plan_count"], str(len(plans)))
        counts = Counter(kinds.values())
        self.assertEqual(result["counts"], {k: counts[k] for k in ("required", "choice", "covered")})
        selected = set(map(RECORDS.index, result["selected"]))
        self.assertIn(selected, plans)
        self.assertEqual(result["selected"], [RECORDS[p] for p in sorted(selected)])
        branches = result["branches"]
        self.assertEqual([row["branch"] for row in branches], [RECORDS[p] for p in sorted(model.direct)])
        groups = {}
        for row in branches:
            p = RECORDS.index(row["branch"])
            self.assertEqual(row["kind"], kinds[p])
            self.assertIs(row["selected"], p in selected)
            if not uses[p]:
                self.assertIsNone(row["group_id"])
            else:
                self.assertGreater(row["group_id"], 0)
                groups[p] = row["group_id"]
        # Two possible choices conflict precisely when no minimum contains both.
        for p, q in combinations(groups, 2):
            self.assertEqual(groups[p] == groups[q], not any({p, q} <= plan for plan in plans))

        for target in sorted(model.scope):
            data = cover(lock, IDS[root], target=IDS[target])
            item = data["target"]
            self.assertEqual(item["package"], RECORDS[target])
            kind = kinds.get(target, "root" if target == root else "transitive")
            self.assertEqual(item["kind"], kind)
            expected_uses = str(uses[target]) if target in model.direct else None
            self.assertEqual(item.get("selected_in"), expected_uses)
            self.assertIs(item["selected"], target in selected)
            self.check_path(model, selected, target, item["path"])
            if kind == "choice" and target in selected:
                replacements = [p for p in model.direct - selected if (selected - {target}) | {p} in plans]
                other = min(replacements)
                alt = item["alternative"]
                self.assertEqual(alt["instead"], RECORDS[other])
                self.check_path(model, selected - {target} | {other}, target, alt["path"])
            if summary:
                short = cover(lock, IDS[root], target=IDS[target], summary=True)
                self.assertTrue({"selected", "branches", "groups"}.isdisjoint(short))
                self.assertEqual(short["target"], item)
                for key in ("root", "dependencies", "direct", "minimum", "plan_count", "counts"):
                    self.assertEqual(short[key], result[key])

    def test_every_three_node_graph_and_root(self):
        links = list(product(range(3), repeat=2))
        for mask in range(1 << len(links)):
            graph = [set() for _ in range(3)]
            for i, (p, q) in enumerate(links):
                if mask & (1 << i):
                    graph[p].add(q)
            for root in range(3):
                with self.subTest(mask=mask, root=root):
                    self.check_graph(graph, root)

    def test_independent_choices_source_twins_and_root_returns(self):
        graph = [(0, 1, 2, 3, 4, 5, 6), (2, 0), (1, 3), (0,), (5, 3), (4,), (7,), (0,), (), (0,)]
        self.check_graph(graph, summary=True)
        self.check_graph(graph, root=8, summary=True)
        self.check_graph([(3, 2, 1), (2,), (3,), (1,)], summary=True)

    def test_seeded_graphs(self):
        rng = Random(169)
        for i in range(32):
            size = rng.randrange(4, len(IDS) + 1)
            graph = [[q for q in range(size) if rng.random() < .24] for _ in range(size)]
            with self.subTest(i=i):
                self.check_graph(graph, root=rng.randrange(size))
