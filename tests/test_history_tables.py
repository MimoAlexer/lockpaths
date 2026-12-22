"""Stable chronology keys, exact interval boundaries and physical CSV bytes."""

import csv
import gc
from io import StringIO
import json
from pathlib import Path
import subprocess
import sys
import unittest
import weakref

from lockpaths.history import history
from lockpaths.history_tables import HISTORY_COLUMNS
from lockpaths.model import InputError, Lockfile
from tools.benchmark_history import graph

ROOT = Path(__file__).resolve().parents[1]
DEMO = ("examples/before.lock", "examples/trial.lock", "examples/after.lock")


class HistoryTableTests(unittest.TestCase):
    def cli(self, *args, files=DEMO, data=None, status=0):
        invocation = [sys.executable, "-B", "-S", "-m", "lockpaths", "history", *files, *args]
        proc = subprocess.run(invocation, cwd=ROOT, capture_output=True, input=data, timeout=40)
        self.assertEqual(proc.returncode, status, (proc.stdout[:800], proc.stderr))
        if status == 2:
            self.assertFalse(proc.stdout)
            self.assertNotIn(b"Traceback", proc.stderr)
            return proc.stderr.decode()
        self.assertFalse(proc.stderr)
        return proc.stdout

    def test_json_recreates_the_csv_values_and_order(self):
        for table, columns in HISTORY_COLUMNS.items():
            with self.subTest(table=table):
                flags = ("--root", "app", "--table", table, "--alias-sources", "--exit-code")
                raw = self.cli(*flags, status=1)
                self.assertNotIn(b".invalid", raw)
                self.assertTrue(raw.endswith(b"\r\n"))
                self.assertNotIn(b"\n", raw.replace(b"\r\n", b""))
                rows = list(csv.reader(StringIO(raw.decode(), newline="")))
                structured = json.loads(self.cli(*flags, "--json", status=1))
                self.assertTrue(structured["sources_aliased"])
                self.assertTrue(structured["changed"])
                self.assertEqual(structured["snapshot_count"], 3)
                self.assertEqual(structured["columns"], list(columns))
                self.assertEqual(rows[0], list(columns))
                self.assertEqual(rows[1:], [["" if row[key] is None else str(row[key])
                                             for key in columns] for row in structured["rows"]])

    def test_full_union_keys_survive_root_filters(self):
        old, new = "examples/suite.lock", "examples/suite-next.lock"
        all_rows = json.loads(self.cli("--table", "packages", "--json", files=(old, new)))["rows"]
        keys = {(p["name"], p["version"], p["source"]): p["package_id"] for p in all_rows}
        files = (old, "-", old)
        data = (ROOT / new).read_bytes()
        flags = ("--root", "desktop", "--root-at", "2", "client")
        packages = json.loads(self.cli(*flags, "--table", "packages", "--json",
                                       files=files, data=data))["rows"]
        self.assertLess(len(packages), len(all_rows))
        for p in packages:
            self.assertEqual(p["package_id"], keys[p["name"], p["version"], p["source"]])
        builds = json.loads(self.cli(*flags, "--table", "snapshots", "--json",
                                     files=files, data=data))
        self.assertTrue(builds["returned_to_baseline"])
        self.assertEqual([s["file"] for s in builds["rows"]], ["suite.lock", "<stdin>", "suite.lock"])
        self.assertEqual([s["root_id"] for s in builds["rows"]],
                         [keys["desktop", "1.0.0", None], keys["client", "2.0.0", None],
                          keys["desktop", "1.0.0", None]])
        self.assertEqual([s["changed"] for s in builds["rows"]], [None, 1, 1])

    def test_membership_depth_checksum_and_absence_split_runs(self):
        def snapshot(distance, value):
            packages = [{"name": "root", "version": "1.0.0", "dependencies": ["mid"]},
                        {"name": "mid", "version": "1.0.0",
                         "dependencies": ["leaf"] if distance == 2 else ["other"] if distance else []},
                        {"name": "other", "version": "1.0.0", "dependencies": ["leaf"]},
                        {"name": "leaf", "version": "1.0.0", "checksum": value}]
            return Lockfile({"package": packages})
        inputs = [snapshot(distance, value) for distance, value in (
            (2, "abc"), (2, "abc"), (3, "abc"), (3, 'd,"é'), (None, 'd,"é'), (3, 'd,"é'))]
        table = history(inputs, "root", table="memberships")
        key = next(i for p, i in table.ids.items() if p.name == "leaf")
        leaf = [row for row in table.rows() if row["package_id"] == key]
        self.assertEqual([(r["first"], r["last"], r["distance"], r["checksum"]) for r in leaf],
                         [(1, 2, 2, "abc"), (3, 3, 3, "abc"), (4, 4, 3, 'd,"é'), (6, 6, 3, 'd,"é')])
        self.assertEqual({r["role"] for r in leaf}, {"transitive"})
        stream = StringIO(newline="")
        table.write_csv(stream)
        self.assertIn('"d,""é"', stream.getvalue())
        self.assertEqual(list(csv.DictReader(StringIO(stream.getvalue())))[0]["checksum"], "abc")

    def test_no_edges_and_identical_snapshots(self):
        file = "examples/workspace.lock"
        options = ("--root", "bridge::local", "--table", "edges", "--exit-code")
        raw = self.cli(*options, files=(file, file))
        self.assertEqual(raw, b"dependent_id,dependency_id,first,last\r\n")
        points = json.loads(self.cli("--table", "snapshots", "--json", files=(file, file)))
        self.assertFalse(points["changed"])
        self.assertEqual(points["rows"][1]["changed"], 0)
        self.assertIsNone(points["rows"][1]["root_id"])

    def test_unchanged_runs_are_compressed_without_retaining_inputs(self):
        refs = []
        content = graph(90, True)

        def source():
            for i in range(22):
                if i % 5 == 4:
                    gc.collect()
                    self.assertLessEqual(sum(ref() is not None for ref in refs), 3)
                item = Lockfile.from_bytes(content)
                refs.append(weakref.ref(item))
                yield item

        for table, count in (("edges", 181), ("memberships", 92)):
            data = history(source(), root="app", table=table)
            rows = list(data.rows())
            self.assertEqual(len(rows), count)
            self.assertTrue(all((r["first"], r["last"]) == (1, 22) for r in rows))
            gc.collect()
            self.assertTrue(all(ref() is None for ref in refs))

    def test_interspersed_flags_and_root_only_changes(self):
        reference = self.cli("--table", "packages", "--json")
        mixed = self.cli(DEMO[0], "--table", "packages", DEMO[1], "--json", DEMO[2], files=())
        self.assertEqual(mixed, reference)
        paths = ("examples/cycles.lock",) * 2
        flags = ("--root", "lab", "--root-at", "2", "test", "--exit-code")
        text = self.cli(*flags, "--summary", files=paths, status=1).decode()
        self.assertIn("root changes 1", text)
        self.assertIn("root changed", text)
        reports = json.loads(self.cli(*flags, "--table", "snapshots", "--json", files=paths, status=1))
        self.assertEqual([s["root_changed"] for s in reports["rows"]], [None, 1])
        self.assertEqual(reports["rows"][1]["added"], 0)
        self.assertEqual(reports["rows"][1]["edges_added"], 0)
        for switch in ("--events", "--alias-sources", "--json"):
            error = self.cli("--root", "app", "--root-at", "2", switch, status=2)
            self.assertIn("--root-at", error)
            self.assertNotIn("unknown package", error)

    def test_incompatible_options_and_late_errors_produce_no_partial_csv(self):
        for flags in [("--csv",), ("--table", "edges", "--summary"),
                      ("--table", "edges", "--limit", "2"), ("--table", "edges", "--name", "codec"),
                      ("--table", "packages", "--events"), ("--table", "edges", "--trace", "codec"),
                      ("--table", "snapshots", "--lifetimes"), ("--table", "edges", "--table", "packages"),
                      ("--table", "edges", "--json", "--csv")]:
            with self.subTest(flags=flags):
                self.assertTrue(self.cli(*flags, status=2))
        failure = self.cli("--table", "snapshots", files=(*DEMO, "-"), data=b"not a lock", status=2)
        self.assertIn("snapshot 4", failure)
        with self.assertRaises(InputError):
            history([], table="unknown")
