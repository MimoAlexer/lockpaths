"""Targeted two-snapshot reports through the installed command interface."""

import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAIR = ("examples/split-before.lock", "examples/split-after.lock")


class TraceTests(unittest.TestCase):
    def diff(self, *flags, files=PAIR, code=0, text=False):
        arguments = [sys.executable, "-B", "-S", "-m", "lockpaths", "diff", *files, *flags]
        if not text:
            arguments.append("--json")
        proc = subprocess.run(arguments, cwd=ROOT, encoding="utf-8", capture_output=True, timeout=20)
        self.assertEqual(proc.returncode, code, (proc.stderr, proc.stdout))
        if code == 2:
            self.assertFalse(proc.stdout)
            self.assertNotIn("Traceback", proc.stderr)
            return proc.stderr
        return proc.stdout if text else json.loads(proc.stdout)

    def test_scope_movement_distinct_from_removal(self):
        data = self.diff("--trace", "old-map", "--trace", "spell", "--trace", "mapper",
                         "--trace", "spell", "--root", "app", "--summary")
        self.assertTrue(data["changed"])
        self.assertNotIn("edges_added", data)
        self.assertEqual(len(data["traces"]), 3)
        records = {item["name"]: item for item in data["traces"]}
        self.assertEqual(records["old-map"]["after"]["state"], "absent")
        self.assertEqual(records["spell"]["after"]["state"], "outside_scope")
        self.assertEqual(records["mapper"]["before"]["state"], "absent")
        self.assertEqual(records["mapper"]["after"]["state"], "present")
        self.assertEqual(records["spell"]["after"]["outside_scope"][0]["version"], "1.0.0")
        self.assertEqual(records["spell"]["consumer_changes"][0]["after"], [])

    def test_single_parent_changes_version_and_path(self):
        full = self.diff("--root", "app", "--trace", "codec")
        trace, = full["traces"]
        before, = trace["before"]["packages"]
        after, = trace["after"]["packages"]
        self.assertEqual([p["name"] for p in before["path"]], ["app", "view", "codec"])
        self.assertEqual(after["path"][-1]["version"], "2.0.0")
        self.assertEqual(after["role"], "transitive")
        self.assertEqual(after["distance"], 2)
        self.assertEqual(before["required_by"], [before["path"][1]])
        self.assertEqual(after["dependencies"], [])
        consumer, = trace["consumer_changes"]
        self.assertEqual(consumer["consumer"]["name"], "view")
        self.assertEqual(consumer["before"], [before["path"][-1]])
        self.assertEqual(consumer["after"], [after["path"][-1]])
        self.assertEqual({k: len(full[k]) for k in full["counts"]}, full["counts"])

    def test_unrooted_whole_file_and_unknown_name(self):
        report = self.diff("--summary", "--trace", "codec", "--trace", "absent",
                           "--exit-code", code=1)
        grouped = {item["name"]: item for item in report["traces"]}
        self.assertEqual(grouped["absent"]["before"]["state"], "absent")
        self.assertEqual(grouped["absent"]["after"]["state"], "absent")
        self.assertEqual(len(grouped["codec"]["consumer_changes"]), 2)
        for p in grouped["codec"]["before"]["packages"]:
            self.assertIsNone(p["role"])
            self.assertIsNone(p["distance"])
            self.assertIsNone(p["path"])
        self.assertEqual(report["counts"]["version_changes"], 0)

    def test_self_comparison_and_trace_of_root(self):
        same = self.diff("--trace", "app", "--root", "app", "--summary", "--exit-code",
                         files=(PAIR[0], PAIR[0]))
        self.assertFalse(same["changed"])
        self.assertEqual(sum(same["counts"].values()), 0)
        trace, = same["traces"]
        self.assertEqual(trace["consumer_changes"], [])
        root, = trace["before"]["packages"]
        self.assertEqual(root["role"], "root")
        self.assertEqual(root["distance"], 0)
        self.assertEqual(root["path"], [same["before"]["root"]])

    def test_git_pin_change_and_deterministic_tie(self):
        data = self.diff("--trace", "stamp", "--trace", "bits", "--root", "app",
                         files=("examples/before.lock", "examples/after.lock"))
        traces = {item["name"]: item for item in data["traces"]}
        stamp, = traces["stamp"]["consumer_changes"]
        self.assertNotEqual(stamp["before"][0]["source"], stamp["after"][0]["source"])
        before, = traces["bits"]["before"]["packages"]
        self.assertEqual(before["path"][1]["name"], "capture")
        self.assertEqual(traces["bits"]["after"]["packages"][0]["role"], "direct")

    def test_trace_text_and_validation(self):
        out = self.diff("--summary", "--trace", "codec", "--root", "app", text=True)
        self.assertIn("Trace codec", out)
        self.assertIn("view@1.0.0: codec@1.0.0 -> codec@2.0.0", out)
        self.assertNotIn("old-map@", out)
        self.assertIn("name", self.diff("--trace", "codec@1.0.0", code=2))
