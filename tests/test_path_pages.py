"""Exact integer route counts and late-page selection at the public entry point."""

import json
from pathlib import Path
import subprocess
import sys
import unittest

from lockpaths.cli import page_offset
from lockpaths.reports import decimal_count
from tools.benchmark_paths import layered_graph

ROOT = Path(__file__).resolve().parents[1]


class PageTests(unittest.TestCase):
    def cli(self, *flags, data=None, text=False, error=False, target="bits"):
        args = ["why", "-" if data is not None else "examples/before.lock", target, *flags]
        result = subprocess.run(
            [sys.executable, "-B", "-S", "-m", "lockpaths", *args,
             *([] if text else ["--json"])],
            cwd=ROOT, input=data, capture_output=True, timeout=15,
        )
        if error:
            self.assertEqual(result.returncode, 2)
            self.assertFalse(result.stdout)
            self.assertNotIn(b"Traceback", result.stderr)
            return result.stderr.decode()
        self.assertEqual(result.returncode, 0, result)
        self.assertFalse(result.stderr)
        return result.stdout.decode() if text else json.loads(result.stdout)

    def test_page_joins_and_zero_offset(self):
        baseline = self.cli()
        self.assertNotIn("shortest_count", baseline)
        first = self.cli("--count", "--limit", "2")
        second = self.cli("--offset", first["next_offset"], "--limit", "2")
        self.assertEqual((first["shortest_count"], first["offset"], first["next_offset"]),
                         ("3", "0", "2"))
        self.assertEqual(first["paths"] + second["paths"], baseline["paths"])
        self.assertIsNone(second["next_offset"])
        self.assertFalse(second["truncated"])
        self.assertEqual(self.cli("--offset", "0000", "--limit", "2"), first)
        self.assertIn("Continue with --offset 2", self.cli("--count", "--limit", "2", text=True))
        self.assertIn("No paths at this offset", self.cli("--offset", "3", text=True))

    def test_large_skip_and_exact_total_at_cli(self):
        size = 512
        total = 1 << size
        report = self.cli("--offset", str(total - 2), "--limit", "2", target="sink",
                          data=layered_graph(size))
        self.assertEqual(report["shortest_count"], str(total))
        paths = [[node["name"] for node in path] for path in report["paths"]]
        self.assertEqual(paths[1], ["app", *(f"b{i}" for i in range(size)), "sink"])
        self.assertEqual(paths[0][-2], f"a{size - 1}")
        self.assertEqual(paths[0][:-2], paths[1][:-2])
        self.assertIsNone(report["next_offset"])

    def test_count_after_exclusion_and_empty_page_mandatory(self):
        baseline = self.cli("--avoid", "capture", "--avoid", "preview", "--count", "--mandatory")
        empty = self.cli("--avoid", "capture", "--avoid", "preview", "--offset", "1", "--mandatory")
        self.assertEqual((empty["shortest_count"], empty["paths"], empty["distance"]), ("1", [], 3))
        self.assertEqual(empty["mandatory"], baseline["mandatory"])
        self.assertEqual([p["name"] for p in empty["mandatory"]["packages"]], ["export", "codec"])
        self.assertEqual(self.cli("--avoid", "capture", "--avoid", "preview", "--avoid", "export",
                                  "--count")["shortest_count"], "0")

    def test_decimal_strings_beyond_usual_conversion_limits(self):
        n = 1 << 16000
        text = decimal_count(n)
        self.assertEqual(len(text), 4817)
        self.assertEqual(page_offset(text), n)
        self.assertEqual(self.cli("--offset", text)["offset"], text)
        for token in ("-1", "2.5", "1e6", "+2", "x", "1_2"):
            self.assertIn("--offset", self.cli("--offset", token, error=True))
