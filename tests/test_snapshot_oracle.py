"""Compare public commands on archived snapshots against the original inputs."""

from contextlib import redirect_stderr, redirect_stdout
import csv
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

from lockpaths.cli import main

PROJECT = Path(__file__).resolve().parents[1]
INPUTS = {side: PROJECT / "examples" / f"{side}.lock" for side in ("before", "after")}
QUERIES = (
    ("cover", "--target", "bits"),
    ("order", "--target", "bits"),
    ("order", "--target", "bits", "--chains", "--offset", "1", "--limit", "2"),
    ("order", "--target", "bits", "--diagram", "--hide-context"),
    ("stats", "--top", "2"), ("roots",), ("deps",), ("footprint", "--target", "bits"),
    ("dominators", "--edge", "app", "capture"), ("tree", "--depth", "3"),
    ("why", "bits", "--branches", "--mandatory"), ("disjoint", "bits", "--mode", "packages"),
    ("cycle", "bits", "--mandatory", "--branches"),
    ("impact", "bits"), ("simulate", "--avoid", "capture"),
    ("graph", "--root", "app", "--target", "bits"),
    ("workspace", "--root", "export", "--root", "capture", "--trace", "bits"),
    ("sources",), ("duplicates", "--root", "app", "--explain"),
)


def identity(row):
    return row["name"], row["version"], row["source"] or None


class SnapshotOracleTests(unittest.TestCase):
    def cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main([*map(str, args), "--json"])
        self.assertEqual(code, 0, (args, err.getvalue()))
        self.assertFalse(err.getvalue())
        return json.loads(out.getvalue())

    def create_bundle(self, *flags):
        folder = tempfile.TemporaryDirectory(prefix="lockpaths-snapshot-")
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name).resolve() / "two builds.zip"
        self.cli("bundle", INPUTS["before"], INPUTS["after"], "--output", self.path, *flags)
        with ZipFile(self.path) as archive:
            self.manifest = json.loads(archive.read("manifest.json"))
            rows = csv.DictReader(io.StringIO(archive.read("packages.csv").decode("utf-8")))
            self.union_ids = {identity(row): int(row["package_id"]) for row in rows}

    def snapshot(self, side, command, *options):
        data = self.cli(command, self.path, *options, "--snapshot", side)
        self.assertEqual(data.pop("snapshot"), side)
        self.assertEqual(data.pop("bundle_version"), self.manifest["version"])
        self.assertEqual(data.pop("selected_root"), self.manifest[side]["root"])
        self.assertIs(data.pop("archive_sources_aliased"), False)
        self.assertIs(data.pop("sources_aliased"), False)
        return data

    def test_whole_file_cli_equality(self):
        self.create_bundle()
        for side, source in INPUTS.items():
            for command, *options in QUERIES:
                with self.subTest(side=side, command=command):
                    expected = self.cli(command, source, *options)
                    self.assertEqual(self.snapshot(side, command, *options), expected)

    def test_export_uses_two_build_union_keys(self):
        self.create_bundle()
        for side, source in INPUTS.items():
            remap = {}
            for table in ("packages", "edges"):
                with self.subTest(side=side, table=table):
                    options = ("--table", table, "--root", "app")
                    expected = self.cli("export", source, *options)
                    if table == "packages":
                        remap = {r["package_id"]: self.union_ids[identity(r)] for r in expected["rows"]}
                        # The new stamp sorts last, so only AFTER has gaps in this union.
                        if side == "after":
                            self.assertTrue(any(k != v for k, v in remap.items()))
                    expected["root_id"] = remap[expected["root_id"]]
                    for row in expected["rows"]:
                        for key in ("package_id", "dependent_id", "dependency_id"):
                            if key in row:
                                row[key] = remap[row[key]]
                    self.assertEqual(self.snapshot(side, "export", *options), expected)

    def test_saved_root_and_remapped_root_are_automatic(self):
        self.create_bundle("--root", "export", "--after-root", "preview")
        for side, root in (("before", "export"), ("after", "preview")):
            for query in (("stats",), ("why", "bits", "--count"), ("impact", "bits")):
                with self.subTest(side=side, command=query[0]):
                    command, *options = query
                    expected = self.cli(command, INPUTS[side], *options, "--root", root)
                    self.assertEqual(self.snapshot(side, *query), expected)

        proc = subprocess.run(
            [sys.executable, "-B", "-S", "-m", "lockpaths", "why", self.path, "bits",
             "--snapshot", "after", "--count", "--json"],
            cwd=PROJECT, capture_output=True, encoding="utf-8", timeout=15,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout),
                         self.cli("why", self.path, "bits", "--snapshot", "after", "--count"))
