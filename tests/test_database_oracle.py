"""Read exported databases back with sqlite3 and join the exact timeline rows."""

from contextlib import closing, redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest

from lockpaths.cli import main


PROJECT = Path(__file__).resolve().parents[1]
TABLES = ("snapshots", "packages", "memberships", "edges")


class DatabaseOracleTests(unittest.TestCase):
    def database(self, builds, *flags):
        folder = tempfile.TemporaryDirectory(prefix="lockpaths-db-")
        self.addCleanup(folder.cleanup)
        path = Path(folder.name).resolve() / "three builds.sqlite"
        args = ["history", *(str(PROJECT / "examples" / f"{name}.lock") for name in builds), *flags]
        process = subprocess.run(
            [sys.executable, "-B", "-S", "-m", "lockpaths", *args, "--database", str(path), "--json"],
            cwd=PROJECT, capture_output=True, text=True, timeout=15)
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertIsInstance(json.loads(process.stdout), dict)
        self.assertTrue(path.is_file())

        db = self.enterContext(closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)))
        self.assertEqual(db.execute("PRAGMA integrity_check").fetchall(), [("ok",)])
        self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
        for table in TABLES:
            with self.subTest(table=table):
                out, err = StringIO(), StringIO()
                with redirect_stdout(out), redirect_stderr(err):
                    code = main([*args, "--table", table, "--json"])
                self.assertEqual(code, 0, err.getvalue())
                expected = json.loads(out.getvalue())
                cursor = db.execute(f'SELECT * FROM "{table}"')
                columns = [field[0] for field in cursor.description]
                self.assertCountEqual(columns, expected["columns"])
                rows = [tuple(row[key] for key in columns) for row in expected["rows"]]
                self.assertCountEqual(cursor.fetchall(), rows)
        return db

    def test_root_change_and_rollback(self):
        db = self.database(["suite", "suite-next", "suite"],
                           "--root", "desktop", "--root-at", "2", "client")
        rows = db.execute("""
            SELECT p.name, s.root_changed FROM snapshots s
            JOIN packages p ON p.package_id = s.root_id ORDER BY s.snapshot_id
        """).fetchall()
        self.assertEqual(rows, [("desktop", None), ("client", 1), ("desktop", 1)])

    def test_unscoped_twin_rewiring_and_checksum_rollback(self):
        for flags in ((), ("--alias-sources",)):
            with self.subTest(flags=flags):
                db = self.database(["review-before", "review-after", "review-before"], *flags)
                links = db.execute("""
                    SELECT e.first, e.last, dst.source FROM edges e
                    JOIN packages src ON src.package_id = e.dependent_id
                    JOIN packages dst ON dst.package_id = e.dependency_id
                    WHERE src.name = 'input' AND src.version = '1.0.0' AND dst.name = 'wire'
                    ORDER BY e.first
                """).fetchall()
                self.assertEqual([(a, b) for a, b, _ in links], [(1, 1), (2, 2), (3, 3)])
                self.assertEqual(links[0][2], links[2][2])
                self.assertNotEqual(links[0][2], links[1][2])
                values = db.execute("""
                    SELECT m.checksum FROM memberships m JOIN packages p USING (package_id)
                    WHERE p.name = 'output' AND m.role = 'unscoped' ORDER BY m.first
                """).fetchall()
                self.assertEqual(values, [("a" * 64,), ("b" * 64,), ("a" * 64,)])
