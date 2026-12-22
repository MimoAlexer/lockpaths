"""Compute route histories from exhaustive forward walks of tiny synthetic builds."""

from itertools import pairwise
import unittest

from lockpaths.history import history
from lockpaths.model import Lockfile


def record(label):
    if label in ("east", "west"):
        return {"name": "codec", "version": "1.0.0", "source": f"registry+https://{label}.invalid/"}
    return {"name": label, "version": "1.0.0", "source": None}


def lockfile(graph):
    def reference(label):
        p = record(label)
        return f"{p['name']} {p['version']} ({p['source']})" if p["source"] else p["name"]

    return Lockfile({"version": 4, "package": [
        dict(record(node), dependencies=list(map(reference, children)))
        for node, children in graph.items()
    ]})


def shortest(graph, root, target):
    pending, complete = [(root,)], []
    while pending:
        path = pending.pop()
        if path[-1] == target:
            complete.append(path)
        else:
            pending.extend(path + (p,) for p in graph[path[-1]] if p not in path)
    length = min(map(len, complete), default=0)
    return {path[1:-1]: list(map(record, path)) for path in complete if len(path) == length}


class RouteHistoryOracleTests(unittest.TestCase):
    def check_change(self, row, before, after):
        lost = before.keys() - after.keys()
        gained = after.keys() - before.keys()
        self.assertEqual(row["lost"], str(len(lost)))
        self.assertEqual(row["retained"], str(len(before.keys() & after.keys())))
        self.assertEqual(row["gained"], str(len(gained)))
        self.assertIs(row["changed"], bool(lost or gained))
        for kind, keys, source in (("lost", lost, before), ("gained", gained, after)):
            witness = row["witnesses"][kind]
            if keys:
                self.assertIn(witness, [source[key] for key in keys])
            else:
                self.assertIsNone(witness)

    def check_history(self, builds):
        roots = {i: r for i, (r, _, _) in enumerate(builds, 1) if r != "app"}
        targets = {i: t for i, (_, t, _) in enumerate(builds, 1) if t != "sink"}
        reports = history((lockfile(g) for _, _, g in builds), root="app", root_at=roots,
                          routes="sink", target_at=targets)["route_history"]
        timeline = []
        for i, (row, (root, target, graph)) in enumerate(zip(reports["snapshots"], builds, strict=True), 1):
            paths = shortest(graph, root, target)
            timeline.append(paths)
            status = "present" if paths else ("outside_scope" if target in graph else "absent")
            self.assertEqual(row["index"], i)
            self.assertEqual(row["status"], status)
            self.assertEqual(row["target"], record(target) if target in graph else None)
            self.assertEqual(row["count"], str(len(paths)))
            self.assertEqual(row["distance"], len(next(iter(paths))) + 1 if paths else None)

        for row, (before, after) in zip(reports["transitions"], pairwise(timeline), strict=True):
            self.check_change(row, before, after)
        self.check_change(reports["net"], timeline[0], timeline[-1])
        common = set.intersection(*(set(paths) for paths in timeline))
        restored = (timeline[0].keys() & timeline[-1].keys()) - common
        changed = any(a.keys() != b.keys() for a, b in pairwise(timeline))
        self.assertEqual(reports["continuous"], str(len(common)))
        self.assertEqual(reports["restored"], str(len(restored)))
        self.assertIs(reports["changed"], changed)
        self.assertIs(reports["returned_to_baseline"], changed and timeline[0].keys() == timeline[-1].keys())

    def test_tied_routes_independent_interruptions_and_rollback(self):
        def build(root, target, left, right):
            return root, target, {
                root: ["left", "right"], "left": ["stable", left], "right": ["stable", right],
                "stable": [target, "left"], "east": [target], "west": [target], target: [root],
            }

        old = build("app", "sink", "east", "east")
        self.check_history([old, build("client", "alternate", "west", "east"),
                            build("app", "sink", "east", "west"), old])

    def test_swapped_endpoints_alone_preserve_paths(self):
        old = ("app", "sink", {"app": ["a", "b"], "a": ["sink"], "b": ["sink"], "sink": []})
        swap = ("sink", "app", {"sink": ["b", "a"], "a": ["app"], "b": ["app"], "app": []})
        self.check_history([old, swap, old])

    def test_opposite_target_in_the_middle_and_changed_distance(self):
        self.check_history([
            ("app", "sink", {"app": ["alternate", "a"], "alternate": ["sink"], "a": ["sink"], "sink": []}),
            ("app", "alternate", {"app": ["sink", "a"], "sink": ["alternate"], "a": ["alternate"], "alternate": []}),
            ("app", "sink", {"app": ["sink", "a"], "a": ["sink"], "sink": []}),
        ])

    def test_missing_then_outside_scope_then_restored(self):
        old = ("app", "sink", {"app": ["sink"], "sink": []})
        gap = {"app": ["a"], "a": ["app"]}
        self.check_history([old, ("app", "sink", gap), ("app", "sink", {**gap, "sink": ["app"]}), old])
