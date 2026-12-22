"""Compare the relational event views against the full public history stream."""

from contextlib import closing, redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from lockpaths.cli import main


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
COLUMNS = ("step", "kind", "package_id", "dependent_id", "dependency_id", "before_root_id",
           "after_root_id", "name", "before_value", "after_value")


def relational_rows(events, packages):
    """Resolve exact identities, preserving nulls for every inapplicable field."""
    def package_id(record):
        return packages[record["name"], record["version"], record["source"]]

    changes, versions = [], []
    for event in events:
        step, kind, change = event["step"], event["kind"], event["change"]
        row = {"step": step, "kind": kind}
        if kind in ("added", "removed"):
            row["package_id"] = package_id(change)
        elif kind in ("checksum_changes", "role_changes"):
            row.update(package_id=package_id(change["package"]),
                       before_value=change["before"], after_value=change["after"])
        elif kind in ("edges_added", "edges_removed"):
            row.update(dependent_id=package_id(change["from"]),
                       dependency_id=package_id(change["to"]))
        elif kind == "root_changes":
            row.update(before_root_id=package_id(change["before"]),
                       after_root_id=package_id(change["after"]))
        elif kind == "version_changes":
            row["name"] = change["name"]
            left, right = set(change["before"]), set(change["after"])
            for version in left ^ right:
                versions.append((step, change["name"], version, "added" if version in right else "removed"))
        else:
            raise AssertionError(f"unrecognized event {kind}")
        changes.append(tuple(row.get(key) for key in COLUMNS))
    return changes, versions


class SQLChangesOracleTests(unittest.TestCase):
    def history(self, *args):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(["history", *map(str, args), "--json"])
        self.assertEqual(code, 0, err.getvalue())
        return json.loads(out.getvalue())

    def check_views(self, stems, *options):
        args = [*(EXAMPLES / f"{stem}.lock" for stem in stems), *options]
        events = self.history(*args, "--events", "--limit", "all")["events"]
        self.assertEqual(events["omitted"], 0)
        with tempfile.TemporaryDirectory(prefix="lockpaths-events-") as folder:
            path = Path(folder).resolve() / "timeline.sqlite"
            self.history(*args, "--database", path)
            with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
                packages = {(name, version, source): number for number, name, version, source in
                            db.execute("SELECT package_id, name, version, source FROM packages")}
                changes, versions = relational_rows(events["rows"], packages)
                cursor = db.execute("SELECT * FROM change_events")
                fields = [col[0] for col in cursor.description]
                self.assertCountEqual(fields, COLUMNS)
                actual = [tuple(row[fields.index(key)] for key in COLUMNS) for row in cursor]
                self.assertCountEqual(actual, changes)
                details = db.execute("SELECT step, name, version, kind FROM version_changes")
                self.assertCountEqual(details.fetchall(), versions)

    def test_renamed_root_and_role_change(self):
        self.check_views(["suite", "suite-next", "suite"], "--root", "desktop",
                         "--root-at", "2", "client")

    def test_aliased_trial_version_and_rollback(self):
        self.check_views(["before", "trial", "after", "before"], "--root", "app", "--alias-sources")

    def test_unscoped_checksums_and_source_twin_rewiring(self):
        self.check_views(["review-before", "review-after", "review-before"])
