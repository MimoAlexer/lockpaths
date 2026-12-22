"""The public command, including its stdout, stderr and exit statuses."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BEFORE = "examples/before.lock"
AFTER = "examples/after.lock"
WORKSPACE = "examples/workspace.lock"


class CommandTests(unittest.TestCase):
    def invoke(self, *args, code=0):
        result = subprocess.run(
            [sys.executable, "-B", "-S", "-m", "lockpaths", *args], cwd=ROOT,
            capture_output=True, encoding="utf-8", timeout=10,
        )
        self.assertEqual(result.returncode, code, (args, result.stderr, result.stdout))
        if code == 2:
            self.assertFalse(result.stdout)
            self.assertTrue(result.stderr.strip())
            self.assertNotIn("Traceback", result.stderr)
            return result.stderr
        self.assertFalse(result.stderr)
        return result.stdout

    def test_json_envelope_and_defaults(self):
        report = json.loads(self.invoke("deps", BEFORE, "--json"))
        self.assertEqual(report["command"], "deps")
        self.assertEqual(report["schema_version"], 1)
        self.assertEqual(report["root"]["name"], "app")
        self.assertEqual(len(report["direct"]), 3)
        self.assertEqual(len(report["transitive"]), 4)
        self.assertEqual(report["outside_scope"], 0)

    def test_roots_and_selector_guidance(self):
        self.assertIn("use --root", self.invoke("roots", WORKSPACE))
        self.assertIn("--root", self.invoke("deps", WORKSPACE, code=2))
        msg = self.invoke("why", BEFORE, "codec", "--json", code=2)
        self.assertIn("codec@1.0.0", msg)
        self.assertIn("codec@2.0.0", msg)
        self.assertIn("No path", self.invoke("why", WORKSPACE, "bridge::local", "--root", "editor"))
        msg = self.invoke("why", WORKSPACE, "missing", "--root", "editor", code=2)
        self.assertIn("unknown", msg)

    def test_demo_output_and_limit(self):
        expected = (
            "app@0.4.0 -> codec@1.0.0\n"
            "Required by: capture@0.8.0, export@0.6.0\n"
            "Shortest paths (depth 2)\n"
            "  app@0.4.0 -> capture@0.8.0 -> codec@1.0.0\n"
            "  app@0.4.0 -> export@0.6.0 -> codec@1.0.0\n"
        )
        self.assertEqual(self.invoke("why", BEFORE, "codec@1.0.0"), expected)
        limited = self.invoke("why", BEFORE, "codec@1.0.0", "--limit", "1")
        self.assertIn("More shortest paths", limited)
        for limit in ("0", "-1", "x", "1001", "9223372036854775807"):
            error = self.invoke("why", BEFORE, "bits", "--limit", limit, code=2)
            self.assertIn("expected an integer from 1 to 1000", error)
            self.assertNotIn("positive_limit", error)

    def test_diff_exit_codes_and_renamed_roots(self):
        flags = ("--exit-code", "--json")
        self.assertFalse(json.loads(self.invoke("diff", BEFORE, BEFORE, *flags))["changed"])
        self.assertTrue(json.loads(self.invoke("diff", BEFORE, AFTER, *flags, code=1))["changed"])
        report = self.invoke("diff", WORKSPACE, WORKSPACE, "--root", "editor",
                             "--after-root", "plugin", "--json")
        self.assertEqual(json.loads(report)["after"]["root"]["name"], "plugin")
        self.assertIn("requires --root", self.invoke("diff", BEFORE, AFTER, "--after-root",
                                                     "app", code=2))

    def test_failures_are_actionable(self):
        with tempfile.TemporaryDirectory(prefix="two words ") as temp:
            path = Path(temp) / "Cargo.lock"
            self.assertIn("Cargo.lock", self.invoke("deps", path, code=2))
            for content in (b"[[package]", b"\xff", b"version=5", b"package=[]"):
                path.write_bytes(content)
                self.assertIn("Cargo.lock", self.invoke("deps", path, "--json", code=2))
