"""Round-trip history files without changing them or inferring unavailable IDs."""

from contextlib import closing, redirect_stderr, redirect_stdout
import csv
from io import StringIO
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from lockpaths.cli import main
from lockpaths.history_reader import open_history


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
SERIES = [EXAMPLES / f"{name}.lock" for name in ("before", "trial", "after")]


class HistoryCLICase(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.path = self.folder / "builds Σ #50%.sqlite"

    def cli(self, *args, raw=False, error=False, code=0):
        expected = code
        out, err = StringIO(), StringIO()
        argv = [*map(str, args)]
        if not raw:
            argv.append("--json")
        with redirect_stdout(out), redirect_stderr(err):
            try:
                code = main(argv)
            except SystemExit as exc:
                code = exc.code
        if error:
            self.assertEqual(code, 2, args)
            self.assertNotIn("Traceback", err.getvalue())
            self.assertFalse(out.getvalue())
            return err.getvalue()
        self.assertEqual(code, expected, err.getvalue())
        self.assertFalse(err.getvalue())
        return out.getvalue() if raw else json.loads(out.getvalue())

    def save(self, names=SERIES, *args):
        self.cli("history", *names, *args, "--database", self.path)
        return self.path


class BuildSnapshotTests(HistoryCLICase):
    def test_read_only_uri_and_textual_checksum(self):
        # A literal question mark is legal on POSIX and significant in a URI.
        if self.folder.drive == "":
            self.path = self.folder / "builds ? Σ #50%.sqlite"
        trial = self.folder / "trial.lock"
        trial.write_text(SERIES[1].read_text(encoding="utf-8") + '\nchecksum="demo-42"\n',
                         encoding="utf-8")
        path = self.save([SERIES[0], trial, SERIES[2]], "--root", "app")
        before = path.read_bytes()
        with open_history(path) as db:
            self.assertEqual(db.db.execute("PRAGMA query_only").fetchone()[0], 1)
            self.assertEqual(db.db.execute("PRAGMA trusted_schema").fetchone()[0], 0)
            build = db.build(2)
            self.assertEqual(build.root.name, "app")
            self.assertEqual(build.graph.version, 4)
            self.assertIn("demo-42", build.graph.checksums.values())
        self.assertIn("preview@", self.cli("why", path, "probe", "--build", "02", raw=True))
        self.cli("why", path, "probe", "--build", "3", error=True)
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(set(self.folder.iterdir()), {path, trial})

    def test_membership_gap_single_build_override_and_same_version_twins(self):
        f = EXAMPLES / "workspace.lock"
        path = self.save([f, f, f], "--root", "plugin", "--root-at", "2", "editor")
        for i in (1, 3):
            both = self.cli("export", path, "--build", i)["rows"]
            self.assertEqual([p["name"] for p in both], ["bridge", "bridge", "plugin"])
        data = self.cli("export", path, "--build", 2)
        self.assertEqual(data["root"]["name"], "editor")
        self.assertEqual([r["name"] for r in data["rows"]], ["bridge", "editor"])
        self.assertNotEqual(data["rows"][0]["package_id"], 1)
        self.assertIn("registry+", data["rows"][0]["source"])
        self.cli("stats", path, "--build", 2, "--root", "bridge::local", error=True)
        self.assertEqual(self.cli("stats", path, "--build", 2, "--root", "bridge")["package_count"], 1)

    def test_twelve_source_aliases_preserve_path_order_and_csv_keys(self):
        f = self.folder / "variants.lock"
        sources = [f"registry+https://r{i:02}.invalid/index" for i in range(12)]
        refs = [f"part 1.0.0 ({s})" for s in reversed(sources)]
        body = ['[[package]]', 'name="app"', 'version="1.0.0"', "dependencies=" + json.dumps(refs)]
        for source in sources:
            body += ['[[package]]', 'name="part"', 'version="1.0.0"', f'source="{source}"',
                     'dependencies=["sink"]']
        body += ['[[package]]', 'name="sink"', 'version="1.0.0"']
        f.write_text("\n".join(body), encoding="utf-8")
        path = self.save([f, f], "--root", "app", "--alias-sources")
        paths = self.cli("why", path, "sink", "--build", 1, "--alias-sources")["paths"]
        aliases = [f"registry+source-{i}" for i in range(1, 13)]
        self.assertEqual([p[1]["source"] for p in paths], aliases)
        pair = self.cli("path-diff", path, "--from-history", 2, 1, "--target", "sink",
                        "--kind", "retained", "--limit", 12, "--alias-sources")
        self.assertEqual([p[1]["source"] for p in pair["paths"]], aliases)
        raw = self.cli("export", path, "--build", 2, "--alias-sources", raw=True)
        self.assertEqual([p["source"] for p in csv.DictReader(StringIO(raw)) if p["name"] == "part"], aliases)

    def test_reject_unavailable_or_ambiguous_inputs_without_reading_them(self):
        for options in (("--build", 0), ("--build", -1), ("--build", "9" * 5000),
                        ("--build", 1, "--build", 2), ("--build", 1, "--snapshot", "after"),
                        ("--build", 1, "--compare", "next"), ("--build", 1, "--from-bundle")):
            self.cli("export", self.path, *options, error=True)
        self.assertIn("named", self.cli("stats", "-", "--build", 1, error=True))
        self.cli("stats", self.path, "--build", 1, error=True)
        self.assertFalse(self.path.exists())
        self.path.write_text("unrelated", encoding="utf-8")
        self.cli("stats", self.path, "--build", 1, error=True)
        self.assertEqual(self.path.read_text(), "unrelated")

    def test_sidecars_and_out_of_range_builds(self):
        path = self.save()
        self.assertIn("1 to 3", self.cli("stats", path, "--build", 4, error=True))
        self.assertIn("1 to 3", self.cli("stats", path, "--build", 4, "--alias-sources", error=True))
        self.assertIn("--build N", self.cli("stats", path, "--alias-sources", error=True))
        for ending in ("-journal", "-wal", "-shm"):
            candidate = self.folder / f"file{ending}.sqlite"
            candidate.write_bytes(path.read_bytes())
            companion = Path(str(candidate) + ending)
            companion.write_bytes(b"existing data")
            self.assertIn("sidecar", self.cli("stats", candidate, "--build", 1, error=True))
            self.assertEqual(companion.read_bytes(), b"existing data")
            self.assertEqual(candidate.read_bytes(), path.read_bytes())

    def test_reject_structural_mismatches_without_partial_output(self):
        original = self.save(SERIES, "--root", "app", "--alias-sources")
        cases = (
            "PRAGMA user_version=25",
            "UPDATE snapshots SET packages=55 WHERE snapshot_id=2",
            "UPDATE snapshots SET root_id=999 WHERE snapshot_id=2",
            "UPDATE packages SET source_kind='other' WHERE source IS NULL",
            "UPDATE packages SET source='registry+https://bad.invalid' WHERE name='bits'",
            "UPDATE memberships SET role='unscoped' WHERE package_id=1",
            "UPDATE memberships SET distance=99 WHERE package_id=1",
            "UPDATE edges SET dependency_id=999 WHERE dependent_id=1 AND dependency_id=3",
            "INSERT INTO memberships SELECT package_id,2,2,role,distance,checksum FROM memberships WHERE first=1 AND last>=2 LIMIT 1",
            "INSERT INTO edges SELECT dependent_id,dependency_id,2,2 FROM edges WHERE first=1 AND last>=2 LIMIT 1",
        )
        for i, statement in enumerate(cases):
            with self.subTest(statement=statement):
                path = self.folder / f"changed-{i}.sqlite"
                path.write_bytes(original.read_bytes())
                with closing(sqlite3.connect(path)) as db:
                    db.execute("PRAGMA foreign_keys = OFF")
                    with db:
                        db.execute(statement)
                content = path.read_bytes()
                self.cli("export", path, "--table", "packages", "--build", "2", raw=True, error=True)
                self.assertEqual(content, path.read_bytes())
