"""Compare reports from numbered SQLite builds with their source lockfiles."""

from contextlib import closing, redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from lockpaths.cli import main


PROJECT = Path(__file__).resolve().parents[1]
APP_QUERIES = (
    ("cover", "--target", "bits"),
    ("order", "--target", "bits"),
    ("order", "--target", "bits", "--chains", "--offset", "1", "--limit", "2"),
    ("order", "--target", "bits", "--diagram", "--hide-context"),
    ("stats", "--top", "2"), ("roots",), ("deps",), ("footprint", "--target", "bits"),
    ("dominators", "--edge", "app", "capture"), ("tree", "--depth", "3"),
    ("why", "bits", "--mandatory", "--branches"), ("disjoint", "bits", "--mode", "packages"),
    ("impact", "bits", "--routes", "all"), ("cycle", "bits", "--mandatory"),
    ("simulate", "--avoid", "capture"), ("graph", "--target", "bits"),
    ("workspace", "--root", "capture", "--root", "preview", "--trace", "bits"),
    ("sources",), ("duplicates", "--explain"),
)


def identity(row):
    return row["name"], row["version"], row["source"]


class BuildSnapshotOracleTests(unittest.TestCase):
    def cli(self, *args):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            status = main([*map(str, args), "--json"])
        self.assertEqual(status, 0, (args, err.getvalue()))
        self.assertFalse(err.getvalue())
        return json.loads(out.getvalue())

    def save(self, names, *options):
        folder = self.enterContext(tempfile.TemporaryDirectory(prefix="lockpaths-build-"))
        self.database = Path(folder) / "saved history.sqlite"
        self.files = [PROJECT / "examples" / f"{n}.lock" for n in names]
        self.aliased = "--alias-sources" in options
        self.cli("history", *self.files, *options, "--database", self.database)
        with closing(sqlite3.connect(self.database.as_uri() + "?mode=ro", uri=True)) as db:
            items = {i: dict(name=n, version=v, source=s) for i, n, v, s in
                     db.execute("SELECT package_id, name, version, source FROM packages")}
            self.ids = {identity(p): i for i, p in items.items()}
            self.roots = {i: items.get(r) for i, r in db.execute("SELECT snapshot_id, root_id FROM snapshots")}

    def compare(self, index, root, command, *options, remap=None):
        flags = list(options)
        if root and command not in ("roots", "workspace") and "--root" not in options:
            flags.extend(["--root", root])
        # Both synthetic review inputs contain the same registry origins, so raw
        # aliases have exactly the same numbering as the stored history aliases.
        if self.aliased:
            flags.append("--alias-sources")
        expected = self.cli(command, self.files[index - 1], *flags)
        if command == "export":
            if expected["table"] == "packages":
                remap.update({p["package_id"]: self.ids[identity(p)] for p in expected["rows"]})
            if expected["root_id"] is not None:
                expected["root_id"] = remap[expected["root_id"]]
            for row in expected["rows"]:
                for field in ("package_id", "dependent_id", "dependency_id"):
                    if field in row:
                        row[field] = remap[row[field]]

        data = self.cli(command, self.database, *options, "--build", index)
        self.assertEqual(data["build"], index)
        self.assertEqual(data["build_count"], len(self.files))
        self.assertEqual(data["selected_root"], self.roots[index])
        self.assertIs(data["database_sources_aliased"], self.aliased)
        self.assertIs(data["sources_aliased"], self.aliased or "--alias-sources" in options)
        self.assertEqual({key: data[key] for key in expected}, expected)

    def exports(self, index, root):
        remap = {}
        for table in ("packages", "edges"):
            self.compare(index, root, "export", "--table", table, remap=remap)
        return remap

    def test_all_single_build_reports_and_history_ids(self):
        self.save(("before", "trial", "after"), "--root", "app")
        for index in (1, 2, 3):
            for command, *options in APP_QUERIES:
                with self.subTest(index=index, command=command):
                    self.compare(index, "app", command, *options)
            with self.subTest(index=index, command="export"):
                ids = self.exports(index, "app")
                if index == 2:
                    self.assertTrue(any(i != j for i, j in ids.items()))
        self.compare(3, "app", "sources", "--alias-sources")

    def test_root_override_and_narrowing(self):
        self.save(("suite", "suite-next", "suite"), "--root", "desktop", "--root-at", "2", "client")
        for index, root in enumerate(("desktop", "client", "desktop"), 1):
            with self.subTest(index=index):
                self.compare(index, root, "stats")
                self.compare(index, root, "why", "bytes", "--count")
                self.compare(index, root, "why", "bytes", "--root", "engine", "--count")

    def test_aliased_source_twins_and_checksums(self):
        self.save(("review-before", "review-after"), "--alias-sources")
        for index in (1, 2):
            with self.subTest(index=index):
                self.compare(index, None, "deps", "--root", "app")
                self.compare(index, None, "duplicates")
                self.compare(index, None, "sources")
                self.exports(index, None)

    def test_real_return_paths_and_self_loop(self):
        self.save(("cycles", "cycles"))
        self.compare(1, None, "cycle", "a", "--diagram")
        self.compare(2, None, "cycle", "c", "--disjoint", "edges")
        self.compare(2, None, "cycle", "sink", "--mandatory", "--branches")

    def test_stored_git_alias_survives_a_missing_earlier_revision(self):
        self.save(("before", "after"), "--root", "app", "--alias-sources")
        expected = self.cli("deps", self.files[1], "--root", "app", "--alias-sources")
        stamp, = (p for p in expected["transitive"] if p["name"] == "stamp")
        self.assertEqual(stamp["source"], "git+source-1")
        # Revision 1 belongs to the first build, so revision 2 keeps its union alias.
        stamp["source"] = "git+source-2"
        self.assertIn(identity(stamp), self.ids)
        data = self.cli("deps", self.database, "--build", 2)
        self.assertIs(data["database_sources_aliased"], True)
        self.assertEqual({key: data[key] for key in expected}, expected)
