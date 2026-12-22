"""Compare directed links inside cyclic components, including splits and merges."""

from __future__ import annotations

from copy import copy
from typing import TYPE_CHECKING, Iterator

from .graph import Edge, records, strong_components
from .model import InputError, Package, ordered
from .stats import cycle_group, cycle_witness, is_cyclic

if TYPE_CHECKING:
    from .comparison import Comparison, Snapshot


STATES = ("formed", "dissolved", "split", "merged", "regrouped", "expanded",
          "contracted", "exchanged", "rewired", "unchanged")


class CycleIndex:
    """Index only in-scope cycles, keeping any alignment out of the output."""

    def __init__(self, snapshot: Snapshot, *, anchor: Package | None = None):
        self.snapshot = snapshot
        self.anchor = anchor
        graph = snapshot.graph
        self.groups = [
            group for group in strong_components(graph, snapshot.packages)
            if is_cyclic(graph, group)
        ]
        self.groups.sort(key=lambda group: min(p.order() for p in group))
        self.members: list[set[Package]] = []
        self.links: list[set[Edge]] = []
        self.by_key: dict[Package, int] = {}
        self.edges: set[Edge] = set()
        for index, group in enumerate(self.groups):
            members = {self.key(p) for p in group}
            self.members.append(members)
            self.by_key.update(dict.fromkeys(members, index))
            links = {(self.key(p), self.key(q))
                     for p in group for q in graph.dependencies[p] if q in group}
            self.links.append(links)
            self.edges.update(links)
        self.incoming = {
            p: sum(q in snapshot.packages for q in graph.parents[p])
            for group in self.groups for p in group
        }

    def aligned_to(self, anchor: Package) -> CycleIndex:
        """Reuse exact memberships for a renamed root absent on the other side."""
        root = self.snapshot.root
        view = copy(self)
        view.anchor = anchor
        # Even an acyclic root needs the mapping for has() when links become
        # acyclic. A root that participates can affect only its own SCC.
        if root in self.by_key:
            view.by_key = self.by_key.copy()
            i = view.by_key[anchor] = view.by_key.pop(root)
            view.members = self.members.copy()
            view.members[i] = (self.members[i] - {root}) | {anchor}
            view.links = self.links.copy()
            view.links[i] = {(view.key(p), view.key(q)) for p, q in self.links[i]}
            view.edges = (self.edges - self.links[i]) | view.links[i]
        return view

    def key(self, p: Package) -> Package:
        return self.anchor if self.anchor and p == self.snapshot.root else p

    def actual(self, key: Package) -> Package:
        if self.anchor and key == self.anchor:
            return self.snapshot.root
        return key

    def has(self, edge: Edge) -> bool:
        p, q = edge
        return (self.actual(p), self.actual(q)) in self.snapshot.edges

    def summary(self) -> dict:
        return {"groups": len(self.groups), "packages": len(self.by_key), "edges": len(self.edges)}

    def describe(self, indexes: set[int]) -> list[dict]:
        return [cycle_group(self.snapshot.graph, self.groups[i], self.incoming) for i in sorted(indexes)]

    def links_changed(self, edges: set[Edge], other: CycleIndex) -> list[dict]:
        pairs = sorted(edges, key=lambda e: (self.actual(e[0]).order(), self.actual(e[1]).order()))
        return [
            {"from": self.actual(p).record(), "to": self.actual(q).record(),
             "existing": other.has((p, q)), "parent_in_both": other.actual(p) in other.snapshot.packages}
            for p, q in pairs
        ]

    def focus(self, names: set[str], limit: int | None) -> dict:
        matches = ordered(p for p in self.snapshot.packages if p.name in names)
        rows = []
        for p in matches[:limit]:
            i = self.by_key.get(self.key(p))
            group = set() if i is None else self.groups[i]
            path = cycle_witness(self.snapshot.graph, group, p) if group else None
            rows.append({"package": p.record(), "group_size": len(group), "witness": path})
        return {"total": len(matches), "rows": rows, "omitted": len(matches) - len(rows)}


