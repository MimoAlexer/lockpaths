"""Acceptance tests for streaming chain continuity and position events."""

from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import unittest

from lockpaths.cli import main
from lockpaths.history import history
from lockpaths.model import Lockfile
from tools.benchmark_paths import changed_graph, layered_graph


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
ALBUM = ("layers", "layers-next", "layers")


class OrderHistoryTests(unittest.TestCase):
    def cli(self, *args, files=ALBUM, status=0, text=False):
        out, err = StringIO(), StringIO()
        argv = ["history", *(str(EXAMPLES / f"{file}.lock") for file in files), *map(str, args)]
        with redirect_stdout(out), redirect_stderr(err):
            try:
                code = main(argv if text else argv + ["--json"])
            except SystemExit as exc:
                code = exc.code
        self.assertEqual(code, status, (args, err.getvalue()))
        if status == 2:
            self.assertFalse(out.getvalue())
            self.assertNotIn("Traceback", err.getvalue())
            return err.getvalue()
        self.assertFalse(err.getvalue())
        return out.getvalue() if text else json.loads(out.getvalue())

    def test_rollback_has_chain_events_for_an_unchanged_position(self):
        args = ("--root", "album", "--order", "--order-exit-code", "--name", "export")
        data = self.cli(*args, status=1)["order_history"]
        self.assertEqual((data["continuous"], data["restored"]), ("1", "1"))
        self.assertEqual(data["net"]["retained"], "2")
        self.assertFalse(data["net"]["changed"])
        self.assertTrue(data["returned_to_baseline"])
        self.assertEqual(data["changed_steps"], 2)
        self.assertEqual(data["totals"]["states"]["later"], 1)
        self.assertEqual(data["totals"]["states"]["earlier"], 1)
        log = data["events"]
        self.assertEqual((log["total"], log["matching"], log["omitted"]), (12, 2, 0))
        for index, row in enumerate(log["rows"], 1):
            self.assertEqual((row["from"], row["to"]), (index, index + 1))
            self.assertEqual(row["state"], "unchanged")
            self.assertEqual(row["fields"], [])
            self.assertEqual([row[k] for k in ("lost", "retained", "gained")], ["1", "0", "1"])
        partial = self.cli(*args, "--limit", 1, status=1)["order_history"]
        self.assertEqual(partial["events"]["rows"], log["rows"][:1])
        self.assertEqual(partial["events"]["omitted"], 1)
        self.assertEqual(data["totals"], partial["totals"])
        compact = self.cli(*args, "--summary", status=1)["order_history"]
        self.assertEqual(compact["events"], {"matching": 2, "total": 12, "omitted": 2})
        self.assertEqual(data["net"], compact["net"])
        text = self.cli(*args, "--limit", 1, status=1, text=True)
        self.assertIn("1 more event (use --limit all)", text)
        self.assertIn("Continuous longest chains 1 | restored 1", text)

    def test_filters_and_trace_are_independent(self):
        args = ("--order", "--name", "missing", "--trace", "codec", "--alias-sources",
                "--root", "app", "--order-exit-code")
        data = self.cli(*args, files=("before", "trial", "after"), status=1)
        self.assertNotIn(".invalid", json.dumps(data))
        self.assertEqual(len(data["traces"][0]["snapshots"]), 3)
        self.assertEqual(data["order_history"]["events"]["matching"], 0)
        self.assertGreater(data["order_history"]["events"]["total"], 0)
        data = self.cli("--order", "--name", "album", "--name", "album", "--root", "album")
        events = data["order_history"]["events"]
        self.assertEqual(events["matching"], 2)
        self.assertEqual(events["rows"][0]["after"]["package"]["version"], "1.1.0")

    def test_unchanged_and_conflicting_options(self):
        same = self.cli("--order", "--order-exit-code", files=("layers", "layers"))["order_history"]
        self.assertEqual((same["continuous"], same["restored"]), ("2", "0"))
        self.assertFalse(same["changed"])
        self.assertFalse(same["returned_to_baseline"])
        self.assertEqual(same["events"]["total"], 0)
        self.assertIn("--order-exit-code requires --order", self.cli("--order-exit-code", status=2))
        for args in (("--cycles",), ("--events",), ("--lifetimes",), ("--routes", "parser"),
                     ("--table", "edges"), ("--name", "bad!"), ("--cycle-exit-code",),
                     ("--route-exit-code",), ("--order-exit-code", "--exit-code")):
            self.cli("--order", *args, status=2)

    def test_alternating_deep_graph_and_limited_events(self):
        n = 720
        a = Lockfile.from_bytes(layered_graph(n))
        b = Lockfile.from_bytes(changed_graph(n))
        report = history(iter([a, b, a, b, a]), "app", order=True, names=["sink"], limit=1)
        data = report["order_history"]
        self.assertEqual(data["changed_steps"], 4)
        self.assertEqual(data["totals"]["lost"], str(4*2**(n-1)))
        self.assertEqual(data["totals"]["gained"], str(4*2**(n-1)))
        self.assertEqual(data["continuous"], str(2**(n-1)))
        self.assertEqual(data["restored"], data["continuous"])
        self.assertEqual(data["events"]["matching"], 4)
        self.assertEqual(data["events"]["omitted"], 3)
        self.assertEqual(data["events"]["total"], 4*(2*n+2))
        self.assertEqual(data["events"]["rows"][0]["retained"], data["continuous"])
