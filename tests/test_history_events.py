"""CLI behavior for chronological changes and individually selected roots."""

import gc
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch
import weakref

from lockpaths import comparison
from lockpaths.history import history
from lockpaths.model import InputError, Lockfile
from tools.benchmark_history import graph


ROOT = Path(__file__).resolve().parents[1]
A, B = "examples/suite.lock", "examples/suite-next.lock"
FILES = (A, B, A)
SELECT = ("--root", "desktop", "--root-at", "2", "client")
CODECS = ("examples/before.lock", "examples/trial.lock", "examples/after.lock")


class HistoryEventTests(unittest.TestCase):
    def cli(self, *flags, files=FILES, raw=False, status=0, data=None):
        invocation = [sys.executable, "-B", "-S", "-m", "lockpaths", "history", *files, *flags]
        if not raw:
            invocation.append("--json")
        result = subprocess.run(invocation, cwd=ROOT, capture_output=True, input=data, timeout=30)
        self.assertEqual(result.returncode, status, (result.stdout[:800], result.stderr))
        if status == 2:
            self.assertNotIn(b"Traceback", result.stderr)
            self.assertFalse(result.stdout)
            return result.stderr.decode()
        self.assertFalse(result.stderr)
        return result.stdout.decode() if raw else json.loads(result.stdout)

    def test_renamed_application_step_order_and_filtered_events(self):
        events = self.cli(*SELECT, "--events", "--name", "store", "--exit-code", status=1)
        self.assertTrue(events["returned_to_baseline"])
        self.assertEqual([r["root"]["name"] for r in events["snapshots"]],
                         ["desktop", "client", "desktop"])
        view = events["events"]
        self.assertEqual((view["total"], view["omitted"]), (4, 0))
        self.assertEqual([(r["step"], r["kind"]) for r in view["rows"]],
                         [(1, "edges_removed"), (1, "role_changes"),
                          (2, "edges_added"), (2, "role_changes")])
        self.assertEqual(view["rows"][1]["change"]["after"], "transitive")
        self.assertEqual(view["rows"][-1]["change"]["after"], "direct")
        self.assertNotIn("transient", events)
        rendered = self.cli(*SELECT, "--events", "--name", "store", raw=True)
        self.assertIn("[2 -> 3] role store@0.3.0  transitive -> direct", rendered)

    def test_root_at_accepts_explicit_coverage_and_pipe(self):
        coverage = ("--root-at", "2", "client", "--root-at", "3", "desktop",
                    "--root-at", "1", "desktop")
        expected = self.cli(*SELECT, "--events", "--limit", "all", "--trace", "store")
        same = self.cli(*coverage, "--events", "--limit", "all", "--trace", "store")
        self.assertEqual(expected, same)
        piped = self.cli(*SELECT, "--events", "--limit", "all", "--trace", "store",
                         files=(A, "-", A), data=(ROOT / B).read_bytes())
        self.assertEqual(piped["events"], same["events"])
        self.assertEqual(piped["traces"], same["traces"])
        self.assertEqual(piped["snapshots"][1]["file"], "<stdin>")
        root_changes = [r for r in same["events"]["rows"] if r["kind"] == "root_changes"]
        self.assertEqual(len(root_changes), 2)
        self.assertEqual(root_changes[0]["change"]["before"], root_changes[1]["change"]["after"])
        self.assertEqual(same["events"]["total"], sum(same["totals"].values()) + 2)
        for kind, total in same["totals"].items():
            self.assertEqual(same["events"]["counts"][kind], total)

    def test_root_at_in_other_views_preserves_exact_ids(self):
        scoped = self.cli(*SELECT, "--lifetimes", "--name", "client", "--name", "desktop")
        rows = scoped["lifetimes"]["packages"]["rows"]
        self.assertEqual([(row["package"]["name"], row["state"]) for row in rows],
                         [("desktop", "interrupted"), ("client", "transient")])
        standard = self.cli(*SELECT, "--trace", "store")
        self.assertEqual(standard["transient"][0]["name"], "client")
        paths = standard["traces"][0]["snapshots"]
        self.assertEqual([p["name"] for p in paths[1]["packages"][0]["path"]],
                         ["client", "engine", "store"])

    def test_global_limit_summaries_and_aliases(self):
        options = ("--events", "--name", "codec", "--name", "stamp", "--alias-sources")
        full = self.cli(*options, "--limit", "all", files=CODECS)
        self.assertNotIn(".invalid", json.dumps(full))
        self.assertNotIn("https://", self.cli(*options, "--limit", "all", files=CODECS, raw=True))
        self.assertIn("git+source-1", json.dumps(full))
        short = self.cli(*options, "--limit", "2", files=CODECS)["events"]
        self.assertEqual(short["rows"], full["events"]["rows"][:2])
        self.assertEqual(short["omitted"], full["events"]["total"] - 2)
        summary = self.cli(*options, "--summary", files=CODECS)["events"]
        self.assertEqual(summary["counts"], short["counts"])
        self.assertEqual(summary["rows"], [])
        self.assertEqual(summary["omitted"], summary["total"])
        filtered = self.cli(*options[:1], "--name", "unseen", files=CODECS)
        self.assertTrue(filtered["changed"])
        self.assertEqual(filtered["events"]["total"], 0)

    def test_limited_history_allocates_only_requested_event_rows(self):
        inputs = [graph(80, x) for x in (True, False)]
        refs = []

        def stream():
            for i in range(15):
                if i > 3:
                    gc.collect()
                    self.assertLessEqual(sum(ref() is not None for ref in refs), 3)
                build = Lockfile.from_bytes(inputs[i % 2])
                refs.append(weakref.ref(build))
                yield build

        # A wrapping Mock retains every delta in its call_args_list. Count
        # allocations without keeping either of the input graphs alive.
        render = comparison._record
        allocated = 0

        def tracked(*args):
            nonlocal allocated
            allocated += 1
            return render(*args)

        with patch("lockpaths.comparison._record", new=tracked):
            data = history(stream(), "app", events=True, limit=2)
        self.assertEqual(allocated, 2)
        gc.collect()
        self.assertTrue(all(ref() is None for ref in refs))
        self.assertEqual(data["events"]["total"], 80 * 14)
        self.assertEqual(data["events"]["omitted"], 80 * 14 - 2)
        with patch("lockpaths.comparison._record", side_effect=AssertionError("summary expanded rows")):
            counts = history(stream(), "app", events=True, summary=True)
        self.assertEqual(data["events"]["counts"], counts["events"]["counts"])

    def test_bad_indices_and_incompatible_views(self):
        for flags, reason in (
            (("--root-at", "1", "desktop"), "snapshot 2"),
            (("--root-at", "4", "client"), "from 1 to 3"),
            (("--root-at", "0", "client"), "from 1 to 3"),
            (("--root-at", "1.5", "client"), "from 1 to 3"),
            ((*SELECT, "--root-at", "02", "client"), "more than once"),
            (("--root", "desktop", "--root-at", "2", "missing"), "snapshot 2"),
            (("--events", "--lifetimes"), "not allowed"),
        ):
            with self.subTest(flags=flags):
                self.assertIn(reason, self.cli(*flags, status=2))
        files = [Lockfile.load(ROOT / file) for file in FILES]
        for opts in ({"root_at": {0: "x"}}, {"root_at": {True: "x"}}, {"root_at": {1: "desktop"}},
                     {"root": "desktop", "root_at": {2: "client", 5: "client"}},
                     {"events": True, "lifetimes": True}):
            with self.subTest(options=opts), self.assertRaises(InputError):
                history(files, **opts)
