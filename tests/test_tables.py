"""Verify the actual byte stream, null handling and file order independence."""

import csv
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
SINGLE = '[[package]]\nname = "écran"\nversion = "1.2.3+build"\n'
WEIRD = 'source = \'registry+https://index.invalid/a,"tag"\'\nchecksum = \'value,"é"\'\n'


class TableTests(unittest.TestCase):
    def csv_cli(self, *flags, data=SINGLE, status=0, encoding="ascii"):
        proc = subprocess.run(
            [sys.executable, "-B", "-S", "-m", "lockpaths", "export", "-", *flags],
            input=data.encode("utf-8"), env={**os.environ, "PYTHONIOENCODING": encoding},
            cwd=ROOT, capture_output=True, timeout=15,
        )
        self.assertEqual(proc.returncode, status, (proc.stdout, proc.stderr))
        if status == 2:
            self.assertFalse(proc.stdout)
            self.assertTrue(proc.stderr)
            self.assertNotIn(b"Traceback", proc.stderr)
            return proc.stderr
        self.assertFalse(proc.stderr)
        return proc.stdout

    def test_header_only_edge_table_and_empty_json(self):
        flags = ["--root", "écran", "--table", "edges"]
        self.assertEqual(self.csv_cli(*flags), b"dependent_id,dependency_id\r\n")
        report = json.loads(self.csv_cli(*flags, "--json"))
        self.assertEqual(report["root"]["name"], "écran")
        self.assertEqual(report["root_id"], 1)
        self.assertEqual(report["rows"], [])

    def test_writes_utf8_even_when_terminal_uses_ascii(self):
        raw = self.csv_cli(data=SINGLE + WEIRD)
        self.assertEqual(raw, self.csv_cli("--csv", "--table", "packages",
                                           data=SINGLE + WEIRD, encoding="utf-8"))
        self.assertEqual(raw.count(b"\r\n"), 2)
        self.assertNotIn(b"\r\r", raw)
        self.assertIn("écran".encode(), raw)
        row, = csv.DictReader(io.StringIO(raw.decode("utf-8"), newline=""), strict=True)
        self.assertEqual(row["name"], "écran")
        self.assertEqual(row["version"], "1.2.3+build")
        self.assertEqual(row["source"], 'registry+https://index.invalid/a,"tag"')
        self.assertEqual(row["checksum"], 'value,"é"')
        self.assertEqual(row["distance"], "")

    def test_order_is_independent_of_toml_table_and_reference_order(self):
        app = '[[package]]\nname="app"\nversion="1.0.0"\ndependencies=["écran","a","a"]\n'
        leaf = '[[package]]\nname="a"\nversion="1.0.0"\n'
        a = app + leaf + SINGLE
        b = SINGLE + leaf + app.replace('"écran","a","a"', '"a","écran"')
        for table in ("packages", "edges"):
            self.assertEqual(self.csv_cli("--table", table, data=a),
                             self.csv_cli("--table", table, data=b))
        self.assertEqual(self.csv_cli("--table", "edges", data=a),
                         b"dependent_id,dependency_id\r\n2,1\r\n2,3\r\n")

    def test_validation_precedes_header_and_aliases_hide_bad_sources(self):
        self.csv_cli("--root", "missing", status=2)
        self.csv_cli("--csv", "--json", status=2)
        self.csv_cli("--table", "missing", status=2)
        self.csv_cli(data=SINGLE + 'dependencies=["absent"]\n', status=2)
        message = self.csv_cli("--alias-sources", data=SINGLE + WEIRD + 'dependencies=["?"]\n',
                               status=2)
        self.assertNotIn(b".invalid", message)
        self.assertIn(b"hidden", message)

    def test_metadata_and_inline_values_export_identically(self):
        before = (ROOT / "examples/legacy.lock").read_text(encoding="utf-8")
        after = (ROOT / "examples/modern.lock").read_text(encoding="utf-8")
        raw = self.csv_cli("--root", "desk", data=before)
        self.assertIn(b"synthetic-value-42", raw)
        self.assertEqual(raw, self.csv_cli("--root", "desk", data=after))
