"""Public reverse comparison, scoped root matching, exact counts and saved inputs."""

from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from lockpaths.cli import main
from lockpaths.comparison import Comparison
from lockpaths.consumer_diff import consumer_diff
from lockpaths.model import InputError, Lockfile, Package
from lockpaths.path_diff import matched_paths
from tools.benchmark_paths import changed_graph, layered_graph

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
PAIR = (EXAMPLES / "routes-before.lock", EXAMPLES / "routes-after.lock")
BASE = (EXAMPLES / "before.lock", EXAMPLES / "after.lock")


def names(path):
    return [row["name"] for row in path]


class ConsumerDiffTests(unittest.TestCase):
    def cli(self, *args, code=0):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            try:
                status = main(list(map(str, args)))
            except SystemExit as stop:
                status = stop.code
        self.assertEqual(status, code, (out.getvalue(), err.getvalue()))
        if code == 2:
            self.assertFalse(out.getvalue())
            self.assertTrue(err.getvalue())
            return err.getvalue()
        self.assertFalse(err.getvalue())
        return out.getvalue()

    def query(self, *args, code=0):
        return json.loads(self.cli("path-diff", *args, "--json", code=code))

    def test_change_attribution_and_offsets(self):
        options = [*PAIR, "--root", "studio", "--target", "pixels", "--consumers", "all"]
        page = self.query(*options, "--limit", 1, "--exit-code", code=1)
        self.assertEqual([page[k] for k in ("lost", "retained", "gained")], ["2", "3", "2"])
        self.assertEqual(page["consumers"]["changed"], 3)
        self.assertEqual(page["consumers"]["total"], 5)
        rows = page["consumers"]["rows"]
        self.assertEqual([r["state"] for r in rows],
                         ["rerouted", "unchanged", "removed", "added", "unchanged"])
        self.assertEqual([r["offset"] for r in rows], ["0", None, "1", None, None])
        self.assertTrue(rows[0]["selected_root"])
        self.assertEqual(rows[0]["before"]["distance"], 3)
        self.assertEqual(rows[0]["after"]["count"], "2")
        self.assertEqual(names(page["paths"][0]), ["studio", "editor", "filter", "pixels"])
        self.assertEqual(page["next_offset"], "1")
        tail = self.query(*options, "--offset", page["next_offset"], "--paths-only")
        self.assertNotIn("rows", tail["consumers"])
        self.assertEqual(names(tail["paths"][0]), ["editor", "filter", "pixels"])
        self.assertIsNone(tail["next_offset"])
        self.assertEqual(self.query(*options, "--offset", "999", "--exit-code", code=1)["paths"], [])

    def test_no_implicit_rename_and_unchanged_single_entry(self):
        whole = self.query(*PAIR, "--consumers", "all", "--target", "pixels")
        self.assertEqual(whole["consumers"]["changed"], 4)
        self.assertEqual(whole["consumers"]["total"], 6)
        self.assertIsNone(whole["before"]["root"])
        self.assertEqual(whole["retained"], "2")
        unchanged = self.query(*PAIR, "--consumers", "entries", "--target", "camera",
                               "--root", "studio", "--kind", "retained", "--exit-code")
        self.assertFalse(unchanged["changed"])
        self.assertEqual(unchanged["paths"][0][0]["version"], "1.0.0")
        self.assertEqual(unchanged["consumers"]["states"]["unchanged"], 1)

    def test_one_sided_target_and_empty_consumer_pool(self):
        gone = self.query(*BASE, "--consumers", "all", "--target", "codec@1.0.0")
        self.assertEqual(gone["lost"], "4")
        self.assertFalse(gone["after"]["target_in_scope"])
        self.assertEqual(gone["after"]["count"], "0")
        self.assertEqual(gone["consumers"]["states"]["removed"], 3)
        gained = self.query(*reversed(BASE), "--consumers", "all", "--target", "codec@1.0.0",
                            "--kind", "gained")
        self.assertEqual(gone["paths"], gained["paths"])
        empty = self.query(*BASE, "--consumers", "all", "--target", "app", "--exit-code")
        self.assertEqual(empty["consumers"]["total"], 0)
        self.assertFalse(empty["changed"])

    def test_entry_eligibility_is_per_snapshot(self):
        def graph(children):
            return Lockfile({"package": [
                {"name": name, "version": "1.0.0", "dependencies": deps}
                for name, deps in {"other": children, "client": ["tool"], "tool": []}.items()
            ]})
        a, b = graph([]), graph(["client"])
        delta = Comparison(a, b, None, None)
        target = a.select("tool")
        result = consumer_diff(delta, target, mode="entries")
        self.assertEqual(result["lost"], "1")
        self.assertEqual(result["gained"], "1")
        self.assertEqual(result["retained"], "0")
        self.assertEqual(consumer_diff(delta, target)["retained"], "1")

    def test_bundle_and_markdown_repeat_the_same_page(self):
        options = ["--target", "pixels", "--consumers", "all", "--kind", "retained", "--offset", 1]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "comparison.zip"
            self.cli("bundle", *PAIR, "--root", "studio", "--alias-sources", "--output", path)
            raw = self.cli("path-diff", *PAIR, "--root", "studio", "--alias-sources", *options, "--markdown")
            saved = self.cli("path-diff", path, "--from-bundle", *options, "--markdown")
            self.assertEqual(raw, saved)
            self.assertNotIn(".invalid", saved)
            self.assertIn("Changed consumers 3 of 5", saved)
            self.assertIn("| Retained offset |", saved)
            self.assertIn("rerouted (root)", saved)
            rooted = self.query(path, "--from-bundle", *options)
            self.assertEqual([names(path) for path in rooted["paths"]],
                             [["camera", "filter", "pixels"], ["filter", "pixels"]])
            self.assertTrue(rooted["archive_sources_aliased"])

    def test_huge_page_offset_in_the_last_consumer_block(self):
        n = 1024
        k = n // 2
        old, new = Lockfile.from_bytes(layered_graph(n)), Lockfile.from_bytes(changed_graph(n))
        delta = Comparison(old, new, old.select("app"), new.select("app"))
        total = 3 * (1 << n) - 2
        exclusive = 3 * (1 << (n - 1)) - (1 << (n - k - 1))
        for kind, size in (("lost", exclusive), ("retained", total - exclusive), ("gained", exclusive)):
            with self.subTest(kind=kind), patch("lockpaths.consumer_diff.matched_paths",
                                                wraps=matched_paths) as calls:
                data = consumer_diff(delta, old.select("sink"), kind=kind, paths_only=True,
                                     offset=size - 1, limit=1)
                self.assertEqual(data[kind], str(size))
                self.assertEqual(calls.call_count, 1)
                self.assertEqual(data["before"]["count"], str(total))
                self.assertIsNone(data["next_offset"])
                self.assertEqual(len(data["paths"]), 1)
                self.assertEqual(names(data["paths"][0])[-1], "sink")
                if kind == "gained":
                    self.assertEqual(names(data["paths"][0])[0], f"c{k}")

    def test_input_errors(self):
        for options in [("--paths-only", "--root", "studio"), ("--consumers", "invalid"),
                        ("--consumers", "local", "--consumers", "all")]:
            self.cli("path-diff", *PAIR, "--target", "pixels", *options, code=2)
        graph = Lockfile.load(PAIR[0])
        comparison = Comparison(graph, graph, None, None)
        for flags in ({"limit": 1001}, {"offset": -1}, {"kind": "all"}, {"mode": "invalid"}):
            with self.assertRaises(InputError):
                consumer_diff(comparison, graph.select("pixels"), **flags)
        with self.assertRaises(InputError):
            consumer_diff(comparison, Package("absent", "1.0.0"))
