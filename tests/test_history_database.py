"""History database receipts, public views and exclusive publication."""

from contextlib import closing, redirect_stderr, redirect_stdout
from hashlib import sha256
from io import StringIO
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

from lockpaths import __version__
from lockpaths.cli import main
from lockpaths.history import history
from lockpaths.history_database import write_database
from lockpaths.model import InputError, Lockfile, OutputError

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
FILES = [str(EXAMPLES / f"{name}.lock") for name in ("before", "trial", "after")]


class HistoryDatabaseTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory(prefix="lockpaths-db-test-"))
        self.base = Path(folder).resolve()
        self.dest = self.base / "builds #1+.sqlite"

    def cli(self, *options, status=0, files=FILES, dest=None):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            try:
                result = main(["history", *files, "--database", str(dest or self.dest), *options])
            except SystemExit as exc:
                result = exc.code
        self.assertEqual(result, status, (out.getvalue(), err.getvalue()))
        if status == 2:
            self.assertFalse(out.getvalue())
            self.assertTrue(err.getvalue())
            return err.getvalue()
        self.assertFalse(err.getvalue())
        return out.getvalue()

    def read(self):
        return self.enterContext(closing(sqlite3.connect(self.dest.as_uri() + "?mode=ro", uri=True)))

    def test_views_receipt_and_aliases(self):
        data = json.loads(self.cli("--root", "app", "--exit-code", "--json", "--alias-sources", status=1))
        self.assertEqual(data["database"], str(self.dest))
        self.assertEqual(data["snapshot_count"], 3)
        self.assertEqual(data["database_version"], 1)
        self.assertTrue(data["changed"])
        self.assertFalse(data["returned_to_baseline"])
        self.assertTrue(data["sources_aliased"])
        raw = self.dest.read_bytes()
        self.assertNotIn(b".invalid", raw)
        self.assertEqual(data["bytes"], len(raw))
        self.assertEqual(data["sha256"], sha256(raw).hexdigest())
        db = self.read()
        self.assertEqual(db.execute("PRAGMA user_version").fetchone(), (1,))
        self.assertEqual(db.execute("SELECT * FROM metadata").fetchall(), [(1, __version__, 1, 1, 0)])
        for table in ("packages", "snapshots", "memberships", "edges"):
            self.assertEqual(data["rows"][table], db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
        self.assertEqual(db.execute("""
            SELECT snapshot_id, name, COUNT(DISTINCT version) FROM package_history
             GROUP BY snapshot_id, name HAVING COUNT(DISTINCT version) > 1 ORDER BY 1, 2
        """).fetchall(), [(1, "codec", 2), (2, "codec", 2)])
        self.assertEqual(db.execute("""
            SELECT h.snapshot_id, p.name FROM edge_history h
              JOIN packages p ON p.package_id = h.dependency_id
             WHERE p.name = 'export' ORDER BY h.snapshot_id
        """).fetchall(), [(1, "export"), (3, "export")])
        self.assertEqual(db.execute("""
            SELECT COUNT(*) FROM snapshots s WHERE
                s.packages != (SELECT COUNT(*) FROM package_history p WHERE p.snapshot_id=s.snapshot_id)
                OR s.edges != (SELECT COUNT(*) FROM edge_history e WHERE e.snapshot_id=s.snapshot_id)
        """).fetchone(), (0,))

    def test_stdin_and_repeat_file_no_changes(self):
        with Path(FILES[0]).open(encoding="utf-8") as source, patch("sys.stdin", source):
            output = self.cli("--exit-code", files=[FILES[0], "-", FILES[0]])
        self.assertIn("No changes.", output)
        self.assertIn("3 snapshots", output)
        self.assertEqual(self.read().execute("SELECT file, root_id FROM snapshots ORDER BY 1").fetchall(),
                         [("<stdin>", None), ("before.lock", None), ("before.lock", None)])

    def test_exclusive_paths_sidecars_and_bad_inputs(self):
        for name in ("", "-wal", "-shm", "-journal"):
            target = self.base / f"sidecar-{name}.db"
            sidecar = Path(str(target) + name)
            sidecar.write_bytes(b"untouched")
            self.assertIn("already exists", self.cli(dest=target, status=2))
            self.assertEqual(sidecar.read_bytes(), b"untouched")
            if name:
                self.assertFalse(target.exists())
        self.assertIn("directory", self.cli(dest=self.base / "missing" / "file.db", status=2))
        self.assertIn("snapshot 3", self.cli(files=[*FILES[:2], str(self.base / "absent")], status=2))
        self.assertFalse(self.dest.exists())
        self.assertFalse(list(self.base.glob(".lockpaths-*")))

    def test_conflicting_names_preserve_stdin(self):
        self.dest.write_bytes(b"existing DB")
        paths = [self.dest, *(Path(str(self.dest) + suffix)
                             for suffix in ("-journal", "-wal", "-shm", "-WAL"))]
        paths.append(self.base / ".-wal")
        for path in paths:
            with patch("lockpaths.cli._load", side_effect=AssertionError("consumed stdin")):
                self.assertIn("exist", self.cli(files=["-", FILES[1]], dest=path, status=2))
            self.assertEqual(list(self.base.iterdir()), [self.dest])
        self.assertEqual(self.dest.read_bytes(), b"existing DB")
        error = self.cli("--csv", "--alias-sources", status=2)
        self.assertIn("--json", error)
        self.assertNotIn("--table", error)

    def test_dangling_symlink(self):
        try:
            self.dest.symlink_to(self.base / "missing")
        except (OSError, NotImplementedError):
            self.skipTest("symlinks unavailable")
        self.assertIn("already exists", self.cli("--alias-sources", status=2))
        self.assertTrue(self.dest.is_symlink())
        self.assertFalse(self.dest.exists())

    def test_publication_race_and_write_failure(self):
        link = os.link

        def competitor(source, target):
            Path(target).write_text("winner", encoding="utf-8")
            link(source, target)

        with patch("lockpaths.history_database.os.link", competitor):
            self.assertIn("already exists", self.cli(status=2))
        self.assertEqual(self.dest.read_text(encoding="utf-8"), "winner")
        for exc in (sqlite3.OperationalError("write failed"), OSError("out of space")):
            with patch("lockpaths.history_database._populate", side_effect=exc):
                self.assertIn("SQLite", self.cli(dest=self.base / "new.db", status=2))
            self.assertEqual(list(self.base.iterdir()), [self.dest])

    def test_missing_sqlite_extension(self):
        with patch.dict(sys.modules, {"sqlite3": None}):
            self.assertIn("sqlite3", self.cli(status=2))
        self.assertFalse(self.dest.exists())

    def test_reject_partial_output_options(self):
        for flags in (("--name", "app"), ("--limit", "2"), ("--summary",), ("--trace", "codec"),
                      ("--database", str(self.base / "other.db")), ("--csv",), ("--events",), ("--lifetimes",),
                      ("--table", "edges")):
            with self.subTest(flags=flags):
                self.cli(*flags, status=2)
                self.assertFalse(self.dest.exists())
        for dest in ("-", str(self.base) + os.sep):
            self.cli(dest=dest, status=2)

    def test_views_require_complete_capture_and_validate_intervals(self):
        graph = Lockfile({"package": [{"name": "app", "version": "1.0.0"}]})
        part = history([graph, graph], table="packages")
        with self.assertRaisesRegex(InputError, "did not capture"):
            part.records("memberships")
        data = history([graph, graph], table="database")
        for item in data.snapshots:
            item["file"] = "test.lock"
        data.memberships.clear()
        with self.assertRaisesRegex(OutputError, "counts disagree"):
            write_database(data, self.dest)
        self.assertFalse(list(self.base.iterdir()))
