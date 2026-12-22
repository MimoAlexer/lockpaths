"""Structural overview of resolved graphs with and without an explicit root."""

import json
from pathlib import Path
import subprocess
import sys
import unittest

from lockpaths.model import Lockfile
from lockpaths.stats import stats

ROOT = Path(__file__).resolve().parents[1]


class StatsTests(unittest.TestCase):
    def run_stats(self, *flags, code=0, text=False):
        result = subprocess.run(
            [sys.executable, "-B", "-S", "-m", "lockpaths", "stats",
             "examples/cycles.lock", *flags, *([] if text else ["--json"])],
            capture_output=True, cwd=ROOT, encoding="utf-8", timeout=20,
        )
        self.assertEqual(result.returncode, code, (result.stdout, result.stderr))
        if code:
            self.assertFalse(result.stdout)
            self.assertNotIn("Traceback", result.stderr)
            return result.stderr
        return result.stdout if text else json.loads(result.stdout)

    def test_topology_whole_file(self):
        data = self.run_stats("--top", "1")
        self.assertEqual((data["package_count"], data["edge_count"]), (8, 10))
        self.assertEqual((data["weak_components"], data["strong_components"]), (3, 5))
        self.assertEqual((data["cycle_count"], data["cyclic_packages"]), (3, 6))
        self.assertIsNone(data["depths"])
        self.assertIsNone(data["farthest_path"])
        self.assertEqual([r["package"]["name"] for r in data["top_consumers"]], ["c"])
        self.assertEqual(data["top_consumers"][0]["count"], 3)
        self.assertEqual(data["top_dependencies"][0]["package"]["name"], "a")
        self.assertEqual(data["leaf_count"], 1)
        self.assertEqual(data["entry_count"], 2)

    def test_rooted_topology_and_deterministic_cycle_witness(self):
        data = self.run_stats("--root", "app")
        self.assertEqual((data["weak_components"], data["strong_components"]), (1, 3))
        self.assertEqual((data["cycle_count"], data["cyclic_packages"]), (2, 4))
        self.assertEqual([r["packages"] for r in data["depths"]], [1, 2, 1, 1])
        self.assertEqual([p["name"] for p in data["farthest_path"]], ["app", "a", "c", "sink"])
        first, second = data["cycles"]
        self.assertEqual([p["name"] for p in first["members"]], ["a", "b", "c"])
        self.assertEqual([p["name"] for p in first["witness"]], ["a", "c", "a"])
        self.assertEqual((first["internal_edges"], first["incoming_edges"], first["outgoing_edges"]),
                         (4, 2, 1))
        self.assertEqual([p["name"] for p in second["witness"]], ["sink", "sink"])

    def test_isolated_root_and_errors(self):
        data = self.run_stats("--root", "lonely")
        self.assertEqual(data["cycles"] + data["top_consumers"] + data["top_dependencies"], [])
        self.assertEqual(data["depths"], [{"depth": 0, "packages": 1}])
        self.assertEqual(data["farthest_path"], [data["root"]])
        for value in ("0", "1001", "many"):
            self.assertIn("--top", self.run_stats("--top", value, code=2))
        self.assertIn("a@1.0.0 -> c@1.0.0 -> a@1.0.0", self.run_stats("--root", "app", text=True))

    def test_large_strong_component(self):
        size = 2500
        graph = Lockfile({"package": [
            {"name": f"p{i}", "version": "1.0.0", "dependencies": [f"p{(i + 1) % size}"]}
            for i in range(size)
        ]})
        data = stats(graph)
        self.assertEqual(data["cycle_count"], 1)
        self.assertEqual(data["cyclic_packages"], size)
        self.assertEqual(len(data["cycles"][0]["witness"]), size + 1)
