"""Independently group exact IDs and edges to verify the review report."""

import unittest
from collections import defaultdict

from lockpaths.model import Lockfile, Package
from lockpaths.reports import diff

INDEX = "registry+https://example.invalid/index"
MIRROR = "registry+https://mirror.invalid/index"
APP = ("app", "1.0.0", None)


def pkg(name, major=1, source=INDEX):
    return name, f"{major}.0.0", source


def build(after):
    left, right = pkg("codec"), pkg("codec", source=MIRROR)
    if after:
        left, right = right, left
    worker = pkg("worker", 2 if after else 1)
    origin = pkg("origin", source=MIRROR if after else INDEX)
    unique = pkg("fresh" if after else "legacy")
    api = pkg("api", 3 if after else 1)
    graph = {
        APP: [pkg("adapter"), pkg("adapter", 2), worker, api, pkg("api", 2), unique],
        pkg("adapter"): [left, pkg("codec", 2)], pkg("adapter", 2): [right],
        worker: [pkg("stable"), origin], origin: [pkg("stable")],
        pkg("outside"): [pkg("detached", 2 if after else 1)],
    }
    if not after:
        graph[APP].append(APP)  # an edge change, but never a direct dependency
    for p in {q for children in graph.values() for q in children}:
        graph.setdefault(p, [])
    return graph


def reference(p):
    return f"{p[0]} {p[1]} ({p[2]})" if p[2] else p[0]


def lockfile(graph):
    return Lockfile({"version": 4, "package": [
        {"name": n, "version": v, "source": s, "dependencies": list(map(reference, deps))}
        for (n, v, s), deps in graph.items()
    ]})


def identity(p):
    return p["name"], p["version"], p["source"]


def groups(graph, root):
    scope = {root} if root else set(graph)
    while new := {q for p in scope for q in graph[p]} - scope:
        scope.update(new)
    result = {k: defaultdict(set) for k in
              ("direct", "packages", "duplicates", "sources", "relationships")}
    for p in scope:
        result["packages"][p[0]].add(p)
        result["duplicates"][p[0]].add(p[1])
        result["sources"][p[:2]].add(p)
        if root and p != root and p in graph[root]:
            result["direct"][p[0]].add(p)
        for q in graph[p]:
            result["relationships"][p[0], q[0]].add((p, q))
    return result


def relationship(a, b):
    if not a or not b:
        return "added" if b else "removed"
    changes = tuple({e[i] for e in a} != {e[i] for e in b} for i in (0, 1))
    return {(False, False): "rewired", (True, True): "both_changed",
            (True, False): "consumer_changed", (False, True): "target_changed"}[changes]


class ReviewOracleTests(unittest.TestCase):
    def check_review(self, old, new, first, last):
        a, b = groups(old, first), groups(new, last)
        data = diff(lockfile(old), lockfile(new), Package(*first) if first else None,
                    Package(*last) if last else None, review=True, limit=None)["review"]
        states = set()
        for key, left in a.items():
            right = b[key]
            section = data[key]
            if key == "direct" and first is None:
                self.assertIsNone(section)
                continue
            changed = {k for k in left.keys() | right.keys() if left[k] != right[k]}
            if key == "duplicates":
                changed = {k for k in changed if max(len(left[k]), len(right[k])) > 1}
            if key == "sources":
                changed = {k for k in changed if left[k] and right[k]}
            self.assertEqual((section["total"], section["omitted"]), (len(changed), 0))
            seen = []
            for row in section["rows"]:
                if key == "relationships":
                    k = row["consumer"], row["dependency"]
                    self.assertEqual(row["state"], relationship(left[k], right[k]))
                    states.add(row["state"])
                else:
                    k = (row["name"], row["version"]) if key == "sources" else row["name"]
                seen.append(k)
                for side, expected in (("before", left[k]), ("after", right[k])):
                    values = row[side]
                    if key == "relationships":
                        values = [(identity(e["from"]), identity(e["to"])) for e in values]
                    elif key != "duplicates":
                        values = list(map(identity, values))
                    self.assertCountEqual(values, expected)
            self.assertCountEqual(seen, changed)
        return states

    def test_all_relationship_states_in_one_root(self):
        self.assertEqual(self.check_review(build(False), build(True), APP, APP), {
            "added", "removed", "rewired", "consumer_changed", "target_changed", "both_changed",
        })

    def test_whole_graph_changed_roots_and_identical_builds(self):
        old, new = build(False), build(True)
        self.check_review(old, new, None, None)
        self.check_review(old, new, pkg("worker"), pkg("worker", 2))
        self.check_review(new, old, APP, APP)
        self.check_review(old, old, APP, APP)
