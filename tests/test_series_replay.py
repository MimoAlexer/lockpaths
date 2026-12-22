"""Selection position, recorded scope and one-pass replay of SQLite timelines."""

from contextlib import closing
import csv
from io import StringIO
import sqlite3
from unittest.mock import patch

from lockpaths.history_reader import HistoryReader, open_history
from tests.test_build_snapshot import EXAMPLES, SERIES, HistoryCLICase


class SeriesReplayTests(HistoryCLICase):
    def test_reordered_route_lapse_and_position_overrides(self):
        path = self.save(SERIES, "--root", "app", "--alias-sources")
        before = path.read_bytes()
        series = ("history", path, "--from-history", "--build", 3, "--build", 2, "--build", 3)
        answer = self.cli(*series, "--routes", "probe", "--route-exit-code", "--trace", "probe", code=1)
        self.assertTrue(answer["returned_to_baseline"])
        self.assertEqual(answer["source_builds"], [3, 2, 3])
        self.assertEqual([p["file"] for p in answer["snapshots"]], ["after.lock", "trial.lock", "after.lock"])
        routes = answer["route_history"]
        self.assertTrue(routes["returned_to_baseline"])
        self.assertEqual(routes["changed_steps"], 2)
        expected = ["not_recorded", "present", "not_recorded"]
        self.assertEqual([r["status"] for r in routes["snapshots"]], expected)
        self.assertEqual([r["state"] for r in answer["traces"][0]["snapshots"]], expected)
        res = self.cli(*series, "--root-at", 2, "preview", "--routes", "probe")
        self.assertEqual([r["root"]["name"] for r in res["snapshots"]], ["app", "preview", "app"])
        self.assertEqual(res["route_history"]["snapshots"][1]["distance"], 1)
        self.assertEqual([r["name"] for r in res["stored_roots"]], ["app"] * 3)
        line = self.cli(*series, "--routes", "probe", raw=True)
        self.assertIn("[1] build 3  after.lock", line)
        self.assertIn("[3] not recorded", line)
        self.assertEqual(before, path.read_bytes())

    def test_override_boundaries_apply_after_skips_and_repeats(self):
        path = self.save(SERIES, "--root", "app")
        skipped = ("history", path, "--from-history", "--build", 1, "--build", 3)
        self.cli(*skipped, "--root-at", 3, "app", error=True)
        self.cli(*skipped, "--routes", "bits", "--target-at", 3, "bits", error=True)
        same = self.cli("history", "--build", 2, path, "--from-history", "--build", 2, "--exit-code")
        self.assertFalse(same["changed"])
        self.assertEqual(same["source_builds"], [2, 2])
        longer = self.cli(*skipped, "--build", 2, "--build", 2, "--root-at", 4, "probe")
        self.assertEqual(longer["snapshots"][3]["root"]["name"], "probe")
        self.assertEqual(longer["build_count"], 3)
        self.assertEqual(len(longer["snapshots"]), 4)

    def test_complete_timeline_is_swept_once_and_matches_individual_queries(self):
        f = EXAMPLES / "workspace.lock"
        path = self.save([f] * 6, "--root", "plugin", "--root-at", 2, "editor",
                         "--root-at", 5, "editor", "--alias-sources")
        with open_history(path) as reader:
            ids = list(range(1, 7))
            expected = [reader.build(i) for i in ids]
            self.assertEqual([set(p.package_ids.values()) for p in expected],
                             [{1, 2, 4}, {2, 3}, {1, 2, 4}, {1, 2, 4}, {2, 3}, {1, 2, 4}])
            statements = []
            reader.db.set_trace_callback(statements.append)
            actual = list(reader.builds(ids))
            for a, b in zip(actual, expected, strict=True):
                self.assertEqual(a.graph.dependencies, b.graph.dependencies)
                self.assertEqual(a.graph.checksums, b.graph.checksums)
                self.assertEqual(a.graph.captured_root, b.graph.captured_root)
                self.assertEqual(a.package_ids, b.package_ids)
            for table in ("memberships", "edges"):
                self.assertEqual(sum(f"FROM {table}" in sql for sql in statements), 1)
        with patch.object(HistoryReader, "build", side_effect=AssertionError("unnecessary seek")):
            result = self.cli("history", path, "--from-history", "--events")
        self.assertEqual(result["source_builds"], [1, 2, 3, 4, 5, 6])
        self.assertTrue(result["returned_to_baseline"])

    def test_skipped_graph_is_neither_queried_nor_counted(self):
        path = self.save(SERIES, "--root", "app")
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("UPDATE snapshots SET packages=222 WHERE snapshot_id=2")
        self.cli("history", path, "--from-history", "--table", "edges", error=True, raw=True)
        selected = self.cli("history", path, "--from-history", "--build", 1, "--build", 3)
        self.assertEqual(selected["transient_count"], 0)
        self.assertEqual(selected["net"]["counts"]["removed"], 2)
        self.cli("verify", path, "--history", error=True)

    def test_joinable_csv_preserves_stored_source_numbers_after_filtering(self):
        path = self.save(SERIES, "--root", "app", "--alias-sources")
        series = ("history", path, "--from-history", "--build", 3, "--build", 2, "--build", 3)
        csv_data = self.cli(*series, "--table", "packages", "--alias-sources", raw=True)
        rows = list(csv.DictReader(StringIO(csv_data)))
        self.assertNotIn("git+source-1", csv_data)
        pin, = [p for p in rows if p["source_kind"] == "git"]
        self.assertEqual((pin["package_id"], pin["source"], pin["runs"]), ("11", "git+source-2", "2"))
        memberships = self.cli(*series, "--table", "memberships")["rows"]
        self.assertEqual([(p["first"], p["last"]) for p in memberships if p["package_id"] == 11],
                         [(1, 1), (3, 3)])

    def test_invalid_modes_and_unrooted_partial_overrides(self):
        path = self.save()
        for args in ((path, "--build", 1), (path, "--from-history", "--build", 2),
                     (path, "--from-history", "--build", 1, "--build", 4),
                     (path, "--from-history", "--root-at", 1, "app"),
                     (path, "--from-history", "--routes", "bits"),
                     (path, "--from-history", "--root", "app", "--routes", "probe", "--target-at", 1, "probe"),
                     (path, path, "--from-history"), ("-", "--from-history")):
            with self.subTest(args=args):
                self.cli("history", *args, error=True)
