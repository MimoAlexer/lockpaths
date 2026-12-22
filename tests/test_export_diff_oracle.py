"""Join public two-build CSV and JSON tables using the split workspace fixture."""

import csv
import io
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
FILES = ("examples/split-before.lock", "examples/split-after.lock")
INDEX = "registry+https://packages.invalid/index"
# One-based order over both complete inputs. ID 4 is absent in both app scopes.
PACKAGES = {
    1: ("app", "1.0.0", None), 2: ("codec", "1.0.0", INDEX),
    3: ("codec", "2.0.0", INDEX), 4: ("exporter", "1.0.0", None),
    5: ("mapper", "0.3.0", INDEX), 6: ("old-map", "0.2.0", INDEX),
    7: ("spell", "1.0.0", INDEX), 8: ("view", "1.0.0", None),
}
ALL = (set(PACKAGES) - {5}, set(PACKAGES) - {6})
DEPTH = ({1: 0, 8: 1, 2: 2, 6: 2, 7: 2}, {1: 0, 8: 1, 3: 2, 5: 2})
EDGES = (
    {(1, 8), (8, 2), (8, 6), (8, 7), (4, 3)},
    {(1, 8), (8, 3), (8, 5), (4, 2), (4, 7)},
)


def status(item, old, new, changed=False):
    if item not in old:
        return "added"
    if item not in new:
        return "removed"
    return "changed" if changed else "unchanged"


class ExportDiffOracleTests(unittest.TestCase):
    def export(self, table, first, last, rooted, changes, check_csv):
        cmd = [sys.executable, "-B", "-S", "-m", "lockpaths", "export", FILES[first],
               "--compare", FILES[last], "--table", table]
        if rooted:
            cmd.extend(["--root", "app"])
        if changes:
            cmd.append("--changes-only")

        def run(*flags):
            proc = subprocess.run([*cmd, *flags], cwd=ROOT, capture_output=True,
                                  encoding="utf-8", timeout=10)
            self.assertEqual(proc.returncode, 0, (cmd, proc.stderr))
            return proc.stdout

        report = json.loads(run("--json"))
        self.assertIs(report["changed"], first != last)
        for key in ("before", "after"):
            self.assertEqual(report[key]["root_id"], 1 if rooted else None)
        if check_csv:
            reader = csv.DictReader(io.StringIO(run(), newline=""), strict=True)
            self.assertEqual(reader.fieldnames, report["columns"])
            expected = [{k: "" if v is None else str(v) for k, v in row.items()}
                        for row in report["rows"]]
            self.assertCountEqual(list(reader), expected)
        return report["rows"]

    def check_join(self, first=0, last=1, rooted=True, changes=False, check_csv=False):
        def scope(i):
            nodes = set(DEPTH[i]) if rooted else ALL[i]
            return nodes, {(p, q) for p, q in EDGES[i] if p in nodes and q in nodes}

        old, before = scope(first)
        new, after = scope(last)
        args = first, last, rooted, changes, check_csv
        packages = self.export("packages", *args)
        edges = self.export("edges", *args)
        expected = []
        for i in old | new:
            name, version, source = PACKAGES[i]
            row = dict(package_id=i, name=name, version=version, source=source,
                       source_kind="registry" if source else "local")
            for side, snapshot, visible in (("before", first, old), ("after", last, new)):
                present = "outside_scope" if i in ALL[snapshot] else "absent"
                row[side + "_state"] = "present" if i in visible else present
                depth = DEPTH[snapshot].get(i) if rooted else None
                row[side + "_distance"] = depth
                role = {None: "unscoped", 0: "root", 1: "direct", 2: "transitive"}[depth]
                row[side + "_role"] = role if i in visible else None
                row[side + "_checksum"] = None
            for change, delta in (("added", after - before), ("removed", before - after)):
                row["dependencies_" + change] = sum(p == i for p, q in delta)
                row["dependents_" + change] = sum(q == i for p, q in delta)
            incident = any(i in pair for pair in before ^ after)
            row["state"] = status(i, old, new, incident)
            if not changes or row["state"] != "unchanged":
                expected.append(row)
        self.assertCountEqual(packages, expected)

        arcs = before ^ after if changes else before | after
        self.assertCountEqual(edges, [
            dict(dependent_id=p, dependency_id=q, state=status((p, q), before, after))
            for p, q in arcs
        ])
        ids = {p["package_id"] for p in packages}
        for row in edges:
            self.assertLessEqual({row["dependent_id"], row["dependency_id"]}, ids)

    def test_scoped_csv_and_reversed_changes(self):
        self.check_join()
        self.check_join(changes=True, check_csv=True)
        self.check_join(first=1, last=0, changes=True)

    def test_whole_snapshot_and_no_changes(self):
        self.check_join(rooted=False)
        self.check_join(first=0, last=0, changes=True)
