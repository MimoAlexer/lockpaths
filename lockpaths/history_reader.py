"""Recover individual graphs from a closed Lockpaths SQLite history."""

from __future__ import annotations

from collections import defaultdict
from contextlib import contextmanager, closing
from dataclasses import dataclass
import os
from pathlib import Path
import re
from typing import Iterator

from .graph import distances, version_sets
from .history_database import DATABASE_VERSION, SCHEMA
from .history_tables import METRICS
from .model import InputError, Lockfile, OptionError, Package, _read_id, _valid_text, version_key
from .sources import source_kind

# Require the table definitions used by this version of the writer. Queries
# name the base tables directly. No stored views or user queries are executed.
TABLES = {s.split()[2]: s for s in re.findall(r"CREATE TABLE [^;]+", SCHEMA)}


def _require(ok: bool, reason: str) -> None:
    if not ok:
        raise InputError(f"invalid SQLite history: {reason}")


def _natural(value, minimum: int = 0) -> bool:
    return type(value) is int and value >= minimum


def _range(row, size: int) -> None:
    _require(_natural(row["first"], 1) and _natural(row["last"], 1)
             and row["first"] <= row["last"] <= size, "invalid interval")


def _package(row, aliased: bool) -> Package:
    key = row["package_id"]
    _require(_natural(key, 1), "invalid package key")
    p = _read_id({k: v for k, v in row.items() if v is not None}, key)
    _require(source_kind(p.source) == row["source_kind"], "source kind disagrees with source")
    if aliased and p.source is not None:
        _require(re.fullmatch(r"(registry|git|sparse|other)\+source-[1-9][0-9]*", p.source) is not None,
                 "unexpected alias for a package source")
    return Package(p.name, p.version, p.source, _rank=key if aliased else 0)


@dataclass
class StoredBuild:
    index: int
    graph: Lockfile
    package_ids: dict[Package, int]
    row: dict

    @property
    def root(self) -> Package | None:
        return self.graph.captured_root


