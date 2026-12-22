"""Check mandatory route components by intersecting every simple path."""

import random
import unittest
from itertools import pairwise, permutations

from lockpaths.routes import mandatory_on_path


def simple_paths(edges, start, target):
    # Removing a cycle cannot introduce a vertex or edge, so simple paths suffice.
    pending = [(start,)]
    while pending:
        path = pending.pop()
        if path[-1] == target:
            yield path
            continue
        for child in edges[path[-1]]:
            if child not in path:
                pending.append((*path, child))


def seeded_graph(seed):
    rng = random.Random(seed)
    vertices = [("crate", i) for i in range(5 + seed % 4)]
    rng.shuffle(vertices)
    # Plant one long route. Random shortcuts, self-loops and back edges are allowed.
    chain = dict(pairwise(vertices))
    density = rng.uniform(0.05, 0.4)
    graph = {
        v: tuple(w for w in vertices if rng.random() < density or w == chain.get(v))
        for v in vertices
    }
    return graph, vertices[0], vertices[-1]


class MandatoryOracleTests(unittest.TestCase):
    def check_routes(self, edges, start, target):
        routes = list(simple_paths(edges, start, target))
        if not routes:
            return 0
        common_nodes = set(routes[0][1:-1])
        common_edges = set(pairwise(routes[0]))
        for path in routes[1:]:
            common_nodes.intersection_update(path)
            common_edges.intersection_update(pairwise(path))

        # Test every valid witness, including non-shortest routes and all ties.
        for path in routes:
            expected = (
                [v for v in path[1:-1] if v in common_nodes],
                [arc for arc in pairwise(path) if arc in common_edges],
            )
            self.assertEqual(mandatory_on_path(edges, list(path)), expected, (edges, path))
        return len(routes)

    def test_all_four_vertex_digraphs_without_self_loops(self):
        vertices = range(4)
        arcs = list(permutations(vertices, 2))
        reachable = witnesses = 0
        for mask in range(1 << len(arcs)):
            children = {v: [] for v in vertices}
            for bit, (u, v) in enumerate(arcs):
                if mask & (1 << bit):
                    children[u].append(v)
            edges = {v: tuple(neighbors) for v, neighbors in children.items()}
            count = self.check_routes(edges, 0, 3)
            reachable += bool(count)
            witnesses += count
        self.assertEqual((reachable, witnesses), (3072, 5120))

    def test_seeded_larger_graphs(self):
        for seed in range(64):
            with self.subTest(seed=seed):
                self.assertGreater(self.check_routes(*seeded_graph(seed)), 0)

    def test_same_endpoint_on_cycle(self):
        self.assertEqual(self.check_routes({"a": ("a", "b"), "b": ("a",)}, "a", "a"), 1)
