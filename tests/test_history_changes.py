"""Targeted event boundary cases independent of the CLI's event formatter."""

from contextlib import closing
from itertools import product
import sqlite3
import unittest

from lockpaths.history import history
from lockpaths.history_database import _populate
from lockpaths.model import Lockfile


def database(graphs, root=None, overrides=None):
    data = history(graphs, root, root_at=overrides, table="database")
    for s in data.snapshots:
        s["file"] = "Cargo.lock"
    db = sqlite3.connect(":memory:")
    try:
        _populate(db, data, alias=False)
    except Exception:
        db.close()
        raise
    return closing(db)


def package(name, *links, version="1.0.0", **fields):
    return {"name": name, "dependencies": list(links), "version": version, **fields}


class SQLChangeTests(unittest.TestCase):
    def test_every_two_version_two_source_transition(self):
        ids = list(product(("1.0.0", "2.0.0"), ("registry+main", "registry+mirror")))
        inputs, versions = [], []
        for mask in range(1 << len(ids)):
            present = [(v, s) for i, (v, s) in enumerate(ids) if (mask >> i) & 1]
            rows = [package("codec", version=v, source=s) for v, s in present]
            inputs.append(Lockfile({"package": [package("app"), *rows]}))
            versions.append({v for v, s in present})
        # Every ordered pair occurs as an actual adjacent transition. Also
        # inspect the extra transitions between pairs and repeated builds.
        sequence = [x for pair in product(range(len(inputs)), repeat=2) for x in pair]
        expected = []
        for step, (a, b) in enumerate(zip(sequence, sequence[1:]), 1):
            left, right = versions[a], versions[b]
            if left and right:
                expected.extend((step, "codec", v, "removed") for v in left - right)
                expected.extend((step, "codec", v, "added") for v in right - left)
        with database([inputs[i] for i in sequence]) as db:
            self.assertCountEqual(db.execute("SELECT * FROM version_changes").fetchall(), expected)
            changed = db.execute("SELECT step, name FROM change_events WHERE kind='version_changes'")
            self.assertCountEqual(changed.fetchall(), {(step, name) for step, name, _, _ in expected})

    def test_adjacent_interval_boundaries(self):
        def build(shortcut, checksum=None, direct=False):
            app = package("app", "a", *(["b"] if shortcut else []), *(["leaf"] if direct else []))
            meta = {"checksum": checksum} if checksum is not None else {}
            return Lockfile({"package": [
                app, package("a", "b"), package("b", "leaf"), package("leaf", **meta)]})

        # For leaf the first two changes only alter depth, from 3 to 2 and back.
        # Adding the direct link also changes the checksum from NULL.
        chain = build(False)
        with database([chain, build(True), chain, build(True, "123", True), chain], "app") as db:
            self.assertEqual(db.execute("""
                SELECT step, kind, before_value, after_value
                  FROM package_changes JOIN packages USING (package_id)
                 WHERE name='leaf' ORDER BY 1, 2
            """).fetchall(), [(3, "checksum_changes", None, "123"),
                              (3, "role_changes", "transitive", "direct"),
                              (4, "checksum_changes", "123", None),
                              (4, "role_changes", "direct", "transitive")])
            self.assertEqual(db.execute("""
                SELECT step FROM package_changes JOIN packages USING (package_id)
                 WHERE name='b' AND kind='role_changes' ORDER BY 1
            """).fetchall(), [(1,), (2,), (3,), (4,)])
            self.assertEqual(db.execute("""
                SELECT distance FROM package_history WHERE name='leaf' ORDER BY snapshot_id
            """).fetchall(), [(3,), (2,), (3,), (1,), (3,)])

    def test_root_only_cycle_and_self_loop(self):
        loop = Lockfile({"package": [package("a", "a", "b"), package("b", "a")]})
        with database([loop, loop, loop], "a", {2: "b"}) as db:
            self.assertEqual(db.execute("SELECT * FROM root_changes ORDER BY 1").fetchall(),
                             [(1, 1, 2), (2, 2, 1)])
            self.assertEqual(db.execute("SELECT step, kind FROM change_events ORDER BY 1").fetchall(),
                             [(1, "root_changes"), (2, "root_changes")])
            self.assertEqual(db.execute("SELECT COUNT(*) FROM edge_history").fetchone(), (9,))
