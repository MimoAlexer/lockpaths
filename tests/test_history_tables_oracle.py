"""Reconstruct raw example builds by joining the public JSON history tables."""

from collections import defaultdict, deque
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from itertools import pairwise
import json
from pathlib import Path
import tomllib
import unittest

from lockpaths.cli import main


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def identity(row):
    return row["name"], row["version"], row.get("source")


def read_snapshot(path, selector):
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    records = {identity(p): p for p in data["package"]}

    def resolve(reference):
        match, = (p for p in records if reference in (
            p[0], f"{p[0]} {p[1]}", f"{p[0]} {p[1]} ({p[2]})"))
        return match

    graph = {p: set(map(resolve, row.get("dependencies", []))) for p, row in records.items()}
    root = resolve(selector) if selector else None
    depths = {root: 0} if root else dict.fromkeys(graph)
    queue = deque([root] if root else [])
    while queue:
        p = queue.popleft()
        for q in graph[p]:
            if q not in depths:
                depths[q] = depths[p] + 1
                queue.append(q)
    members = {}
    for p, depth in depths.items():
        role = {None: "unscoped", 0: "root", 1: "direct"}.get(depth, "transitive")
        members[p] = (role, depth, records[p].get("checksum"))
    edges = {(p, q) for p in members for q in graph[p]}
    return data["version"], root, members, edges


def versions(members):
    result = defaultdict(set)
    for name, version, _ in members:
        result[name].add(version)
    return result


def transition(before, after):
    _, old_root, left, old_edges = before
    _, new_root, right, new_edges = after
    names, next_names = versions(left), versions(right)
    shared = left.keys() & right.keys()
    counts = dict(
        added=len(right.keys() - left.keys()), removed=len(left.keys() - right.keys()),
        edges_added=len(new_edges - old_edges), edges_removed=len(old_edges - new_edges),
        version_changes=sum(names[n] != next_names[n] for n in names.keys() & next_names.keys()),
        checksum_changes=sum(left[p][2] != right[p][2] for p in shared),
        role_changes=sum(left[p][0] != right[p][0] for p in shared - {old_root, new_root}),
    )
    counts["changed"] = int(old_root != new_root or any(counts.values()))
    return counts


class HistoryTablesOracleTests(unittest.TestCase):
    def table(self, files, flags, name):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            status = main(["history", *map(str, files), *flags, "--table", name, "--json"])
        self.assertEqual(status, 0, err.getvalue())
        data = json.loads(out.getvalue())
        for row in data["rows"]:
            self.assertCountEqual(data["columns"], row.keys())
        return data["rows"]

    def expand(self, rows, count, key, value):
        snapshots = [{} for _ in range(count)]
        previous = {}
        for row in sorted(rows, key=lambda r: r["first"]):
            item, details = key(row), value(row)
            start, end = row["first"], row["last"]
            self.assertTrue(1 <= start <= end <= count)
            # Adjacent runs with identical data must have been merged.
            self.assertNotEqual(previous.get(item), (start - 1, details))
            previous[item] = end, details
            for i in range(start - 1, end):
                self.assertNotIn(item, snapshots[i])
                snapshots[i][item] = details
        return snapshots

    def check_sequence(self, stems, selectors, *flags):
        files = [EXAMPLES / f"{stem}.lock" for stem in stems]
        raw = [read_snapshot(path, name) for path, name in zip(files, selectors, strict=True)]
        packages = self.table(files, flags, "packages")
        ids = {row["package_id"]: identity(row) for row in packages}
        self.assertEqual(len(ids), len(packages))
        self.assertCountEqual(ids.values(), {p for _, _, members, _ in raw for p in members})
        for row in packages:
            p = identity(row)
            self.assertEqual(row["source_kind"], p[2].partition("+")[0] if p[2] else "local")
            bits = [p in members for _, _, members, _ in raw]
            occupied = [i for i, active in enumerate(bits, 1) if active]
            adds = sum(not a and b for a, b in pairwise(bits))
            drops = sum(a and not b for a, b in pairwise(bits))
            state = {(True, True): "interrupted", (False, False): "transient",
                     (False, True): "introduced", (True, False): "retired"}[bits[0], bits[-1]]
            expected = dict(first=min(occupied), last=max(occupied), present=len(occupied),
                            runs=adds + bits[0], additions=adds, removals=drops,
                            state="persistent" if all(bits) else state)
            self.assertEqual({k: row[k] for k in expected}, expected)

        members = self.expand(self.table(files, flags, "memberships"), len(files),
                              lambda r: ids[r["package_id"]],
                              lambda r: (r["role"], r["distance"], r["checksum"]))
        edges = self.expand(self.table(files, flags, "edges"), len(files),
                            lambda r: (ids[r["dependent_id"]], ids[r["dependency_id"]]), lambda r: ())
        summaries = self.table(files, flags, "snapshots")
        self.assertCountEqual([r["snapshot_id"] for r in summaries], range(1, len(files) + 1))
        for row in summaries:
            i = row["snapshot_id"] - 1
            version, root, expected_members, expected_edges = raw[i]
            self.assertEqual(members[i], expected_members)
            self.assertEqual(set(edges[i]), expected_edges)
            self.assertEqual(ids[row["root_id"]] if row["root_id"] is not None else None, root)
            self.assertEqual(row["file"], files[i].name)
            self.assertEqual(row["lock_version"], version)
            self.assertEqual(row["packages"], len(expected_members))
            self.assertEqual(row["edges"], len(expected_edges))
            duplicates = sum(len(v) > 1 for v in versions(expected_members).values())
            self.assertEqual(row["duplicate_names"], duplicates)
            metrics = transition(raw[i - 1], raw[i]) if i else dict.fromkeys(transition(raw[0], raw[0]))
            self.assertEqual({key: row[key] for key in metrics}, metrics)

    def test_trial_upgrade_and_rollback(self):
        self.check_sequence(["before", "trial", "after", "before"], ["app"] * 4, "--root", "app")

    def test_renamed_application(self):
        self.check_sequence(["suite", "suite-next", "suite"], ["desktop", "client", "desktop"],
                            "--root", "desktop", "--root-at", "2", "client")

    def test_whole_file_source_twins_and_checksum_change(self):
        self.check_sequence(["review-before", "review-after"], [None, None])

    def test_unchanged_cycles_and_isolated_nodes(self):
        self.check_sequence(["cycles"] * 3, [None] * 3)
