"""Recheck a saved SQLite history by sweeping its interval boundaries."""

from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass
from pathlib import Path
import re

from .history_database import SCHEMA
from .history_lineage import read_lineage
from .history_reader import HistoryReader, _active, _require, open_history
from .history_tables import HISTORY_COLUMNS
from .lifetimes import Presence
from .model import Package, version_key


# Verify the SQL definitions without relying on any view for the answers.
# The first database writer (1.44) predates the transition views.
_AUX = re.findall(r"CREATE (?:VIEW|(?:UNIQUE )?INDEX) [^;]+", SCHEMA)
_ORIGINAL = {"identities", "consumers", "package_history", "edge_history"}
_BOUNDARIES = {"memberships_first", "edges_first"}


def _structure(reader: HistoryReader) -> None:
    objects = dict(reader.db.execute(
        "SELECT name, sql FROM sqlite_master WHERE type IN ('index', 'view')"))
    version = version_key(reader.info["lockpaths_version"])
    for definition in _AUX:
        name = definition.replace("UNIQUE ", "").split()[2].split("(")[0]
        introduced = "1.58.0" if name in _BOUNDARIES else "1.45.0"
        if name in _ORIGINAL or name in objects or version >= version_key(introduced):
            _require(objects.get(name) == definition, f"missing or incompatible {name} definition")
    status = reader.db.execute("PRAGMA integrity_check").fetchone()
    _require(status is not None and status[0] == "ok", "SQLite integrity check failed")
    _require(reader.db.execute("PRAGMA foreign_key_check").fetchone() is None,
             "unresolved foreign key")


@dataclass
class _State:
    root: int | None
    members: dict
    edges: frozenset
    versions: dict[str, set[str]]

    @classmethod
    def check(cls, row: dict, members: dict, edges: dict, packages: dict[int, Package]):
        """Recompute depths and roles on numeric keys independently of Lockfile."""
        label = f"build {row['snapshot_id']}"
        root = row["root_id"]
        _require(len(members) == row["packages"], f"{label} package count mismatch")
        _require(len(edges) == row["edges"], f"{label} edge count mismatch")
        _require(root is None or root in members, f"{label} missing root")
        children = defaultdict(list)
        for a, b in edges:
            _require(a in members and b in members, f"{label} edge leaves the recorded graph")
            if root is not None:
                children[a].append(b)
        depths = {}
        if root is not None:
            queue = deque([root])
            depths[root] = 0
            while queue:
                p = queue.popleft()
                for child in children.get(p, ()):
                    if child not in depths:
                        depths[child] = depths[p] + 1
                        queue.append(child)
            _require(len(depths) == len(members), f"{label} contains unreachable packages")
        versions = defaultdict(set)
        for key, (role, distance, _) in members.items():
            p = packages[key]
            versions[p.name].add(p.version)
            depth = depths.get(key)
            expected = "unscoped" if root is None else ("root", "direct", "transitive")[min(depth, 2)]
            _require(distance == depth and role == expected, f"{label} role or distance mismatch")
        duplicates = sum(len(labels) > 1 for labels in versions.values())
        _require(duplicates == row["duplicate_names"], f"{label} duplicate count mismatch")
        # The iterators mutate their live maps. Keep only the baseline, previous
        # and current graph, regardless of the length of a history.
        return cls(root, members.copy(), frozenset(edges), versions)

    def transition(self, after: _State, row: dict) -> bool:
        a, b = self.members, after.members
        common = a.keys() & b.keys()
        roots = {self.root, after.root}
        counts = {
            "added": len(b) - len(common),
            "removed": len(a) - len(common),
            "edges_added": len(after.edges - self.edges),
            "edges_removed": len(self.edges - after.edges),
            "version_changes": sum(self.versions[n] != after.versions[n]
                                   for n in self.versions.keys() & after.versions.keys()),
            "role_changes": sum(a[k][0] != b[k][0] for k in common if k not in roots),
            "checksum_changes": sum(a[k][2] != b[k][2] for k in common),
        }
        root_changed = self.root != after.root
        changed = root_changed or any(counts.values())
        for key, actual in dict(counts, root_changed=root_changed, changed=changed).items():
            _require(row[key] == actual, f"build {row['snapshot_id']} transition mismatch for {key}")
        return changed


def _check_lifetimes(reader: HistoryReader, seen: dict[int, Presence]) -> None:
    for row in reader.db.execute("SELECT * FROM packages ORDER BY package_id"):
        key = row["package_id"]
        _require(key in seen, f"package {key} has no memberships")
        value = seen[key]
        expected = dict(first=value.first, last=value.last, present=value.present,
                        runs=value.runs, state=value.state(reader.size),
                        additions=value.additions(), removals=value.removals(reader.size))
        for field, actual in expected.items():
            _require(row[field] == actual, f"package {key} lifetime mismatch for {field}")


def verify_history(path: Path, list_builds: bool = False):
    """Check every saved build and return a report only after the final check."""
    with open_history(path) as reader:
        _structure(reader)
        lineage = read_lineage(reader)
        packages = reader.packages()
        counts = dict.fromkeys(HISTORY_COLUMNS, 0)
        counts.update(packages=len(packages), snapshots=reader.size)
        histories = _active(reader, "memberships", counts), _active(reader, "edges", counts)
        baseline = previous = None
        seen, builds = {}, []
        transitions = 0
        for i, (members, edges) in enumerate(zip(*histories, strict=True), 1):
            row = reader.snapshot(i)
            current = _State.check(row, members, edges, packages)
            for key in members:
                if key in seen:
                    seen[key].observe(i)
                else:
                    seen[key] = Presence(i, i)
            if previous is None:
                baseline = current
            else:
                _require((previous.root is None) == (current.root is None), "inconsistent root selections")
                transitions += previous.transition(current, row)
            previous = current
            if list_builds:
                root = packages[current.root].record() if current.root is not None else None
                builds.append({**row, "root": root})
        _check_lifetimes(reader, seen)
        changed = transitions > 0
        returned = changed and baseline == previous
        _require(reader.info["changed"] == changed, "history change flag mismatch")
        _require(reader.info["returned_to_baseline"] == returned, "return-to-baseline flag mismatch")
        result = {
            **reader.metadata(), "consistent": True, "rows": counts, "lineage_count": len(lineage),
            "verified_transitions": reader.size - 1, "changed_transitions": transitions,
            "changed": changed, "returned_to_baseline": returned,
        }
        if list_builds:
            result["builds"] = builds
            result["lineage"] = lineage
        return result, packages.values()
