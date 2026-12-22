"""Build a queryable, single-file SQLite history from one capture of the inputs."""

from __future__ import annotations

from contextlib import closing
from hashlib import file_digest
from itertools import accumulate
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from . import __version__, history_lineage
from .history_tables import HISTORY_COLUMNS, HistoryTable
from .model import OutputError
from .sources import source_aliases

DATABASE_VERSION = 1


# Root references and lifetime bounds run in opposite directions. Deferring
# the root FK lets us populate all four tables inside one transaction.
SCHEMA = """
CREATE TABLE metadata (
    database_version INTEGER PRIMARY KEY,
    lockpaths_version TEXT NOT NULL,
    sources_aliased INTEGER NOT NULL CHECK (sources_aliased IN (0, 1)),
    changed INTEGER NOT NULL CHECK (changed IN (0, 1)),
    returned_to_baseline INTEGER NOT NULL CHECK (returned_to_baseline IN (0, 1))
);
CREATE TABLE snapshots (
    snapshot_id INTEGER PRIMARY KEY CHECK (snapshot_id > 0),
    file TEXT NOT NULL,
    lock_version INTEGER,
    root_id INTEGER REFERENCES packages(package_id) DEFERRABLE INITIALLY DEFERRED,
    packages INTEGER NOT NULL CHECK (packages > 0),
    edges INTEGER NOT NULL CHECK (edges >= 0),
    duplicate_names INTEGER NOT NULL CHECK (duplicate_names >= 0),
    changed INTEGER CHECK (changed IN (0, 1)),
    root_changed INTEGER CHECK (root_changed IN (0, 1)),
    added INTEGER, removed INTEGER, edges_added INTEGER, edges_removed INTEGER,
    version_changes INTEGER, role_changes INTEGER, checksum_changes INTEGER
);
CREATE TABLE packages (
    package_id INTEGER PRIMARY KEY CHECK (package_id > 0),
    name TEXT NOT NULL, version TEXT NOT NULL, source_kind TEXT NOT NULL, source TEXT,
    first INTEGER NOT NULL REFERENCES snapshots(snapshot_id),
    last INTEGER NOT NULL REFERENCES snapshots(snapshot_id) CHECK (last >= first),
    present INTEGER NOT NULL CHECK (present BETWEEN 1 AND last - first + 1),
    runs INTEGER NOT NULL CHECK (runs BETWEEN 1 AND present),
    state TEXT NOT NULL,
    additions INTEGER NOT NULL CHECK (additions >= 0),
    removals INTEGER NOT NULL CHECK (removals >= 0)
);
CREATE UNIQUE INDEX identities ON packages(name, version, ifnull(source, ''));
CREATE TABLE memberships (
    package_id INTEGER NOT NULL REFERENCES packages(package_id),
    first INTEGER NOT NULL REFERENCES snapshots(snapshot_id),
    last INTEGER NOT NULL REFERENCES snapshots(snapshot_id) CHECK (last >= first),
    role TEXT NOT NULL, distance INTEGER CHECK (distance >= 0), checksum TEXT,
    PRIMARY KEY (package_id, first)
) WITHOUT ROWID;
CREATE TABLE edges (
    dependent_id INTEGER NOT NULL REFERENCES packages(package_id),
    dependency_id INTEGER NOT NULL REFERENCES packages(package_id),
    first INTEGER NOT NULL REFERENCES snapshots(snapshot_id),
    last INTEGER NOT NULL REFERENCES snapshots(snapshot_id) CHECK (last >= first),
    PRIMARY KEY (dependent_id, dependency_id, first)
) WITHOUT ROWID;
CREATE INDEX consumers ON edges(dependency_id, dependent_id, first);
CREATE VIEW package_history AS
    SELECT s.snapshot_id, s.file, m.package_id, p.name, p.version, p.source_kind, p.source,
           m.role, m.distance, m.checksum
      FROM snapshots s JOIN memberships m ON s.snapshot_id BETWEEN m.first AND m.last
      JOIN packages p USING (package_id);
CREATE VIEW edge_history AS
    SELECT s.snapshot_id, s.file, e.dependent_id, e.dependency_id
      FROM snapshots s JOIN edges e ON s.snapshot_id BETWEEN e.first AND e.last;

CREATE INDEX memberships_last ON memberships(package_id, last);
CREATE INDEX memberships_first ON memberships(first, package_id);
CREATE INDEX edges_first ON edges(first, dependent_id, dependency_id);

-- Adjacent membership intervals can meet because a role, distance or
-- recorded checksum changed. Only genuine absence counts as a removal.
CREATE VIEW package_changes(step, kind, package_id, before_value, after_value) AS
    SELECT b.first - 1, 'added', b.package_id, NULL, NULL
      FROM memberships b
     WHERE b.first > 1 AND NOT EXISTS (
           SELECT 1 FROM memberships a
            WHERE a.package_id=b.package_id AND a.last=b.first-1)
    UNION ALL
    SELECT a.last, 'removed', a.package_id, NULL, NULL
      FROM memberships a
     WHERE a.last < (SELECT max(snapshot_id) FROM snapshots) AND NOT EXISTS (
           SELECT 1 FROM memberships b
            WHERE b.package_id=a.package_id AND b.first=a.last+1)
    UNION ALL
    SELECT a.last, 'checksum_changes', a.package_id, a.checksum, b.checksum
      FROM memberships a JOIN memberships b
        ON b.package_id=a.package_id AND b.first=a.last+1
     WHERE a.checksum IS NOT b.checksum
    UNION ALL
    SELECT a.last, 'role_changes', a.package_id, a.role, b.role
      FROM memberships a JOIN memberships b
        ON b.package_id=a.package_id AND b.first=a.last+1
     WHERE a.role IN ('direct','transitive') AND b.role IN ('direct','transitive')
       AND a.role != b.role;

CREATE VIEW edge_changes(step, kind, dependent_id, dependency_id) AS
    SELECT first-1, 'edges_added', dependent_id, dependency_id
      FROM edges WHERE first>1
    UNION ALL
    SELECT last, 'edges_removed', dependent_id, dependency_id
      FROM edges WHERE last < (SELECT max(snapshot_id) FROM snapshots);

CREATE VIEW root_changes(step, before_root_id, after_root_id) AS
    SELECT a.snapshot_id, a.root_id, b.root_id
      FROM snapshots a JOIN snapshots b ON b.snapshot_id=a.snapshot_id+1
     WHERE a.root_id IS NOT b.root_id;

-- Probe the other side only for names that gained or lost exact IDs.
-- An identical version from another source keeps that version present.
CREATE VIEW version_changes(step, name, version, kind) AS
    WITH candidates AS (
        SELECT DISTINCT c.step, p.name, p.version, c.kind,
               c.step + (c.kind='removed') AS other
          FROM package_changes c JOIN packages p USING (package_id)
         WHERE c.kind IN ('added','removed')
    )
    SELECT x.step, x.name, x.version, x.kind
      FROM candidates x
     WHERE EXISTS (
           SELECT 1 FROM packages p JOIN memberships m USING (package_id)
            WHERE p.name=x.name AND x.other BETWEEN m.first AND m.last)
       AND NOT EXISTS (
           SELECT 1 FROM packages p JOIN memberships m USING (package_id)
            WHERE p.name=x.name AND p.version=x.version AND x.other BETWEEN m.first AND m.last);

CREATE VIEW change_events(step, kind, package_id, dependent_id, dependency_id,
                          before_root_id, after_root_id, name, before_value, after_value) AS
    SELECT step, kind, package_id, NULL, NULL, NULL, NULL, NULL, before_value, after_value
      FROM package_changes
    UNION ALL
    SELECT step, kind, NULL, dependent_id, dependency_id, NULL, NULL, NULL, NULL, NULL
      FROM edge_changes
    UNION ALL
    SELECT step, 'root_changes', NULL, NULL, NULL, before_root_id, after_root_id, NULL, NULL, NULL
      FROM root_changes
    UNION ALL
    SELECT DISTINCT step, 'version_changes', NULL, NULL, NULL, NULL, NULL, name, NULL, NULL
      FROM version_changes;
"""


