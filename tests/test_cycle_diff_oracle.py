"""Identify cyclic links by independent positive-length walks from each vertex."""

from collections import Counter
from itertools import pairwise, product
import unittest

from lockpaths.comparison import diff
from lockpaths.model import Lockfile


STATES = ("formed", "dissolved", "regrouped", "merged", "split", "expanded",
          "contracted", "exchanged", "rewired", "unchanged")
# The first two labels are exact source twins.
IDS = [{"name": "adapter", "version": "1.0.0", "source": f"registry+https://{host}.invalid/"}
       for host in ("a", "b")] + [
           {"name": name, "version": "1.0.0", "source": None} for name in "cdef"]


def reference(p):
    name, version, source = IDS[p].values()
    return f"{name} {version} ({source})" if source else name


class Snapshot:
    def __init__(self, links, size=3):
        self.links = set(links)
        graph = {p: [b for a, b in self.links if a == p] for p in range(size)}
        self.lock = Lockfile({"version": 4, "package": [
            dict(IDS[p], dependencies=list(map(reference, children))) for p, children in graph.items()
        ]})
        reach = {}
        for p in graph:
            seen, pending = set(), graph[p].copy()
            while pending:
                q = pending.pop()
                if q not in seen:
                    seen.add(q)
                    pending.extend(graph[q])
            reach[p] = seen
        self.nodes = {p for p in graph if p in reach[p]}
        self.edges = {(p, q) for p, q in self.links if p in reach[q]}
        self.groups = {frozenset(q for q in reach[p] if p in reach[q]) for p in self.nodes}
        self.summary = dict(groups=len(self.groups), packages=len(self.nodes), edges=len(self.edges))


def regions(a, b):
    # Components of the undirected union of cyclic links identify related groups.
    unseen = a.nodes | b.nodes
    while unseen:
        region = {unseen.pop()}
        while True:
            more = {p for edge in a.edges | b.edges if region.intersection(edge) for p in edge}
            if more <= region:
                break
            region.update(more)
        unseen -= region
        yield frozenset(region)


def classify(left, right, changed):
    if not changed:
        return "unchanged"
    if not left or not right:
        return "formed" if right else "dissolved"
    if len(left) > 1:
        return "regrouped" if len(right) > 1 else "merged"
    if len(right) > 1:
        return "split"
    a, b = next(iter(left)), next(iter(right))
    if a == b:
        return "rewired"
    if a < b or a > b:
        return "expanded" if a < b else "contracted"
    return "exchanged"


class CycleDiffOracleTests(unittest.TestCase):
    def groups(self, rows, snapshot):
        groups = []
        for row in rows:
            members = list(map(IDS.index, row["members"]))
            self.assertEqual(members, sorted(set(members)))
            path = list(map(IDS.index, row["witness"]))
            self.assertGreaterEqual(len(path), 2)
            self.assertEqual(path[0], path[-1])
            self.assertTrue(set(path) <= set(members))
            self.assertTrue(set(pairwise(path)) <= snapshot.links)
            groups.append(frozenset(members))
        self.assertEqual(len(groups), len(set(groups)))
        return set(groups)

    def check_pair(self, a, b):
        report = diff(a.lock, b.lock, None, None, cycles=True, limit=None)["cycles"]
        self.assertEqual(report["before"], a.summary)
        self.assertEqual(report["after"], b.summary)
        self.assertIs(report["changed"], a.edges != b.edges)
        for key, left, right in (("packages", a.nodes, b.nodes), ("edges", a.edges, b.edges)):
            expected = dict(gained=len(right - left), lost=len(left - right), retained=len(left & right))
            if key == "edges":
                expected.update(added=len(right - a.links), removed=len(left - b.links),
                                became_cyclic=len((right - left) & a.links),
                                ceased_cyclic=len((left - right) & b.links))
            for metric, value in expected.items():
                self.assertEqual(report[key][metric], value)

        states, expected = Counter(), {}
        for region in regions(a, b):
            left = {g for g in a.groups if g <= region}
            right = {g for g in b.groups if g <= region}
            gained = {e for e in b.edges - a.edges if e[0] in region}
            lost = {e for e in a.edges - b.edges if e[0] in region}
            state = classify(left, right, gained or lost)
            states[state] += 1
            if state != "unchanged":
                expected[region] = state, left, right, gained, lost
        self.assertEqual(report["states"], {name: states[name] for name in STATES})
        changes = report["changes"]
        self.assertEqual((changes["total"], changes["omitted"]), (len(expected), 0))
        for row in changes["rows"]:
            left, right = self.groups(row["before"], a), self.groups(row["after"], b)
            region = frozenset().union(*left, *right)
            state, old, new, gained, lost = expected.pop(region)
            self.assertEqual((row["state"], left, right), (state, old, new))
            for key, links in (("edges_gained", gained), ("edges_lost", lost)):
                actual = [(IDS.index(e["from"]), IDS.index(e["to"]), e["existing"]) for e in row[key]]
                self.assertCountEqual(actual, [(p, q, (p, q) in a.links & b.links) for p, q in links])
        self.assertFalse(expected)

    def test_every_three_node_graph_and_single_link_toggle(self):
        links = list(product(range(3), repeat=2))
        cases = [Snapshot(e for i, e in enumerate(links) if mask & (1 << i))
                 for mask in range(1 << len(links))]
        for mask, before in enumerate(cases):
            for i in range(len(links)):
                with self.subTest(mask=mask, link=links[i]):
                    self.check_pair(before, cases[mask ^ (1 << i)])

    def test_multiple_changes_and_overlapping_groups(self):
        ab, cd = {(0, 1), (1, 0)}, {(2, 3), (3, 2)}
        split = ab | cd
        for old, new in (
            (split, split | {(1, 2), (3, 0)}),
            (split | {(4, 4)}, {(0, 2), (2, 0), (1, 3), (3, 1), (5, 5)}),
            (ab | {(5, 5)}, {(1, 2), (2, 1), (5, 5)}),
        ):
            a, b = Snapshot(old, 6), Snapshot(new, 6)
            self.check_pair(a, b)
            self.check_pair(b, a)
