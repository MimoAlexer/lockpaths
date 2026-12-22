"""Check a Lockpaths review archive and rebuild its two selected graphs."""

from __future__ import annotations

import csv
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO, StringIO
import json
import re
from pathlib import Path
from typing import BinaryIO, Iterator
from zipfile import BadZipFile, ZipFile

from .comparison import Comparison, full_report
from .model import InputError, Lockfile, Package, _read_id, valid_name, version_key
from .table_diff import COMPARISON_COLUMNS, ComparisonTable
from .trace import TraceIndex, traces

try:
    from zlib import error as CompressionError
except ImportError:
    CompressionError = RuntimeError

FILES = {"README.md", "review.md", "diff.json", "packages.csv", "edges.csv", "changes.dot"}
NEEDED = {"diff.json", "packages.csv", "edges.csv"}
SIDES = ("before", "after")


@dataclass
class ReviewBundle:
    manifest: dict
    before: Lockfile
    after: Lockfile
    before_root: Package | None
    after_root: Package | None
    package_ids: dict[Package, int]

    def comparison_metadata(self) -> dict:
        return {
            "from_bundle": True, "bundle_version": self.manifest["version"],
            "selected_roots": {side: self.manifest[side]["root"] for side in SIDES},
            "recorded_traces": self.manifest["trace"],
            "archive_sources_aliased": self.manifest["sources_aliased"],
            "sources_aliased": self.manifest["sources_aliased"],
        }

    def identities(self) -> set[Package]:
        packages = set(self.package_ids)
        for graph in (self.before, self.after):
            for group in graph.recorded_outside.values():
                packages.update(group)
        return packages

    def summary(self) -> dict:
        m = self.manifest
        return {
            "consistent": True, "version": m["version"],
            "files_checked": len(m["files"]), "sources_aliased": m["sources_aliased"],
            "archive_sources_aliased": m["sources_aliased"],
            "before": m["before"], "after": m["after"],
            "changed": m["changed"], "counts": m["counts"],
        }


def _require(ok: bool, message: str) -> None:
    if not ok:
        raise InputError(f"invalid review bundle: {message}")


def _object(pairs: list[tuple[str, object]]) -> dict:
    values = dict(pairs)
    _require(len(values) == len(pairs), "duplicate JSON key")
    return values


def _invalid_constant(_value: str):
    raise InputError("invalid review bundle: non-finite JSON number")


def _json(payload: bytes, name: str) -> dict:
    try:
        data = json.loads(payload.decode("utf-8"), object_pairs_hook=_object,
                          parse_constant=_invalid_constant)
    except InputError:
        raise
    except (ValueError, RecursionError) as exc:
        raise InputError(f"invalid review bundle: malformed {name}") from exc
    _require(isinstance(data, dict), f"{name} must be an object")
    return data


def _archive(path: Path | BinaryIO) -> tuple[dict, dict[str, bytes]]:
    """Read only known names. No archive member is written to disk."""
    payloads = {}
    with ZipFile(path) as archive:
        names = archive.namelist()
        _require(len(names) == len(FILES) + 1 and set(names) == FILES | {"manifest.json"},
                 "unexpected, missing or duplicate ZIP member")
        m = _json(archive.read("manifest.json"), "manifest.json")
        _require(m.get("command") == "bundle" and type(m.get("schema_version")) is int
                 and m["schema_version"] == 1, "unsupported manifest format")
        _require(isinstance(m.get("version"), str) and type(m.get("sources_aliased")) is bool,
                 "invalid producer or source metadata")
        version_key(m["version"])
        _require(isinstance(m.get("files"), list) and len(m["files"]) == len(FILES),
                 "manifest needs six file records")
        pending = FILES.copy()
        for row in m["files"]:
            _require(isinstance(row, dict) and isinstance(row.get("name"), str)
                     and row["name"] in pending, "unexpected or duplicate manifest entry")
            name = row["name"]
            pending.remove(name)
            _require(type(row.get("bytes")) is int and
                     row["bytes"] == archive.getinfo(name).file_size,
                     f"size mismatch for {name}")
            digest = sha256()
            target = BytesIO() if name in NEEDED else None
            with archive.open(name) as stream:
                while chunk := stream.read(1 << 16):
                    digest.update(chunk)
                    if target is not None:
                        target.write(chunk)
            _require(digest.hexdigest() == row.get("sha256"), f"digest mismatch for {name}")
            if target is not None:
                payloads[name] = target.getvalue()
    return m, payloads


