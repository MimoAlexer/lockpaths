"""Consumer selection, very large offsets, compact pages and ZIP replay."""

from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from lockpaths.cli import main
from lockpaths import reports
from lockpaths.graph import shortest_paths
from lockpaths.model import Lockfile
from tools.benchmark_paths import layered_graph

ROOT = Path(__file__).resolve().parents[1] / "examples"
FILE = ROOT / "consumers.lock"
TARGET = "wire@1.0.0"


def names(items):
    return [p["name"] for p in items]


class ReverseRouteTests(unittest.TestCase):
    def invoke(self, *args, code=0):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            try:
                status = main(list(map(str, args)))
            except SystemExit as stop:
                status = stop.code
        self.assertEqual(status, code, (out.getvalue(), err.getvalue()))
        if code == 2:
            self.assertFalse(out.getvalue())
            self.assertNotIn("Traceback", err.getvalue())
            return err.getvalue()
        self.assertFalse(err.getvalue())
        return out.getvalue()

    def query(self, *args):
        return json.loads(self.invoke("impact", FILE, TARGET, *args, "--json"))

    def test_implicit_local_and_tied_paths(self):
        implicit = self.query("--offset", "0")
        self.assertEqual(implicit, self.query("--routes", "local"))
        self.assertEqual(implicit["route_page"]["shortest_count"], "4")
        self.assertEqual([names(path) for path in implicit["paths"]], [
            ["adapter", "wire"], ["collector", "packet", "wire"],
            ["viewer", "adapter", "wire"], ["viewer", "packet", "wire"]])
        self.assertEqual(implicit["local_count"], 3)
        self.assertEqual([p["path_offset"] for p in implicit["direct"]], ["0", None])
        self.assertNotIn("omitted", implicit)

    def test_selected_and_unreachable(self):
        result = self.query("--consumer", "viewer", "--consumer", "other", "--paths-only",
                            "--offset", "1", "--alias-sources")
        self.assertEqual(names(result["route_page"]["unreachable"]), ["other"])
        self.assertEqual(result["route_page"]["consumer_count"], 1)
        self.assertEqual(names(result["paths"][0]), ["viewer", "packet", "wire"])
        self.assertEqual((result["direct_count"], result["transitive_count"]), (2, 2))
        self.assertNotIn("direct", result)
        self.assertNotIn("transitive", result)
        self.assertNotIn(".invalid", json.dumps(result))
        self.assertEqual(result["paths"][0][-1]["source"], "registry+source-1")
        self.assertEqual(self.query("--consumer", "other")["route_page"]["shortest_count"], "0")

    def test_invalid_combinations_and_scope(self):
        for flags in [
            ("--routes", "all", "--consumer", "viewer"), ("--consumer", TARGET),
            ("--consumer", "other", "--root", "viewer"), ("--consumer", "missing"),
            ("--consumer", "packet", "--consumer", "packet@0.2.0"),
            ("--routes", "local", "--routes", "entries"), ("--offset", "-1"),
            ("--offset", "2", "--offset", "2"), ("--routes", "all", "--limit", "1001"),
        ]:
            with self.subTest(flags=flags):
                self.assertTrue(self.invoke("impact", FILE, TARGET, *flags, code=2))
        data = self.query("--root", "other", "--consumer", "other")
        self.assertFalse(data["target_in_scope"])
        self.assertEqual(data["paths"], [])
        self.assertEqual(data["route_page"]["shortest_count"], "0")

    def test_text_pages_and_end(self):
        base = ["impact", FILE, TARGET, "--routes", "entries", "--limit", 2]
        text = self.invoke(*base)
        self.assertIn("entry packages (2) | total 3 | offset 0", text)
        self.assertIn("Continue with --offset 2.", text)
        self.assertIn("outside route selection", text)
        self.assertIn("No paths at this offset.", self.invoke(*base, "--offset", 3))
        self.assertIn("No matching paths.", self.invoke("impact", FILE, "other", "--paths-only"))
        self.assertIn("No path from other@", self.invoke("impact", FILE, TARGET, "--consumer", "other"))

    def test_huge_offset_is_preserved_even_when_past_end(self):
        huge = "1" + "0" * 4500
        data = self.query("--routes", "all", "--offset", huge)
        self.assertEqual(data["route_page"]["offset"], huge)
        self.assertIsNone(data["route_page"]["next_offset"])
        self.assertEqual(data["paths"], [])
        self.assertFalse(data["truncated"])

    def test_skip_whole_groups_and_subtrees(self):
        layers = 1200
        graph = Lockfile.from_bytes(layered_graph(layers))
        target = graph.select("sink")
        total = 3 * (1 << layers) - 2
        with patch("lockpaths.consumer_routes.shortest_paths", wraps=shortest_paths) as calls:
            data = reports.impact(graph, None, target, 1, routes="all", paths_only=True,
                                  offset=total - 1)
        self.assertEqual(calls.call_count, 1)
        self.assertEqual(calls.call_args.kwargs["offset"], (1 << layers) - 1)
        self.assertEqual(data["route_page"]["shortest_count"], str(total))
        self.assertEqual(names(data["paths"][0]),
                         ["app", *(f"b{i}" for i in range(layers)), "sink"])
        self.assertFalse(data["truncated"])

    def test_aliased_review_bundle_page(self):
        with tempfile.TemporaryDirectory() as folder:
            saved = Path(folder) / "saved.zip"
            self.invoke("bundle", FILE, FILE, "--root", "viewer", "--output", saved, "--alias-sources")
            options = ["--routes", "all", "--offset", 1, "--limit", 2, "--json"]
            actual = json.loads(self.invoke("impact", saved, "wire", "--snapshot", "after", *options))
            expected = self.query("--root", "viewer", "--alias-sources", *options[:-1])
            for key in ("paths", "route_page", "direct", "transitive", "local_count", "truncated"):
                self.assertEqual(actual[key], expected[key])
            self.assertTrue(actual["archive_sources_aliased"])
