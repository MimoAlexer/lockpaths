"""Explain graph changes upstream, independently on either side of a diff."""

from __future__ import annotations

from collections import deque
from typing import TYPE_CHECKING, Callable, Iterable

from .model import Package, ordered

if TYPE_CHECKING:
    from .comparison import Comparison, Snapshot


def _children(snapshot: Snapshot, package: Package) -> set[Package | None]:
    # Called only when the two root IDs disappear from opposite scopes.
    return {None if q == snapshot.root else q for q in snapshot.graph.dependencies[package]}


def _sites(current: Snapshot, other: Snapshot, before: bool,
           align: bool) -> dict[Package, list[str]]:
    changes = {}
    for package in current.packages:
        peer = other.root if align and package == current.root else package
        if peer not in other.packages:
            if other.graph.contains(package):
                reason = "left_scope" if before else "entered_scope"
            elif other.graph.partial_capture:
                reason = "left_capture" if before else "entered_capture"
            else:
                reason = "removed" if before else "added"
            changes[package] = [reason]
            continue
        reasons = []
        if package == peer and current.graph.checksums[package] != other.graph.checksums[peer]:
            reasons.append("checksum")
        if (current.graph.dependencies[package] != other.graph.dependencies[peer] and
                (not align or _children(current, package) != _children(other, peer))):
            reasons.append("dependencies")
        if reasons:
            changes[package] = reasons
    return changes


def _upstream(snapshot: Snapshot, sites: dict[Package, list[str]]) -> tuple[
    dict[Package, int], dict[Package, Package], dict[Package, Package]
]:
    """Build a shortest-path forest with no forwarding across a selected root."""
    distance = dict.fromkeys(sites, 0)
    queue = deque(sites)
    while queue:
        package = queue.popleft()
        if package == snapshot.root:
            continue
        for parent in snapshot.graph.parents[package]:
            if parent in snapshot.packages and parent not in distance:
                distance[parent] = distance[package] + 1
                queue.append(parent)

    # BFS inserts keys in nondecreasing distance order, hence each chosen
    # child's site is already known. Adjacencies are in package order.
    hop, end = {}, {p: p for p in sites}
    for package, depth in distance.items():
        if depth:
            child = next(
                q for q in snapshot.graph.dependencies[package]
                if q != snapshot.root and distance.get(q) == depth - 1
            )
            hop[package], end[package] = child, end[child]
    return distance, hop, end


def _side(current: Snapshot, other: Snapshot, before: bool, limit: int | None,
          trace: set[str], align: bool) -> dict:
    sites = _sites(current, other, before, align)
    distance, hop, end = _upstream(current, sites)

    def section(packages: Iterable[Package], row: Callable[[Package], dict]) -> dict:
        group = ordered(packages)
        if current.root in group:
            group.remove(current.root)
            group.insert(0, current.root)
        rows = [row(p) for p in group[:limit]]
        return {"total": len(group), "omitted": len(group) - len(rows), "rows": rows}

    def site(p: Package) -> dict:
        return {"package": p.record(), "role": current.role(p), "reasons": sites[p]}

    def consumer(p: Package) -> dict:
        return {"package": p.record(), "role": current.role(p), "distance": distance[p],
                "next": hop[p].record(), "site": end[p].record()}

    def witness(p: Package) -> dict:
        path = [p.record()]
        while p in hop:
            p = hop[p]
            path.append(p.record())
        return {"path": path, "reasons": sites[p]}

    focus = [p for p in distance if p == current.root or p.name in trace]
    return {
        "sites": section(sites, site),
        "consumers": section(hop, consumer),
        "unaffected": len(current.packages) - len(distance),
        "witnesses": section(focus, witness),
    }


def change_impact(delta: Comparison, limit: int | None, trace: set[str]) -> dict:
    left, right = delta.before, delta.after
    align = delta.can_align_roots
    return {
        "root_changed": left.root != right.root, "roots_aligned": align, "limit": limit,
        "before": _side(left, right, True, limit, trace, align),
        "after": _side(right, left, False, limit, trace, align),
    }


REASONS = {
    "checksum": "recorded checksum changed",
    "dependencies": "direct dependencies changed",
    "removed": "removed from file",
    "added": "added to file",
    "left_capture": "not recorded in the later selection",
    "entered_capture": "not recorded in the earlier selection",
    "left_scope": "left selected scope",
    "entered_scope": "entered selected scope",
}


def root_note(data: dict) -> str:
    if data["roots_aligned"]:
        return "Root IDs differ. Impact compares their dependency lists as selected roots."
    return "A selected root also occurs in the opposite scope. Impact compares exact IDs."


def reasons(row: dict) -> str:
    return ", ".join(REASONS[key] for key in row["reasons"])
