"""Describe recorded package origins and optionally alias source fields for display."""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Iterable

from .graph import distances, records
from .model import Lockfile, Package, ordered

KINDS = ("local", "registry", "sparse", "git", "other")
SOURCE_FIELDS = frozenset(("source", "from_source", "to_source"))


def source_kind(source: str | None) -> str:
    if source is None:
        return "local"
    kind, sep, _ = source.partition("+")
    return kind if sep and kind in ("registry", "sparse", "git") else "other"


def _order(source: str | None) -> tuple:
    return KINDS.index(source_kind(source)), source or ""


def source_aliases(identities: Iterable[Package]) -> dict[str, str]:
    """Assign display labels after resolution, across the full set of inputs."""
    all_sources = {p.source for p in identities if p.source is not None}
    counters = Counter()
    table = {}
    for source in sorted(all_sources):
        kind = source_kind(source)
        counters[kind] += 1
        table[source] = f"{kind}+source-{counters[kind]}"

    return table


def alias_sources(report: dict, identities: Iterable[Package]) -> dict:
    """Replace structured source values after query execution, across all inputs."""
    table = source_aliases(identities)

    def visit(value):
        if isinstance(value, dict):
            return {
                k: table[v] if k in SOURCE_FIELDS and v is not None else visit(v)
                for k, v in value.items()
            }
        if isinstance(value, list):
            return [visit(v) for v in value]
        return value

    return {**visit(report), "sources_aliased": True}


def sources(graph: Lockfile, root: Package | None = None, *, summary: bool = False) -> dict:
    """Count packages and links for every distinct source (including null)."""
    depth = distances(root, graph.dependencies) if root else None
    scope = set(depth if depth is not None else graph.dependencies)
    by_source = defaultdict(list)
    by_name = defaultdict(list)
    internal, incoming, outgoing, crossings = Counter(), Counter(), Counter(), Counter()
    for package in ordered(scope):
        origin = package.source
        by_source[origin].append(package)
        by_name[package.name].append(package)
        for dependency in graph.dependencies[package]:
            dest = dependency.source
            if origin == dest:
                internal[origin] += 1
            else:
                outgoing[origin] += 1
                incoming[dest] += 1
                crossings[origin, dest] += 1

    groups, split_names = [], []
    counts = {kind: 0 for kind in KINDS}
    for source in sorted(by_source, key=_order):
        packages = by_source[source]
        kind = source_kind(source)
        counts[kind] += len(packages)
        group = {
            "kind": kind, "source": source, "package_count": len(packages),
            "direct": sum(depth[p] == 1 for p in packages) if depth is not None else None,
            "transitive": sum(depth[p] > 1 for p in packages) if depth is not None else None,
            "internal_edges": internal[source], "incoming_edges": incoming[source],
            "outgoing_edges": outgoing[source],
        }
        if not summary:
            group["packages"] = [p.record() for p in packages]
        groups.append(group)
    for name, packages in by_name.items():
        distinct = {p.source for p in packages}
        if len(distinct) > 1:
            split = {"name": name, "source_count": len(distinct)}
            if not summary:
                split["packages"] = records(packages)
            split_names.append(split)

    return {
        "root": root.record() if root else None, "package_count": len(scope),
        "edge_count": sum(internal.values()) + sum(crossings.values()),
        "source_count": len(groups), "kind_counts": counts, "groups": groups,
        "cross_source_edges": sum(crossings.values()),
        "links": [
            {"from_source": a, "to_source": b, "edge_count": crossings[a, b]}
            for a, b in sorted(crossings, key=lambda pair: (_order(pair[0]), _order(pair[1])))
        ],
        "split_names": split_names,
    }