def _rows(data: bytes, table: str) -> Iterator[dict]:
    columns = COMPARISON_COLUMNS[table]
    # The source parser accepts long checksum text. Bound any individual
    # field by the actual table length and restore the process-wide setting.
    default = csv.field_size_limit()
    try:
        csv.field_size_limit(max(default, len(data)))
        with StringIO(data.decode("utf-8"), newline="") as stream:
            reader = csv.reader(stream, strict=True)
            _require(next(reader, None) == list(columns), f"unexpected {table}.csv header")
            for i, fields in enumerate(reader, 2):
                _require(len(fields) == len(columns), f"invalid {table}.csv row {i}")
                yield dict(zip(columns, fields, strict=True))
    finally:
        csv.field_size_limit(default)


def _identity(obj: dict | None) -> Package | None:
    if obj is None:
        return None
    _require(isinstance(obj, dict) and obj.keys() == {"name", "version", "source"} and
             isinstance(obj["name"], str) and isinstance(obj["version"], str) and
             (obj["source"] is None or isinstance(obj["source"], str)), "invalid root ID")
    return _read_id({k: v for k, v in obj.items() if v is not None}, 1)


def _check_alias(package: Package, aliased: bool) -> None:
    if aliased and package.source:
        _require(re.fullmatch(r"(registry|git|sparse|other)\+source-[1-9][0-9]*", package.source),
                 "unexpected source label in aliased bundle")


def _key(obj: object) -> str:
    return json.dumps(obj, sort_keys=True, allow_nan=False)


def _normalized(obj: object, field: str = "") -> object:
    """Allow display aliases to change sibling order, never route order."""
    if isinstance(obj, list):
        rows = [_normalized(item) for item in obj]
        return rows if field == "path" else sorted(rows, key=_key)
    if isinstance(obj, dict):
        return {name: _normalized(item, name) for name, item in obj.items()}
    return obj


def _check_traces(
    delta: Comparison, names: list[str], data: list[dict], packages: dict[Package, dict], aliased: bool,
) -> None:
    if not names:
        return
    old, new = delta.before, delta.after
    truth = traces(names, TraceIndex(old.graph, old.root, old.packages),
                   TraceIndex(new.graph, new.root, new.packages))
    for actual, expected in zip(data, truth, strict=True):
        for side, snapshot in (("before", old), ("after", new)):
            # The export omits IDs outside both selected scopes. Cross-check
            # outside membership where possible without inventing their links.
            outside = actual[side]["outside_scope"]
            _require(isinstance(outside, list) and (not outside or snapshot.root is not None),
                     "invalid outside-scope trace list")
            seen = set()
            for item in outside:
                p = _identity(item)
                _require(p is not None and p.name == expected["name"] and p not in seen
                         and p not in snapshot.packages, "invalid outside-scope trace ID")
                _check_alias(p, aliased)
                if p in packages:
                    _require(packages[p][side + "_state"] == "outside_scope",
                             "trace differs from the recorded scope")
                seen.add(p)
            recorded = snapshot.graph.recorded_outside.get(expected["name"], set())
            _require(recorded <= seen, "trace omits a package recorded outside its selection")
            snapshot.graph.recorded_outside[expected["name"]].update(seen)
            expected[side]["outside_scope"] = outside
            if outside and not expected[side]["packages"]:
                expected[side]["state"] = "outside_scope"
        _require(_key(_normalized(expected)) == _key(_normalized(actual)),
                 "recorded trace does not match its selected graphs")


def _check_diff(
    delta: Comparison, m: dict, diff: dict, packages: dict[Package, dict],
) -> None:
    """Check every ordinary change array independent of aliased source order."""
    expected = full_report(delta)
    _require(type(diff.get("schema_version")) is int and diff["schema_version"] == 1
             and diff.get("command") == "diff", "unsupported diff.json format")
    _require(diff.get("sources_aliased", False) is m["sources_aliased"],
             "inconsistent source display flags")
    for field, value in expected.items():
        if isinstance(value, list):
            actual = diff.get(field)
            _require(isinstance(actual, list) and
                     sorted(map(_key, actual)) == sorted(map(_key, value)),
                     f"diff.json {field} differs from the tables")
        else:
            _require(_key(diff.get(field)) == _key(value),
                     f"diff.json {field} differs from the tables")
            _require(_key(m.get(field)) == _key(value),
                     f"manifest {field} differs from the tables")
    trace = m.get("trace")
    _require(isinstance(trace, list) and all(valid_name(name) for name in trace)
             and len(trace) == len(set(trace)), "invalid trace selection")
    _require(isinstance(diff.get("traces", []), list) and
             [row["name"] for row in diff.get("traces", [])] == trace,
             "trace names differ from the manifest")
    _check_traces(delta, trace, diff.get("traces", []), packages, m["sources_aliased"])