class HistoryReader:
    """Read selected intervals, validating any graph before returning it."""

    def __init__(self, db):
        self.db = db
        _require(db.execute("PRAGMA user_version").fetchone()[0] == DATABASE_VERSION,
                 "unsupported database version")
        tables = {r["name"]: r["sql"] for r in db.execute(
            "SELECT name, sql FROM sqlite_master WHERE type = 'table'")}
        _require(all(tables.get(name) == statement for name, statement in TABLES.items()),
                 "missing or incompatible tables")
        rows = db.execute("SELECT * FROM metadata LIMIT 2").fetchall()
        _require(len(rows) == 1 and rows[0]["database_version"] == DATABASE_VERSION,
                 "expected a single compatible metadata record")
        self.info = dict(rows[0])
        version = self.info["lockpaths_version"]
        _require(isinstance(version, str), "missing writer version")
        version_key(version)
        for flag in ("sources_aliased", "changed", "returned_to_baseline"):
            _require(self.info[flag] in (0, 1), "invalid metadata flags")
        self.aliased = bool(self.info["sources_aliased"])
        count, low, high = db.execute(
            "SELECT count(*), min(snapshot_id), max(snapshot_id) FROM snapshots").fetchone()
        _require(count >= 2 and low == 1 and high == count, "build indexes must be consecutive from 1")
        self.size = count

    def metadata(self) -> dict:
        return {"history_version": self.info["lockpaths_version"], "build_count": self.size,
                "database_version": DATABASE_VERSION, "database_sources_aliased": self.aliased,
                "sources_aliased": self.aliased}

    def snapshot(self, index: int) -> dict:
        if not _natural(index, 1) or index > self.size:
            raise OptionError(f"select a history build from 1 to {self.size}")
        row = dict(self.db.execute("SELECT * FROM snapshots WHERE snapshot_id = ?", (index,)).fetchone())
        _require(isinstance(row["file"], str) and row["file"] and "\x00" not in row["file"],
                 "missing build filename")
        _require(row["lock_version"] is None or row["lock_version"] in (1, 2, 3, 4),
                 "invalid recorded lockfile version")
        _require(row["root_id"] is None or _natural(row["root_id"], 1), "invalid root ID")
        _require(_natural(row["packages"], 1) and _natural(row["edges"]) and _natural(row["duplicate_names"]),
                 "invalid graph counts")
        metrics = [row[k] for k in METRICS]
        flags = row["changed"], row["root_changed"]
        if index == 1:
            _require(all(n is None for n in (*metrics, *flags)), "unexpected initial transition")
        else:
            _require(all(_natural(n) for n in metrics) and all(n in (0, 1) for n in flags),
                     "invalid transition counts")
            _require(bool(flags[0]) == (bool(flags[1]) or any(metrics)), "inconsistent change flag")
        return row

    def build(self, index: int) -> StoredBuild:
        row = self.snapshot(index)
        matches = self.db.execute("""
            SELECT m.package_id, m.first, m.last, m.role, m.distance, m.checksum,
                   p.name, p.version, p.source_kind, p.source
              FROM memberships m LEFT JOIN packages p ON p.package_id = m.package_id
             WHERE ? BETWEEN m.first AND m.last
             ORDER BY m.package_id, m.first
        """, (index,))
        packages, members = {}, {}
        for match in matches:
            entry = dict(match)
            _range(entry, self.size)
            key = entry["package_id"]
            _require(key not in members, "overlapping memberships")
            packages[key] = _package(entry, self.aliased)
            members[key] = entry["role"], entry["distance"], entry["checksum"]
        links = set()
        for link in self.db.execute("""
            SELECT dependent_id, dependency_id, first, last FROM edges
             WHERE ? BETWEEN first AND last
        """, (index,)):
            _range(link, self.size)
            edge = link["dependent_id"], link["dependency_id"]
            _require(edge not in links, "overlapping edge intervals")
            links.add(edge)
        return _restore(row, packages, members, links)

    def packages(self) -> dict[int, Package]:
        packages, identities = {}, set()
        prior = None
        for row in self.db.execute("SELECT * FROM packages ORDER BY package_id"):
            p = _package(dict(row), self.aliased)
            order = p.order()
            _require(p not in identities and (prior is None or prior < order),
                     "duplicate or unordered package identities")
            prior = order
            packages[row["package_id"]] = p
            identities.add(p)
        return packages

    def builds(self, indexes: list[int]) -> Iterator[StoredBuild]:
        """Sweep the complete timeline once or seek to the requested snapshots."""
        if len(indexes) != self.size or any(i != n for n, i in enumerate(indexes, 1)):
            previous = None
            for index in indexes:
                if previous is None or previous.index != index:
                    previous = self.build(index)
                yield previous
            return
        packages = self.packages()
        counts = {"memberships": 0, "edges": 0}
        cursors = _active(self, "memberships", counts), _active(self, "edges", counts)
        for i, (members, links) in enumerate(zip(*cursors, strict=True), 1):
            yield _restore(self.snapshot(i), packages, members, links)


def _restore(row: dict, packages: dict[int, Package], members: dict, edges) -> StoredBuild:
    """Validate and reconstruct one graph from live numeric records."""
    _require(len(members) == row["packages"], "package count mismatch")
    _require(len(edges) == row["edges"], "edge count mismatch")
    _require(row["root_id"] is None or row["root_id"] in members, "selected root is missing")
    root = packages.get(row["root_id"])
    checksums, ids = {}, {}
    prior = None
    for key in sorted(members):
        _require(key in packages, "membership for an unknown package")
        p = packages[key]
        order = p.order()
        _require(p not in ids and (prior is None or prior < order), "unexpected package ID order")
        prior = order
        _, depth, checksum = members[key]
        _require(depth is None or _natural(depth), "invalid distance")
        ids[p] = key
        checksums[p] = checksum

    def links():
        for a, b in edges:
            _require(a in members and b in members, "edge outside the recorded memberships")
            yield packages[a], packages[b]

    graph = Lockfile.from_resolved(checksums, links(), root=root, version=row["lock_version"])
    graph.partial_capture = root is not None
    depths = distances(root, graph.dependencies) if root else {}
    if root:
        _require(len(depths) == len(members), "a member is unreachable from the recorded root")
    for p, key in ids.items():
        d = depths.get(p)
        role = "unscoped" if d is None else ("root", "direct", "transitive")[min(d, 2)]
        _require(members[key][:2] == (role, d), "membership role or distance mismatch")
    duplicates = sum(len(v) > 1 for v in version_sets(set(ids)).values())
    _require(duplicates == row["duplicate_names"], "duplicate version count mismatch")
    return StoredBuild(row["snapshot_id"], graph, ids, row)


