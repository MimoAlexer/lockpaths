"""Tree presentation, traversal limits and shortest-depth expansion."""

import json
import os
from pathlib import Path
import subprocess
import sys
import unittest

from lockpaths.model import Lockfile
from lockpaths.tree import tree

ROOT = Path(__file__).resolve().parents[1]


class TreeTests(unittest.TestCase):
    def cli(self, *flags, file="examples/detours.lock", code=0, encoding="utf-8"):
        result = subprocess.run(
            [sys.executable, "-B", "-S", "-m", "lockpaths", "tree", file, *flags],
            env=dict(os.environ, PYTHONIOENCODING=encoding), cwd=ROOT, timeout=20,
            capture_output=True, encoding=encoding,
        )
        self.assertEqual(result.returncode, code, (result.stdout, result.stderr))
        if code:
            self.assertFalse(result.stdout)
            self.assertNotIn("Traceback", result.stderr)
            return result.stderr
        self.assertFalse(result.stderr)
        return result.stdout

    def test_cycle_and_shorter_parent_later_in_display(self):
        data = json.loads(self.cli("--json"))
        self.assertEqual(len(data["rows"]), 11)
        wires = [r for r in data["rows"] if r["package"]["name"] == "wire"]
        # bulk -> adapter appears before fast, but is one hop longer.
        self.assertEqual([(r["kind"], r["depth"]) for r in wires], [("shared", 4), ("package", 3)])
        cycle, = [r for r in data["rows"] if r["kind"] == "cycle"]
        self.assertEqual(cycle["package"]["name"], "bulk")
        self.assertEqual(cycle["parent"]["name"], "adapter")
        self.assertFalse(data["truncated"])

    def test_unicode_ascii_and_auto_fallback(self):
        text = self.cli()
        self.assertIn("└── gateway@1.0.0", text)
        self.assertIn("bulk@1.0.0 [cycle]", text)
        self.assertIn("wire@1.0.0 [shared]", text)
        plain = self.cli("--ascii")
        self.assertTrue(plain.isascii())
        self.assertIn("\\-- gateway@1.0.0", plain)
        self.assertEqual(self.cli(encoding="ascii"), plain)

    def test_limit_is_exact(self):
        data = json.loads(self.cli("--depth", "0", "--json"))
        self.assertEqual(len(data["rows"]), 1)
        self.assertEqual(data["rows"][0]["hidden_children"], 1)
        self.assertEqual((data["omitted_packages"], data["omitted_edges"]), (7, 10))
        exactly = json.loads(self.cli("--limit", "11", "--json"))
        self.assertFalse(exactly["truncated"])
        limited = json.loads(self.cli("--limit", "3", "--json"))
        self.assertEqual(limited["omitted_edges"], 8)
        self.assertTrue(limited["truncated"])
        self.assertIn("omitted", self.cli("--depth", "1"))
        self.assertEqual(self.cli("--depth", "all", "--limit", "all"), self.cli())
        for bad in (("--depth", "-1"), ("--limit", "0"), ("--depth", "xx")):
            self.assertIn(bad[0], self.cli(*bad, code=2))

    def test_reverse_tree_uses_scoped_parents(self):
        args = ("--root", "viewer", "--invert", "wire", "--json")
        data = json.loads(self.cli(*args, file="examples/consumers.lock"))
        self.assertEqual(data["direction"], "reverse")
        self.assertEqual(data["start"]["version"], "1.0.0")
        self.assertEqual({r["package"]["name"] for r in data["rows"]},
                         {"wire", "packet", "adapter", "viewer"})
        whole = self.cli("--invert", "wire@1.0.0", file="examples/consumers.lock")
        self.assertIn("collector@", whole)
        self.assertIn("outside", self.cli("--root", "other", "--invert", "wire@1.0.0",
                                          file="examples/consumers.lock", code=2))

    def test_long_chain_and_wide_tree_are_iterative(self):
        graph = Lockfile({"package": [
            {"name": f"row{i}", "version": "1.0.0", "dependencies": [f"row{i+1}"] if i < 2300 else []}
            for i in range(2301)
        ]})
        full = tree(graph, graph.select("row0"))
        self.assertEqual(full["rows"][-1]["depth"], 2300)
        reverse = tree(graph, None, invert=graph.select("row2300"), limit=10)
        self.assertEqual(reverse["omitted_packages"], 2291)
        self.assertEqual(reverse["omitted_edges"], 2291)