def _populate(db, data: HistoryTable, alias: bool) -> dict[str, int]:
    """Insert bound values only. The names in generated SQL are fixed constants."""
    aliases = source_aliases(data.ids) if alias and not data.already_aliased else {}
    counts = dict.fromkeys(HISTORY_COLUMNS, 0)
    # Each interval increments the population on entry and decrements it
    # just after exit. A prefix sum checks the sizes without expanding spans.
    changes = {name: [0] * (len(data.snapshots) + 1) for name in ("memberships", "edges")}

    def records(table):
        for row in data.records(table):
            if table == "packages" and aliases and row["source"] is not None:
                row["source"] = aliases[row["source"]]
            if table in changes:
                changes[table][row["first"] - 1] += 1
                changes[table][row["last"]] -= 1
            counts[table] += 1
            yield row

    db.execute("PRAGMA foreign_keys = ON")
    db.execute("PRAGMA journal_mode = MEMORY")
    db.execute("PRAGMA temp_store = MEMORY")
    with db:
        db.executescript(f"BEGIN;\nPRAGMA user_version = {DATABASE_VERSION};\n" + SCHEMA + history_lineage.SCHEMA)
        db.execute("INSERT INTO metadata VALUES (?, ?, ?, ?, ?)",
                   (DATABASE_VERSION, __version__, alias or data.already_aliased, data.changed, data.returned))
        for table, columns in HISTORY_COLUMNS.items():
            names = ", ".join(columns)
            params = ", ".join(":" + col for col in columns)
            db.executemany(f"INSERT INTO {table} ({names}) VALUES ({params})", records(table))
        history_lineage.write_lineage(db, data.lineage)
        for table, field in (("memberships", "packages"), ("edges", "edges")):
            expected = [row[field] for row in data.snapshots] + [0]
            if list(accumulate(changes[table])) != expected:
                raise OutputError(f"SQLite history counts disagree for {table}")
    if db.execute("PRAGMA foreign_key_check").fetchone() is not None:
        raise OutputError("SQLite history contains an unresolved reference")
    if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
        raise OutputError("SQLite history failed its integrity check")
    return counts


