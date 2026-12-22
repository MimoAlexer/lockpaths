"""Verify complete history receipts and reject inconsistent derived measurements."""

from contextlib import closing, redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
from shutil import copyfile
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from lockpaths.cli import main


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
CASES = (
    (("before", "trial", "after", "before"), ("--root", "app"), True, True),
    (("suite", "suite-next", "suite"),
     ("--root", "desktop", "--root-at", "2", "client", "--alias-sources"), True, True),
    (("review-before", "review-after"), (), True, False),
    (("cycles", "cycles"), (), False, False),
)
EDITS = {
    "runs": "UPDATE packages SET runs = 1 WHERE name = 'export' AND runs = 2",
    "links": "UPDATE snapshots SET edges_added = edges_added + 1 WHERE snapshot_id = 2",
    "versions": "UPDATE snapshots SET version_changes = version_changes + 1 WHERE snapshot_id = 3",
    "duplicates": "UPDATE snapshots SET duplicate_names = duplicate_names + 1 WHERE snapshot_id = 1",
    "rollback": "UPDATE metadata SET returned_to_baseline = 0 WHERE returned_to_baseline = 1",
}


class VerifyHistoryOracleTests(unittest.TestCase):
    def cli(self, *args, status=0):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main([*map(str, args), "--json"])
        self.assertEqual(code, status, (args, err.getvalue()))
        if status:
            self.assertEqual(out.getvalue(), "")
            self.assertTrue(err.getvalue().strip())
            return
        self.assertEqual(err.getvalue(), "")
        return json.loads(out.getvalue())

    def capture(self, stems, flags):
        folder = self.enterContext(TemporaryDirectory())
        path = Path(folder).resolve() / "original history.sqlite"
        args = ["history", *(EXAMPLES / f"{name}.lock" for name in stems), *flags]
        receipt = self.cli(*args, "--database", path)
        expected = self.cli(*args, "--table", "snapshots")["rows"]
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            db.row_factory = sqlite3.Row
            stored = [dict(row) for row in db.execute("SELECT * FROM snapshots ORDER BY snapshot_id")]
            self.assertEqual(stored, expected)
            roots = {i: dict(name=n, version=v, source=s) for i, n, v, s in
                     db.execute("SELECT package_id, name, version, source FROM packages")}
            counts = {name: db.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0]
                      for name in ("packages", "snapshots", "edges", "memberships")}
        self.assertEqual(receipt["rows"], counts)
        builds = [dict(row, root=roots.get(row["root_id"])) for row in expected]
        return path, receipt, builds

    def test_list_builds_matches_original_history(self):
        for stems, flags, changed, returned in CASES:
            with self.subTest(stems=stems):
                path, receipt, builds = self.capture(stems, flags)
                data = self.cli("verify", path, "--history", "--list-builds")
                self.assertIs(data["consistent"], True)
                self.assertEqual(data["rows"], receipt["rows"])
                self.assertEqual(data["build_count"], len(stems))
                self.assertIs(data["changed"], changed)
                self.assertIs(data["returned_to_baseline"], returned)
                self.assertEqual(data["builds"], builds)

    def altered_copy(self, original, label, sql):
        path = original.with_name(f"{label}.sqlite")
        copyfile(original, path)
        with closing(sqlite3.connect(path)) as db:
            with db:
                self.assertEqual(db.execute(sql).rowcount, 1)
            # SQLite itself still considers the file and all references valid.
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchall(), [("ok",)])
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
        return path

    def test_reject_inaccurate_measures_on_independent_copies(self):
        original, _, builds = self.capture(*CASES[0][:2])
        for label, sql in EDITS.items():
            with self.subTest(measure=label):
                path = self.altered_copy(original, label, sql)
                self.cli("verify", path, "--history", "--list-builds", status=2)
        clean = self.cli("verify", original, "--history", "--list-builds")
        self.assertEqual(clean["builds"], builds)
