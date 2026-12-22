"""Verify the offline wheel independently of its builder and any installer."""

import base64
import configparser
import csv
from email.parser import BytesParser
import hashlib
import io
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

from lockpaths import __version__

ROOT = Path(__file__).resolve().parents[1]
STEM = f"lockpaths-{__version__}"
WHEEL = f"{STEM}-py3-none-any.whl"
INFO = f"{STEM}.dist-info"
RECORD = f"{INFO}/RECORD"


class WheelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        scratch = tempfile.TemporaryDirectory(prefix="lockpaths wheel ")
        cls.addClassCleanup(scratch.cleanup)
        first = Path(scratch.name) / "first build"
        second = Path(scratch.name) / "second build"
        for output in (first, second):
            subprocess.run(
                [sys.executable, "-I", "-B", "-S", str(ROOT / "tools/build_release.py"),
                 "--out", str(output)],
                cwd=scratch.name, stdout=subprocess.PIPE, check=True, timeout=30,
            )
        cls.wheel = first / WHEEL
        cls.rebuilt = second / WHEEL
        cls.app = first / f"{STEM}.pyz"

    def test_reproducible_wheel_bytes(self):
        self.assertEqual(self.wheel.read_bytes(), self.rebuilt.read_bytes())

    def test_exact_zipapp_payload_and_dist_info(self):
        with ZipFile(self.app) as app, ZipFile(self.wheel) as wheel:
            payload = [name for name in app.namelist() if name.startswith("lockpaths/")]
            self.assertIn("lockpaths/__main__.py", payload)
            self.assertNotIn("__main__.py", wheel.namelist())
            info = ("METADATA", "WHEEL", "entry_points.txt", "RECORD")
            expected = set(payload) | {f"{INFO}/{name}" for name in info}
            self.assertCountEqual(wheel.namelist(), expected)
            for name in payload:
                with self.subTest(path=name):
                    self.assertEqual(wheel.read(name), app.read(name))

    def test_metadata_and_compatibility(self):
        with ZipFile(self.wheel) as wheel:
            metadata = BytesParser().parsebytes(wheel.read(f"{INFO}/METADATA"))
            tags = BytesParser().parsebytes(wheel.read(f"{INFO}/WHEEL"))
        self.assertFalse(metadata.defects or tags.defects)
        self.assertRegex(metadata.get("Metadata-Version", ""), r"^\d+\.\d+$")
        self.assertEqual(metadata.get_all("Name"), ["lockpaths"])
        self.assertEqual(metadata.get_all("Version"), [__version__])
        self.assertEqual(metadata.get_all("Requires-Python"), [">=3.11"])
        self.assertNotIn("Requires-Dist", metadata)
        self.assertEqual(tags.get_all("Wheel-Version"), ["1.0"])
        self.assertEqual(tags.get_all("Root-Is-Purelib"), ["true"])
        self.assertEqual(tags.get_all("Tag"), ["py3-none-any"])

    def test_console_entry_point(self):
        config = configparser.ConfigParser(interpolation=None)
        config.optionxform = str
        with ZipFile(self.wheel) as wheel:
            config.read_string(wheel.read(f"{INFO}/entry_points.txt").decode("utf-8"))
        self.assertEqual(config.defaults(), {})
        self.assertEqual(config.sections(), ["console_scripts"])
        expected = {"lockpaths": "lockpaths.__main__:entrypoint"}
        self.assertEqual(dict(config["console_scripts"]), expected)

    def test_record_covers_every_file_once(self):
        with ZipFile(self.wheel) as wheel:
            record = wheel.read(RECORD).decode("utf-8")
            rows = list(csv.reader(io.StringIO(record, newline=""), strict=True))
            self.assertTrue(all(len(row) == 3 for row in rows), "expected three fields per RECORD row")
            self.assertCountEqual([row[0] for row in rows], set(wheel.namelist()))
            self.assertIn([RECORD, "", ""], rows)
            for name, digest, size in rows:
                if name == RECORD:
                    continue
                with self.subTest(path=name):
                    data = wheel.read(name)
                    raw = base64.urlsafe_b64encode(hashlib.sha256(data).digest())
                    self.assertEqual(digest, "sha256=" + raw.rstrip(b"=").decode("ascii"))
                    self.assertEqual(size, str(len(data)))
