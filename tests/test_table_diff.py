"""Run actual comparison exports, including differences without changed edges."""

import csv
import io
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
A, B = "examples/before.lock", "examples/after.lock"


class ComparisonExportTests(unittest.TestCase):
    def run_cli(self, *flags, first=A, stream=None, status=0, as_json=False):
        proc = subprocess.run(
            [sys.executable, "-B", "-S", "-m", "lockpaths", "export", first,
             *flags, *(["--json"] if as_json else [])],
            cwd=ROOT, input=stream, capture_output=True, timeout=12,
        )
        self.assertEqual(proc.returncode, status, (proc.stdout, proc.stderr))
        if status == 2:
            self.assertFalse(proc.stdout)
            self.assertTrue(proc.stderr)
            self.assertNotIn(b"Traceback", proc.stderr)
            return proc.stderr
        self.assertFalse(proc.stderr)
        return json.loads(proc.stdout) if as_json else proc.stdout

    def test_root_remapping_source_alias_and_full_diff_counts(self):
        old, after = "examples/suite.lock", "examples/suite-next.lock"
        args = ["--root", "desktop", "--after-root", "client", "--alias-sources"]
        data = self.run_cli("--compare", after, *args, "--exit-code", status=1,
                            first=old, as_json=True)
        self.assertNotIn(".invalid", json.dumps(data))
        equivalent = self.run_cli("--compare", "-", *args, first=old,
                                  stream=(ROOT / after).read_bytes(), as_json=True)
        self.assertEqual(data, equivalent)
        report = json.loads(subprocess.check_output(
            [sys.executable, "-B", "-S", "-m", "lockpaths", "diff", old, after, *args,
             "--json", "--summary"], cwd=ROOT, timeout=12))
        self.assertEqual(data["counts"], report["counts"])
        self.assertEqual(data["changed"], report["changed"])
        packages = {p["package_id"]: p for p in data["rows"]}
        for side, root in (("before", "desktop"), ("after", "client")):
            item = packages[data[side]["root_id"]]
            self.assertEqual(item["name"], root)
            self.assertEqual(item[side + "_role"], "root")

    def test_checksum_only_edge_output_and_unscoped_roles(self):
        old = "examples/modern.lock"
        updated = (ROOT / old).read_bytes().replace(b"synthetic-value-42", b"other-value")
        flags = ("--compare", "-", "--changes-only", "--exit-code")
        output = self.run_cli(*flags, "--table", "edges", first=old, stream=updated, status=1)
        self.assertEqual(output, b"dependent_id,dependency_id,state\r\n")
        package, = self.run_cli(*flags, first=old, stream=updated, status=1, as_json=True)["rows"]
        self.assertEqual(package["state"], "changed")
        self.assertEqual(package["before_role"], "unscoped")
        self.assertEqual(package["before_checksum"], "synthetic-value-42")
        self.assertEqual(package["after_checksum"], "other-value")
        self.assertIsNone(package["after_distance"])

    def test_subtree_depth_changes_without_incident_edits(self):
        path = "examples/routes-before.lock"
        raw = (ROOT / path).read_bytes().replace(b'["camera", "editor", "export", "metrics"]',
                                               b'["camera", "editor", "export", "metrics", "filter"]')
        data = self.run_cli("--compare", "-", "--root", "studio", "--changes-only",
                            first=path, stream=raw, as_json=True)
        row = next(p for p in data["rows"] if p["name"] == "pixels")
        self.assertEqual((row["before_distance"], row["after_distance"]), (3, 2))
        self.assertEqual((row["before_role"], row["after_role"]), ("transitive", "transitive"))
        self.assertEqual(row["state"], "changed")
        self.assertEqual(sum(v for k, v in row.items() if k.startswith("depend")), 0)

    def test_equal_selection_and_only_changes_outside_scope(self):
        path = "examples/suite.lock"
        modified = (ROOT / path).read_bytes().replace(b'name = "docs-tool"', b'name = "manual"')
        data = self.run_cli("--compare", "-", "--root", "server", "--changes-only",
                            "--exit-code", first=path, stream=modified, as_json=True)
        self.assertFalse(data["changed"])
        self.assertEqual(data["rows"], [])
        self.assertTrue(data["changes_only"])
        for table in ("packages", "edges"):
            output = self.run_cli("--compare", A, "--table", table, "--changes-only", "--exit-code")
            self.assertEqual(list(csv.DictReader(io.StringIO(output.decode()))), [])
            self.assertTrue(output.endswith(b"\r\n"))

    def test_compare_argument_errors_and_source_alias_diagnostics(self):
        for args in [("--after-root", "app"), ("--exit-code",), ("--changes-only",),
                     ("--compare", B, "--after-root", "app"),
                     ("--compare", A, "--compare", B)]:
            with self.subTest(flags=args):
                self.run_cli(*args, status=2)
        self.assertIn(b"once", self.run_cli("--compare", "-", first="-", status=2))
        hidden = self.run_cli("--compare", B, "--root", "app", "--after-root", "missing",
                              "--alias-sources", status=2)
        self.assertNotIn(b"missing", hidden)
        self.assertIn(b"hidden", hidden)
