"""Parse the lockfile itself. No manifest, local registry or subprocess is used."""

from __future__ import annotations

import re
import tomllib
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Collection, Iterable


SQLITE_HEADER = b"SQLite format 3\0"


class InputError(ValueError):
    """An invalid lockfile or an unresolved package selector."""


class OptionError(ValueError):
    """Public usage diagnostics without source strings, paths or selectors."""


class OutputError(ValueError):
    """An output error with a public, source-independent diagnostic."""


# Cargo uses a full SemVer for each resolved ID. Keep build metadata in the
# identity even though it has no precedence in SemVer ordering.
_NAME = re.compile(r"[\w-]+")
_VERSION = re.compile(
    r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)"
    r"(?:-([a-zA-Z0-9-]+(?:\.[a-zA-Z0-9-]+)*))?"
    r"(?:\+[a-zA-Z0-9-]+(?:\.[a-zA-Z0-9-]+)*)?"
)
_REFERENCE = re.compile(r"([^ ]+)(?: +([^ ]+)(?: +\((.+)\))?)?")


def version_key(version: str) -> tuple:
    """SemVer precedence, with a string tiebreaker for stable build labels."""
    match = _VERSION.fullmatch(version)
    if not match:
        raise InputError(f"invalid package version {version!r}")
    major, minor, patch, pre = match.groups()
    parts = []
    for token in pre.split(".") if pre else ():
        if token.isdecimal() and len(token) > 1 and token.startswith("0"):
            raise InputError(f"invalid prerelease version {version!r}")
        # Length first compares non-padded numeric strings without int limits.
        parts.append((0, len(token), token) if token.isdecimal() else (1, token))
    core = tuple((len(n), n) for n in (major, minor, patch))
    return core, pre is None, tuple(parts), version


@dataclass(frozen=True, slots=True)
class Package:
    name: str
    version: str
    source: str | None = None
    # Preserve the original tie order when a review hides exact source strings.
    # It is presentation metadata and never participates in identity or hashing.
    _rank: int = field(default=0, repr=False, compare=False, kw_only=True)

    @property
    def selector(self) -> str:
        return f"{self.name}@{self.version}::{self.source or 'local'}"

    def record(self) -> dict:
        return {"name": self.name, "version": self.version, "source": self.source}

    def order(self) -> tuple:
        return self.name, version_key(self.version), self._rank, self.source or ""


def ordered(packages: Iterable[Package]) -> list[Package]:
    return sorted(packages, key=Package.order)


def _valid_text(value: Any) -> bool:
    return isinstance(value, str) and bool(value) and value.isprintable()


def valid_name(name: Any) -> bool:
    # Preserve exact Unicode spelling, including combining marks that Python's
    # regex word class excludes. Never normalize different locked identities.
    return _valid_text(name) and (
        _NAME.fullmatch(name) is not None or ("_" + name.replace("-", "_")).isidentifier()
    )


def _read_id(entry: Any, index: int) -> Package:
    if not isinstance(entry, dict):
        raise InputError(f"package #{index} must be a table")
    name, version, source = (entry.get(k) for k in ("name", "version", "source"))
    if not valid_name(name):
        raise InputError(f"invalid name in package #{index}")
    if not _valid_text(version):
        raise InputError(f"missing or invalid version for {name}")
    version_key(version)
    if source is not None and (
        not _valid_text(source) or " " in source or source == "local"
    ):
        raise InputError(f"invalid source for {name}@{version}")
    if "checksum" in entry and not _valid_text(entry["checksum"]):
        raise InputError(f"invalid checksum field for {name}@{version}")
    return Package(name, version, source)


