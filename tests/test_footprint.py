"""User-facing footprint examples, paths, errors, and nonrecursive traversal."""

import json
from pathlib import Path
import subprocess
import sys
import unittest

from lockpaths.footprint import footprint
from lockpaths.model import Lockfile

ROOT = Path(__file__).resolve().parents[1]


class FootprintTests(unittest.TestCase):
    def cli(self, *args, file="removal", error=False, text=False):
        proc = subprocess.run(
            [sys.executable, "-B", "-S", "-m", "lockpaths", "footprint",
             f"examples/{file}.lock", *args, *([] if text else ["--json"])],
            cwd=ROOT, capture_output=True, encoding="utf-8", timeout=20,
        )
        if error:
            self.assertEqual(proc.returncode, 2, proc)
            self.assertFalse(proc.stdout)
            self.assertNotIn("Traceback", proc.stderr)
            return proc.stderr
        self.assertEqual(proc.returncode, 0, proc)
        self.assertFalse(proc.stderr)
        return proc.stdout if text else json.loads(proc.stdout)

    def test_membership_and_longer_branch_routes(self):
        report = self.cli("--target", "shared", "--alias-sources")
        self.assertEqual((report["command"], report["schema_version"]), ("footprint", 1))
        self.assertNotIn(".invalid", json.dumps(report))
        self.assertEqual((report["dependencies"], report["exclusive"], report["shared"]), (9, 6, 3))
        self.assertEqual([row["exclusive"] for row in report["branches"]], [2, 4, 0, 0])
        self.assertEqual([row["retained"] for row in report["branches"]], [False, False, True, True])
        self.assertEqual([[p["name"] for p in path] for path in report["target"]["paths"]], [
            ["app", "shared"], ["app", "plugin", "shared"], ["app", "keep", "bridge", "shared"],
        ])
        self.assertEqual(report["target"]["omitted"], 0)
        self.assertEqual(len(report["packages"]), 9)

    def test_summary_and_limited_paths(self):
        report = self.cli("--summary", "--target", "leaf", "--limit", "1")
        self.assertNotIn("packages", report)
        self.assertEqual(len(report["target"]["branches"]), 4)
        self.assertEqual(report["target"]["omitted"], 3)
        self.assertEqual([p["name"] for p in report["target"]["paths"][0]], ["app", "shared", "leaf"])
        out = self.cli("--summary", "--target", "leaf", "--limit", "1", text=True)
        self.assertIn("app@1.0.0 -> shared@1.0.0 -> leaf@1.0.0", out)
        self.assertIn("3 more routes", out)

    def test_same_version_distinct_origins_and_bad_inputs(self):
        data = self.cli("--root", "plugin", "--target", "bridge::local", file="workspace")
        self.assertEqual(data["exclusive"], 2)
        self.assertIsNone(data["target"]["package"]["source"])
        for args, expected in [
            (("--root", "plugin", "--target", "bridge"), "ambiguous"),
            (("--root", "editor", "--target", "bridge::local"), "outside"),
            (("--root", "editor", "--target", "editor"), "root"),
            (("--root", "editor", "--limit", "3"), "--target"),
            (("--root", "editor", "--target", "bridge", "--limit", "0"), "--limit"),
            ((), "cannot infer"),
        ]:
            with self.subTest(args=args):
                self.assertIn(expected, self.cli(*args, file="workspace", error=True))

    def test_long_branch_cycle_does_not_leak_back_through_root(self):
        count = 2400
        packages = [
            {"name": f"p{i}", "version": "1.0.0", "dependencies": [f"p{(i + 1) % count}"]}
            for i in range(count)
        ]
        packages[0]["dependencies"].append("spare")
        packages.append({"name": "spare", "version": "1.0.0", "dependencies": ["p0"]})
        graph = Lockfile({"package": packages})
        data = footprint(graph, graph.select("p0"), target=graph.select(f"p{count - 1}"), summary=True)
        self.assertEqual(data["exclusive"], count)
        self.assertEqual([r["total"] for r in data["branches"]], [count - 1, 1])
        self.assertEqual([len(p) for p in data["target"]["paths"]], [count])
