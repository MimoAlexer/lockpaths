"""Saved queries on exact source aliases, crossed roots and sparse union keys."""

import csv
from io import StringIO
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

from lockpaths.bundle import bundle
from lockpaths.comparison import Comparison
from lockpaths.model import Lockfile

ROOT = Path(__file__).resolve().parents[1]


def graph(version, source):
    return Lockfile({"version": version, "package": [
        {"name": "aaa", "version": "1.0.0"},
        {"name": "studio", "version": f"{version}.0.0", "dependencies": ["consumer"]},
        {"name": "consumer", "version": "1.0.0", "dependencies": ["codec"]},
        {"name": "codec", "version": "1.0.0", "source": source},
    ]})


class SnapshotTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        folder = Path(temp.name).resolve()
        cls.zip = folder / "aliased.zip"
        cls.raw = folder / "raw.zip"
        left = graph(3, "registry+https://z.invalid")
        right = graph(4, "registry+https://a.invalid")
        pair = Comparison(left, right, left.select("studio"), right.select("studio"))
        bundle(pair, cls.zip, alias=True, trace=["aaa"])
        bundle(pair, cls.raw)
        with ZipFile(cls.zip) as archive:
            cls.rows = list(csv.DictReader(StringIO(archive.read("packages.csv").decode())))

    def query(self, command, *args, side="before", path=None, stdin=None, code=0, kind="json"):
        file = "-" if stdin is not None else path or self.zip
        argv = [sys.executable, "-B", "-S", "-m", "lockpaths", command, file,
                "--snapshot", side, *args]
        if kind == "json":
            argv.append("--json")
        proc = subprocess.run(argv, cwd=ROOT, capture_output=True, input=stdin, timeout=30)
        self.assertEqual(proc.returncode, code, (proc.stdout, proc.stderr))
        if code:
            self.assertFalse(proc.stdout)
            self.assertNotIn(b"Traceback", proc.stderr)
            return proc.stderr.decode()
        self.assertFalse(proc.stderr)
        if kind == "json":
            data = json.loads(proc.stdout)
            self.assertEqual(data["command"], command)
            self.assertEqual(data["snapshot"], side)
            return data
        return proc.stdout.decode("utf-8")

    def test_alias_selector_retains_the_original_number(self):
        old = self.query("why", "codec::registry+source-2", "--alias-sources")
        self.assertEqual(old["target"]["source"], "registry+source-2")
        self.assertEqual(old["selected_root"]["version"], "3.0.0")
        self.assertTrue(old["archive_sources_aliased"])
        new = self.query("why", "codec", side="after")
        self.assertEqual(new["target"]["source"], "registry+source-1")
        self.assertNotIn(".invalid", json.dumps([old, new]))
        self.assertIn("unknown", self.query("why", "codec::registry+source-1", code=2))

    def test_unaliased_bundle_can_be_aliased_for_one_display(self):
        data = self.query("why", "codec", "--alias-sources", path=self.raw)
        self.assertTrue(data["sources_aliased"])
        self.assertFalse(data["archive_sources_aliased"])
        self.assertNotIn(".invalid", json.dumps(data))
        self.assertIn("z.invalid", self.query("why", "codec", path=self.raw)["target"]["source"])

    def test_sparse_union_ids_survive_json_csv_and_root_narrowing(self):
        self.assertEqual(self.rows[0]["package_id"], "2")
        for side in ("before", "after"):
            expected = {p["name"]: int(p["package_id"]) for p in self.rows
                        if p[side + "_state"] == "present"}
            data = self.query("export", "--table", "packages", side=side)
            self.assertEqual(data["root_id"], expected["studio"])
            self.assertEqual({p["name"]: p["package_id"] for p in data["rows"]}, expected)
            csv_text = self.query("export", "--alias-sources", "--root", "consumer",
                                  side=side, kind="csv")
            limited = list(csv.DictReader(StringIO(csv_text)))
            self.assertEqual({r["name"] for r in limited}, {"consumer", "codec"})
            for p in limited:
                self.assertEqual(int(p["package_id"]), expected[p["name"]])
                self.assertEqual(p["source"], next(r["source"] for r in self.rows
                                                   if r["package_id"] == p["package_id"]))
            edges = self.query("export", "--table", "edges", "--root", "consumer", side=side)
            self.assertEqual(edges["rows"], [{"dependent_id": expected["consumer"],
                                              "dependency_id": expected["codec"]}])

    def test_subset_and_snapshot_root_are_distinct(self):
        data = self.query("deps", "--root", "consumer")
        self.assertEqual(data["selected_root"]["name"], "studio")
        self.assertEqual(data["root"]["name"], "consumer")
        self.assertEqual(data["outside_scope"], 1)
        self.assertIn("unknown", self.query("why", "aaa", code=2))
        roots = self.query("roots", side="after")
        self.assertEqual(roots["lock_version"], 4)
        self.assertEqual(roots["inferred"], roots["selected_root"])

    def test_archive_stdin_json_and_dot(self):
        payload = self.zip.read_bytes()
        self.assertEqual(self.query("deps", stdin=payload), self.query("deps"))
        dot = self.query("graph", "--target", "codec", kind="dot", stdin=payload)
        self.assertTrue(dot.startswith("digraph lockpaths {"))
        self.assertNotIn("Consistent review", dot)
        self.assertNotIn(".invalid", dot)

    def test_invalid_or_incompatible_selection(self):
        self.assertIn("review bundle", self.query("deps", stdin=b"version=4", code=2))
        self.assertIn("--snapshot", self.query("deps", side="old", code=2))
        self.assertIn("only once", self.query("deps", "--snapshot", "after", code=2))
        self.assertIn("cannot be combined", self.query("export", "--compare", self.zip, code=2))
        self.assertIn("--snapshot", self.query("diff", self.zip, code=2))

    def test_whole_bundle_remembers_a_legacy_root(self):
        graph = Lockfile({"root": {"name": "project", "version": "1.0.0",
                                    "dependencies": ["right"]},
                          "package": [{"name": n, "version": "1.0.0"} for n in ("left", "right")]})
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder).resolve() / "legacy.zip"
            bundle(Comparison(graph, graph, None, None), path)
            result = self.query("deps", path=path)
            self.assertEqual(result["root"]["name"], "project")
            self.assertIsNone(result["selected_root"])
            self.assertEqual(result["outside_scope"], 1)
            self.assertEqual(self.query("roots", path=path)["lock_version"], 1)
