"""Summarize exact dependency changes at the name level without matching versions."""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import TYPE_CHECKING, Iterable

from .graph import Edge, edge_records, records
from .model import InputError, Package, ordered, version_key

if TYPE_CHECKING:
    from .comparison import Comparison


RELATIONSHIPS = ("added", "removed", "target_changed", "consumer_changed", "both_changed", "rewired")


def _section(rows: Iterable[dict], limit: int | None) -> dict:
    """Apply an independent row budget per section and preserve exact totals."""
    visible = []
    total = 0
    for row in rows:
        total += 1
        if limit is None or total <= limit:
            visible.append(row)
    return {"total": total, "omitted": total - len(visible), "rows": visible}


def _groups(packages: set[Package], *, by_version: bool = False) -> dict:
    groups = defaultdict(set)
    for p in packages:
        key = (p.name, p.version) if by_version else p.name
        groups[key].add(p)
    return groups


def _ids(before: set[Package], after: set[Package]) -> Iterable[dict]:
    old, new = _groups(before), _groups(after)
    for name in sorted(old.keys() | new.keys()):
        if old[name] != new[name]:
            yield {"name": name, "before": records(old[name]), "after": records(new[name])}


def _source_changes(delta: Comparison) -> Iterable[dict]:
    old = _groups(delta.before.packages, by_version=True)
    new = _groups(delta.after.packages, by_version=True)
    changed = (key for key in old.keys() & new.keys() if old[key] != new[key])
    for name, version in sorted(changed, key=lambda k: (k[0], version_key(k[1]))):
        yield {"name": name, "version": version, "before": records(old[name, version]),
               "after": records(new[name, version])}


def _duplicate_changes(delta: Comparison) -> Iterable[dict]:
    old, new = delta.before.versions, delta.after.versions
    for name in sorted(old.keys() | new.keys()):
        left, right = old.get(name, set()), new.get(name, set())
        if left == right or max(len(left), len(right)) < 2:
            continue
        if len(left) < 2:
            state = "introduced"
        elif not right:
            state = "removed"
        elif len(right) == 1:
            state = "resolved"
        else:
            state = "changed"
        yield {"name": name, "state": state, "before": sorted(left, key=version_key),
               "after": sorted(right, key=version_key)}


def _link_state(old: set[Edge], new: set[Edge]) -> str:
    if not old:
        return "added"
    if not new:
        return "removed"
    parents_changed = {p for p, _ in old} != {p for p, _ in new}
    targets_changed = {q for _, q in old} != {q for _, q in new}
    if targets_changed:
        return "both_changed" if parents_changed else "target_changed"
    return "consumer_changed" if parents_changed else "rewired"


def _relationships(delta: Comparison, limit: int | None) -> dict:
    # Filter using exact changed links first. Include unchanged edges in each
    # affected name pair so a change of pairing cannot masquerade as an ID swap.
    keys = {(p.name, q.name) for p, q in delta.added_edges | delta.removed_edges}

    def group(edges: set[Edge]) -> dict:
        groups = defaultdict(set)
        for p, q in edges:
            key = (p.name, q.name)
            if key in keys:
                groups[key].add((p, q))
        return groups

    old, new = group(delta.before.edges), group(delta.after.edges)
    counts = Counter()
    rows = []
    for key in sorted(keys):
        state = _link_state(old[key], new[key])
        counts[state] += 1
        if limit is None or len(rows) < limit:
            rows.append({"consumer": key[0], "dependency": key[1], "state": state,
                         "before": edge_records(old[key]), "after": edge_records(new[key])})
    return {"total": len(keys), "omitted": len(keys) - len(rows), "rows": rows,
            "counts": {state: counts[state] for state in RELATIONSHIPS}}


def review_report(delta: Comparison, limit: int | None = 20) -> dict:
    """Compare name and source sets. Preserve the exact edges without guessed pairings."""
    if limit is not None and limit < 1:
        raise InputError("the review limit must be positive")
    old, new = delta.before, delta.after
    direct = None
    if old.root and new.root:
        direct = _section(_ids(old.direct - {old.root}, new.direct - {new.root}), limit)
    checksums = (
        {"package": p.record(), "before": old.graph.checksums[p], "after": new.graph.checksums[p]}
        for p in ordered(delta.checksums)
    )
    roles = (
        {"package": p.record(), "before": old.role(p), "after": new.role(p)}
        for p in ordered(delta.roles)
    )
    return {
        "limit": limit, "direct": direct, "duplicates": _section(_duplicate_changes(delta), limit),
        "sources": _section(_source_changes(delta), limit), "checksums": _section(checksums, limit),
        "roles": _section(roles, limit), "packages": _section(_ids(old.packages, new.packages), limit),
        "relationships": _relationships(delta, limit),
    }