def _check_packages(delta: Comparison, actual: dict[Package, dict]) -> None:
    # Recompute row metadata with fresh IDs. The original table can have key
    # gaps when an ID belongs to neither selected closure.
    for expected in ComparisonTable(delta, "packages", False).rows():
        p = Package(expected["name"], expected["version"], expected["source"])
        row = actual[p]
        expected["package_id"] = row["package_id"]
        for key, value in expected.items():
            _require(row[key] == ("" if value is None else str(value)),
                     f"packages.csv row {row['package_id']} has inconsistent {key}")


def _rebuild(m: dict, payloads: dict[str, bytes]) -> ReviewBundle:
    roots = {side: _identity(m[side]["root"]) for side in SIDES}
    rooted = roots["before"] is not None
    _require(rooted == (roots["after"] is not None), "only one selected root")
    _require(m["limit"] is None or (type(m["limit"]) is int and m["limit"] > 0),
             "invalid review row limit")
    _require(type(m["graph_context"]) is int and m["graph_context"] == 1,
             "invalid graph context")
    expected_views = ["review", "impact"]
    if rooted:
        expected_views.extend(("by_branch", "routes", "dominators", "bridges"))
        if version_key(m["version"]) >= version_key("1.40.0"):
            expected_views.append("coexistence")
    _require(m["views"] == expected_views, "unexpected review views")
    for key in ("lock_versions", "default_roots"):
        if key in m:
            _require(isinstance(m[key], dict) and set(m[key]) == set(SIDES),
                     "invalid recorded graph metadata")
    states = {"present", "absent", "outside_scope"} if rooted else {"present", "absent"}
    checksums: dict[str, dict[Package, str | None]] = {s: {} for s in SIDES}
    links: dict[str, list[tuple[Package, Package]]] = {s: [] for s in SIDES}
    ids: dict[str, Package] = {}
    packages: dict[Package, dict] = {}
    previous = 0
    for row in _rows(payloads["packages.csv"], "packages"):
        key = row["package_id"]
        _require(key.isascii() and key.isdecimal() and not key.startswith("0") and
                 int(key) > previous, "package IDs must be positive and strictly increasing")
        previous = int(key)
        p = Package(row["name"], row["version"], row["source"] or None,
                    _rank=previous if m["sources_aliased"] else 0)
        _require(p not in packages, "duplicate package identity")
        _check_alias(p, m["sources_aliased"])
        ids[key] = p
        packages[p] = row
        for side in SIDES:
            state = row[side + "_state"]
            _require(state in states, "unknown package membership")
            if state == "present":
                checksums[side][p] = row[side + "_checksum"] or None
        _require(any(p in checksums[s] for s in SIDES), "package absent from both selections")

    edge_states = {"added": ("after",), "removed": ("before",), "unchanged": SIDES}
    seen = set()
    for row in _rows(payloads["edges.csv"], "edges"):
        i, j = row["dependent_id"], row["dependency_id"]
        _require(i in ids and j in ids, "edges.csv has an unknown package ID")
        _require((i, j) not in seen, "duplicate edge")
        seen.add((i, j))
        state = row["state"]
        _require(state in edge_states, "unknown edge state")
        for side in edge_states[state]:
            _require(ids[i] in checksums[side] and ids[j] in checksums[side],
                     f"edge endpoint missing from {side}")
            links[side].append((ids[i], ids[j]))

    originals = {p: p for p in packages}
    graphs = {}
    for side in SIDES:
        if roots[side] is not None:
            roots[side] = originals[roots[side]]
        default = _identity(m.get("default_roots", {}).get(side, m[side]["root"]))
        if default is not None:
            default = originals[default]
        _require(not rooted or roots[side] == default, f"{side} root differs from default")
        version = m.get("lock_versions", {}).get(side)
        graphs[side] = Lockfile.from_resolved(checksums[side], links[side],
                                              root=default, version=version)
        for p, row in packages.items():
            if row[side + "_state"] == "outside_scope":
                graphs[side].recorded_outside[p.name].add(p)
    bundle = ReviewBundle(m, graphs["before"], graphs["after"], roots["before"], roots["after"],
                          {p: int(i) for i, p in ids.items()})
    delta = Comparison(bundle.before, bundle.after, bundle.before_root, bundle.after_root)
    _require(delta.before.packages == checksums["before"].keys() and
             delta.after.packages == checksums["after"].keys(), "unreachable selected package")
    _check_packages(delta, packages)
    _check_diff(delta, m, _json(payloads["diff.json"], "diff.json"), packages)
    return bundle


def read_bundle(path: Path | BinaryIO) -> ReviewBundle:
    try:
        m, payloads = _archive(path)
        return _rebuild(m, payloads)
    except InputError:
        raise
    except (BadZipFile, CompressionError, OSError, RuntimeError, EOFError, csv.Error, KeyError, TypeError,
            ValueError, AttributeError, OverflowError) as exc:
        raise InputError("invalid or unreadable Lockpaths review bundle") from exc
