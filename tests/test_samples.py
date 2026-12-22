"""The demo must call the normal reports and emit exact, readable synthetic files."""

import json
from pathlib import Path
import subprocess
import sys
import unittest

from lockpaths.model import InputError, Lockfile
from lockpaths.samples import SAMPLES, read_sample

ROOT = Path(__file__).resolve().parents[1]


class SampleTests(unittest.TestCase):
    def cli(self, *args, error=False):
        result = subprocess.run(
            [sys.executable, "-B", "-S", "-m", "lockpaths", *args],
            capture_output=True, cwd=ROOT, timeout=15,
        )
        if error:
            self.assertEqual(result.returncode, 2)
            self.assertFalse(result.stdout)
            self.assertTrue(result.stderr)
            self.assertNotIn(b"Traceback", result.stderr)
        else:
            self.assertEqual(result.returncode, 0, result)
            self.assertFalse(result.stderr)
        return result.stdout

    def test_demo_reports_match_normal_entry_points(self):
        data = json.loads(self.cli("demo", "--json"))
        self.assertEqual(data["command"], "demo")
        self.assertEqual(data["schema_version"], 1)
        options = {"deps": [], "why": ["codec@1.0.0"], "duplicates": ["--explain"],
                   "diff": ["examples/after.lock", "--summary"]}
        self.assertEqual(list(data["reports"]), list(options))
        for command, values in options.items():
            report = json.loads(self.cli(command, "examples/before.lock", *values,
                                         "--root", "app", "--json"))
            self.assertEqual(report.pop("command"), command)
            report.pop("schema_version")
            self.assertEqual(data["reports"][command], report)
        self.assertNotIn(b".invalid", self.cli("demo", "--alias-sources", "--json"))

    def test_catalog_and_raw_bytes(self):
        catalog = json.loads(self.cli("demo", "--list", "--json"))["examples"]
        self.assertEqual([r["name"] for r in catalog], list(SAMPLES))
        for item in catalog:
            name = item["name"]
            self.assertTrue(item["description"])
            data = read_sample(name)
            self.assertEqual(data, (ROOT / "examples" / f"{name}.lock").read_bytes())
            self.assertTrue(Lockfile.from_bytes(data).dependencies)
        self.assertEqual(self.cli("demo", "--emit", "trial"), read_sample("trial"))

    def test_reject_unknown_or_conflicting_modes(self):
        with self.assertRaises(InputError):
            read_sample("../before")
        for flags in [("--list", "--emit", "trial"), ("--emit", "before", "--json"),
                      ("--emit", "before", "--alias-sources"), ("--emit", "../before")]:
            self.cli("demo", *flags, error=True)
