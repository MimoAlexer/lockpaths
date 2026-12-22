"""Remember build positions when a SQLite history is filtered and saved again."""

from __future__ import annotations

from hashlib import file_digest
from pathlib import Path
import re

from .model import InputError, version_key


SCHEMA = """
CREATE TABLE history_sources (
    generation INTEGER PRIMARY KEY CHECK (generation > 0),
    sha256 TEXT NOT NULL CHECK (length(sha256) = 64),
    history_version TEXT NOT NULL,
    build_count INTEGER NOT NULL CHECK (build_count >= 2),
    sources_aliased INTEGER NOT NULL CHECK (sources_aliased IN (0, 1))
);
CREATE TABLE source_builds (
    generation INTEGER NOT NULL REFERENCES history_sources(generation),
    snapshot_id INTEGER NOT NULL REFERENCES snapshots(snapshot_id),
    source_build INTEGER NOT NULL CHECK (source_build > 0),
    PRIMARY KEY (generation, snapshot_id)
) WITHOUT ROWID;
"""
_TABLES = {s.split()[2]: s for s in re.findall(r"CREATE TABLE [^;]+", SCHEMA)}


def write_lineage(db, lineage: list[dict]) -> None:
    for generation, source in enumerate(lineage, 1):
        db.execute("INSERT INTO history_sources VALUES (?, ?, ?, ?, ?)",
                   (generation, source["sha256"], source["history_version"],
                    source["build_count"], source["sources_aliased"]))
        db.executemany("INSERT INTO source_builds VALUES (?, ?, ?)",
                       ((generation, index, original)
                        for index, original in enumerate(source["source_builds"], 1)))


def _require(condition: bool, reason: str) -> None:
    if not condition:
        raise InputError(f"invalid SQLite history lineage: {reason}")


def read_lineage(reader) -> list[dict]:
    """Validate source mappings without consulting or opening any ancestor file."""
    tables = dict(reader.db.execute(
        "SELECT name, sql FROM sqlite_master WHERE type = 'table'"))
    if not tables.keys() & _TABLES.keys() and (
            version_key(reader.info["lockpaths_version"]) < version_key("1.60.0")):
        return []
    _require(all(tables.get(k) == v for k, v in _TABLES.items()), "missing or incompatible tables")
    lineage = []
    aliased = reader.aliased
    positions = iter(reader.db.execute(
        "SELECT * FROM source_builds ORDER BY generation, snapshot_id"))
    for generation, source in enumerate(reader.db.execute(
            "SELECT * FROM history_sources ORDER BY generation"), 1):
        _require(source["generation"] == generation, "skipped generation")
        digest = source["sha256"]
        _require(isinstance(digest, str) and re.fullmatch("[a-f0-9]{64}", digest) is not None,
                 "invalid source digest")
        version = source["history_version"]
        _require(isinstance(version, str), "missing source writer version")
        version_key(version)
        limit = source["build_count"]
        _require(type(limit) is int and limit >= 2, "invalid source size")
        flag = source["sources_aliased"]
        _require(flag in (0, 1) and (aliased or not flag), "inconsistent source aliases")
        aliased = bool(flag)
        builds, mapping = [], {}
        for i in range(1, reader.size + 1):
            row = next(positions, None)
            _require(row is not None and row["generation"] == generation
                     and row["snapshot_id"] == i, "incomplete position mapping")
            original = row["source_build"]
            _require(type(original) is int and 1 <= original <= limit, "out-of-range source position")
            if lineage:
                # Repeated selections of the same intermediate build must
                # always lead back to the same earlier build.
                prior = lineage[-1]["source_builds"][i - 1]
                _require(mapping.setdefault(prior, original) == original, "conflicting source positions")
            builds.append(original)
        lineage.append({"sha256": digest, "history_version": version, "build_count": limit,
                        "sources_aliased": aliased, "source_builds": builds})
    _require(next(positions, None) is None, "extra position mapping")
    return lineage


def project_lineage(reader, path: Path, selection: list[int]) -> list[dict]:
    """Compose a new position map from the immediate input to its earliest ancestor."""
    parents = read_lineage(reader)
    try:
        with path.open("rb") as stream:
            digest = file_digest(stream, "sha256").hexdigest()
    except OSError as exc:
        raise InputError("cannot read the original SQLite history for its digest") from exc
    source = {"sha256": digest, "history_version": reader.info["lockpaths_version"],
              "build_count": reader.size, "sources_aliased": reader.aliased,
              "source_builds": list(selection)}
    return [source, *({**parent, "source_builds": [parent["source_builds"][i - 1] for i in selection]}
                      for parent in parents)]