def _connected(left: CycleIndex, right: CycleIndex, *, sort: bool) -> Iterator[tuple[set[int], set[int]]]:
    """One pair of sets per connected component of the overlap graph.

    Each package belongs to at most one group per side. Visit its two memberships
    once, instead of comparing every old group with every new group.
    """
    seen = set()
    members = left.by_key.keys() | right.by_key.keys()
    for start in ordered(members) if sort else members:
        if start in seen:
            continue
        indexes = set(), set()
        pending = [start]
        while pending:
            p = pending.pop()
            if p in seen:
                continue
            seen.add(p)
            for side, selected in zip((left, right), indexes):
                i = side.by_key.get(p)
                if i is not None and i not in selected:
                    selected.add(i)
                    pending.extend(side.members[i])
        yield indexes


def _state(a: set[int], b: set[int], left: CycleIndex, right: CycleIndex) -> str:
    if not a or not b:
        return "formed" if b else "dissolved"
    if len(a) > 1:
        return "regrouped" if len(b) > 1 else "merged"
    if len(b) > 1:
        return "split"
    i, j = next(iter(a)), next(iter(b))
    old, new = left.members[i], right.members[j]
    if old == new:
        return "unchanged" if left.links[i] == right.links[j] else "rewired"
    if old < new:
        return "expanded"
    return "contracted" if new < old else "exchanged"


def _row(left: CycleIndex, right: CycleIndex, a: set[int], b: set[int], state: str) -> dict:
    old = {p for i in a for p in left.members[i]}
    new = {p for j in b for p in right.members[j]}
    lost = {e for i in a for e in left.links[i] if e not in right.edges}
    gained = {e for j in b for e in right.links[j] if e not in left.edges}
    return {
        "state": state, "before": left.describe(a), "after": right.describe(b),
        "packages_lost": records(left.actual(p) for p in old - new),
        "packages_gained": records(right.actual(p) for p in new - old),
        "edges_lost": left.links_changed(lost, right),
        "edges_gained": right.links_changed(gained, left),
    }


def cycle_changes(left: CycleIndex, right: CycleIndex, limit: int | None,
                  trace: set[str]) -> dict:
    """Aggregate every change before filtering rows or expanding witnesses."""
    old = left.by_key.keys()
    new = right.by_key.keys()
    lost = left.edges - right.edges
    gained = right.edges - left.edges
    stayed = sum(right.has(e) for e in lost)
    present = sum(left.has(e) for e in gained)
    states = dict.fromkeys(STATES, 0)
    rows = []
    matching = 0
    for a, b in _connected(left, right, sort=limit != 0):
        state = _state(a, b, left, right)
        states[state] += 1
        if state == "unchanged":
            continue
        if trace and not any(p.name in trace for side, group in ((left, a), (right, b))
                             for i in group for p in side.groups[i]):
            continue
        matching += 1
        if limit is None or len(rows) < limit:
            rows.append(_row(left, right, a, b, state))
    return {
        "changed": bool(lost or gained), "before": left.summary(), "after": right.summary(),
        "states": states,
        "packages": {"gained": len(new - old), "lost": len(old - new), "retained": len(old & new)},
        "edges": {"gained": len(gained), "lost": len(lost), "retained": len(left.edges) - len(lost),
                  "added": len(gained) - present, "removed": len(lost) - stayed,
                  "became_cyclic": present, "ceased_cyclic": stayed},
        "changes": {"total": sum(states.values()) - states["unchanged"], "matching": matching,
                    "rows": rows, "omitted": matching - len(rows)},
    }


def cycle_report(delta: Comparison, limit: int | None, trace: set[str]) -> dict:
    if limit is not None and limit < 1:
        raise InputError("the cycle comparison limit must be positive")
    aligned = delta.can_align_roots
    left = CycleIndex(delta.before)
    right = CycleIndex(delta.after, anchor=delta.before.root if aligned else None)
    report = cycle_changes(left, right, limit, trace)
    report.update(limit=limit, rooted=delta.before.root is not None,
                  roots_aligned=aligned, root_changed=delta.before.root != delta.after.root,
                  names=sorted(trace))
    if trace:
        report["focus"] = {"before": left.focus(trace, limit), "after": right.focus(trace, limit)}
    return report
