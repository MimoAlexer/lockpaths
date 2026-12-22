"""Check anchor diagrams by independent forward/reverse walks and simple cycles."""

from collections import Counter
from itertools import pairwise, product
import unittest

from lockpaths.model import Lockfile, Package


IDS = (
    Package("anchor", "1.0.0"),
    Package("bridge", "1.0.0", "registry+https://a.invalid/"),
    Package("bridge", "1.0.0", "registry+https://b.invalid/"),
    *(Package(name, "1.0.0") for name in ("detour", "hub", "bend", "end", "side", "dead", "app")),
)
RECORDS = [p.record() for p in IDS]
# Vertex 7 is in the SCC but any return via 7 would have to repeat 4.
GRAPH = [(0, 1, 2, 3, 8), (4,), (4,), (5,), (6, 7), (4,), (0,), (4,), (8,), (0,)]


def lockfile(graph):
    def reference(p):
        return f"{p.name} {p.version} ({p.source})" if p.source else p.name

    return Lockfile({"version": 4, "package": [
        dict(RECORDS[i], dependencies=[reference(IDS[q]) for q in children])
        for i, children in enumerate(graph)
    ]})


def component(anchor, edges):
    def walk(links):
        seen = {anchor}
        while True:
            more = {q for p, q in links if p in seen}
            if more <= seen:
                return seen
            seen.update(more)

    return walk(edges) & walk({(q, p) for p, q in edges})


def enumerate_cycles(anchor, edges):
    pending = [(anchor,)]
    while pending:
        path = pending.pop()
        for p, q in edges:
            if p != path[-1]:
                continue
            if q == anchor:
                yield (*path, q)
            elif q not in path:
                pending.append((*path, q))


class CycleDiagramOracleTests(unittest.TestCase):
    def check_graph(self, graph, anchor=0, root=None, avoid=(), cuts=()):
        from lockpaths.cycle_diagram import cycle_diagram

        lock = lockfile(graph)
        links = {(p, q) for p, children in enumerate(graph) for q in children}
        visible = component(anchor, links)
        shown = {(p, q) for p, q in links if p in visible and q in visible}
        options = [q for q in graph[anchor] if q not in avoid and (anchor, q) not in cuts]
        for via in [None, *options]:
            with self.subTest(anchor=anchor, via=via, avoid=avoid, cuts=cuts):
                data = cycle_diagram(
                    lock, IDS[anchor], root=IDS[root] if root is not None else None,
                    via=IDS[via] if via is not None else None, avoid=[IDS[p] for p in avoid],
                    avoid_edges=[(IDS[p], IDS[q]) for p, q in cuts],
                )
                blocked = {}
                for p, q in shown:
                    if (p, q) in cuts:
                        blocked[p, q] = "cut"
                    elif p in avoid or q in avoid:
                        blocked[p, q] = "excluded"
                    elif p == anchor and via is not None and q != via:
                        blocked[p, q] = "other_branch"
                live = shown - blocked.keys()
                active = component(anchor, live)
                routes = list(enumerate_cycles(anchor, live))
                distance = min((len(path) - 1 for path in routes), default=None)
                shortest = [path for path in routes if len(path) - 1 == distance]
                nodes = Counter(v for path in shortest for v in set(path))
                edges = Counter(e for path in shortest for e in pairwise(path))
                required = set.intersection(*(set(p[1:-1]) for p in routes)) if routes else set()
                unavoidable = set.intersection(*(set(pairwise(p)) for p in routes)) if routes else set()
                self.assertEqual(data["distance"], distance)
                self.assertEqual(data["shortest_count"], str(len(shortest)))

                ids = {}
                for row in data["nodes"]:
                    p = RECORDS.index({k: row[k] for k in RECORDS[0]})
                    self.assertNotIn(row["id"], ids)
                    ids[row["id"]] = p
                    self.assertIs(row["anchor"], p == anchor)
                    state = "excluded" if p in avoid else ("active" if p in active else "disconnected")
                    self.check_flags(row, state, nodes[p], p in required)
                self.assertCountEqual(ids.values(), visible)

                observed = []
                for row in data["edges"]:
                    link = ids[row["from"]], ids[row["to"]]
                    observed.append(link)
                    state = blocked.get(link, "active" if set(link) <= active else "disconnected")
                    self.check_flags(row, state, edges[link], link in unavoidable)
                self.assertCountEqual(observed, shown)

    def check_flags(self, row, state, count, mandatory):
        self.assertEqual(row["state"], state)
        self.assertIs(row["mandatory"], mandatory)
        self.assertIs(row["shortest"], bool(count))
        self.assertEqual(row["shortest_count"], str(count))

    def test_exhaustive_three_node_graphs_and_all_first_hops(self):
        links = list(product(range(3), repeat=2))
        for mask in range(1 << len(links)):
            graph = [[], [], []]
            for bit, (p, q) in enumerate(links):
                if mask & (1 << bit):
                    graph[p].append(q)
            with self.subTest(mask=mask):
                self.check_graph(graph)

    def test_tied_branches_detour_walk_only_vertices_and_cuts(self):
        self.check_graph(GRAPH, root=9)
        self.check_graph(GRAPH, root=9, cuts=((0, 0),))
        self.check_graph(GRAPH, root=9, cuts=((0, 0), (4, 6)))
        self.check_graph(GRAPH, root=9, avoid=(1, 5), cuts=((0, 0), (2, 4)))
        self.check_graph(GRAPH, root=9, avoid=(6,))
        self.check_graph(GRAPH, root=9, anchor=4)
