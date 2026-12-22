"""Joinable interval tables for an ordered collection of Cargo.lock snapshots."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import Iterator

from .graph import Edge
from .lifetimes import Presence
from .model import InputError, Lockfile, Package
from .sources import source_kind
from .tables import Table


METRICS = ("added", "removed", "edges_added", "edges_removed", "version_changes",
           "role_changes", "checksum_changes")
HISTORY_COLUMNS = {
    "snapshots": ("snapshot_id", "file", "lock_version", "root_id", "packages", "edges",
                  "duplicate_names", "changed", "root_changed", *METRICS),
    "packages": ("package_id", "name", "version", "source_kind", "source", "first", "last",
                 "present", "runs", "state", "additions", "removals"),
    "memberships": ("package_id", "first", "last", "role", "distance", "checksum"),
    "edges": ("dependent_id", "dependency_id", "first", "last"),
}


@dataclass(slots=True)
class Interval:
    first: int
    last: int
    distance: int | None
    checksum: str | None

    def row(self, package_id: int) -> dict:
        role = ("unscoped" if self.distance is None else
                ("root", "direct", "transitive")[min(self.distance, 2)])
        return {"package_id": package_id, "first": self.first, "last": self.last,
                "role": role, "distance": self.distance, "checksum": self.checksum}


class HistoryData:
    """Collect only the requested attributes while consuming each graph once."""

    def __init__(self, table: str):
        if table != "database" and table not in HISTORY_COLUMNS:
            raise InputError(f"unknown history table {table!r}")
        self.table = table
        self.identities: set[Package] = set()
        self.versions: list[int | None] = []
        self.memberships: dict[Package, list[Interval]] = defaultdict(list)

    def observe(self, graph: Lockfile, depths: dict[Package, int] | None) -> None:
        self.identities.update(graph.dependencies)
        self.versions.append(graph.version)
        if self.table not in ("memberships", "database"):
            return
        index = len(self.versions)
        for p in depths if depths is not None else graph.dependencies:
            distance = depths[p] if depths is not None else None
            checksum = graph.checksums[p]
            runs = self.memberships[p]
            if (runs and runs[-1].last == index - 1 and
                    runs[-1].distance == distance and runs[-1].checksum == checksum):
                runs[-1].last = index
            else:
                runs.append(Interval(index, index, distance, checksum))


class HistoryTable(Table):
    """IDs are ranked over every input record before any per-build root filter."""

    def __init__(self, data: HistoryData, report: dict, packages: dict[Package, Presence],
                 links: dict[Edge, Presence]):
        self.metadata = {}
        self.lineage: list[dict] = []
        self.complete = data.table == "database"
        super().__init__(data.identities, "packages" if self.complete else data.table, HISTORY_COLUMNS)
        self.snapshots = report["snapshots"]
        self.transitions = report["transitions"]
        self.changed = report["changed"]
        self.returned = report["returned_to_baseline"]
        self.versions = data.versions
        self.memberships = data.memberships
        self.packages = packages if self.table == "packages" else {}
        self.links = links

    def bind_history(self, ids: dict[Package, int], metadata: dict) -> None:
        """Keep the saved keys and source labels even if only a subset is replayed."""
        if self.ids.keys() != ids.keys():
            raise InputError("history key set differs from selected builds")
        self.ids = ids
        self.metadata = metadata
        self.already_aliased = metadata["sources_aliased"]

    def _snapshots(self) -> Iterator[dict]:
        for pos, row in enumerate(self.snapshots):
            root = Package(**row["root"]) if row["root"] else None
            prior = self.transitions[pos - 1] if pos else None
            yield {
                "snapshot_id": row["index"], "file": row.get("file"),
                "lock_version": self.versions[pos], "root_id": self.ids.get(root),
                "packages": row["packages"], "edges": row["edges"],
                "duplicate_names": row["duplicate_names"],
                "changed": int(prior["changed"]) if prior else None,
                "root_changed": (int(self.snapshots[pos - 1]["root"] != row["root"])
                                 if prior else None),
                **(prior["counts"] if prior else dict.fromkeys(METRICS)),
            }

    def _packages(self) -> Iterator[dict]:
        size = len(self.snapshots)
        for package, key in self.ids.items():
            if package not in self.packages:
                continue
            seen = self.packages[package]
            yield {
                "package_id": key, "name": package.name, "version": package.version,
                "source_kind": source_kind(package.source), "source": package.source,
                "first": seen.first, "last": seen.last, "present": seen.present,
                "runs": seen.runs, "state": seen.state(size),
                "additions": seen.additions(), "removals": seen.removals(size),
            }

    def _memberships(self) -> Iterator[dict]:
        for package, key in self.ids.items():
            for entry in self.memberships.get(package, ()):
                yield entry.row(key)

    def _edges(self) -> Iterator[dict]:
        def rank(edge: Edge) -> tuple[int, int]:
            return self.ids[edge[0]], self.ids[edge[1]]

        for link in sorted(self.links, key=rank):
            source, target = rank(link)
            for first, last in self.links[link].intervals():
                yield {"dependent_id": source, "dependency_id": target,
                       "first": first, "last": last}

    def rows(self) -> Iterator[dict]:
        return self.records(self.table)

    def records(self, table: str) -> Iterator[dict]:
        """Read a collected table without duplicating the shared package ID index."""
        if table not in HISTORY_COLUMNS or (not self.complete and table != self.table):
            raise InputError(f"history did not capture table {table!r}")
        return {"snapshots": self._snapshots, "packages": self._packages,
                "memberships": self._memberships, "edges": self._edges}[table]()

    def report(self) -> dict:
        return {
            **self.metadata, "snapshot_count": len(self.snapshots), "changed": self.changed,
            "returned_to_baseline": self.returned, "table": self.table,
            "columns": list(self.columns), "rows": list(self.rows()),
        }
