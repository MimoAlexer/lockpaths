"""Replay ordered build selections against fresh histories of the same inputs."""

from contextlib import closing, redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from lockpaths.cli import main


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
APP = ("before", "trial", "after")


class SeriesReplayOracleTests(unittest.TestCase):
    def cli(self, *args):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(["history", *map(str, args), "--json"])
        self.assertEqual(code, 0, (args, err.getvalue()))
        self.assertEqual(err.getvalue(), "")
        return json.loads(out.getvalue())

    def save(self, stems, *flags):
        folder = self.enterContext(TemporaryDirectory())
        self.db = Path(folder).resolve() / "ordered builds.sqlite"
        self.files = [EXAMPLES / f"{stem}.lock" for stem in stems]
        self.cli(*self.files, *flags, "--database", self.db)

    def replay(self, selection, *options):
        flags = [arg for i in selection for arg in ("--build", i)]
        report = self.cli(self.db, "--from-history", *flags, *options)
        self.assertIs(report["from_history"], True)
        self.assertEqual(report["build_count"], len(self.files))
        self.assertEqual(report["source_builds"], list(selection or range(1, len(self.files) + 1)))
        return report

    def compare(self, selection, *options, implicit=()):
        files = [self.files[i - 1] for i in selection] or self.files
        expected = self.cli(*files, *implicit, *options)
        actual = self.replay(selection, *options)
        self.assertEqual({key: actual[key] for key in expected}, expected)

    def test_full_reverse_skipped_and_repeated_observations(self):
        self.save(APP)
        self.compare(())
        self.compare((3, 2, 1), "--trace", "stamp", "--trace", "codec")
        self.compare((3, 1, 3), "--lifetimes", "--limit", "all")
        self.compare((3, 1, 3), "--order", "--name", "bits", "--limit", "all")
        self.compare((2, 3, 2, 1), "--order", "--root", "app", "--root-at", "2", "preview")
        self.compare((), "--order", "--summary")
        self.compare((3, 1, 2, 1), "--events", "--root", "app", "--root-at", "2", "preview")
        # Observation 2 is before.lock. Original build 2 has neither export nor stamp.
        options = ("--routes", "bits", "--root", "app", "--root-at", "2", "export",
                   "--target-at", "2", "stamp")
        self.compare((3, 1, 2, 1), *options)
        self.compare((3, 1, 2, 1), *options, "--consumers", "all")

    def test_implicit_roots_follow_selected_builds(self):
        self.save(("suite", "suite-next", "suite"), "--root", "desktop", "--root-at", "2", "client")
        self.compare((2, 3, 1, 2), implicit=("--root", "desktop", "--root-at", "1", "client",
                                             "--root-at", "4", "client"))
        self.compare((3, 2, 1), "--root", "engine", "--lifetimes")

    def test_selected_intervals_use_history_ids_and_stored_aliases(self):
        self.save(APP, "--alias-sources")
        with closing(sqlite3.connect(self.db.as_uri() + "?mode=ro", uri=True)) as db:
            stored = {i: (name, version, source) for i, name, version, source in
                      db.execute("SELECT package_id, name, version, source FROM packages")}
        # The complete raw series supplies the exact origin for each stored ID.
        original_ids = {(p["name"], p["version"], p["source"]): p["package_id"]
                        for p in self.cli(*self.files, "--table", "packages")["rows"]}
        for selection in ((3, 1, 3), (3, 2, 3)):
            files = [self.files[i - 1] for i in selection]
            remap = {}
            for table in ("packages", "snapshots", "memberships", "edges"):
                with self.subTest(selection=selection, table=table):
                    options = ("--root", "app", "--table", table)
                    expected = self.cli(*files, *options)
                    for row in expected["rows"]:
                        if table == "packages":
                            key = row["name"], row["version"], row["source"]
                            index = original_ids[key]
                            remap[row["package_id"]] = index
                            self.assertEqual(stored[index][:2], key[:2])
                            row["source"] = stored[index][2]
                        for field in ("root_id", "package_id", "dependent_id", "dependency_id"):
                            if row.get(field) is not None:
                                row[field] = remap[row[field]]
                    actual = self.replay(selection, *options)
                    self.assertIs(actual["sources_aliased"], True)
                    self.assertEqual({key: actual[key] for key in expected}, expected)
            self.assertTrue(any(local != saved for local, saved in remap.items()))
