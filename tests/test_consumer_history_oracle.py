"""Check reverse route history by enumerating simple forward paths in each build."""

from itertools import pairwise
import unittest

from lockpaths.history import history
from lockpaths.model import Lockfile


def record(name):
    source = "registry+https://example.invalid/" if name in ("remote", "solo") else None
    return {"name": name, "version": "1.0.0", "source": source}


def lockfile(graph):
    return Lockfile({"version": 4, "package": [
        dict(record(p), dependencies=list(children)) for p, children in graph.items()
    ]})


def walks(graph, origin):
    pending = [(origin,)]
    while pending:
        path = pending.pop()
        yield path
        pending.extend((*path, p) for p in graph[path[-1]] if p not in path)


def shortest(root, target, graph, mode):
    scope = set(graph) if root is None else {p[-1] for p in walks(graph, root)}
    candidates = scope - {target}
    if mode == "entries":
        candidates -= {q for p in scope for q in graph[p]}
    elif mode == "local":
        candidates = {p for p in candidates if record(p)["source"] is None}
    routes = set()
    for origin in candidates:
        paths = [path for path in walks(graph, origin) if path[-1] == target]
        length = min(map(len, paths), default=0)
        # Unique names identify exact IDs. The empty first slot is reserved for the root.
        for path in paths:
            if len(path) == length:
                routes.add(("" if origin == root else origin, *path[1:-1]))
    return routes


def slot_row(slot, timeline, builds):
    sets = [{r for r in routes if r[0] == slot} for routes in timeline]
    seen = [i for i, routes in enumerate(sets) if routes]
    first, last = seen[0], seen[-1]
    common = set.intersection(*sets)
    return {
        "selected_root": slot == "", "first": first + 1, "last": last + 1, "present": len(seen),
        "first_consumer": record(slot or builds[first][0]),
        "last_consumer": record(slot or builds[last][0]),
        "changed_steps": sum(a != b for a, b in pairwise(sets)),
        "lost": str(sum(len(a - b) for a, b in pairwise(sets))),
        "gained": str(sum(len(b - a) for a, b in pairwise(sets))),
        "continuous": str(len(common)), "restored": str(len((sets[0] & sets[-1]) - common)),
    }


class ConsumerHistoryOracleTests(unittest.TestCase):
    def check_change(self, row, a, b):
        self.assertEqual(row["lost"], str(len(a - b)))
        self.assertEqual(row["retained"], str(len(a & b)))
        self.assertEqual(row["gained"], str(len(b - a)))
        self.assertIs(row["changed"], a != b)

    def check_builds(self, builds):
        root = builds[0][0]
        roots = {i: r for i, (r, _, _) in enumerate(builds, 1) if r != root}
        targets = {i: t for i, (_, t, _) in enumerate(builds, 1) if t != "sink"}
        for mode in ("all", "local", "entries"):
            with self.subTest(mode=mode):
                timeline = [shortest(*build, mode) for build in builds]
                graphs = (lockfile(g) for _, _, g in builds)
                result = history(graphs, root=root, root_at=roots, target_at=targets,
                                 routes="sink", consumers=mode)["route_history"]
                slots = [{route[0] for route in paths} for paths in timeline]
                for snapshot, paths, origins in zip(result["snapshots"], timeline, slots, strict=True):
                    self.assertEqual(snapshot["consumer_count"], len(origins))
                    self.assertEqual(snapshot["count"], str(len(paths)))
                for row, (a, b) in zip(result["transitions"], pairwise(timeline), strict=True):
                    self.check_change(row, a, b)
                self.check_change(result["net"], timeline[0], timeline[-1])
                common = set.intersection(*timeline)
                restored = (timeline[0] & timeline[-1]) - common
                self.assertEqual(result["continuous"], str(len(common)))
                self.assertEqual(result["restored"], str(len(restored)))
                self.assertIs(result["changed"], any(a != b for a, b in pairwise(timeline)))

                rows = [slot_row(k, timeline, builds) for k in sorted(set.union(*slots))]
                section = result["consumers"]
                self.assertEqual(section["origins"], mode)
                self.assertEqual(section["total"], len(rows))
                self.assertEqual(section["changed"], sum(r["changed_steps"] > 0 for r in rows))
                self.assertEqual(section["always_reaching"], len(set.intersection(*slots)))
                self.assertEqual(section["continuous"], len({r[0] for r in common}))
                self.assertEqual(section["restored"], len({r[0] for r in restored}))
                self.assertEqual(section["rows"], rows)

    def test_new_predecessor_changes_entry_eligibility(self):
        old = {"entry": ["worker"], "worker": ["remote", "a"], "a": ["sink", "worker"],
               "remote": ["sink"], "solo": ["sink"], "sink": ["sink"], "unused": []}
        new = {**old, "extra": ["entry"], "worker": ["a", "b"], "b": ["sink"]}
        self.check_builds([(None, "sink", graph) for graph in (old, new, old)])

    def test_renamed_root_and_terminal_also_appear_as_intermediates(self):
        def build(root, other, target, alternate, cycle):
            graph = {root: [other, "hub"], other: [target], "hub": [alternate, "remote"],
                     alternate: [target], "remote": [target], target: [], "outside": [root]}
            if cycle:
                graph["remote"].append(root)
            return root, target, graph

        before = build("app", "client", "sink", "alternate", False)
        after = build("client", "app", "alternate", "sink", False)
        self.check_builds([before, build("client", "app", "alternate", "sink", True), after])

    def test_tied_routes_disappear_then_return(self):
        old = {"app": ["remote", "a"], "a": ["sink"], "remote": ["sink"], "sink": []}
        missing = {"app": ["a"], "a": ["app"]}
        self.check_builds([("app", "sink", graph) for graph in (old, missing, old)])
