"""Exercise bundle creation and every exported table through the public CLI."""

import csv
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
FILES = {"README.md", "review.md", "diff.json", "packages.csv", "edges.csv", "changes.dot"}
BEFORE, AFTER = "examples/before.lock", "examples/after.lock"


def identity(p):
    return p["name"], p["version"], p["source"] or None


def table(data):
    return list(csv.DictReader(io.StringIO(data.decode("utf-8"), newline=""), strict=True))


class BundleOracleTests(unittest.TestCase):
    def cli(self, *args, code=0):
        result = subprocess.run([sys.executable, "-B", "-S", "-m", "lockpaths", *args],
                                cwd=ROOT, capture_output=True, timeout=15)
        self.assertEqual(result.returncode, code, (args, result.stdout, result.stderr))
        self.assertFalse(result.stderr)
        return result.stdout

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="lockpaths-bundle-")
        self.addCleanup(self.tmp.cleanup)
        self.directory = Path(self.tmp.name).resolve()

    def unpack(self, path, diff, alias):
        with ZipFile(path) as archive:
            self.assertCountEqual(archive.namelist(), FILES | {"manifest.json"})
            self.assertIsNone(archive.testzip())
            files = {name: archive.read(name) for name in archive.namelist()}
        manifest = json.loads(files["manifest.json"])
        entries = manifest["files"]
        self.assertCountEqual([e["name"] for e in entries], FILES)
        for entry in entries:
            body = files[entry["name"]]
            self.assertTrue(body)
            self.assertEqual(entry["bytes"], len(body))
            self.assertEqual(entry["sha256"], hashlib.sha256(body).hexdigest())
        for key in ("before", "after", "changed", "counts"):
            self.assertEqual(manifest[key], diff[key])
        self.assertIs(manifest["sources_aliased"], alias)
        self.assertNotIn(b"examples/", files["manifest.json"])
        for body in files.values():
            self.assertNotIn(self.directory.name.encode(), body)
            if alias:
                self.assertNotIn(b".invalid", body)
        return files

    def check_joins(self, files, diff):
        packages = table(files["packages.csv"])
        edges = table(files["edges.csv"])
        by_id = {p["package_id"]: identity(p) for p in packages}
        self.assertEqual(len(by_id), len(packages))
        for edge in edges:
            self.assertIn(edge["dependent_id"], by_id)
            self.assertIn(edge["dependency_id"], by_id)
        for state in ("added", "removed"):
            self.assertCountEqual([identity(p) for p in packages if p["state"] == state],
                                  list(map(identity, diff[state])))
            self.assertCountEqual(
                [(by_id[e["dependent_id"]], by_id[e["dependency_id"]])
                 for e in edges if e["state"] == state],
                [(identity(e["from"]), identity(e["to"])) for e in diff["edges_" + state]],
            )
        for side in ("before", "after"):
            self.assertEqual(sum(p[side + "_state"] == "present" for p in packages),
                             diff[side]["packages"])
            excluded = "added" if side == "before" else "removed"
            self.assertEqual(sum(e["state"] != excluded for e in edges), diff[side]["edges"])

    def check_outputs(self, old, new, *, flags=(), trace=(), limit="all", repeat=False):
        output = self.directory / "review bundle.zip"
        args = ("bundle", old, new, *flags, *trace, "--limit", limit)
        expected_diff = self.cli("diff", old, new, *flags, *trace, "--json")
        diff = json.loads(expected_diff)
        receipt = self.cli(*args, "--output", output, "--exit-code", "--json", code=int(diff["changed"]))
        self.assertIsInstance(json.loads(receipt), dict)
        if repeat:
            other = self.directory / "second.zip"
            self.cli(*args, "--output", other)
            self.assertEqual(output.read_bytes(), other.read_bytes())

        files = self.unpack(output, diff, "--alias-sources" in flags)
        self.assertEqual(files["diff.json"], expected_diff)
        for name in ("packages", "edges"):
            expected = self.cli("export", old, "--compare", new, *flags, "--table", name)
            self.assertEqual(files[name + ".csv"], expected)
        self.assertEqual(files["changes.dot"], self.cli("graph-diff", old, new, *flags, "--context", "1"))
        self.check_joins(files, diff)
        return files

    def test_reproducible_aliased_rooted_report(self):
        files = self.check_outputs(BEFORE, AFTER, flags=("--root", "app", "--alias-sources"),
                                   trace=("--trace", "stamp"), limit="1", repeat=True)
        review = files["review.md"].decode()
        for heading in ("Direct dependencies", "Before impact", "After impact", "First-hop changes",
                        "Shortest route changes", "Single package removals", "Reachability bridges",
                        "Trace `stamp`"):
            self.assertIn(heading, review)
        self.assertEqual(review.count("Trace `stamp`"), 1)
        for alias in (b"git+source-1", b"git+source-2"):
            for name in ("packages.csv", "review.md", "diff.json", "changes.dot"):
                self.assertIn(alias, files[name])

    def test_whole_file_no_change(self):
        files = self.check_outputs(BEFORE, BEFORE)
        self.assertNotIn(b"First-hop changes", files["review.md"])

    def test_remapped_workspace(self):
        workspace = "examples/workspace.lock"
        self.check_outputs(workspace, workspace, flags=("--root", "editor", "--after-root", "plugin"),
                           trace=("--trace", "bridge"))
