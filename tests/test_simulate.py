"""Whole-root what-if scenarios. Every edit exists only in memory."""

import json
from pathlib import Path
import subprocess
import sys
import unittest

from lockpaths.model import Lockfile
from lockpaths.simulation import simulate

ROOT = Path(__file__).resolve().parents[1]
FILE = ROOT / "examples/removal.lock"
CUTS = ("--avoid", "plugin", "--avoid-edge", "app", "shared")


class SimulationTests(unittest.TestCase):
    def cli(self, *cuts, file=FILE, root="app", code=0, text=False):
        cmd = [sys.executable, "-B", "-S", "-m", "lockpaths", "simulate", file, "--root", root, *cuts]
        if not text:
            cmd.append("--json")
        proc = subprocess.run(cmd, cwd=ROOT, encoding="utf-8", capture_output=True, timeout=20)
        self.assertEqual(proc.returncode, code, (proc.stderr, proc.stdout))
        if code:
            self.assertNotIn("Traceback", proc.stderr)
            self.assertFalse(proc.stdout)
            return proc.stderr
        return proc.stdout if text else json.loads(proc.stdout)

    def test_duplicate_disappears_and_cycle_disconnects(self):
        raw = FILE.read_bytes()
        data = self.cli(*CUTS)
        self.assertEqual(FILE.read_bytes(), raw)
        self.assertEqual(data["before"], {"packages": 10, "edges": 16, "direct": 4,
                                          "transitive": 5, "duplicate_names": 1})
        self.assertEqual(data["after"], {"packages": 6, "edges": 7, "direct": 2,
                                         "transitive": 3, "duplicate_names": 0})
        self.assertEqual({p["name"]: p["reason"] for p in data["lost"]},
                         {"plugin": "excluded", "x": "disconnected",
                          "y": "disconnected", "util": "disconnected"})
        self.assertEqual(data["duplicate_changes"], [
            {"name": "util", "before": ["1.0.0", "2.0.0"], "after": ["1.0.0"], "status": "resolved"}
        ])
        self.assertEqual(data["counts"]["lost_links_to_retained"], 4)
        self.assertEqual(len(data["retained"]), 2)
        change, = data["depth_changes"]
        self.assertEqual((change["package"]["name"], change["before"], change["after"]),
                         ("shared", 1, 3))
        paths = [[p["name"] for p in path] for path in data["paths"]]
        self.assertIn(["app", "keep", "bridge", "shared"], paths)
        self.assertIn(["app", "util", "leaf"], paths)

    def test_limits_summary_and_text(self):
        summary = self.cli(*CUTS, "--summary")
        limited = self.cli(*CUTS, "--limit", "1")
        self.assertEqual(len(limited["paths"]), 1)
        self.assertTrue(limited["truncated"])
        self.assertEqual(len(limited["retained"]), 2)
        self.assertEqual(summary["counts"], limited["counts"])
        for key in ("lost", "retained", "paths", "depth_changes", "duplicate_changes"):
            self.assertNotIn(key, summary)
        text = self.cli(*CUTS, text=True)
        self.assertIn("app@1.0.0 -> keep@1.0.0 -> bridge@1.0.0 -> shared@1.0.0", text)
        self.assertIn("util", text)
        self.assertIn("resolved", text)

    def test_duplicate_and_redundant_cuts(self):
        data = self.cli("--avoid", "plugin", "--avoid", "plugin",
                        "--avoid-edge", "plugin", "x", "--avoid-edge", "plugin", "x")
        self.assertEqual(len(data["excluded_packages"]), 1)
        self.assertEqual(len(data["excluded_edges"]), 1)
        self.assertEqual(data["redundant_edges"], data["excluded_edges"])
        self.assertEqual(len(data["lost"]), 4)

    def test_invalid_cuts(self):
        for args, message in (
            ((), "--avoid"), (("--avoid", "app"), "root"),
            (("--avoid", "util"), "ambiguous"), (("--avoid", "absent"), "unknown"),
            (("--avoid-edge", "leaf", "keep"), "no edge"),
        ):
            self.assertIn(message, self.cli(*args, code=2))
        self.assertIn("outside", self.cli("--avoid", "other", root="viewer",
                                          file="examples/consumers.lock", code=2))

    def test_three_versions_shrink_or_all_disappear(self):
        rows = [{"name": "root", "version": "1.0.0", "dependencies": ["branch"]},
                {"name": "branch", "version": "1.0.0",
                 "dependencies": ["lib 1.0.0", "lib 2.0.0", "lib 10.0.0"]}]
        rows.extend({"name": "lib", "version": ver} for ver in ("1.0.0", "2.0.0", "10.0.0"))
        graph = Lockfile({"package": rows})
        root = graph.select("root")
        partial = simulate(graph, root, avoid=[graph.select("lib@1.0.0")])
        change, = partial["duplicate_changes"]
        self.assertEqual((change["status"], change["after"]), ("reduced", ["2.0.0", "10.0.0"]))
        all_lost = simulate(graph, root, avoid=[graph.select("branch")])
        self.assertEqual(all_lost["duplicate_changes"][0]["status"], "removed")
        self.assertEqual(len(graph.dependencies[root]), 1)

    def test_edge_only_change_without_lost_nodes(self):
        result = self.cli("--avoid-edge", "app", "shared")
        self.assertEqual(result["lost"], [])
        self.assertEqual(result["retained"][0]["name"], "shared")
        self.assertEqual(result["depth_changes"][0]["after"], 2)
