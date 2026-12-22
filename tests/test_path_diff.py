"""Public route paging checks across raw lockfiles, ZIP and stdin."""

import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from lockpaths.bundle import bundle
from lockpaths.comparison import Comparison
from lockpaths.graph import decimal_count
from lockpaths.model import InputError, Lockfile
from lockpaths.path_diff import path_diff
from tools.benchmark_paths import changed_graph, layered_graph


ROOT = Path(__file__).resolve().parents[1]
PAIR = ("examples/before.lock", "examples/after.lock", "--root", "app")
ROUTES = ("examples/routes-before.lock", "examples/routes-after.lock", "--root", "studio")


class PathComparisonTests(unittest.TestCase):
    def cli(self, *args, code=0, raw=False, data=None):
        argv = [sys.executable, "-B", "-S", "-m", "lockpaths", "path-diff", *args]
        if not raw:
            argv.append("--json")
        result = subprocess.run(argv, cwd=ROOT, capture_output=True, input=data, timeout=30)
        self.assertEqual(result.returncode, code, (result.stdout[:1000], result.stderr))
        if code == 2:
            self.assertFalse(result.stdout)
            self.assertNotIn(b"Traceback", result.stderr)
            return result.stderr.decode()
        self.assertFalse(result.stderr)
        return result.stdout.decode() if raw else json.loads(result.stdout)

    def test_one_removed_exact_id_and_unambiguous_continuation(self):
        first = self.cli(*PAIR, "--target", "codec@1.0.0", "--limit", "1", "--exit-code", code=1)
        self.assertEqual(first["lost"], "2")
        self.assertEqual(first["state"], "removed")
        self.assertEqual(first["after"]["count"], "0")
        self.assertIsNone(first["after"]["distance"])
        self.assertEqual(first["next_offset"], "1")
        second = self.cli(*PAIR, "--target", "codec@1.0.0", "--offset", first["next_offset"])
        self.assertEqual([d["paths"][0][1]["name"] for d in (first, second)], ["capture", "export"])
        self.assertIsNone(second["next_offset"])
        notice = self.cli(*PAIR, "--target", "codec@1.0.0", "--limit", "1", raw=True)
        self.assertIn("Continue with --kind lost --offset 1", notice)
        missing = self.cli(*PAIR, "--target", "codec@1.0.0", "--kind", "gained", "--exit-code",
                           code=1, raw=True)
        self.assertIn("empty", missing)

    def test_equal_counts_rewiring_and_changed_root_id(self):
        for kind, hop in (("lost", "editor"), ("retained", "camera"), ("gained", "export")):
            with self.subTest(kind=kind):
                report = self.cli(*ROUTES, "--target", "pixels", "--kind", kind)
                self.assertEqual((report["lost"], report["retained"], report["gained"]), ("1",) * 3)
                self.assertEqual(report["state"], "rerouted")
                self.assertEqual(report["paths"][0][1]["name"], hop)
                root = report["after" if kind == "gained" else "before"]["root"]
                self.assertEqual(report["paths"][0][0], root)
        same = self.cli(*ROUTES, "--target", "camera", "--exit-code", "--kind", "retained")
        self.assertEqual(same["state"], "unchanged")
        self.assertFalse(same["changed"])
        self.assertNotEqual(same["before"]["root"], same["after"]["root"])

    def test_moved_target_version_and_build_side_selectors(self):
        args = ["examples/workspace.lock", "examples/workspace.lock", "--root", "editor",
                "--after-root", "plugin"]
        report = self.cli(*args, "--target", "bridge::local", "--kind", "gained")
        self.assertEqual(report["state"], "added")
        self.assertEqual(report["before"]["count"], "0")
        self.assertEqual(report["paths"][0][0]["name"], "plugin")
        self.assertIn("ambiguous", self.cli(*args, "--target", "bridge", code=2))

    def test_archived_pair_matches_and_labels_are_preserved(self):
        old, new = [Lockfile.load(ROOT / file) for file in ROUTES[:2]]
        pair = Comparison(old, new, old.select("studio"), new.select("studio"))
        with TemporaryDirectory() as folder:
            path = Path(folder).resolve() / "routes.zip"
            bundle(pair, path, alias=True)
            flags = ("--target", "pixels", "--kind", "gained")
            raw = self.cli(*ROUTES, *flags, "--alias-sources")
            restored = self.cli("-", "--from-bundle", *flags, data=path.read_bytes())
            self.assertTrue(restored["from_bundle"])
            self.assertEqual({k: restored[k] for k in raw}, raw)
            rendered = self.cli(path, "--from-bundle", *flags, "--markdown", raw=True)
            self.assertIn("Gained paths", rendered)
            self.assertIn("registry+source-", rendered)
            self.assertNotIn(".invalid", rendered)

    def test_offset_beyond_conversion_limits_and_bad_inputs(self):
        huge = decimal_count(1 << 16000)
        data = self.cli(*PAIR, "--target", "bits", "--offset", huge)
        self.assertEqual((data["offset"], data["paths"], data["next_offset"]), (huge, [], None))
        self.assertIn("No paths at this offset", self.cli(*PAIR, "--target", "bits", "--offset",
                                                         "300", "--markdown", raw=True))
        for flags, error in ((("--target", "app"), "dependency"), (("--target", "codec"), "ambiguous"),
                             (("--target", "missing"), "unknown"), (("--target", "bits", "--limit", "0"), "limit"),
                             (("--target", "bits", "--offset", "-1"), "offset"),
                             (("--target", "bits", "--target", "bits"), "only once")):
            with self.subTest(flags=flags):
                self.assertIn(error, self.cli(*PAIR, *flags, code=2))
        self.assertIn("--root", self.cli(*PAIR[:2], "--target", "bits", code=2))

    def test_outside_targets_do_not_suggest_irrelevant_selectors(self):
        groups = ((*ROUTES, "--target", "studio"),
                  ("examples/coexist-before.lock", "examples/coexist-after.lock", "--root",
                   "editor", "--target", "font"))
        for args in groups:
            error = self.cli(*args, code=2)
            self.assertIn("reachable as a dependency", error)
            self.assertNotIn("ambiguous", error)
        # Both codec versions occur in the files. Only v2 is under editor.
        data = self.cli(*groups[1][:-1], "codec", "--kind", "retained")
        self.assertEqual(data["target"]["version"], "2.0.0")

    def test_last_pages_in_exponential_route_sets(self):
        layers = 512
        after = changed_graph(layers)
        last = (1 << (layers - 1)) - 1
        with TemporaryDirectory() as folder:
            new = Path(folder).resolve() / "changed.lock"
            new.write_bytes(after)
            for kind, middle in (("lost", "b"), ("retained", "a"), ("gained", "c")):
                result = self.cli("-", new, "--root", "app", "--target", "sink", "--kind", kind,
                                  "--limit", "1", "--offset", str(last), data=layered_graph(layers))
                expected = ["app", *(f"b{i}" for i in range(layers)), "sink"]
                expected[layers // 2 + 1] = middle + str(layers // 2)
                self.assertEqual([p["name"] for p in result["paths"][0]], expected)
                self.assertEqual(result[kind], str(last + 1))
                self.assertIsNone(result["next_offset"])

    def test_deep_iterative_walk_and_invalid_api(self):
        size = 4200
        graph = Lockfile({"package": [{"name": f"p{i}", "version": "1.0.0",
                          "dependencies": [f"p{i+1}"] if i < size else []} for i in range(size+1)]})
        root, end = graph.select("p0"), graph.select(f"p{size}")
        pair = Comparison(graph, graph, root, root)
        report = path_diff(pair, end, kind="retained")
        self.assertEqual(len(report["paths"][0]), size + 1)
        for options in ({"offset": -1}, {"kind": "other"}, {"limit": 1001}):
            with self.assertRaises(InputError):
                path_diff(pair, end, **options)
        with self.assertRaises(InputError):
            path_diff(Comparison(graph, graph, None, None), end)
