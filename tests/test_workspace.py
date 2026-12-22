"""Workspace consumption matrix and focused paths."""

import json
from pathlib import Path
import subprocess
import sys
import unittest

from lockpaths.model import Lockfile
from lockpaths.workspace import workspace

ROOT = Path(__file__).resolve().parents[1]
TRIO = ("--root", "desktop", "--root", "server", "--root", "worker")


class WorkspaceTests(unittest.TestCase):
    def cli(self, *args, file="examples/suite.lock", code=0, text=False):
        proc = subprocess.run(
            [sys.executable, "-B", "-S", "-m", "lockpaths", "workspace", file, *args,
             *([] if text else ["--json"])],
            cwd=ROOT, capture_output=True, encoding="utf-8", timeout=20,
        )
        self.assertEqual(proc.returncode, code, (proc.stderr, proc.stdout))
        if code:
            self.assertNotIn("Traceback", proc.stderr)
            self.assertFalse(proc.stdout)
            return proc.stderr
        return proc.stdout if text else json.loads(proc.stdout)

    def test_three_roots_and_partial_sharing(self):
        report = self.cli(*TRIO)
        self.assertEqual(report["counts"], {
            "dependencies": 9, "exclusive": 4, "partial": 3, "common": 2,
            "mixed_roles": 2, "outside": 2, "variant_names": 1,
        })
        self.assertEqual(report["variant_names"], ["codec"])
        self.assertEqual([row["exclusive"] for row in report["roots"]], [2, 0, 2])
        self.assertEqual([p["name"] for p in report["outside"]], ["docs-tool", "mock"])
        store, = [row for row in report["dependencies"] if row["package"]["name"] == "store"]
        self.assertEqual(store["sharing"], "common")
        self.assertEqual(store["direct_in"], [0, 2])
        self.assertEqual(store["transitive_in"], [1])

    def test_focused_shortest_paths_and_summary(self):
        report = self.cli(*TRIO, "--summary", "--trace", "codec", "--trace", "codec",
                          "--trace", "missing", "--alias-sources")
        self.assertNotIn("dependencies", report)
        self.assertNotIn("outside", report)
        self.assertNotIn(".invalid", json.dumps(report))
        trace, missing = report["traces"]
        self.assertEqual(trace["name"], "codec")
        self.assertEqual([len(x["packages"]) for x in trace["roots"]], [2, 1, 1])
        self.assertEqual([x["packages"] for x in missing["roots"]], [[], [], []])
        for item in trace["roots"]:
            for p in item["packages"]:
                self.assertEqual(item["root"], p["path"][0])
                self.assertEqual(p["version"], p["path"][-1]["version"])
                self.assertEqual(p["distance"], len(p["path"]) - 1)
        self.assertEqual(trace["roots"][1]["packages"][0]["role"], "direct")

    def test_source_variant_and_duplicate_root_selectors(self):
        result = self.cli("--root", "plugin", "--root", "plugin::local", "--root", "editor",
                          file="examples/workspace.lock")
        self.assertEqual(len(result["roots"]), 2)
        self.assertEqual(result["variant_names"], ["bridge"])
        self.assertEqual(result["counts"]["common"], 1)
        self.assertEqual(result["counts"]["exclusive"], 1)
        self.assertIn("distinct", self.cli("--root", "desktop", "--root", "desktop::local", code=2))
        self.assertIn("name", self.cli(*TRIO, "--trace", "codec@1.0.0", code=2))

    def test_compact_text_and_wide_matrix(self):
        text = self.cli(*TRIO, "--trace", "codec", text=True)
        self.assertIn("desktop@1.0.0", text)
        self.assertIn("D  T  D  store@0.3.0", text)
        self.assertIn("server@1.0.0 -> codec@2.0.0", text)
        rows = [{"name": f"entry{i}", "version": "1.0.0", "dependencies": ["shared"]}
                for i in range(130)]
        graph = Lockfile({"package": [*rows, {"name": "shared", "version": "1.0.0"}]})
        report = workspace(graph, [graph.select(r["name"]) for r in rows])
        self.assertEqual(report["dependencies"][0]["direct_in"], list(range(130)))
        self.assertEqual(report["counts"]["common"], 1)
