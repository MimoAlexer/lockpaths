"""Counterfactual route queries and exact mandatory dependency analysis."""

import json
from pathlib import Path
import subprocess
import sys
import unittest

from lockpaths.routes import mandatory_on_path

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "examples/detours.lock"


def names(rows):
    return [p["name"] for p in rows]


def edge_names(rows):
    return [(e["from"]["name"], e["to"]["name"]) for e in rows]


class RouteTests(unittest.TestCase):
    def query(self, *flags, target="sink", code=0):
        proc = subprocess.run(
            [sys.executable, "-B", "-S", "-m", "lockpaths", "why", DEMO,
             target, "--root", "app", "--json", *flags],
            cwd=ROOT, capture_output=True, encoding="utf-8", timeout=20,
        )
        self.assertEqual(proc.returncode, code, (proc.stdout, proc.stderr))
        if code:
            self.assertNotIn("Traceback", proc.stderr)
            self.assertFalse(proc.stdout)
            return proc.stderr
        return json.loads(proc.stdout)

    def test_mandatory_uses_every_route_including_longer_ones(self):
        data = self.query("--mandatory", "--limit", "1")
        self.assertEqual(names(data["paths"][0]), ["app", "gateway", "fast", "wire", "sink"])
        self.assertEqual(names(data["mandatory"]["packages"]), ["gateway", "wire"])
        self.assertEqual(edge_names(data["mandatory"]["edges"]), [("app", "gateway")])

    def test_package_and_edge_exclusions_combined(self):
        original = DEMO.read_bytes()
        data = self.query("--avoid", "fast", "--avoid", "fast", "--avoid-edge", "wire",
                          "sink", "--mandatory")
        self.assertEqual(DEMO.read_bytes(), original)
        self.assertEqual(data["baseline_distance"], 4)
        self.assertEqual(data["distance"], 6)
        self.assertEqual(names(data["excluded_packages"]), ["fast"])
        self.assertEqual(edge_names(data["excluded_edges"]), [("wire", "sink")])
        path = ["app", "gateway", "bulk", "adapter", "wire", "shim", "sink"]
        self.assertEqual(names(data["paths"][0]), path)
        self.assertEqual(names(data["required_by"]), ["shim"])
        self.assertEqual(names(data["mandatory"]["packages"]), path[1:-1])
        self.assertEqual(edge_names(data["mandatory"]["edges"]), list(zip(path, path[1:])))

    def test_unreachable_and_reflexive_routes(self):
        data = self.query("--avoid", "gateway", "--mandatory")
        self.assertEqual(data["baseline_distance"], 4)
        self.assertIsNone(data["distance"])
        self.assertEqual(data["paths"], [])
        self.assertIsNone(data["mandatory"])
        data = self.query("--mandatory", target="app")
        self.assertEqual(data["mandatory"], {"packages": [], "edges": []})

    def test_multiple_edge_exclusions_disconnect_target(self):
        data = self.query("--avoid-edge", "wire", "sink", "--avoid-edge", "shim", "sink")
        self.assertIsNone(data["distance"])
        self.assertEqual(data["required_by"], [])
        self.assertEqual(len(data["excluded_edges"]), 2)

    def test_invalid_exclusions(self):
        for package in ("app", "sink"):
            self.assertIn("endpoint", self.query("--avoid", package, code=2))
        self.assertIn("unknown", self.query("--avoid", "nowhere", code=2))
        self.assertIn("no edge", self.query("--avoid-edge", "app", "sink", code=2))

    def test_excluded_package_or_edge_must_belong_to_original_scope(self):
        for cuts in (("--avoid", "other"), ("--avoid-edge", "collector", "wire@2.0.0")):
            proc = subprocess.run(
                [sys.executable, "-B", "-S", "-m", "lockpaths", "why", "examples/consumers.lock",
                 "wire", "--root", "viewer", *cuts], cwd=ROOT, capture_output=True,
                encoding="utf-8", timeout=20,
            )
            self.assertEqual(proc.returncode, 2)
            self.assertIn("outside", proc.stderr)
            self.assertFalse(proc.stdout)

    def test_no_recursion_on_deep_bypass(self):
        edges = {i: (i + 1,) for i in range(5000)}
        edges[5000] = ()
        self.assertEqual(len(mandatory_on_path(edges, list(range(5001)))[0]), 4999)
        # A direct edge and a very long bypass. Both avoid the other's edges.
        edges[0] = (1, 5000)
        self.assertEqual(mandatory_on_path(edges, [0, 5000]), ([], []))

    def test_early_longer_bypass_wins_over_late_shortcut(self):
        edges = {"a": ("b", "x"), "b": ("c", "z"), "c": ("d",),
                 "x": ("y",), "y": ("z",), "z": ("d", "x"), "d": ()}
        self.assertEqual(mandatory_on_path(edges, list("abcd")), ([], []))
