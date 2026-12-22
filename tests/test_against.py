"""A correct projection must contain exactly the outgoing links in its source."""

from contextlib import closing
import sqlite3
from unittest.mock import patch

from lockpaths.history import history
from lockpaths.history_database import write_database
from lockpaths.history_lineage import project_lineage
from lockpaths.history_reader import HistoryReader, open_history
from lockpaths.model import Lockfile
from tests.test_build_snapshot import SERIES, HistoryCLICase


class AgainstTests(HistoryCLICase):
    def save_graph(self, name, links, root, source=None):
        # Construct independent, internally consistent examples with different
        # links. Record the same source file label in both candidate graphs.
        graph = Lockfile({"version": 4, "package": [
            {"name": package, "version": "1.0.0", "dependencies": list(deps)}
            for package, deps in links.items()
        ]})
        data = history([graph, graph], root, table="database")
        for snapshot in data.snapshots:
            snapshot["file"] = "graph.lock"
        if source:
            with open_history(source) as reader:
                data.lineage = project_lineage(reader, source, [2, 1])
        dest = self.folder / (name + ".sqlite")
        write_database(data, dest)
        self.assertTrue(self.cli("verify", dest, "--history")["consistent"])
        return dest

    def check(self, child, *sources, **options):
        against = [flag for source in sources for flag in ("--against", source)]
        return self.cli("verify", child, "--history", *against, **options)

    def test_subset_edges_equal_counts_and_spurious_leaf(self):
        original = {"app": ["consumer", "leaf"], "consumer": ["leaf"], "leaf": []}
        parent = self.save_graph("parent", original, "app")
        correct = self.save_graph("correct", original, "app", parent)
        self.assertEqual(self.check(correct, parent)["verified_generations"], 1)
        missing = self.save_graph("missing", {**original, "consumer": []}, "app", parent)
        self.assertIn("missing a dependency", self.check(missing, parent, error=True))
        swapped = self.save_graph("swapped", {**original, "consumer": ["consumer"]}, "app", parent)
        self.assertIn("link missing", self.check(swapped, parent, error=True))

    def test_unscoped_requires_the_whole_graph(self):
        small = {"app": ["branch"], "branch": []}
        full = self.save_graph("full", {**small, "other": ["branch"]}, None)
        child = self.save_graph("bad-subset", small, None, full)
        self.assertIn("complete source", self.check(child, full, error=True))
        narrow = self.save_graph("closure", small, "app", full)
        self.assertEqual(self.check(narrow, full)["source_checks"][0]["narrowed_builds"], 2)
        rooted = self.save_graph("rooted", small, "app")
        entire = self.save_graph("wrong-scope", small, None, rooted)
        self.assertIn("complete source", self.check(entire, rooted, error=True))

    def test_sparse_alias_numbers_precede_root_overrides(self):
        parent = self.save([SERIES[0], SERIES[2]], "--root", "app")
        child = self.folder / "narrow.db"
        self.cli("history", parent, "--from-history", "--build", 1, "--build", 2, "--build", 2,
                 "--root", "preview", "--root-at", 2, "export", "--alias-sources", "--database", child)
        data = self.cli("history", child, "--from-history", "--table", "packages")
        aliases = [r["source"] for r in data["rows"] if r["source_kind"] == "git"]
        self.assertEqual(aliases, ["git+source-2"])
        with patch.object(HistoryReader, "build", side_effect=AssertionError("re-read whole graph")):
            result = self.check(child, parent)
        self.assertTrue(result["source_checks"][0]["aliasing_applied"])
        self.assertEqual(result["source_checks"][0]["narrowed_builds"], 3)

    def test_wrong_file_missing_inputs_and_extra_sources(self):
        parent = self.save()
        child = self.folder / "child.db"
        self.cli("history", parent, "--from-history", "--build", 1, "--build", 3, "--database", child)
        self.cli("verify", child, "--against", parent, error=True)
        self.check(parent, child, error=True)
        self.check(child, "-", error=True)
        self.check(child, child, error=True)
        self.check(child, parent, parent, error=True)
        missing = self.folder / "missing.sqlite"
        self.check(child, missing, error=True)
        self.assertFalse(missing.exists())
        text = self.check(child, parent, raw=True)
        self.assertIn("passed for 1 of 1", text)
        self.assertIn("2 builds checked", text)

    def test_legacy_version_identity_and_recorded_positions_match(self):
        parent = self.save()
        child = self.folder / "child.db"
        self.cli("history", parent, "--from-history", "--database", child)
        statements = [
            "UPDATE snapshots SET file='another.lock' WHERE snapshot_id=1",
            "UPDATE snapshots SET lock_version=1 WHERE snapshot_id=2",
            "UPDATE packages SET name='zz' WHERE name='stamp'",
            "UPDATE source_builds SET source_build=3 WHERE snapshot_id=2",
        ]
        for i, statement in enumerate(statements):
            candidate = self.folder / f"changed-{i}.db"
            candidate.write_bytes(child.read_bytes())
            with closing(sqlite3.connect(candidate)) as db, db:
                self.assertGreater(db.execute(statement).rowcount, 0)
            with self.subTest(statement=statement):
                self.assertTrue(self.check(candidate)["consistent"])
                self.assertIn("source comparison", self.check(candidate, parent, error=True))
