"""Flat package and edge tables with stable, snapshot-local join keys."""

from __future__ import annotations

import csv
from abc import ABC, abstractmethod
from collections import Counter
from typing import Iterable, Iterator, TextIO

from .graph import distances, version_sets
from .model import InputError, Lockfile, Package, ordered
from .sources import source_aliases, source_kind

COLUMNS = {
    "packages": (
        "package_id", "name", "version", "source_kind", "source", "checksum",
        "role", "distance", "required_by_count", "dependency_count",
        "version_count", "source_count",
    ),
    "edges": ("dependent_id", "dependency_id"),
}


class _Utf8:
    """Keep CSV output byte-exact even on a narrow terminal or a CRLF platform."""

    def __init__(self, stream: TextIO):
        self.stream = stream
        self.binary = getattr(stream, "buffer", None)

    def write(self, text: str) -> int:
        if self.binary is not None:
            return self.binary.write(text.encode("utf-8"))
        return self.stream.write(text)


class Table(ABC):
    """Deterministic IDs, common headers and one streaming CSV writer."""

    changed = False
    already_aliased = False

    def __init__(self, packages: Iterable[Package], table: str, schema: dict):
        if table not in schema:
            raise InputError(f"unknown export table {table!r}")
        self.table = table
        self.columns = schema[table]
        # Assign keys before filtering the full snapshot or pair. Dict
        # insertion order is the public order of emitted packages.
        self.ids = {p: i for i, p in enumerate(ordered(packages), 1)}

    @abstractmethod
    def rows(self) -> Iterator[dict]:
        """Yield records in table order."""

    @abstractmethod
    def report(self) -> dict:
        """Build a complete structured result with table and scope metadata."""

    def write_csv(self, stream: TextIO, *, alias: bool = False) -> None:
        """Stream records after parsing and selecting the entire graph."""
        aliases = source_aliases(self.ids) if alias and self.table == "packages" else {}
        writer = csv.DictWriter(_Utf8(stream), fieldnames=self.columns, lineterminator="\r\n")
        writer.writeheader()
        for row in self.rows():
            if aliases and row["source"] is not None:
                row["source"] = aliases[row["source"]]
            writer.writerow(row)


class ExportTable(Table):
    def __init__(
        self, graph: Lockfile, root: Package | None, table: str, *,
        metadata: dict | None = None, package_ids: dict[Package, int] | None = None,
    ):
        super().__init__(graph.dependencies, table, COLUMNS)
        self.metadata = metadata or {}
        self.already_aliased = self.metadata.get("sources_aliased", False)
        if package_ids is not None:
            self.ids = {p: i for p, i in package_ids.items() if p in graph.dependencies}
        self.graph, self.root = graph, root
        self.depth = distances(root, graph.dependencies) if root else {}
        self.visible = (self.ids if root is None else
                        {p: i for p, i in self.ids.items() if p in self.depth})

    def rows(self) -> Iterator[dict]:
        graph = self.graph
        if self.table == "edges":
            for p, i in self.visible.items():
                for child in graph.dependencies[p]:
                    yield {"dependent_id": i, "dependency_id": self.visible[child]}
            return
        versions = version_sets(set(self.visible))
        # Each visible (name, version, source) is a distinct record. Count
        # source-less packages too when a registry twin has the same version.
        variants = Counter((p.name, p.version) for p in self.visible)
        for p, i in self.visible.items():
            d = self.depth.get(p)
            role = "unscoped" if d is None else ("root", "direct", "transitive")[min(d, 2)]
            yield {
                "package_id": i, "name": p.name, "version": p.version,
                "source_kind": source_kind(p.source), "source": p.source,
                "checksum": graph.checksums[p], "role": role, "distance": d,
                "required_by_count": sum(q in self.visible for q in graph.parents[p]),
                "dependency_count": len(graph.dependencies[p]),
                "version_count": len(versions[p.name]), "source_count": variants[p.name, p.version],
            }

    def report(self) -> dict:
        return {
            "table": self.table, "columns": list(self.columns),
            "root": self.root.record() if self.root else None,
            "root_id": self.ids.get(self.root), "rows": list(self.rows()), **self.metadata,
        }
