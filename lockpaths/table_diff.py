"""Two-snapshot table export. Numeric keys cover the full union of exact IDs."""

from __future__ import annotations

from collections import Counter
from typing import Iterator, NamedTuple

from .comparison import Comparison, Snapshot
from .graph import distances
from .model import Package
from .sources import source_kind
from .tables import Table

COMPARISON_COLUMNS = {
    "packages": (
        "package_id", "name", "version", "source_kind", "source", "state",
        "before_state", "after_state", "before_role", "after_role",
        "before_distance", "after_distance", "before_checksum", "after_checksum",
        "dependencies_added", "dependencies_removed", "dependents_added", "dependents_removed",
    ),
    "edges": ("dependent_id", "dependency_id", "state"),
}


class _Fields(NamedTuple):
    state: str
    role: str | None
    distance: int | None
    checksum: str | None


def _properties(snapshot: Snapshot, depth: dict[Package, int], p: Package) -> _Fields:
    if p in snapshot.packages:
        role = snapshot.role(p) or "unscoped"
        return _Fields("present", role, depth.get(p), snapshot.graph.checksums[p])
    state = "outside_scope" if snapshot.graph.contains(p) else snapshot.graph.missing_state
    return _Fields(state, None, None, None)


class ComparisonTable(Table):
    def __init__(
        self, delta: Comparison, table: str, changes_only: bool, *,
        metadata: dict | None = None, package_ids: dict[Package, int] | None = None,
    ):
        self.delta, self.changes_only = delta, changes_only
        a, b = delta.before.graph, delta.after.graph
        super().__init__(a.dependencies.keys() | b.dependencies.keys(), table, COMPARISON_COLUMNS)
        self.metadata = metadata or {}
        self.already_aliased = self.metadata.get("sources_aliased", False)
        if package_ids is not None:
            self.ids = package_ids
        self.changed = delta.summary()["changed"]

    def _edges(self) -> Iterator[dict]:
        before, after = self.delta.before, self.delta.after
        for p, index in self.ids.items():
            prior = set(before.graph.dependencies[p]) if p in before.packages else set()
            now = set(after.graph.dependencies[p]) if p in after.packages else set()
            children = prior ^ now if self.changes_only else prior | now
            for q in sorted(children, key=self.ids.__getitem__):
                state = "added" if q not in prior else "removed" if q not in now else "unchanged"
                yield {"dependent_id": index, "dependency_id": self.ids[q], "state": state}

    def _packages(self) -> Iterator[dict]:
        before, after = self.delta.before, self.delta.after
        depths = [distances(s.root, s.graph.dependencies) if s.root else {}
                  for s in (before, after)]
        incoming_add, outgoing_add = Counter(), Counter()
        incoming_remove, outgoing_remove = Counter(), Counter()
        for p, q in self.delta.added_edges:
            outgoing_add[p] += 1
            incoming_add[q] += 1
        for p, q in self.delta.removed_edges:
            outgoing_remove[p] += 1
            incoming_remove[q] += 1

        for p, index in self.ids.items():
            if p not in before.packages and p not in after.packages:
                continue
            a = _properties(before, depths[0], p)
            b = _properties(after, depths[1], p)
            if p not in before.packages:
                state = "added"
            elif p not in after.packages:
                state = "removed"
            elif (a != b or outgoing_add[p] or outgoing_remove[p]
                  or incoming_add[p] or incoming_remove[p]):
                state = "changed"
            else:
                if self.changes_only:
                    continue
                state = "unchanged"
            yield {
                "package_id": index, "name": p.name, "version": p.version,
                "source_kind": source_kind(p.source), "source": p.source, "state": state,
                "before_state": a.state, "after_state": b.state,
                "before_role": a.role, "after_role": b.role,
                "before_distance": a.distance, "after_distance": b.distance,
                "before_checksum": a.checksum, "after_checksum": b.checksum,
                "dependencies_added": outgoing_add[p], "dependencies_removed": outgoing_remove[p],
                "dependents_added": incoming_add[p], "dependents_removed": incoming_remove[p],
            }

    def rows(self) -> Iterator[dict]:
        return self._packages() if self.table == "packages" else self._edges()

    def report(self) -> dict:
        report = self.delta.summary()
        report["before"]["root_id"] = self.ids.get(self.delta.before.root)
        report["after"]["root_id"] = self.ids.get(self.delta.after.root)
        return {
            **report, **self.metadata, "table": self.table, "columns": list(self.columns),
            "changes_only": self.changes_only, "rows": list(self.rows()),
        }
