"""Atomic creation, public receipts, limited views and deterministic output."""

from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from lockpaths import __version__
from lockpaths.bundle import bundle
from lockpaths.comparison import Comparison
from lockpaths.model import Lockfile, OutputError

ROOT = Path(__file__).resolve().parents[1]
BEFORE = ROOT / "examples/impact-before.lock"
AFTER = ROOT / "examples/impact-after.lock"


class ReviewBundleTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="lockpaths bundle ")
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name).resolve()
        self.destination = self.folder / "comparison review.zip"

    def query(self, *args, old=BEFORE, new=AFTER, destination=None, code=0, text=False,
              payload=None, seed="42"):
        argv = [sys.executable, "-B", "-S", "-m", "lockpaths", "bundle", old, new,
                "--output", destination or self.destination, *args]
        if not text:
            argv.append("--json")
        run = subprocess.run(argv, cwd=ROOT, text=True, capture_output=True, timeout=30,
                             input=payload, env={**os.environ, "PYTHONHASHSEED": seed})
        self.assertEqual(run.returncode, code, (run.stdout, run.stderr))
        if code == 2:
            self.assertFalse(run.stdout)
            self.assertNotIn("Traceback", run.stderr)
            return run.stderr
        self.assertFalse(run.stderr)
        return run.stdout if text else json.loads(run.stdout)

    def test_receipt_and_deterministic_metadata(self):
        args = ("--root", "studio", "--trace", "asset", "--trace", "asset", "--alias-sources")
        result = self.query(*args, "--exit-code", code=1)
        raw = self.destination.read_bytes()
        self.assertEqual(result, {
            "command": "bundle", "schema_version": 1, "output": str(self.destination),
            "file_count": 7, "changed": True, "bytes": len(raw), "sources_aliased": True,
            "sha256": sha256(raw).hexdigest(),
        })
        second = self.folder / "other.zip"
        text = self.query(*args, destination=second, text=True, seed="9109")
        self.assertIn("7 files", text)
        self.assertIn(result["sha256"], text)
        self.assertEqual(second.read_bytes(), raw)
        with ZipFile(self.destination) as archive:
            for item in archive.infolist():
                self.assertEqual(item.date_time, (1980, 1, 1, 0, 0, 0))
                self.assertEqual(item.external_attr >> 16, 0o100644)
            manifest = json.loads(archive.read("manifest.json"))
            self.assertEqual(manifest["trace"], ["asset"])
            self.assertEqual(manifest["version"], __version__)
            self.assertEqual(manifest["graph_context"], 1)
            review = archive.read("review.md").decode("utf-8")
            self.assertEqual(review.count("## Trace "), 1)
            self.assertIn("Shortest surviving route", review)

    def test_reject_directory_spellings_before_path_normalization(self):
        for output in ("-", str(self.folder / "absent") + os.sep,
                       str(self.folder / "absent") + os.sep + "."):
            with self.subTest(output=output):
                problem = self.query(destination=output, code=2)
                self.assertIn("expected a new filename", problem)
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_optional_zlib_uses_uncompressed_members(self):
        from zipfile import ZIP_STORED

        a, b = Lockfile.load(BEFORE), Lockfile.load(AFTER)
        delta = Comparison(a, b, a.select("studio"), b.select("studio"))
        with patch("lockpaths.bundle.zipfile.zlib", None):
            bundle(delta, self.destination)
        with ZipFile(self.destination) as archive:
            self.assertTrue(all(item.compress_type == ZIP_STORED for item in archive.infolist()))
            self.assertIsNone(archive.testzip())

    def test_output_exists_and_alias_diagnostic_is_actionable(self):
        self.destination.write_bytes(b"retain this file")
        problem = self.query("--alias-sources", code=2)
        self.assertIn("output already exists", problem)
        self.assertEqual(self.destination.read_bytes(), b"retain this file")
        self.assertEqual(list(self.folder.iterdir()), [self.destination])

    def test_existing_dangling_symlink_is_never_followed(self):
        absent = self.folder / "uncreated"
        try:
            self.destination.symlink_to(absent)
        except (OSError, NotImplementedError) as exc:
            self.skipTest(f"symlink creation unavailable: {exc}")
        self.assertIn("already exists", self.query(code=2))
        self.assertTrue(self.destination.is_symlink())
        self.assertFalse(absent.exists())

    def test_errors_do_not_leave_partial_archives(self):
        missing = self.folder / "absent" / "out.zip"
        self.assertIn("directory does not exist", self.query(destination=missing, code=2))
        self.assertIn("--root", self.query("--after-root", "studio", code=2))
        self.assertIn("--trace", self.query("--trace", "asset@1.0.0", code=2))
        self.assertIn("--output", self.query("--output", "second", code=2))
        self.assertIn("only once", self.query(old="-", new="-", code=2))
        self.assertIn("Input details hidden", self.query("--alias-sources", old="-",
                                                        payload="bad [ input", code=2))
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_late_failure_and_concurrent_creator(self):
        a, b = Lockfile.load(BEFORE), Lockfile.load(AFTER)
        delta = Comparison(a, b, a.select("studio"), b.select("studio"))

        def claim(source, destination):
            Path(destination).write_bytes(b"someone else's file")
            raise FileExistsError

        with patch("lockpaths.bundle.diff_dot", side_effect=OSError("synthetic write failure")):
            with self.assertRaises(OutputError):
                bundle(delta, self.destination)
        self.assertFalse(list(self.folder.iterdir()))
        with patch("lockpaths.bundle.os.link", side_effect=claim):
            with self.assertRaisesRegex(OutputError, "output already exists"):
                bundle(delta, self.destination)
        self.assertEqual(self.destination.read_bytes(), b"someone else's file")
        self.assertEqual(list(self.folder.iterdir()), [self.destination])

    def test_stdin_repeatability_and_rank_limits(self):
        flags = ("--root", "studio", "--trace", "asset", "--limit", "1")
        self.query(*flags, old="-", payload=BEFORE.read_text(encoding="utf-8"))
        repeat = self.folder / "repeat.zip"
        self.query(*flags, destination=repeat)
        self.assertEqual(repeat.read_bytes(), self.destination.read_bytes())
        with ZipFile(repeat) as archive:
            diff = json.loads(archive.read("diff.json"))
            self.assertEqual(len(diff["edges_removed"]), 4)
            self.assertIn("**Rows omitted** 1", archive.read("review.md").decode("utf-8"))
            self.assertEqual(json.loads(archive.read("manifest.json"))["limit"], 1)

    def test_multi_view_review_reuses_the_removal_index(self):
        from lockpaths.dominator_diff import _intersections

        a, b = Lockfile.load(BEFORE), Lockfile.load(AFTER)
        delta = Comparison(a, b, a.select("studio"), b.select("studio"))
        with patch("lockpaths.dominator_diff._intersections", wraps=_intersections) as calls:
            bundle(delta, self.destination, trace=["asset"])
            self.assertEqual(calls.call_count, 1)