class Lockfile:
    """A directed graph indexed by exact package ID and reverse edges."""

    def __init__(self, raw: dict):
        version = raw.get("version", 1)
        if type(version) is not int or version not in (1, 2, 3, 4):
            raise InputError(f"unsupported Cargo.lock version {version!r} (expected 1–4)")
        self.version = version
        rows = raw.get("package", [])
        if not isinstance(rows, list):
            raise InputError("expected an array of [[package]] tables")
        if "root" in raw:
            rows = [raw["root"], *rows]
        if not rows:
            raise InputError("no [[package]] or [root] records found")

        self.captured_root = None
        self._index(rows, legacy="root" in raw)

        metadata = raw.get("metadata")
        if isinstance(metadata, dict) and metadata:
            self._legacy_checksums(metadata)

        self.dependencies: dict[Package, tuple[Package, ...]] = {}
        reverse: dict[Package, list[Package]] = {p: [] for p in self.checksums}
        for package, row in zip(self.checksums, rows, strict=True):
            refs = row.get("dependencies", [])
            if not isinstance(refs, list) or not all(_valid_text(x) for x in refs):
                raise InputError(f"{package.selector} dependencies must be an array of strings")
            # Legacy Cargo replacement records forward to the replacement ID.
            if "replace" in row:
                if refs or not _valid_text(row["replace"]):
                    raise InputError(f"invalid replacement for {package.selector}")
                refs = [row["replace"]]
            try:
                children = ordered({self._dependency(ref) for ref in refs})
            except InputError as exc:
                raise InputError(f"{package.selector}: {exc}") from exc
            self.dependencies[package] = tuple(children)
            for child in children:
                reverse[child].append(package)
        self.parents = {p: tuple(ordered(ps)) for p, ps in reverse.items()}

    def _index(self, rows: Iterable[dict], *, legacy: bool = False,
               originals: dict[Package, Package] | None = None) -> None:
        # A rooted archive can mention packages without capturing their
        # dependency records. Keep that evidence separate from selection.
        self.partial_capture = False
        self.recorded_outside: dict[str, set[Package]] = defaultdict(set)
        self.by_name: dict[str, list[Package]] = defaultdict(list)
        self.by_version: dict[tuple[str, str], list[Package]] = defaultdict(list)
        self.checksums: dict[Package, str | None] = {}
        self.legacy_root = None
        for i, row in enumerate(rows, 1):
            package = _read_id(row, i)
            if originals is not None:
                package = originals[package]
            if package in self.checksums:
                raise InputError(f"duplicate package ID {package.selector}")
            if i == 1 and legacy:
                self.legacy_root = package
            self.by_name[package.name].append(package)
            self.by_version[package.name, package.version].append(package)
            self.checksums[package] = row.get("checksum")

    @property
    def missing_state(self) -> str:
        """A rooted history has no evidence about packages beyond its capture."""
        return "not_recorded" if self.partial_capture else "absent"

    def contains(self, package: Package) -> bool:
        return (package in self.dependencies or
                package in self.recorded_outside.get(package.name, ()))

    @classmethod
    def from_resolved(
        cls, checksums: dict[Package, str | None], links: Iterable[tuple[Package, Package]],
        *, root: Package | None = None, version: int | None = None,
    ) -> Lockfile:
        """Rebuild exact table identities without re-resolving Cargo reference strings."""
        if not checksums:
            raise InputError("empty resolved graph")
        if root is not None and root not in checksums:
            raise InputError("the recorded root is missing from the graph")
        if version is not None and (type(version) is not int or version not in (1, 2, 3, 4)):
            raise InputError("invalid recorded lockfile version")
        graph = cls.__new__(cls)
        graph.version = version
        graph.captured_root = root
        rows = ({**p.record(), **({"checksum": value} if value is not None else {})}
                for p, value in checksums.items())
        graph._index(rows, originals={p: p for p in checksums})
        forward = {p: set() for p in checksums}
        reverse = {p: set() for p in checksums}
        for p, q in links:
            if p not in forward or q not in forward:
                raise InputError("resolved edge has a missing endpoint")
            if q in forward[p]:
                raise InputError("duplicate resolved edge")
            forward[p].add(q)
            reverse[q].add(p)
        # The export order predates display aliases. Reuse that rank for
        # shortest-path ties even when source-10 sorts before source-2.
        rank = {p: i for i, p in enumerate(checksums)}
        graph.dependencies = {p: tuple(sorted(qs, key=rank.get)) for p, qs in forward.items()}
        graph.parents = {p: tuple(sorted(ps, key=rank.get)) for p, ps in reverse.items()}
        return graph

    def _legacy_checksums(self, metadata: dict) -> None:
        """Consult only keys derived from actual sourced IDs, never guess a Git pin."""
        # Include packages with inline values when checking ambiguity. Otherwise
        # a short key could be incorrectly assigned to another revision.
        git_bases = Counter(
            (p.name, p.version, p.source.partition("#")[0])
            for p in self.checksums if p.source and p.source.startswith("git+")
        )
        for package, inline in self.checksums.items():
            source = package.source
            if inline is not None or not source:
                continue
            prefix = f"checksum {package.name} {package.version}"
            key = f"{prefix} ({source})"
            if key not in metadata and source.startswith("git+") and "#" in source:
                base = source.partition("#")[0]
                if git_bases[package.name, package.version, base] == 1:
                    key = f"{prefix} ({base})"
            if key not in metadata or metadata[key] == "<none>":
                continue
            if not _valid_text(metadata[key]):
                raise InputError(f"invalid metadata checksum for {package.name}@{package.version}")
            self.checksums[package] = metadata[key]

    @classmethod
    def from_bytes(cls, data: bytes, label: str = "<input>") -> Lockfile:
        """Keep original line endings so TOML rejects malformed lone CRs."""
        try:
            return cls(tomllib.loads(data.decode("utf-8-sig")))
        except (ValueError, RecursionError) as exc:
            raise InputError(f"{label}: {exc}") from exc

    @classmethod
    def load(cls, path: Path) -> Lockfile:
        try:
            with path.open("rb") as stream:
                if stream.peek(len(SQLITE_HEADER)).startswith(SQLITE_HEADER):
                    raise OptionError("expected Cargo.lock. Query a SQLite history with --build N "
                                      "for one graph or --from-history A B for a comparison")
                data = stream.read()
        except OSError as exc:
            raise InputError(f"{path}: {exc}") from exc
        return cls.from_bytes(data, str(path))

    @staticmethod
    def _one(matches: list[Package], label: str) -> Package:
        if len(matches) == 1:
            return matches[0]
        if not matches:
            raise InputError(f"unknown {label}")
        choices = ", ".join(p.selector for p in ordered(matches))
        raise InputError(f"ambiguous {label}. Choose one of {choices}")

    def _dependency(self, reference: str) -> Package:
        match = _REFERENCE.fullmatch(reference)
        if not match or not valid_name(match[1]):
            raise InputError(f"invalid dependency reference {reference!r}")
        name, version, source = match.groups()
        if not version:
            candidates = self.by_name.get(name, [])
        else:
            candidates = self.by_version.get((name, version), [])
            if source:
                # Cargo can omit the precise Git revision in dependency strings.
                candidates = [
                    p for p in candidates
                    if p.source == source or (
                        source.startswith("git+") and "#" not in source
                        and (p.source or "").startswith(source + "#")
                    )
                ]
            elif len(candidates) > 1:
                # A local crate has no source suffix to disambiguate it.
                local = [p for p in candidates if p.source is None]
                candidates = local or candidates
        return self._one(candidates, f"dependency {reference!r}")

    def candidates(self, selector: str) -> list[Package]:
        """Resolve selector syntax while preserving empty and ambiguous candidate lists."""
        label, sep, source = selector.partition("::")
        name, pinned, version = label.partition("@")
        if not name or (pinned and not version) or (sep and not source):
            raise InputError(f"invalid selector {selector!r}. Use NAME[@VERSION][::SOURCE]")
        matches = self.by_version.get((name, version), []) if pinned else self.by_name.get(name, [])
        return [p for p in matches if not sep or (p.source or "local") == source]

    def select(self, selector: str, scope: Collection[Package] | None = None, *,
               also: Lockfile | None = None, require_scope: bool = False) -> Package:
        """Resolve explicit UI selectors strictly, never choosing a source by default."""
        matches = self.candidates(selector)
        if also is not None:
            matches = list(dict.fromkeys([*matches, *also.candidates(selector)]))
        if scope is not None and matches:
            selected = [p for p in matches if p in scope]
            # Two-build queries require membership in the union. A single
            # graph can instead report an unreachable but known target.
            if also is not None and not selected:
                raise InputError("target must be reachable as a dependency in at least one selection")
            if require_scope and not selected:
                raise InputError("outside the selected dependency scope")
            matches = selected or matches
        return self._one(matches, f"package {selector!r}")

    def inferred_root(self) -> Package | None:
        if self.captured_root:
            return self.captured_root
        if self.legacy_root:
            return self.legacy_root
        local = [p for p in self.dependencies if p.source is None]
        candidates = [p for p in local if not self.parents[p]]
        if len(candidates) == 1:
            return candidates[0]
        if len(local) == 1:
            return local[0]
        return None

    def root(self, selector: str | None) -> Package:
        if selector is not None:
            return self.select(selector)
        auto = self.inferred_root()
        if auto is None:
            raise InputError("cannot infer a unique local root. Use --root NAME or run 'roots'")
        return auto
