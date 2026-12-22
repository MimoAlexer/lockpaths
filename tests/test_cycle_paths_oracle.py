"""Exhaustive simple-cycle enumeration independent of the anchor path search."""

from itertools import pairwise, product
import unittest

from lockpaths.model import Lockfile, Package


# Labels are in canonical order, including source twins and numeric versions.
IDS = (
    Package("anchor", "1.0.0"),
    Package("bridge", "2.0.0", "registry+https://a.invalid/"),
    Package("bridge", "2.0.0", "registry+https://b.invalid/"),
    Package("bridge", "10.0.0"),
    *(Package(name, "1.0.0") for name in ("gate", "helper", "join", "root", "sink")),
)
GRAPH = {
    0: (8, 3, 2, 1, 0), 1: (5, 4, 0), 2: (5, 4, 0), 3: (5, 2),
    4: (6, 2), 5: (6, 4, 1), 6: (4, 0), 7: (0,), 8: (),
}


def lockfile(graph):
    def reference(p):
        return f"{p.name} {p.version}" + (f" ({p.source})" if p.source else "")

    return Lockfile({"version": 4, "package": [
        dict(IDS[p].record(), dependencies=[reference(IDS[q]) for q in children])
        for p, children in graph.items()
    ]})


def cycles(graph, anchor, avoid, cuts):
    todo, found = [(anchor,)], []
    while todo:
        path = todo.pop()
        for q in graph[path[-1]]:
            if q in avoid or (path[-1], q) in cuts:
                continue
            if q == anchor:
                found.append((*path, q))
            elif q not in path:
                todo.append((*path, q))
    return sorted(found, key=lambda path: (len(path), path))


def mandatory(paths):
    if not paths:
        return None
    nodes = set.intersection(*(set(path[1:-1]) for path in paths))
    edges = set.intersection(*(set(pairwise(path)) for path in paths))
    return {
        "packages": [IDS[p].record() for p in paths[0][1:-1] if p in nodes],
        "edges": [{"from": IDS[p].record(), "to": IDS[q].record()}
                  for p, q in pairwise(paths[0]) if (p, q) in edges],
    }


def branches(paths):
    rows = []
    for q in dict.fromkeys(path[1] for path in paths):
        sizes = [len(path) for path in paths if path[1] == q]
        rows.append(dict(branch=IDS[q].record(), distance=sizes[0] - 1,
                         shortest_count=str(sizes.count(sizes[0])), extra_hops=sizes[0] - len(paths[0])))
    return rows


class CyclePathsOracleTests(unittest.TestCase):
    def check_graph(self, graph, anchor=0, root=None, avoid=(), cuts=(), detailed=False):
        from lockpaths.cycle_paths import cycle_paths

        lock = lockfile(graph)
        paths = cycles(graph, anchor, avoid, cuts)
        active = [q for q in graph[anchor] if q not in avoid and (anchor, q) not in cuts]
        rows = branches(paths)
        for via in [None, *active] if detailed else [None]:
            selected = [p for p in paths if via is None or p[1] == via]
            distance = len(selected[0]) - 1 if selected else None
            best = [p for p in selected if len(p) - 1 == distance]
            options = dict(root=IDS[root] if root is not None else None,
                           via=IDS[via] if via is not None else None, avoid=[IDS[p] for p in avoid],
                           avoid_edges=[(IDS[p], IDS[q]) for p, q in cuts])
            pages = [(0, 1), (1, 2), (2, 2), (0, 100), (len(best) + 3, 1)] if detailed else [(0, 1)]
            for offset, limit in pages:
                data = cycle_paths(lock, IDS[anchor], **options, limit=limit, offset=offset,
                                   mandatory=True, branches=True)
                self.check_page(data, distance, best, best, offset, limit)
                self.assertEqual(data["offset"], str(offset))
                end = offset + limit
                self.assertEqual(data["next_offset"], str(end) if end < len(best) else None)
                self.assertEqual(data["mandatory"], mandatory(selected))
                summary = data["branches"]
                self.assertEqual((summary["total"], summary["reaching"]), (len(active), len(rows)))
                self.assertEqual(summary["rows"], rows)

            bounds = [(None, 100), (None, 2), (0, 2), (1, 3), (3, 5)] if detailed else [(None, 3)]
            for extra, limit in bounds:
                data = cycle_paths(lock, IDS[anchor], **options, limit=limit, alternatives=True,
                                   max_extra_hops=extra)
                eligible = [p for p in selected if extra is None or len(p) - 1 <= distance + extra]
                self.check_page(data, distance, best, eligible, 0, limit)

    def check_page(self, data, distance, best, eligible, offset, limit):
        self.assertEqual(data["distance"], distance)
        self.assertEqual(data["shortest_count"], str(len(best)))
        self.assertIs(data["truncated"], offset + limit < len(eligible))
        self.assertEqual(data["paths"], [[IDS[p].record() for p in path]
                                         for path in eligible[offset:offset + limit]])

    def test_every_three_node_graph_including_loops(self):
        edges = list(product(range(3), repeat=2))
        for mask in range(1 << len(edges)):
            graph = {p: [] for p in range(3)}
            for i, (p, q) in enumerate(edges):
                if mask & (1 << i):
                    graph[p].append(q)
            with self.subTest(mask=mask):
                self.check_graph(graph)

    def test_tied_pages_detours_mandatory_links_and_exclusions(self):
        for avoid, cuts in (((), ()), ((), ((0, 0),)), ((), ((0, 0), (1, 0), (2, 0))),
                            ((4, 2), ((0, 0), (1, 0))), ((1, 2, 6), ((0, 0),))):
            with self.subTest(avoid=avoid, cuts=cuts):
                self.check_graph(GRAPH, root=7, avoid=avoid, cuts=cuts, detailed=True)
        self.check_graph(GRAPH, root=7, anchor=6, detailed=True)
