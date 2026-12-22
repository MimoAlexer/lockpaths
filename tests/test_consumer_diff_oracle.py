"""Page reverse-route changes by enumerating simple paths forward from each start."""

import random
import unittest

from lockpaths.comparison import Comparison
from lockpaths.model import Lockfile, Package


def package(name):
    source = "registry+https://fixture.invalid/index" if name in ("a", "c") else None
    return Package(name, "1.0.0", source) if name else None


def lockfile(graph):
    return Lockfile({"version": 4, "package": [
        dict(package(p).record(), dependencies=list(children)) for p, children in graph.items()
    ]})


def paths(graph, start):
    pending = [(start,)]
    while pending:
        route = pending.pop()
        yield route
        pending.extend((*route, q) for q in graph[route[-1]] if q not in route)


def shortest(graph, root, mode):
    scope = set(graph) if root is None else {route[-1] for route in paths(graph, root)}
    starts = scope - {"t"}
    if mode == "entries":
        starts -= {child for parent in scope for child in graph[parent]}
    if mode == "local":
        starts = {p for p in starts if package(p).source is None}

    # Names are unique here. The empty string sorts before every concrete ID
    # and replaces only the initial position of a selected root's own routes.
    result = {}
    for p in starts:
        options = [r for r in paths(graph, p) if r[-1] == "t"]
        length = min(map(len, options), default=0)
        for route in options:
            if len(route) == length:
                key = ("", *route[1:]) if p == root else route
                result[key] = route
    return result


def groups(old, new, first, last, mode):
    left, right = shortest(old, first, mode), shortest(new, last, mode)
    return {
        "lost": [left[k] for k in sorted(left.keys() - right.keys())],
        "retained": [left[k] for k in sorted(left.keys() & right.keys())],
        "gained": [right[k] for k in sorted(right.keys() - left.keys())],
    }


class ConsumerDiffOracleTests(unittest.TestCase):
    def compare(self, old, new, first, last):
        from lockpaths.consumer_diff import consumer_diff

        delta = Comparison(lockfile(old), lockfile(new), package(first), package(last))
        for mode in ("all", "entries", "local"):
            expected = groups(old, new, first, last, mode)
            counts = {kind: str(len(routes)) for kind, routes in expected.items()}
            for kind, routes in expected.items():
                for offset, limit in ((0, 100), (0, 2), (1, 2), (len(routes) + 1, 3)):
                    with self.subTest(mode=mode, kind=kind, offset=offset, limit=limit):
                        page = consumer_diff(delta, package("t"), mode=mode, kind=kind,
                                             offset=offset, limit=limit)
                        self.assertEqual({k: page[k] for k in counts}, counts)
                        self.assertIs(page["changed"], bool(expected["lost"] or expected["gained"]))
                        self.assertEqual(page["offset"], str(offset))
                        end = offset + limit
                        self.assertEqual(page["next_offset"], str(end) if end < len(routes) else None)
                        self.assertEqual(page["paths"], [
                            [package(p).record() for p in route] for route in routes[offset:end]
                        ])

    def test_selected_roots_become_ordinary_consumers_and_intermediates(self):
        shared = {"a": ["u"], "u": ["t"], "t": []}
        old = {**shared, "r1": ["r2", "p"], "r2": ["t"], "p": ["b", "a"], "b": ["u"]}
        new = {**shared, "r2": ["r1", "p"], "r1": ["t"], "p": ["c", "a"], "c": ["u"]}
        totals = groups(old, new, "r1", "r2", "all")
        self.assertEqual({k: len(v) for k, v in totals.items()}, {"lost": 4, "retained": 3, "gained": 4})
        self.compare(old, new, "r1", "r2")

    def test_tied_retained_routes_and_outside_predecessor(self):
        def build(root):
            return {"x": [root], root: ["p"], "p": ["b", "a"], "a": ["p", "t"],
                    "b": ["t"], "t": ["t", "p"]}

        old, new = build("r1"), build("r2")
        self.compare(old, new, "r1", "r2")
        self.compare(old, new, None, None)

    def test_seeded_cyclic_pairs(self):
        rng = random.Random(32710)

        def build(root):
            nodes = ("a", "b", "c", "p", "u", "t", root)
            edges = {p: [q for q in nodes if rng.random() < .22] for p in nodes}
            for p, q in ((root, "p"), ("p", "u"), ("u", "t"), ("u", "p")):
                if q not in edges[p]:
                    edges[p].append(q)
            return edges

        for i in range(12):
            with self.subTest(pair=i):
                roots = ("r1", "r2") if i % 2 else (None, None)
                self.compare(build("r1"), build("r2"), *roots)
