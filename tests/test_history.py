"""Ordered build sequences, reversions, temporary IDs and scoped timelines."""

import gc
import json
from pathlib import Path
import subprocess
import sys
import unittest
import weakref

from lockpaths.history import history
from lockpaths.model import Lockfile

ROOT = Path(__file__).resolve().parents[1]
FIRST, TRIAL, LAST = ("examples/before.lock", "examples/trial.lock", "examples/after.lock")


class HistoryTests(unittest.TestCase):
    def cli(self, *args, code=0, text=False):
        proc = subprocess.run(
            [sys.executable, "-B", "-S", "-m", "lockpaths", "history", *args,
             *([] if text else ["--json"])],
            cwd=ROOT, capture_output=True, encoding="utf-8", timeout=20,
        )
        self.assertEqual(proc.returncode, code, (proc.stdout, proc.stderr))
        if code == 2:
            self.assertFalse(proc.stdout)
            self.assertNotIn("Traceback", proc.stderr)
            return proc.stderr
        return proc.stdout if text else json.loads(proc.stdout)

    def test_rollback_reports_net_zero_but_changes_occurred(self):
        data = self.cli(FIRST, LAST, FIRST, "--root", "app", "--exit-code", code=1)
        self.assertTrue(data["changed"])
        self.assertFalse(data["net"]["changed"])
        self.assertTrue(data["returned_to_baseline"])
        self.assertEqual(sum(data["net"]["counts"].values()), 0)
        self.assertEqual(data["totals"]["edges_added"], 8)
        self.assertEqual(data["totals"]["edges_removed"], 8)
        self.assertEqual([p["name"] for p in data["transient"]], ["stamp"])
        self.assertEqual([p["name"] for p in data["reintroduced"]], ["codec", "stamp"])
        self.assertIn("Returned to baseline", self.cli(FIRST, LAST, FIRST, text=True))

    def test_preview_and_aliased_source_trajectory(self):
        data = self.cli(FIRST, TRIAL, LAST, "--root", "app", "--trace", "stamp",
                        "--trace", "codec", "--trace", "stamp", "--alias-sources")
        self.assertNotIn(".invalid", json.dumps(data))
        self.assertEqual([p["name"] for p in data["transient"]], ["codec", "probe"])
        self.assertEqual([p["name"] for p in data["reintroduced"]], ["export"])
        self.assertEqual([s["packages"] for s in data["snapshots"]], [8, 7, 7])
        self.assertEqual([s["duplicate_names"] for s in data["snapshots"]], [1, 1, 0])
        self.assertEqual([s["index"] for s in data["snapshots"]], [1, 2, 3])
        self.assertEqual(data["transient_count"], 2)
        self.assertEqual(data["reintroduced_count"], 1)
        stamp, codec = data["traces"]
        snapshots = stamp["snapshots"]
        self.assertEqual([s["state"] for s in snapshots], ["present", "absent", "present"])
        self.assertNotEqual(snapshots[0]["packages"][0]["source"], snapshots[2]["packages"][0]["source"])
        beta = codec["snapshots"][1]["packages"][1]
        self.assertEqual(beta["version"], "3.0.0-beta.1")
        self.assertEqual([p["name"] for p in beta["path"]], ["app", "preview", "probe", "codec"])

    def test_no_change_and_invalid_inputs(self):
        data = self.cli(TRIAL, TRIAL, "--summary", "--exit-code")
        self.assertFalse(data["changed"])
        self.assertFalse(data["returned_to_baseline"])
        self.assertNotIn("transient", data)
        self.assertEqual(sum(data["totals"].values()), 0)
        self.assertIn("at least two", self.cli(FIRST, code=2))
        self.assertIn("snapshot 2", self.cli(FIRST, TRIAL, "--root", "export", code=2))
        self.assertIn("name", self.cli(FIRST, TRIAL, "--trace", "codec@1.0.0", code=2))
        self.assertIn("missing.lock", self.cli(FIRST, TRIAL, "missing.lock", code=2))

    def test_single_pass_and_bounded_graph_retention(self):
        refs = []

        def stream():
            for i in range(22):
                if i % 5 == 4:
                    gc.collect()
                    self.assertLessEqual(sum(r() is not None for r in refs), 3)
                graph = Lockfile.load(ROOT / (TRIAL if i % 2 else FIRST))
                refs.append(weakref.ref(graph))
                yield graph

        data = history(stream(), "app", trace=["codec"])
        self.assertEqual(len(data["snapshots"]), 22)
        self.assertEqual(len(data["transitions"]), 21)
        self.assertEqual(len(refs), 22)
