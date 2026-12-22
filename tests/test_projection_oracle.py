"""Check SQLite projections against replayed intervals and composed build positions."""

from contextlib import closing, redirect_stderr, redirect_stdout
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from lockpaths.cli import main


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
TABLES = ("snapshots", "packages", "memberships", "edges")


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def stored(path):
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        return {name: [dict(r) for r in db.execute(f"SELECT * FROM {name}")] for name in TABLES}


class ProjectionOracleTests(unittest.TestCase):
    def cli(self, *args):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            status = main([*map(str, args), "--json"])
        self.assertEqual(status, 0, (args, err.getvalue()))
        self.assertEqual(err.getvalue(), "")
        return json.loads(out.getvalue())

    def capture(self, names, *flags):
        self.folder = Path(self.enterContext(TemporaryDirectory())).resolve()
        files = [EXAMPLES / f"{name}.lock" for name in names]
        self.originals = {path: digest(path) for path in files}
        source = self.folder / "initial history.sqlite"
        self.cli("history", *files, "--database", source, *flags)
        self.originals[source] = digest(source)
        return source

    def project(self, source, selection, previous=(), alias=False):
        output = self.folder / f"generation-{len(previous) + 1}.sqlite"
        args = ["history", source, "--from-history"]
        for index in selection:
            args.extend(["--build", index])
        if alias:
            args.append("--alias-sources")
        expected = {name: self.cli(*args, "--table", name)["rows"] for name in TABLES}
        self.cli(*args, "--database", output)
        actual = stored(output)
        for table in TABLES:
            self.assertCountEqual(actual[table], expected[table], table)
        receipt = self.cli("verify", output, "--history", "--list-builds")
        self.assertIs(receipt["consistent"], True)
        self.assertEqual(receipt["build_count"], len(selection))
        self.assertEqual(receipt["rows"], {k: len(v) for k, v in expected.items()})
        self.assertEqual([b["file"] for b in receipt["builds"]], [r["file"] for r in expected["snapshots"]])

        # Compose positions through each previous selection, including repeats.
        lineage = [(self.originals[source], len(stored(source)["snapshots"]), selection)]
        for checksum, count, builds in previous:
            lineage.append((checksum, count, [builds[i - 1] for i in selection]))
        self.assertEqual([(item["sha256"], item["build_count"], item["source_builds"])
                          for item in receipt["lineage"]], lineage)
        for path, original_hash in self.originals.items():
            self.assertEqual(digest(path), original_hash, path.name)
        self.originals[output] = digest(output)
        return output, lineage

    def test_two_generations_preserve_sparse_keys_and_stored_aliases(self):
        source = self.capture(("before", "trial", "after"), "--root", "app", "--alias-sources")
        first, chain = self.project(source, [3, 2, 3])
        second, chain = self.project(first, [1, 3, 2], chain)
        self.assertEqual([indices for _, _, indices in chain], [[1, 3, 2], [3, 3, 2]])
        catalog = {p["package_id"]: p["source"] for p in stored(source)["packages"]}
        for path in (first, second):
            rows = stored(path)["packages"]
            keys = {p["package_id"] for p in rows}
            self.assertNotEqual(keys, set(range(1, len(keys) + 1)))
            self.assertEqual({p["package_id"]: p["source"] for p in rows}, {i: catalog[i] for i in keys})
            self.assertEqual([p["source"] for p in rows if p["name"] == "stamp"], ["git+source-2"])

    def test_alias_on_projection_and_different_ancestor_sizes(self):
        source = self.capture(("before", "trial", "after", "before"))
        first, chain = self.project(source, [1, 3], alias=True)
        second, chain = self.project(first, [2, 1, 2], chain)
        self.assertEqual([count for _, count, _ in chain], [2, 4])
        self.assertEqual(chain[-1][2], [3, 1, 3])
        for path in (first, second):
            origins = {p["source"] for p in stored(path)["packages"]}
            self.assertEqual(origins, {None, "registry+source-1", "git+source-1", "git+source-2"})
