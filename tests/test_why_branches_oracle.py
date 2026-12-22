"""Compare branch summaries and selected routes with all simple paths."""

import random
import unittest
from itertools import pairwise

from lockpaths.model import Lockfile, Package
from lockpaths.reports import why

ROOT = ("app", "1.0.0", None)
INDEX = "registry+https://example.invalid/index"
LEFT = ("codec", "1.0.0", INDEX)
RIGHT = ("codec", "1.0.0", "registry+https://mirror.invalid/index")
SLOW, FAST, X, Y, HOP, BACK, SINK = (
    (n, "1.0.0", INDEX) for n in ("a-slow", "z-fast", "x", "y", "hop", "back", "sink")
)
GRAPH = {
    ROOT: [ROOT, BACK, RIGHT, SLOW, LEFT, FAST],
    BACK: [ROOT], FAST: [SINK, X], SLOW: [HOP], HOP: [X, Y],
    LEFT: [Y, X, SLOW], RIGHT: [X, Y], X: [RIGHT, SINK], Y: [ROOT, SINK], SINK: [ROOT],
}


def record(p):
    return {"name": p[0], "version": p[1], "source": p[2]}


def lockfile(graph):
    def reference(p):
        return f"{p[0]} {p[1]} ({p[2]})" if p[2] else p[0]

    return Lockfile({"version": 4, "package": [
        dict(record(p), dependencies=list(map(reference, children)))
        for p, children in graph.items()
    ]})


def routes(graph, avoid, cuts):
    pending = [(ROOT,)]
    found = []
    while pending:
        path = pending.pop()
        if path[-1] == SINK:
            found.append(path)
            continue
        for q in graph[path[-1]]:
            if q not in path and q not in avoid and (path[-1], q) not in cuts:
                pending.append((*path, q))
    return sorted(found, key=lambda p: (len(p), p))


def mandatory(paths):
    if not paths:
        return None
    nodes = set.intersection(*(set(p[1:-1]) for p in paths))
    edges = set.intersection(*(set(pairwise(p)) for p in paths))
    return {
        "packages": [record(p) for p in paths[0] if p in nodes],
        "edges": [{"from": record(p), "to": record(q)}
                  for p, q in pairwise(paths[0]) if (p, q) in edges],
    }


class WhyBranchesOracleTests(unittest.TestCase):
    def check_graph(self, graph, avoid=(), cuts=()):
        lock = lockfile(graph)
        active = [p for p in graph[ROOT] if p != ROOT and p not in avoid and (ROOT, p) not in cuts]
        paths = routes(graph, avoid, cuts)
        grouped = {p: [path for path in paths if path[1] == p] for p in active}
        # A branch's shortest path may be longer than every global shortest path.
        rows = []
        for branch in sorted((p for p in active if grouped[p]), key=lambda p: (len(grouped[p][0]), p)):
            size = len(grouped[branch][0])
            rows.append({
                "branch": record(branch), "distance": size - 1,
                "shortest_count": str(sum(len(p) == size for p in grouped[branch])),
                "extra_hops": size - len(paths[0]),
            })
        for via in [None, *active]:
            with self.subTest(via=via, avoid=avoid, cuts=cuts):
                data = why(
                    lock, Package(*ROOT), Package(*SINK), 50, branches=True, count=True,
                    mandatory=True, via=Package(*via) if via else None,
                    avoid=[Package(*p) for p in avoid],
                    avoid_edges=[(Package(*p), Package(*q)) for p, q in cuts],
                )
                summary = data["branches"]
                self.assertEqual((summary["total"], summary["reaching"]), (len(active), len(rows)))
                self.assertEqual(summary["rows"], rows)
                selected = grouped[via] if via else paths
                distance = len(selected[0]) - 1 if selected else None
                best = [list(map(record, p)) for p in selected if len(p) - 1 == distance]
                self.assertEqual(data["distance"], distance)
                self.assertEqual(data["shortest_count"], str(len(best)))
                self.assertEqual(data["paths"], best)
                self.assertEqual(data["mandatory"], mandatory(selected))

    def test_tied_twins_longer_branches_and_root_cycles(self):
        self.check_graph(GRAPH)
        self.check_graph(GRAPH, avoid=[FAST])
        self.check_graph(GRAPH, avoid=[X, LEFT], cuts=[(ROOT, FAST)])
        self.check_graph(GRAPH, cuts=[(X, SINK), (Y, SINK), (FAST, SINK)])
        self.check_graph({**GRAPH, ROOT: [*GRAPH[ROOT], SINK]})

    def test_seeded_small_graphs(self):
        nodes = [ROOT, LEFT, RIGHT, X, Y, BACK, SINK]
        for seed in range(16):
            rng = random.Random(seed)
            graph = {p: [q for q in nodes if rng.random() < 0.3] for p in nodes}
            with self.subTest(seed=seed):
                self.check_graph(graph)
