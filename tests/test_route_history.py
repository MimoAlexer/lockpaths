"""Chronological path comparisons, target selection, gaps and exponential ties."""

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


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
DEMO = [EXAMPLES / f"{name}.lock" for name in ("before", "trial", "after")]
A, B = [EXAMPLES / f"routes-{side}.lock" for side in ("before", "after")]


class RouteHistoryTests(unittest.TestCase):
    def cli(self, *args, code=0, text=False):
        out, err = StringIO(), StringIO()
        argv = ["history", *map(str, args)]
        if not text:
            argv.append("--json")
        with redirect_stdout(out), redirect_stderr(err):
            try:
                result = main(argv)
            except SystemExit as stop:
                result = stop.code
        self.assertEqual(result, code, (out.getvalue(), err.getvalue()))
        if code == 2:
            self.assertFalse(out.getvalue())
            self.assertTrue(err.getvalue())
            return err.getvalue()
        self.assertFalse(err.getvalue())
        return out.getvalue() if text else json.loads(out.getvalue())

    def test_rollback_and_interrupted_route(self):
        flags = [A, B, A, "--root", "studio", "--routes", "pixels", "--route-exit-code"]
        data = self.cli(*flags, code=1)["route_history"]
        self.assertTrue(data["returned_to_baseline"])
        self.assertEqual((data["continuous"], data["restored"]), ("1", "1"))
        self.assertEqual(data["continuous_path"][1]["name"], "camera")
        self.assertEqual(data["restored_path"][1]["name"], "editor")
        self.assertEqual(data["totals"], {"lost": "2", "gained": "2", "target_changes": 0})
        self.assertEqual(data["changed_steps"], 2)
        self.assertIn("Continuous 1 | restored 1", self.cli(*flags, code=1, text=True))
        short = self.cli(*flags, "--summary", code=1)["route_history"]
        self.assertNotIn("witnesses", short["net"])
        self.assertNotIn("witnesses", short["transitions"][0])
        self.assertNotIn("restored_path", short)
        self.assertEqual(short["totals"], data["totals"])

    def test_separate_route_and_graph_status(self):
        flags = [DEMO[0], DEMO[2], "--root", "app", "--routes", "stamp", "--alias-sources"]
        graph = self.cli(*flags, "--exit-code", code=1)
        self.assertEqual(self.cli(*flags, "--route-exit-code"), graph)
        routes = graph["route_history"]
        self.assertTrue(graph["changed"])
        self.assertFalse(routes["changed"])
        self.assertTrue(routes["transitions"][0]["target_changed"])
        self.assertEqual(routes["totals"]["target_changes"], 1)
        self.assertEqual(routes["continuous"], "1")
        self.assertNotIn(".invalid", json.dumps(graph))

    def test_explicit_later_target_only(self):
        flags = [*DEMO, "--root", "app", "--routes", "codec@1.0.0", "--target-at", 2,
                 "codec@3.0.0-beta.1", "--target-at", 3, "codec@2.0.0", "--trace", "export"]
        data = self.cli(*flags)
        self.assertEqual(data["traces"][0]["name"], "export")
        routes = data["route_history"]
        self.assertEqual([r["count"] for r in routes["snapshots"]], ["2", "1", "3"])
        self.assertEqual(routes["continuous"], "0")
        self.assertEqual(routes["restored"], "2")
        self.assertEqual(routes["net"]["gained"], "1")
        self.assertEqual(routes["totals"]["target_changes"], 2)
        self.assertFalse(routes["returned_to_baseline"])

    def test_absence_gap_reappearance_and_stdin(self):
        with DEMO[1].open(encoding="utf-8") as stream, patch("sys.stdin", stream):
            result = self.cli(DEMO[0], "--routes", "export", "-", DEMO[2], "--root", "app",
                              "--route-exit-code", code=1)
        self.assertEqual(result["snapshots"][1]["file"], "<stdin>")
        timeline = result["route_history"]
        self.assertEqual([r["status"] for r in timeline["snapshots"]], ["present", "absent", "present"])
        self.assertEqual([s["state"] for s in timeline["transitions"]], ["removed", "added"])
        self.assertTrue(timeline["returned_to_baseline"])
        self.assertFalse(result["returned_to_baseline"])
        self.assertEqual(timeline["restored"], "1")
        missing = self.cli(*DEMO, "--routes", "codec@1.0.0", "--root", "app")["route_history"]
        self.assertEqual(missing["transitions"][1]["state"], "unavailable")
        self.assertIsNone(missing["continuous_path"])

    def test_route_target_overrides_can_change_a_static_graph(self):
        data = self.cli(DEMO[0], DEMO[0], "--root", "app", "--routes", "codec@1.0.0",
                        "--target-at", 2, "codec@2.0.0", "--route-exit-code", code=1)
        self.assertFalse(data["changed"])
        self.assertTrue(data["route_history"]["changed"])

    def test_layered_graph_counts_and_late_witness(self):
        n = 1150
        first = Lockfile.from_bytes(layered_graph(n))
        changed = Lockfile.from_bytes(changed_graph(n))
        data = history((first, changed, first), "app", routes="sink")["route_history"]
        self.assertEqual((data["continuous"], data["restored"]), (str(1 << (n - 1)),) * 2)
        self.assertEqual(data["net"]["retained"], str(1 << n))
        self.assertEqual(len(data["restored_path"]), n + 2)
        self.assertEqual(data["restored_path"][n // 2 + 1]["name"], f"b{n // 2}")
        self.assertEqual(data["continuous_path"][n // 2 + 1]["name"], f"a{n // 2}")
        self.assertEqual(data["transitions"][0]["witnesses"]["gained"][n // 2 + 1]["name"],
                         f"c{n // 2}")

    def test_input_boundaries(self):
        args = [*DEMO, "--root", "app"]
        valid = [*args, "--routes", "bits"]
        for extra in [
            ("--target-at", 0, "bits"), ("--target-at", 4, "bits"),
            ("--target-at", 1, "bits", "--target-at", "01", "codec"),
            ("--target-at", 3, "codec@1.0.0"), ("--target-at", 1, "app"),
            ("--routes", "stamp"), ("--summary", "--limit", 1),
            ("--table", "edges"), ("--lifetimes",), ("--name", "export"),
            ("--events",), ("--route-exit-code", "--exit-code"), ("--limit", 1),
        ]:
            with self.subTest(flags=extra):
                self.assertTrue(self.cli(*valid, *extra, code=2))
        self.assertIn("--root", self.cli(*DEMO, "--routes", "bits", code=2))
        self.assertIn("snapshot 1", self.cli(*args, "--routes", "codec", code=2))
        self.assertIn("at least one", self.cli(*args, "--routes", "unknown", code=2))
        self.assertIn("--routes", self.cli(*args, "--target-at", 1, "bits", code=2))
        self.assertIn("--routes", self.cli(*args, "--route-exit-code", code=2))
        graph = Lockfile.load(DEMO[0])
        for override in ({1: ""}, {0: "bits"}, {3: "bits"}, {False: "bits"}):
            with self.assertRaises(InputError):
                history([graph, graph], "app", routes="bits", target_at=override)
