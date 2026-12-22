"""Consumer chronology, report bounds, selector scoping and per-slot evidence."""

from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from lockpaths.cli import main
from lockpaths.history import history
from lockpaths.model import InputError, Lockfile
from tools.benchmark_paths import changed_graph, layered_graph

DEMO = Path(__file__).resolve().parents[1] / "examples"
FILES = [DEMO / f"{name}.lock" for name in ("before", "trial", "after")]
A, B = [DEMO / f"routes-{suffix}.lock" for suffix in ("before", "after")]


class ConsumerHistoryTests(unittest.TestCase):
    def invoke(self, *args, code=0, text=False):
        out, err = StringIO(), StringIO()
        argv = ["history", *map(str, args)]
        if not text:
            argv.append("--json")
        with redirect_stdout(out), redirect_stderr(err):
            try:
                status = main(argv)
            except SystemExit as stop:
                status = stop.code
        self.assertEqual(status, code, (out.getvalue(), err.getvalue()))
        if code == 2:
            self.assertFalse(out.getvalue())
            self.assertTrue(err.getvalue())
            return err.getvalue()
        self.assertFalse(err.getvalue())
        return out.getvalue() if text else json.loads(out.getvalue())["route_history"]

    def test_whole_file_topology_and_stdin(self):
        options = ["--routes", "bits", "--consumers", "all", "--alias-sources"]
        with FILES[1].open(encoding="utf-8") as source, patch("sys.stdin", source):
            data = self.invoke(FILES[0], "-", FILES[2], *options, "--route-exit-code", code=1)
        self.assertNotIn(".invalid", json.dumps(data))
        self.assertEqual(data, self.invoke(*FILES, *options))
        self.assertEqual([r["consumer_count"] for r in data["snapshots"]], [6, 6, 5])
        self.assertEqual([r["count"] for r in data["snapshots"]], ["8", "7", "5"])
        self.assertEqual([r["max_distance"] for r in data["snapshots"]], [3, 3, 2])
        group = data["consumers"]
        self.assertEqual((group["total"], group["always_reaching"], group["continuous"]), (8, 4, 2))
        self.assertEqual(group["restored"], 0)
        self.assertEqual(sum(int(row["lost"]) for row in group["rows"]), int(data["totals"]["lost"]))
        self.assertEqual(sum(int(row["gained"]) for row in group["rows"]), int(data["totals"]["gained"]))
        self.assertFalse(any(row["selected_root"] for row in group["rows"]))

    def test_summary_and_row_limits_keep_all_counts(self):
        flags = [A, B, A, "--root", "studio", "--routes", "pixels", "--consumers", "all"]
        full = self.invoke(*flags, "--limit", "all")
        short = self.invoke(*flags, "--limit", 1)
        compact = self.invoke(*flags, "--summary")
        self.assertEqual((full["continuous"], full["restored"]), ("3", "2"))
        self.assertEqual(full["consumers"]["rows"][:1], short["consumers"]["rows"])
        root = short["consumers"]["rows"][0]
        self.assertTrue(root["selected_root"])
        self.assertEqual((root["first"], root["last"], root["present"]), (1, 3, 3))
        self.assertEqual((root["continuous"], root["restored"]), ("1", "1"))
        self.assertEqual(short["consumers"]["omitted"], 4)
        self.assertNotIn("rows", compact["consumers"])
        self.assertNotIn("witnesses", compact["net"])
        for key in ("total", "changed", "always_reaching", "continuous", "restored"):
            self.assertEqual(full["consumers"][key], short["consumers"][key])
            self.assertEqual(full["consumers"][key], compact["consumers"][key])
        self.assertIn("4 more consumers", self.invoke(*flags, "--limit", 1, text=True))
        self.assertIn("root)", self.invoke(*flags, text=True))

    def test_empty_and_missing_are_distinct(self):
        flags = ["--routes", "probe", "--consumers", "all"]
        data = self.invoke(*FILES, *flags)
        self.assertEqual([r["status"] for r in data["snapshots"]], ["absent", "present", "absent"])
        self.assertEqual([r["consumer_count"] for r in data["snapshots"]], [0, 2, 0])
        empty = self.invoke(*FILES, "--routes", "app", "--consumers", "all", "--route-exit-code")
        self.assertEqual(empty["consumers"]["total"], 0)
        self.assertEqual(empty["consumers"]["rows"], [])
        self.assertTrue(all(r["status"] == "present" for r in empty["snapshots"]))
        self.assertTrue(all(r["min_distance"] is None for r in empty["snapshots"]))
        self.assertFalse(empty["changed"])
        self.assertIsNone(empty["continuous_path"])

    def test_intermediate_only_and_same_named_root(self):
        for options in ((), ("--consumers", "local")):
            output = self.invoke(*FILES, "--root", "app", "--routes", "probe", *options, text=True)
            self.assertIn("only in intermediate builds", output)
            self.assertNotIn("restored the original", output)
        twins = DEMO / "sources.lock"
        args = [twins, twins, "--root", "model::local", "--routes", "model"]
        selected = self.invoke(*args, "--alias-sources")
        self.assertEqual(selected["continuous"], "1")
        self.assertEqual(selected["snapshots"][0]["target"]["source"], "registry+source-1")
        self.assertIn("ambiguous", self.invoke(*args, "--consumers", "all", code=2))

    def test_ambiguous_target_and_option_conflicts(self):
        for flags in [
            ("--consumers", "local"), ("--routes", "bits", "--consumers", "none"),
            ("--routes", "bits", "--consumers", "all", "--consumers", "local"),
            ("--consumers", "all", "--events"), ("--consumers", "entries", "--lifetimes"),
            ("--consumers", "entries", "--root", "app", "--table", "edges"),
            ("--routes", "codec", "--consumers", "all"),
            ("--routes", "bits", "--consumers", "all", "--target-at", 1, "absent"),
        ]:
            with self.subTest(flags=flags):
                self.assertTrue(self.invoke(*FILES, *flags, code=2))
        graph = Lockfile.load(FILES[0])
        with self.assertRaises(InputError):
            history([graph, graph], consumers="all")
        with self.assertRaises(InputError):
            history([graph, graph], routes="bits", consumers="bad")

    def test_application_and_terminal_pairing(self):
        routes = self.invoke(*FILES, "--root", "app", "--routes", "codec@1.0.0",
                             "--target-at", 2, "codec@3.0.0-beta.1", "--target-at", 3,
                             "codec@2.0.0", "--consumers", "all")
        self.assertEqual(routes["totals"]["target_changes"], 2)
        self.assertEqual(routes["continuous"], "0")
        self.assertEqual(routes["restored"], "4")
        self.assertEqual(routes["restored_path"][-1]["version"], "1.0.0")
        self.assertEqual(routes["consumers"]["restored"], 3)

    def test_very_deep_and_wide_counts(self):
        n = 1100
        k = n // 2
        before = Lockfile.from_bytes(layered_graph(n))
        after = Lockfile.from_bytes(changed_graph(n))
        data = history([before, after, before], "app", routes="sink", consumers="all", limit=2)
        result = data["route_history"]
        baseline = 3 * (1 << n) - 2
        removed = 3 * (1 << (n - 1)) - (1 << (n - k - 1))
        self.assertEqual(result["net"]["retained"], str(baseline))
        self.assertEqual(result["continuous"], str(baseline - removed))
        self.assertEqual(result["restored"], str(removed))
        self.assertEqual(result["consumers"]["omitted"], n * 2)
        self.assertEqual(result["consumers"]["always_reaching"], n * 2)
        self.assertEqual(result["consumers"]["changed"], k * 2 + 3)
        self.assertEqual(result["restored_path"][k + 1]["name"], f"b{k}")
        self.assertEqual(result["continuous_path"][k + 1]["name"], f"a{k}")
