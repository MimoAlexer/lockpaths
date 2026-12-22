"""Exercise edge rankings, counterfactual route witnesses and input checks."""

import json
from pathlib import Path
import subprocess
import sys
import unittest

from lockpaths.dominators import dominators
from lockpaths.model import Lockfile

ROOT = Path(__file__).resolve().parents[1]


class EdgeRemovalTests(unittest.TestCase):
    def query(self, *args, file="examples/removal.lock", code=0):
        proc = subprocess.run(
            [sys.executable, "-B", "-S", "-m", "lockpaths", "dominators", file,
             "--root", "app", "--json", *args], cwd=ROOT, capture_output=True,
            text=True, timeout=20,
        )
        self.assertEqual(proc.returncode, code, (proc.stderr, proc.stdout))
        if code:
            self.assertNotIn("Traceback", proc.stderr)
            self.assertFalse(proc.stdout)
            return proc.stderr
        self.assertFalse(proc.stderr)
        data = json.loads(proc.stdout)
        self.assertEqual(data["mode"], "edges")
        return data

    def test_all_links_match_direct_branch_footprints(self):
        from lockpaths.footprint import footprint

        data = self.query("--edges", "--limit", "all")
        self.assertEqual((data["edges"], data["with_losses"], data["omitted"]), (16, 6, 0))
        self.assertEqual([r["disconnected"] for r in data["rows"]],
                         [4, 2, 2, 1, 1, 1] + [0] * 10)
        graph = Lockfile.load(ROOT / "examples/removal.lock")
        branches = footprint(graph, graph.select("app"))["branches"]
        direct = [r for r in data["rows"] if r["from"] == data["root"]]
        self.assertEqual(len(direct), len(branches))
        for branch in branches:
            link = next(r for r in direct if r["to"] == branch["branch"])
            self.assertEqual(link["disconnected"], branch["exclusive"])

    def test_longer_surviving_route_and_complete_focus_outside_rank_limit(self):
        data = self.query("--edge", "app", "shared", "--limit", "1")
        self.assertEqual((len(data["rows"]), data["omitted"]), (1, 15))
        edge = data["edge"]
        self.assertEqual(edge["disconnected"], [])
        self.assertEqual((edge["before_distance"], edge["after_distance"]), (1, 2))
        self.assertEqual([p["name"] for p in edge["alternate"]], ["app", "plugin", "shared"])

    def test_entry_to_cycle_cannot_be_replaced_by_return_link(self):
        edge = self.query("--edge", "plugin", "x", "--limit", "1")["edge"]
        self.assertIsNone(edge["alternate"])
        self.assertIsNone(edge["after_distance"])
        self.assertEqual([p["name"] for p in edge["disconnected"]], ["x", "y"])
        reverse = self.query("--edges", "--edge", "y", "x")["edge"]
        self.assertEqual(reverse["before_distance"], reverse["after_distance"])
        self.assertEqual(reverse["disconnected"], [])

    def test_source_aliases_inside_full_disconnect_list(self):
        data = self.query("--edge", "app", "plugin", "--alias-sources")
        lost = data["edge"]["disconnected"]
        self.assertEqual([p["name"] for p in lost], ["plugin", "util", "x", "y"])
        self.assertEqual(lost[1]["source"], "registry+source-1")
        self.assertNotIn("packages.invalid", json.dumps(data))

    def test_bad_combination_direction_and_scope(self):
        cases = [
            (("--edge", "plugin", "app"), "no edge"),
            (("--target", "plugin", "--edges"), "cannot be combined"),
            (("--target", "plugin", "--edge", "plugin", "x"), "cannot be combined"),
            (("--edge", "app", "shared", "--edge", "plugin", "x"), "only once"),
            (("--edge", "app", "util"), "ambiguous"),
        ]
        for args, expected in cases:
            with self.subTest(args=args):
                self.assertIn(expected, self.query(*args, code=2))
        self.assertIn("outside", self.query("--edge", "lab", "test", code=2,
                                           file="examples/cycles.lock"))

    def test_deep_cycle_with_many_unusable_predecessors(self):
        size = 4100
        packages = []
        for i in range(size):
            children = [f"p{i+1}"] if i + 1 < size else []
            if i > 1:
                children += ["p1", "p0"]
            packages.append({"name": f"p{i}", "version": "1.0.0", "dependencies": children})
        graph = Lockfile({"version": 4, "package": packages})
        root = graph.select("p0")
        data = dominators(graph, root, edge=(graph.select("p2"), root), limit=1)
        self.assertEqual((data["with_losses"], data["rows"][0]["disconnected"]),
                         (size - 1, size - 1))
        self.assertEqual(data["edge"]["alternate"], [root.record()])
        self.assertEqual(data["edge"]["after_distance"], 0)
