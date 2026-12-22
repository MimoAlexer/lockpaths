"""Functional consistency checks for saved comparisons, without extraction."""

from copy import deepcopy
import csv
from hashlib import sha256
from io import BytesIO, StringIO
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

from lockpaths.bundle import bundle
from lockpaths.comparison import Comparison
from lockpaths.model import InputError, Lockfile
from lockpaths.replay import read_bundle

ROOT = Path(__file__).resolve().parents[1]


def as_bytes(item):
    return json.dumps(item).encode("utf-8")


def rewrite_csv(raw, column, value, row=1):
    table = list(csv.reader(StringIO(raw.decode(), newline="")))
    table[row][table[0].index(column)] = value
    result = StringIO(newline="")
    csv.writer(result).writerows(table)
    return result.getvalue().encode()


def repack(files, *, update=True):
    """Refresh the inventory separately to distinguish semantic and byte-level checks."""
    output = BytesIO()
    with ZipFile(output, "w") as archive:
        for name, body in files.items():
            if name == "manifest.json" and update:
                manifest = json.loads(body)
                for item in manifest["files"]:
                    content = files[item["name"]]
                    item.update(bytes=len(content), sha256=sha256(content).hexdigest())
                body = as_bytes(manifest)
            archive.writestr(name, body)
    output.seek(0)
    return output


class VerifyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.path = Path(folder.name).resolve() / "base.zip"
        a = Lockfile.load(ROOT / "examples/impact-before.lock")
        b = Lockfile.load(ROOT / "examples/impact-after.lock")
        bundle(Comparison(a, b, a.select("studio"), b.select("studio")),
               cls.path, trace=["asset", "render"])
        with ZipFile(cls.path) as archive:
            cls.files = {key: archive.read(key) for key in archive.namelist()}

    def run_cli(self, *args, payload=None, code=0):
        path = self.path if payload is None else "-"
        proc = subprocess.run([sys.executable, "-B", "-S", "-m", "lockpaths",
                               "verify", path, *args], cwd=ROOT, input=payload,
                              capture_output=True, timeout=30)
        self.assertEqual(proc.returncode, code, (proc.stdout, proc.stderr))
        if code:
            self.assertFalse(proc.stdout)
            self.assertNotIn(b"Traceback", proc.stderr)
            return proc.stderr.decode()
        self.assertFalse(proc.stderr)
        return proc.stdout.decode()

    def test_stdin_file_and_no_extraction(self):
        contents = self.path.read_bytes()
        disk = self.run_cli("--json")
        self.assertEqual(disk, self.run_cli("--json", payload=contents))
        data = json.loads(disk)
        self.assertTrue(data["consistent"])
        self.assertEqual(data["command"], "verify")
        self.assertEqual((data["files_checked"], data["before"]["edges"],
                          data["after"]["edges"]), (6, 8, 7))
        self.assertEqual(self.path.read_bytes(), contents)
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])
        self.assertIn("Consistent review bundle", self.run_cli())
        summary = json.loads(self.run_cli("--alias-sources", "--json"))
        self.assertTrue(summary["sources_aliased"])
        self.assertFalse(summary["archive_sources_aliased"])
        self.assertIn("retains its original source strings", self.run_cli("--alias-sources"))

    def test_prior_manifest_without_format_or_root_hints(self):
        files = dict(self.files)
        metadata = json.loads(files["manifest.json"])
        metadata.pop("lock_versions")
        metadata.pop("default_roots")
        metadata["version"] = "1.35.0"
        metadata["views"] = ["review", "impact", "by_branch", "routes", "dominators", "bridges"]
        files["manifest.json"] = as_bytes(metadata)
        saved = read_bundle(repack(files))
        self.assertIsNone(saved.before.version)
        self.assertEqual(saved.before.root(None), saved.before_root)
        self.assertEqual(saved.after.root(None), saved.after_root)

    def test_manifest_length_and_digest_errors(self):
        for payload, expected in [(b"changed", "size mismatch"),
                                  (b"?" * len(self.files["review.md"]), "digest mismatch")]:
            files = {**self.files, "review.md": payload}
            with self.assertRaisesRegex(InputError, expected):
                read_bundle(repack(files, update=False))

    def test_recomputed_hashes_do_not_hide_inconsistent_csv(self):
        cases = [
            ("packages.csv", "package_id", "0"),
            ("packages.csv", "before_distance", "999"),
            ("packages.csv", "after_role", "direct"),
            ("packages.csv", "after_checksum", "changed-checksum"),
            ("packages.csv", "dependencies_removed", "99"),
            ("packages.csv", "source_kind", "git"),
            ("packages.csv", "before_state", "outside_scope"),
            ("edges.csv", "dependency_id", "9000"),
            ("edges.csv", "state", "moved"),
            ("edges.csv", "dependent_id", "2"),
        ]
        for name, column, value in cases:
            with self.subTest(name=name, column=column):
                raw = rewrite_csv(self.files[name], column, value)
                self.assertNotEqual(raw, self.files[name])
                with self.assertRaises(InputError):
                    read_bundle(repack({**self.files, name: raw}))

    def test_duplicate_edge_and_duplicate_id(self):
        for name in ("edges.csv", "packages.csv"):
            data = self.files[name]
            with self.assertRaises(InputError):
                read_bundle(repack({**self.files, name: data + data.splitlines(True)[-1]}))

    def test_wrong_trace_path_and_ordinary_changes(self):
        original = json.loads(self.files["diff.json"])
        for kind in ("path", "edge", "trace", "root", "alias", "version"):
            with self.subTest(kind=kind):
                data = deepcopy(original)
                if kind == "path":
                    data["traces"][0]["before"]["packages"][0]["path"].reverse()
                elif kind == "edge":
                    data["edges_removed"].pop()
                elif kind == "trace":
                    data["traces"][0]["name"] = "untraced"
                elif kind == "root":
                    data["after"]["root"]["name"] = "viewer"
                elif kind == "alias":
                    data["sources_aliased"] = True
                else:
                    data["schema_version"] = True
                with self.assertRaises(InputError):
                    read_bundle(repack({**self.files, "diff.json": as_bytes(data)}))

    def test_tampered_metadata_or_unexpected_members(self):
        for field, value in (("schema_version", 20), ("changed", 1), ("limit", 0),
                             ("views", ["review"]), ("graph_context", 0),
                             ("lock_versions", {"before": 7, "after": 4}),
                             ("before", {"root": None}), ("trace", ["unknown"])):
            with self.subTest(field=field):
                meta = json.loads(self.files["manifest.json"])
                meta[field] = value
                files = {**self.files, "manifest.json": as_bytes(meta)}
                with self.assertRaises(InputError):
                    read_bundle(repack(files))
        files = {**self.files, "extra.txt": b"unexpected"}
        self.assertIn("ZIP member", self.run_cli(payload=repack(files).getvalue(), code=2))
        self.assertIn("review bundle", self.run_cli(payload=b"not a ZIP", code=2))
        self.assertIn("hidden", self.run_cli("--alias-sources", payload=b"truncated", code=2))

    def test_long_checksum_text_and_parser_setting_restoration(self):
        previous = csv.field_size_limit()
        value = "a" * 150000
        graph = Lockfile({"version": 3, "package": [
            {"name": "a", "version": "1.0.0", "checksum": value}]})
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "long.zip"
            bundle(Comparison(graph, graph, None, None), path)
            result = read_bundle(path)
            self.assertEqual(result.before.checksums[graph.select("a")], value)
        self.assertEqual(csv.field_size_limit(), previous)

    def test_alias_order_gaps_and_hidden_traces(self):
        # Rank 1 is omitted, and source-10 comes lexically before source-2.
        sources = [f"registry+https://index.invalid/{i:02d}" for i in range(12)]
        packages = [{"name": "aaa", "version": "1.0.0"},
                    {"name": "app", "version": "1.0.0", "dependencies": [
                        f"codec 1.0.0 ({src})" for src in sources]},
                    {"name": "sink", "version": "1.0.0"}]
        packages.extend({"name": "codec", "version": "1.0.0", "source": origin,
                         "dependencies": ["sink"]} for origin in sources)
        graph = Lockfile({"version": 3, "package": packages})
        root = graph.select("app")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "twins.zip"
            bundle(Comparison(graph, graph, root, root), path, alias=True,
                   trace=["aaa", "codec", "sink"])
            saved = read_bundle(path)
            self.assertEqual(saved.before.version, 3)
            self.assertEqual([p.source for p in saved.before.dependencies[root]],
                             [f"registry+source-{i}" for i in range(1, 13)])
            self.assertNotIn("aaa", saved.before.by_name)
