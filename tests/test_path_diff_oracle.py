"""Compare exact shortest-route pages against sets of exhaustive simple paths."""

import random
import unittest

from lockpaths.comparison import Comparison
from lockpaths.model import Lockfile, Package


# Integer labels are in canonical package order, including origins and numeric versions.
IDS = (
    Package("app", "1.0.0"), Package("app", "2.0.0"),
    Package("branch", "2.0.0", "registry+https://a.invalid/"),
    Package("branch", "2.0.0", "registry+https://b.invalid/"),
    Package("branch", "10.0.0"), Package("branch", "11.0.0"),
    *(Package(name, "1.0.0") for name in ("c", "d", "e", "f", "target")),
)


def lockfile(graph):
    def reference(p):
        text = f"{p.name} {p.version}"
        return f"{text} ({p.source})" if p.source else text

    return Lockfile({"version": 4, "package": [
        dict(IDS[p].record(), dependencies=[reference(IDS[q]) for q in reversed(children)])
        for p, children in graph.items()
    ]})


def routes(graph, root):
    found = {}
    todo = [(root,)]
    while todo:
        path = todo.pop()
        for child in graph[path[-1]]:
            if child not in path:
                todo.append((*path, child))
                found.setdefault(child, []).append((*path[1:], child))
    shortest = {}
    for target, paths in found.items():
        distance = min(map(len, paths))
        shortest[target] = {path for path in paths if len(path) == distance}
    return shortest


def layered(root, branches, middle):
    # Return edges and a target self-loop must never inflate the page counts.
    return {root: branches, **{p: middle for p in branches},
            **{p: [10, root] for p in middle}, 10: [10, branches[0]]}


class PathDiffOracleTests(unittest.TestCase):
    def check_pair(self, old, new, first, last, pages):
        from lockpaths.path_diff import path_diff

        delta = Comparison(lockfile(old), lockfile(new), IDS[first], IDS[last])
        before, after = routes(old, first), routes(new, last)
        for target in sorted(before.keys() | after.keys()):
            left, right = before.get(target, set()), after.get(target, set())
            groups = {"lost": left - right, "retained": left & right, "gained": right - left}
            counts = {kind: str(len(paths)) for kind, paths in groups.items()}
            for kind, paths in groups.items():
                root = last if kind == "gained" else first
                ordered = sorted(paths)
                for offset, limit in pages:
                    with self.subTest(target=target, kind=kind, offset=offset, limit=limit):
                        page = path_diff(delta, IDS[target], kind=kind, offset=offset, limit=limit)
                        self.assertEqual({k: page[k] for k in counts}, counts)
                        self.assertIs(page["changed"], left != right)
                        end = offset + limit
                        self.assertEqual(page["offset"], str(offset))
                        self.assertEqual(page["next_offset"], str(end) if end < len(paths) else None)
                        self.assertEqual(page["paths"], [
                            [IDS[p].record() for p in (root, *route)]
                            for route in ordered[offset:end]
                        ])

    def test_interleaved_pages_and_root_upgrade(self):
        old = layered(0, [2, 3, 4], [6, 7, 8])
        new = layered(1, [3, 4, 5], [7, 8, 9])
        # The target has five losses, four retentions and five gains.
        self.check_pair(old, new, 0, 1, [(0, 2), (1, 1), (2, 2), (4, 2), (5, 1), (50, 3)])

    def test_selected_root_as_dependency_in_other_snapshot(self):
        graph = {0: [1, 2], 1: [0, 2], 2: [3], 3: [0, 1]}
        self.check_pair(graph, graph, 0, 1, [(0, 1), (1, 2)])

    def test_seeded_tiny_graphs(self):
        rng = random.Random(34915)

        def generate():
            return {p: [q for q in range(7) if rng.random() < .34] for p in range(7)}

        for index in range(32):
            with self.subTest(pair=index):
                self.check_pair(generate(), generate(), 0, index % 2, [(0, 1), (1, 2)])