def _active(reader: HistoryReader, table: str, counts: dict) -> Iterator[dict]:
    """Yield the live map, valid until the next iteration, in build order."""
    if table == "edges":
        sql = "SELECT * FROM edges ORDER BY first, dependent_id, dependency_id"
    else:
        sql = "SELECT * FROM memberships ORDER BY first, package_id"
    cursor = iter(reader.db.execute(sql))
    row = next(cursor, None)
    active, expiry = {}, defaultdict(list)
    for index in range(1, reader.size + 1):
        ended = {k: active.pop(k) for k in expiry.pop(index, ())}
        while row is not None and row["first"] == index:
            _range(row, reader.size)
            if table == "edges":
                key = row["dependent_id"], row["dependency_id"]
                attributes = ()
            else:
                key = row["package_id"]
                role, depth, checksum = row["role"], row["distance"], row["checksum"]
                _require(depth is None or _natural(depth), "invalid distance")
                _require(checksum is None or _valid_text(checksum), "invalid recorded checksum text")
                attributes = role, depth, checksum
            _require(key not in active, f"overlapping {table} intervals at build {index}")
            _require(ended.get(key) != attributes, f"redundant adjacent {table} intervals at build {index}")
            active[key] = attributes
            expiry[row["last"] + 1].append(key)
            counts[table] += 1
            row = next(cursor, None)
        yield active
    _require(row is None, f"{table} interval outside the history")


@contextmanager
def open_history(path: Path) -> Iterator[HistoryReader]:
    """Use one read-only connection to a standalone, closed database export."""
    try:
        import sqlite3
    except ImportError as exc:
        raise InputError("reading a history needs a Python build with sqlite3 support") from exc
    if path == Path("-"):
        raise InputError("SQLite history requires a named file")
    try:
        physical = path.resolve(strict=True)
    except (OSError, RuntimeError) as exc:
        raise InputError("cannot open the SQLite history file") from exc
    try:
        if not physical.is_file():
            raise InputError("expected a SQLite history file")
        if any(os.path.lexists(str(name) + suffix) for name in {path, physical}
               for suffix in ("-journal", "-shm", "-wal")):
            raise InputError("SQLite sidecar found. Use a closed, standalone history export")
        uri = physical.as_uri() + "?mode=ro&immutable=1"
        with closing(sqlite3.connect(uri, uri=True)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA trusted_schema = OFF")
            db.execute("PRAGMA temp_store = MEMORY")
            db.execute("PRAGMA query_only = ON")
            yield HistoryReader(db)
    except (sqlite3.Error, UnicodeError, OverflowError) as exc:
        raise InputError("cannot read the SQLite history. Expected a complete Lockpaths database") from exc


@dataclass
class HistoryPair:
    """An ordered pair of captured graphs with their original database keys."""

    left: StoredBuild
    right: StoredBuild
    package_ids: dict[Package, int]
    metadata: dict

    @property
    def before(self) -> Lockfile:
        return self.left.graph

    @property
    def after(self) -> Lockfile:
        return self.right.graph

    @property
    def before_root(self) -> Package | None:
        return self.left.root

    @property
    def after_root(self) -> Package | None:
        return self.right.root

    def identities(self):
        return self.package_ids.keys()

    def comparison_metadata(self) -> dict:
        return {
            **self.metadata, "from_history": True,
            "before_build": self.left.index, "after_build": self.right.index,
            "capture_relative": self.before.partial_capture,
            "selected_roots": {"before": self.before_root.record() if self.before_root else None,
                               "after": self.after_root.record() if self.after_root else None},
        }


def read_pair(path: Path, first: int, last: int) -> HistoryPair:
    """Compare actual endpoints, independent of the saved transition summaries."""
    with open_history(path) as reader:
        a = reader.build(first)
        b = a if first == last else reader.build(last)
        _require((a.root is None) == (b.root is None), "inconsistent stored root selections")
        keys = a.package_ids.copy()
        merge_keys(keys, b.package_ids)
        return HistoryPair(a, b, ordered_keys(keys), reader.metadata())


def merge_keys(keys: dict[Package, int], extra: dict[Package, int]) -> None:
    for p, key in extra.items():
        _require(keys.setdefault(p, key) == key, "inconsistent identity across selected builds")


def ordered_keys(keys: dict[Package, int]) -> dict[Package, int]:
    # Later builds may introduce identities with early keys. Keep gaps even
    # if the user narrows every graph to a subset after recording.
    ids = dict(sorted(keys.items(), key=lambda item: item[1]))
    _require(len(set(ids.values())) == len(ids) and list(ids) == sorted(ids, key=Package.order),
             "inconsistent package order across selected builds")
    return ids
