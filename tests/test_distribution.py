"""Prove that the source ships everything required to run from a clean directory."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

from lockpaths import __version__
from lockpaths.samples import SAMPLES

ROOT = Path(__file__).resolve().parents[1]
STEM = f"lockpaths-{__version__}"


class DistributionTests(unittest.TestCase):
    def test_reproducible_archive_and_isolated_zipapp(self):
        with tempfile.TemporaryDirectory(prefix="lockpaths distribution ") as folder:
            first = Path(folder) / "build one"
            second = Path(folder) / "build two"
            for destination in (first, second):
                subprocess.run(
                    [sys.executable, "-I", "-B", "-S", str(ROOT / "tools/build_release.py"),
                     "--out", str(destination)], cwd=folder, capture_output=True,
                    timeout=20, check=True,
                )
            for ext in ("zip", "pyz"):
                name = f"{STEM}.{ext}"
                self.assertEqual((first / name).read_bytes(), (second / name).read_bytes())
            with ZipFile(first / f"{STEM}.zip") as archive:
                self.assertIsNone(archive.testzip())
                self.assertIn(f"{STEM}/lockpaths/__main__.py", archive.namelist())
                self.assertIn(f"{STEM}/examples/before.lock", archive.namelist())
            app = first / f"{STEM}.pyz"
            with ZipFile(app) as bundle:
                self.assertEqual({f"lockpaths/_examples/{n}.lock" for n in SAMPLES},
                                 {k for k in bundle.namelist() if k.endswith(".lock")})
                for n in SAMPLES:
                    self.assertEqual(bundle.read(f"lockpaths/_examples/{n}.lock"),
                                     (ROOT / "examples" / f"{n}.lock").read_bytes())
            portable = [sys.executable, "-I", "-B", "-S", str(app)]
            emitted = subprocess.check_output([*portable, "demo", "--emit", "before"],
                                               cwd=folder, timeout=10)
            self.assertEqual(emitted, (ROOT / "examples/before.lock").read_bytes())
            demo = subprocess.check_output([*portable, "demo", "--json"], cwd=folder, timeout=10)
            self.assertEqual(json.loads(demo)["reports"]["diff"]["counts"]["edges_added"], 4)
            args = ["why", str(ROOT / "examples/before.lock"), "codec@1.0.0", "--json"]
            expected = subprocess.check_output(
                [sys.executable, "-B", "-S", "-m", "lockpaths", *args], cwd=ROOT, timeout=10,
            )
            isolated = subprocess.check_output(
                [sys.executable, "-I", "-B", "-S", str(first / f"{STEM}.pyz"), *args],
                cwd=folder, timeout=10,
            )
            self.assertEqual(isolated, expected)
            timed = subprocess.check_output(
                [sys.executable, "-I", "-B", "-S", str(ROOT / "tools/benchmark.py"),
                 "--app", str(first / f"{STEM}.pyz"), "--packages", "4", "--runs", "1",
                 "--command", "footprint", "--command", "history", "--json"],
                cwd=folder, timeout=20,
            )
            timing = json.loads(timed)
            self.assertEqual((timing["entry"], timing["packages"], timing["edges"]), ("zipapp", 4, 4))
            self.assertEqual([r["command"] for r in timing["results"]], ["footprint", "history"])
            for report in timing["results"]:
                self.assertGreater(report["bytes"], 0)
                self.assertEqual(report["samples_ms"], [report["median_ms"]])
