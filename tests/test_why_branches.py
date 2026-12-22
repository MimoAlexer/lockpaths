"""First-hop queries preserve exact targets, paging, exclusions and mandatory edges."""

import json
from pathlib import Path
import subprocess
import sys
import unittest

from tools.benchmark_paths import layered_graph

ROOT = Path(__file__).resolve().parents[1]
BRANCHES = "examples/branches.lock"


class FirstHopCommandTests(unittest.TestCase):
    def cli(self, *flags, target="codec@2.0.0", data=None, status=0, text=False):
        args = [sys.executable, "-B", "-S", "-m", "lockpaths", "why",
                "-" if data is not None else BRANCHES, target, "--root", "app", *flags]
        if not text:
            args.append("--json")
        proc = subprocess.run(args, cwd=ROOT, capture_output=True, input=data, timeout=15)
        self.assertEqual(proc.returncode, status, (proc.stdout, proc.stderr))
        if status == 2:
            self.assertFalse(proc.stdout)
            self.assertTrue(proc.stderr)
            self.assertNotIn(b"Traceback", proc.stderr)
            return proc.stderr.decode()
        self.assertFalse(proc.stderr)
        return proc.stdout.decode() if text else json.loads(proc.stdout)

    def test_source_disambiguation_and_longer_paths(self):
        data = self.cli("--via", "tools", "--branches", "--mandatory", "--alias-sources",
                        target="codec@1.0.0")
        self.assertNotIn(".invalid", json.dumps(data))
        self.assertEqual(data["target"]["source"], "registry+source-1")
        self.assertEqual(data["branches"]["reaching"], 2)
        self.assertEqual(data["branches"]["total"], 3)
        self.assertEqual(data["unrestricted_distance"], 2)
        self.assertEqual((data["distance"], data["shortest_count"]), (3, "1"))
        self.assertEqual([p["name"] for p in data["mandatory"]["packages"]], ["tools", "shim"])
        self.assertEqual([p["name"] for p in data["required_by"]], ["shim"])
        self.assertEqual(self.cli("--via", "beta", target="codec")["target"]["version"], "2.0.0")
        self.assertIn("ambiguous", self.cli("--via", "alpha", target="codec@1.0.0", status=2))

    def test_unreachable_selected_branch_and_active_edges(self):
        data = self.cli("--via", "alpha", "--branches", "--mandatory")
        self.assertIsNone(data["distance"])
        self.assertIsNone(data["mandatory"])
        self.assertEqual(data["unrestricted_distance"], 2)
        self.assertEqual(data["shortest_count"], "0")
        self.assertEqual(data["branches"]["reaching"], 2)
        self.assertIn("No path through this first hop.", self.cli("--via", "alpha", text=True))
        filtered = self.cli("--via", "tools", "--branches", "--avoid-edge", "app", "beta")
        self.assertEqual((filtered["baseline_distance"], filtered["unrestricted_distance"],
                          filtered["distance"]), (2, 3, 3))
        self.assertEqual(filtered["branches"]["total"], 2)
        self.assertEqual(filtered["branches"]["rows"][0]["extra_hops"], 0)

    def test_direct_child_reached_later_and_root_cycles(self):
        raw = b'''[[package]]
name = "app"
version = "1.0.0"
dependencies = ["app", "long", "sink"]
[[package]]
name = "long"
version = "1.0.0"
dependencies = ["sink", "app"]
[[package]]
name = "sink"
version = "1.0.0"
'''
        report = self.cli("--via", "long", "--branches", data=raw, target="sink")
        self.assertEqual(report["branches"]["total"], 2)
        self.assertEqual([p["name"] for p in report["required_by"]], ["long"])
        self.assertEqual([p["name"] for p in report["paths"][0]], ["app", "long", "sink"])
        empty = self.cli("--via", "long", "--branches", "--avoid-edge", "long", "sink",
                         data=raw, target="sink")
        self.assertEqual(empty["branches"]["reaching"], 1)
        self.assertIsNone(empty["distance"])

    def test_last_page_is_relative_to_the_selected_branch(self):
        layers = 240
        count = 1 << (layers - 1)
        report = self.cli("--via", "b0", "--branches", "--offset", str(count - 1), "--limit", "1",
                          data=layered_graph(layers), target="sink")
        self.assertEqual(report["shortest_count"], str(count))
        self.assertIsNone(report["next_offset"])
        self.assertEqual([row["shortest_count"] for row in report["branches"]["rows"]],
                         [str(count), str(count)])
        self.assertEqual([p["name"] for p in report["paths"][0]],
                         ["app", *(f"b{i}" for i in range(layers)), "sink"])

    def test_invalid_branch_conflicts_and_root_zero_path(self):
        for args in [("--via", "shim"), ("--via", "app"), ("--via", "missing"),
                     ("--via", "tools", "--avoid", "tools"),
                     ("--via", "tools", "--avoid-edge", "app", "tools"),
                     ("--via", "alpha", "--via", "beta")]:
            with self.subTest(flags=args):
                self.cli(*args, status=2)
        self.assertIn("no first hop", self.cli("--via", "beta", target="app", status=2))
        root = self.cli("--branches", target="app")
        self.assertEqual(root["branches"], {"total": 3, "reaching": 0, "rows": []})
        self.assertEqual(root["shortest_count"], "1")
