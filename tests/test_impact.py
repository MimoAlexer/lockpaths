"""Consumer reports combine whole-lock reverse reachability with optional scoping."""

import json
from pathlib import Path
import subprocess
import sys
import unittest

from lockpaths import reports
from lockpaths.model import Lockfile

ROOT = Path(__file__).resolve().parents[1]
FILE = ROOT / "examples/consumers.lock"


def run_impact(target, *args):
    return subprocess.run(
        [sys.executable, "-B", "-S", "-m", "lockpaths", "impact", str(FILE), target, *args],
        cwd=ROOT, timeout=10, encoding="utf-8", capture_output=True,
    )


class ConsumerTests(unittest.TestCase):
    def setUp(self):
        self.g = Lockfile.load(FILE)
        self.wire = self.g.select("wire@1.0.0")

    def test_diamond_has_one_canonical_witness_and_all_consumers(self):
        result = reports.impact(self.g, None, self.wire, 20)
        self.assertEqual(result["local_count"], 3)
        self.assertEqual([x["name"] for x in result["direct"]], ["adapter", "packet"])
        self.assertEqual([x["name"] for x in result["transitive"]], ["collector", "viewer"])
        self.assertEqual([x["next_hop"]["name"] for x in result["transitive"]],
                         ["packet", "adapter"])
        self.assertEqual([[p["name"] for p in path] for path in result["paths"]],
                         [["adapter", "wire"], ["collector", "packet", "wire"],
                          ["viewer", "adapter", "wire"]])
        self.assertFalse(result["truncated"])

    def test_limit_only_caps_witnesses(self):
        result = reports.impact(self.g, None, self.wire, 1)
        self.assertEqual(len(result["paths"]), 1)
        self.assertEqual(len(result["direct"]) + len(result["transitive"]), 4)
        self.assertTrue(result["truncated"])
        self.assertEqual(result["omitted"], 2)

    def test_known_id_outside_scope(self):
        result = reports.impact(self.g, self.g.select("other"), self.wire, 4)
        self.assertFalse(result["target_in_scope"])
        self.assertEqual(result["direct"] + result["transitive"] + result["paths"], [])
        self.assertEqual(result["omitted"], 0)

    def test_self_edges_and_cycles_are_finite(self):
        g = Lockfile({"package": [
            {"name": key, "version": "1.0.0", "dependencies": values}
            for key, values in {"target": ["a", "target"], "a": ["b"], "b": ["target"],
                                "c": ["target"]}.items()
        ]})
        target = g.select("target")
        result = reports.impact(g, target, target, 10)
        self.assertTrue(result["target_in_scope"])
        self.assertEqual([p["name"] for p in result["direct"]], ["b"])
        self.assertEqual([p["name"] for p in result["transitive"]], ["a"])
        self.assertEqual(result["local_count"], 2)

    def test_cli_disambiguates_only_if_scope_has_one_match(self):
        result = run_impact("wire", "--root", "viewer", "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(result.stdout)
        self.assertEqual(data["target"]["version"], "1.0.0")
        self.assertEqual(data["command"], "impact")
        self.assertEqual(data["local_count"], 2)
        for args in ((), ("--root", "collector")):
            result = run_impact("wire", *args)
            self.assertEqual(result.returncode, 2)
            self.assertIn("ambiguous", result.stderr)

    def test_cli_text_and_zero_dependents(self):
        result = run_impact("collector")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Direct (0)", result.stdout)
        result = run_impact("wire@1.0.0", "--limit", "1")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("2 more local", result.stdout)
        result = run_impact("wire@1.0.0", "--root", "other")
        self.assertIn("outside", result.stdout)
