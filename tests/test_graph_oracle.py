"""Independent checks of diagram scope, cut states and route annotations."""

import unittest
from itertools import pairwise

from lockpaths.diagram import diagram
from lockpaths.model import Lockfile

REGISTRY = "registry+https://example.invalid/index"
GRAPH = {
    "app": ["gate", "dead"],
    "gate": ["left", "right", "long"],
    "left": ["join", "loop"], "loop": ["left"],
    "right": ["join"], "join": ["target"],
    "long": ["bend"], "bend": ["detour"], "detour": ["target"],
    "target": ["tail"], "dead": ["tail"], "tail": [],
    "outside": ["join"],
}
EDGES = {(p, q) for p, children in GRAPH.items() for q in children}


def closure(start, edges):
    seen = {start}
    while True:
        expanded = seen | {q for p, q in edges if p in seen}
        if expanded == seen:
            return seen
        seen = expanded


def route_flags(root, target, edges):
    # Enumerate simple routes only. A cycle cannot make an edge mandatory.
    pending = [(root,)] if target is not None else []
    routes = []
    while pending:
        path = pending.pop()
        if path[-1] == target:
            routes.append(path)
        else:
            pending.extend((*path, q) for p, q in edges if p == path[-1] and q not in path)
    if not routes:
        return set(), set(), set()
    minimum = min(map(len, routes))
    shortest = {edge for path in routes if len(path) == minimum for edge in pairwise(path)}
    nodes = set.intersection(*(set(path[1:-1]) for path in routes))
    arcs = set.intersection(*(set(pairwise(path)) for path in routes))
    return nodes, arcs, shortest


class DiagramOracleTests(unittest.TestCase):
    def setUp(self):
        self.graph = Lockfile({"package": [
            {"name": p, "version": "1.0.0", "dependencies": children,
             "source": None if p == "app" else REGISTRY}
            for p, children in GRAPH.items()
        ]})

    def check_diagram(self, root="app", target="target", removed=(), cuts=()):
        package = self.graph.select
        result = diagram(
            self.graph, package(root) if root else None, package(target) if target else None,
            avoid=[package(p) for p in removed],
            avoid_edges=[(package(p), package(q)) for p, q in cuts],
        )
        visible = closure(root, EDGES) if root else set(GRAPH)
        if target:
            visible &= closure(target, {(q, p) for p, q in EDGES})
        displayed = {(p, q) for p, q in EDGES if p in visible and q in visible}
        available = {
            (p, q) for p, q in displayed
            if p not in removed and q not in removed and (p, q) not in cuts
        }
        live = closure(root, available) if root else visible
        active = {(p, q) for p, q in available if p in live}
        retained = {q for p, q in displayed - active if q in live and q != root}
        mandatory, required, shortest = route_flags(root, target, active)

        nodes = result["nodes"]
        self.assertCountEqual([p["name"] for p in nodes], visible)
        labels = {p["id"]: p["name"] for p in nodes}
        self.assertEqual(len(labels), len(nodes))
        for node in nodes:
            self.assertIsInstance(node["id"], str)
            p = node["name"]
            self.assertEqual(node["version"], "1.0.0")
            self.assertEqual(node["source"], None if p == "app" else REGISTRY)
            state = ("excluded" if p in removed else "disconnected" if p not in live
                     else "retained" if p in retained else "active")
            self.assertEqual(node["state"], state, p)
            self.assertIs(node["mandatory"], p in mandatory, p)

        actual_edges = []
        for edge in result["edges"]:
            arc = labels[edge["from"]], labels[edge["to"]]
            actual_edges.append(arc)
            state = "cut" if arc in cuts else "active" if arc in active else "disconnected"
            self.assertEqual(edge["state"], state, arc)
            self.assertIs(edge["shortest"], arc in shortest, arc)
            self.assertIs(edge["mandatory"], arc in required, arc)
        self.assertCountEqual(actual_edges, displayed)

    def test_scope_and_no_target(self):
        self.check_diagram(root=None, target=None)
        self.check_diagram(target=None)
        self.check_diagram(target=None, removed=["right"])
        # loop is inside both closures but lies on no simple route to target.
        self.check_diagram()

    def test_alternatives_cycles_and_loss_of_all_routes(self):
        for removed, cuts in (
            (["right"], []),  # one shortest route, but the detour still matters
            (["long"], []),  # join becomes unavoidable
            (["loop"], []),  # left loses a parent without losing its shortest path
            ([], [("left", "join")]),
            (["long"], [("left", "join")]),  # right is now mandatory
            (["left"], [("right", "join")]),  # only the detour survives
            (["join"], [("detour", "target")]),  # target becomes disconnected
            ([], [("app", "gate")]),
        ):
            with self.subTest(removed=removed, cuts=cuts):
                self.check_diagram(removed=removed, cuts=cuts)
