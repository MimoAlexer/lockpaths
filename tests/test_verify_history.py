"""Full history checks, independent of the individual-build reader."""

from contextlib import closing
import sqlite3

from lockpaths.history import history
from lockpaths.history_database import write_database
from lockpaths.history_reader import _active, open_history
from lockpaths.model import Lockfile
from tests.test_build_snapshot import EXAMPLES, SERIES, HistoryCLICase


class VerifyHistoryTests(HistoryCLICase):
    def test_all_three_vertex_graphs_with_self_loops_and_moving_roots(self):
        names = ("alpha", "beta", "gamma")
        # Consecutive Gray codes flip one possible directed edge at a time.
        # Add the first graph at the end for a complete rollback.
        sequence = [i ^ (i >> 1) for i in range(512)] + [0]

        def snapshots():
            for mask in sequence:
                yield Lockfile({"version": 4, "package": [
                    {"name": name, "version": "1.0.0",
                     "dependencies": [q for j, q in enumerate(names) if mask & (1 << (3 * i + j))]}
                    for i, name in enumerate(names)]})

        for rooted in (False, True):
            offset = {i: names[i % 3] for i in range(1, len(sequence))} if rooted else {}
            if rooted:
                offset[len(sequence)] = offset[1]
            data = history(snapshots(), root_at=offset, table="database")
            for row in data.snapshots:
                row["file"] = "same.lock"
            database = self.folder / f"sequence-{rooted}.db"
            receipt = write_database(data, database)
            checked = self.cli("verify", database, "--history", "--list-builds")
            self.assertEqual(checked["rows"], receipt["rows"])
            self.assertTrue(checked["returned_to_baseline"])
            self.assertEqual(checked["verified_transitions"], 512)
            self.assertEqual(checked["changed_transitions"], 512)
            if not rooted:
                self.assertEqual([r["edges"] for r in checked["builds"]],
                                 [mask.bit_count() for mask in sequence])

    def test_no_index_unless_requested_and_root_alias_rendering(self):
        path = self.save(SERIES, "--root", "bits")
        raw = path.read_bytes()
        summary = self.cli("verify", path, "--history")
        self.assertEqual(summary["changed_transitions"], 0)
        self.assertNotIn("builds", summary)
        self.assertFalse(summary["changed"])
        self.assertFalse(summary["returned_to_baseline"])
        details = self.cli("verify", path, "--history", "--list-builds", "--alias-sources")
        self.assertTrue(details["sources_aliased"])
        self.assertFalse(details["database_sources_aliased"])
        self.assertEqual([r["root"]["source"] for r in details["builds"]], ["registry+source-1"] * 3)
        text = self.cli("verify", path, "--history", "--list-builds", "--alias-sources", raw=True)
        self.assertIn("0 of 2 transitions changed", text)
        self.assertIn("3  'after.lock' | bits@0.1.0::registry+source-1", text)
        self.assertNotIn("https://", text)
        self.assertEqual(path.read_bytes(), raw)
        self.assertIn("--history", self.cli("verify", path, error=True))
        self.assertIn("--history", self.cli("verify", path, "--list-builds", error=True))
        self.assertIn("named", self.cli("verify", "-", "--history", error=True))

    def test_invalid_intervals_fail_even_with_consistent_sqlite_counts(self):
        f = EXAMPLES / "before.lock"
        original = self.save([f] * 3, "--root", "app")
        for table, name, columns in (
            ("memberships", "package_id=1", "package_id, 2, 3, role, distance, checksum"),
            ("edges", "dependent_id=1 AND dependency_id=3", "dependent_id, dependency_id, 2, 3"),
        ):
            for end, diagnostic in ((1, "redundant adjacent"), (2, "overlapping")):
                with self.subTest(table=table, end=end):
                    path = self.folder / f"{table}-{end}.db"
                    path.write_bytes(original.read_bytes())
                    with closing(sqlite3.connect(path)) as db, db:
                        n = db.execute(f"UPDATE {table} SET last=? WHERE {name}", (end,))
                        self.assertEqual(n.rowcount, 1)
                        db.execute(f"INSERT INTO {table} SELECT {columns} FROM {table} WHERE {name}")
                    err = self.cli("verify", path, "--history", "--list-builds", error=True)
                    self.assertIn(diagnostic, err)
                    if end == 1:
                        # Equivalent build contents, but a needlessly split interval.
                        self.cli("stats", path, "--build", 2)

    def test_derived_values_rechecked_including_memberships_and_last_step(self):
        path = self.save(SERIES, "--root", "app")
        updates = (
            ("metadata SET changed=0", "change flag"),
            ("packages SET present=1 WHERE name='app'", "lifetime"),
            ("packages SET state='introduced' WHERE name='app'", "lifetime"),
            ("packages SET removals=2 WHERE name='export'", "lifetime"),
            ("memberships SET role='direct' WHERE package_id=1", "role or distance"),
            ("memberships SET distance=40 WHERE package_id=1", "role or distance"),
            ("memberships SET checksum='' WHERE package_id=1", "checksum text"),
            ("snapshots SET root_changed=1 WHERE snapshot_id=3", "root_changed"),
            ("snapshots SET role_changes=0 WHERE snapshot_id=3", "role_changes"),
            ("snapshots SET checksum_changes=1 WHERE snapshot_id=3", "checksum_changes"),
            ("snapshots SET lock_version=9 WHERE snapshot_id=3", "lockfile version"),
            ("edges SET dependency_id=900 WHERE dependent_id=1", "foreign key"),
        )
        for i, (statement, diagnostic) in enumerate(updates):
            with self.subTest(statement=statement):
                altered = self.folder / f"changed-{i}.sqlite"
                altered.write_bytes(path.read_bytes())
                with closing(sqlite3.connect(altered)) as db, db:
                    db.execute("PRAGMA foreign_keys = OFF")
                    if statement.startswith("edges"):
                        statement += " AND dependency_id=3"
                    self.assertGreater(db.execute("UPDATE " + statement).rowcount, 0)
                err = self.cli("verify", altered, "--history", error=True)
                self.assertIn(diagnostic, err)

    def test_cursor_reads_each_interval_table_once(self):
        path = self.save([SERIES[0], SERIES[1]] * 9, "--root", "app")
        with open_history(path) as reader:
            objects = {r[0] for r in reader.db.execute("SELECT name FROM sqlite_master WHERE type='index'")}
            self.assertTrue({"memberships_first", "edges_first"} <= objects)
            records = []
            reader.db.set_trace_callback(records.append)
            counts = {"memberships": 0, "edges": 0}
            for table in counts:
                self.assertEqual(len([len(live) for live in _active(reader, table, counts)]), 18)
            self.assertEqual(len(records), 2)