def check_destination(output: Path) -> None:
    """Reject occupied and conflicting SQLite names before consuming stdin."""
    if os.path.lexists(output):
        raise OutputError("output already exists. Choose a new --database path")
    if not output.parent.is_dir():
        raise OutputError("output directory does not exist or is not a directory")
    companions = ("-journal", "-wal", "-shm")
    for suffix in companions:
        if output.name.lower().endswith(suffix):
            base = output.name[:-len(suffix)]
            if base and os.path.lexists(output.parent / base):
                raise OutputError("destination is a SQLite sidecar for an existing path")
    # Old SQLite rollback journals or shared-memory files may be left
    # behind even when the requested database path is absent.
    if any(os.path.lexists(str(output) + suffix) for suffix in companions):
        raise OutputError("a SQLite sidecar already exists. Choose a new --database path")


def write_database(data: HistoryTable, output: Path, *, alias: bool = False) -> dict:
    """Close and check the isolated DB before publishing via a non-replacing link."""
    try:
        import sqlite3
    except ImportError as exc:
        raise OutputError("--database needs a Python build with sqlite3 support") from exc
    try:
        check_destination(output)
        with TemporaryDirectory(dir=output.parent, prefix=".lockpaths-") as private:
            path = Path(private) / "history.db"
            path.touch(mode=0o600, exist_ok=False)
            with closing(sqlite3.connect(path)) as db:
                counts = _populate(db, data, alias)
            size = path.stat().st_size
            with path.open("rb") as stream:
                digest = file_digest(stream, "sha256").hexdigest()
            check_destination(output)
            os.link(path, output)
    except FileExistsError as exc:
        raise OutputError("output already exists. Choose a new --database path") from exc
    except FileNotFoundError as exc:
        raise OutputError("output directory does not exist") from exc
    except OSError as exc:
        raise OutputError(f"cannot create SQLite history: {exc.strerror or 'write failed'}") from exc
    except (sqlite3.Error, UnicodeError, OverflowError) as exc:
        raise OutputError("cannot write or validate SQLite history") from exc
    return {
        "database": str(output), "database_version": DATABASE_VERSION,
        "bytes": size, "sha256": digest, "rows": counts, "snapshot_count": len(data.snapshots),
        "sources_aliased": alias or data.already_aliased,
        "changed": data.changed, "returned_to_baseline": data.returned,
        **({"lineage": data.lineage} if data.lineage else {}),
    }
