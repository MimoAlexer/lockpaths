"""Report-level aliases must preserve identity across commands and snapshots."""

import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
FILE = "examples/sources.lock"
GIT = "git+https://code.invalid/demo?branch=main#"


class SourceTests(unittest.TestCase):
    def invoke(self, *args, code=0, text=False):
        command = [sys.executable, "-B", "-S", "-m", "lockpaths", *args]
        if not text:
            command.append("--json")
        proc = subprocess.run(command, cwd=ROOT, capture_output=True, encoding="utf-8", timeout=20)
        self.assertEqual(proc.returncode, code, (args, proc.stderr, proc.stdout))
        if code:
            self.assertFalse(proc.stdout)
            return proc.stderr
        self.assertFalse(proc.stderr)
        return proc.stdout if text else json.loads(proc.stdout)

    def test_exact_sources_and_cross_edges(self):
        report = self.invoke("sources", FILE, "--root", "app")
        self.assertEqual(report["kind_counts"], {
            "local": 3, "registry": 1, "sparse": 1, "git": 2, "other": 0,
        })
        self.assertEqual(report["package_count"], 7)
        self.assertEqual(report["edge_count"], 10)
        self.assertEqual(report["source_count"], 5)
        self.assertEqual(sum(link["edge_count"] for link in report["links"]), 8)
        self.assertEqual([group["name"] for group in report["split_names"]], ["model", "service"])
        local = next(group for group in report["groups"] if group["source"] is None)
        self.assertEqual((local["direct"], local["transitive"]), (2, 0))
        self.assertEqual((local["internal_edges"], local["incoming_edges"], local["outgoing_edges"]),
                         (2, 1, 5))
        unscoped = self.invoke("sources", FILE, "--summary")
        self.assertEqual(unscoped["source_count"], 6)
        self.assertEqual(unscoped["package_count"], 8)
        self.assertTrue(all("packages" not in row and row["direct"] is None
                            for row in unscoped["groups"]))

    def test_aliases_preserve_shared_ids_across_both_files(self):
        report = self.invoke("diff", "examples/before.lock", "examples/after.lock", "--root",
                             "app", "--trace", "stamp", "--alias-sources")
        self.assertTrue(report["sources_aliased"])
        self.assertNotIn(".invalid", json.dumps(report))
        before = next(p for p in report["removed"] if p["name"] == "stamp")
        after, = report["added"]
        self.assertNotEqual(before["source"], after["source"])
        change = report["traces"][0]["consumer_changes"][0]
        self.assertEqual(change["before"], [before])
        self.assertEqual(change["after"], [after])
        self.assertIsNone(report["before"]["root"]["source"])

    def test_aliases_cover_source_inventory_and_graph_output(self):
        args = ("sources", FILE, "--root", "app", "--alias-sources")
        result = self.invoke(*args)
        values = {group["source"] for group in result["groups"]}
        self.assertEqual(len(values), 5)
        self.assertIn(None, values)
        self.assertNotIn(".invalid", json.dumps(result))
        for group in result["groups"]:
            self.assertTrue(all(p["source"] == group["source"] for p in group["packages"]))
        for edge in result["links"]:
            self.assertIn(edge["from_source"], values)
            self.assertIn(edge["to_source"], values)
        for report in (args, ("graph", FILE, "--alias-sources"),
                       ("duplicates", FILE, "--alias-sources"),
                       ("why", FILE, "service@1.2.3::" + GIT + "a" * 40, "--alias-sources")):
            rendered = self.invoke(*report, text=True)
            self.assertNotIn(".invalid", rendered)
            self.assertNotIn("a" * 40, rendered)
            self.assertIn("git+source-", rendered)

    def test_ambiguous_filtered_diagnostics(self):
        public = self.invoke("why", FILE, "service", code=2)
        self.assertIn(GIT, public)
        masked = self.invoke("why", FILE, "service", "--alias-sources", code=2)
        self.assertNotIn(".invalid", masked)
        self.assertIn("--alias-sources", masked)
