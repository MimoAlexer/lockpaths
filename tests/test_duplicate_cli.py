"""Rooted duplicate version explanations and repeatable group filters."""

import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]


class DuplicateCliTests(unittest.TestCase):
    def cli(self, *args, error=False, text=False, file="branches"):
        result = subprocess.run(
            [sys.executable, "-B", "-S", "-m", "lockpaths", "duplicates",
             f"examples/{file}.lock", *args, *([] if text else ["--json"])],
            cwd=ROOT, capture_output=True, encoding="utf-8", timeout=15,
        )
        if error:
            self.assertEqual(result.returncode, 2)
            self.assertFalse(result.stdout)
            self.assertNotIn("Traceback", result.stderr)
            return result.stderr
        self.assertEqual(result.returncode, 0, result)
        self.assertFalse(result.stderr)
        return result.stdout if text else json.loads(result.stdout)

    def test_mixed_versions_sources_and_longer_branches(self):
        args = ["--root", "app", "--explain", "--alias-sources", "--limit", "1"]
        data = self.cli(*args)
        self.assertEqual(len(data["duplicates"]), 1)
        self.assertEqual(len(data["source_variants"]), 1)
        self.assertNotIn(".invalid", json.dumps(data))
        item, = data["explanations"]
        self.assertEqual([p["name"] for p in item["packages"][1]["branches"]], ["alpha", "tools"])
        self.assertEqual([bool(p["path"]) for p in item["packages"]], [True, False, False])
        self.assertEqual(data["omitted_paths"], 2)
        self.assertEqual(item["overlaps"][0]["source_variant_versions"], ["1.0.0"])
        self.assertEqual(item["overlaps"][1]["versions"], ["1.0.0", "2.0.0"])
        output = self.cli(*args, text=True)
        self.assertIn("tools@1.0.0 reaches versions 1.0.0, 2.0.0", output)
        self.assertIn("Shortest paths omitted: 2", output)

    def test_filters_and_single_version_twins(self):
        filtered = self.cli("--name", "shim", "--name", "missing", "--name", "shim")
        self.assertEqual(filtered["names"], ["shim", "missing"])
        self.assertEqual(filtered["package_count"], 8)
        self.assertEqual(filtered["duplicates"] + filtered["source_variants"], [])
        twins = self.cli("--root", "plugin", "--explain", "--name", "bridge", file="workspace")
        self.assertEqual(twins["duplicates"], [])
        self.assertEqual(len(twins["explanations"]), 1)
        self.assertEqual(twins["explanations"][0]["overlaps"], [])

    def test_invalid_options(self):
        for args, message in [
            (("--explain",), "requires --root"),
            (("--limit", "1"), "requires --explain"),
            (("--name", "codec@1.0.0"), "bare package name"),
        ]:
            self.assertIn(message, self.cli(*args, error=True))
