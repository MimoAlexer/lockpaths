"""Compute one set of identity, edge and role changes for every comparison view."""

from __future__ import annotations

from heapq import nsmallest
from typing import Iterable, Iterator

from .branch_diff import BranchIndex, branch_report
from .coexistence import coexistence_report
from .change_impact import change_impact
from .cycle_diff import cycle_report
from .dominator_diff import RemovalIndex, dominator_report
from .graph import Edge, scope_of, version_sets
from .model import Lockfile, Package, version_key
from .review import review_report
from .route_diff import route_report
from .trace import TraceIndex, traces


class Snapshot:
    """A whole graph or a forward-closed selection within it."""

    def __init__(self, graph: Lockfile, root: Package | None):
        self.graph = graph
        self.root = root
        self.packages = scope_of(graph, root)
        self.edges = {(p, q) for p in self.packages for q in graph.dependencies[p]}
        self.direct = set(graph.dependencies[root]) if root else set()
        self.versions = version_sets(self.packages)

    def role(self, p: Package) -> str | None:
        if self.root is None or p not in self.packages:
            return None
        if p == self.root:
            return "root"
        return "direct" if p in self.direct else "transitive"

    def summary(self) -> dict:
        return {"root": self.root.record() if self.root else None,
                "packages": len(self.packages), "edges": len(self.edges)}


class Comparison:
    """Keep typed package identities until after all matching and filtering."""

    def __init__(self, old: Lockfile, new: Lockfile,
                 old_root: Package | None, new_root: Package | None):
        before = self.before = Snapshot(old, old_root)
        after = self.after = Snapshot(new, new_root)
        self.changed_versions = {
            name for name in before.versions.keys() & after.versions.keys()
            if before.versions[name] != after.versions[name]
        }
        common = before.packages & after.packages
        self.checksums = {p for p in common if old.checksums[p] != new.checksums[p]}
        self.roles: set[Package] = set()
        if old_root and new_root:
            self.roles = (before.direct ^ after.direct) & (common - {old_root, new_root})
        self.added = after.packages - before.packages
        self.removed = before.packages - after.packages
        self.added_edges = after.edges - before.edges
        self.removed_edges = before.edges - after.edges

    @property
    def can_align_roots(self) -> bool:
        # A surviving root ID already has an exact counterpart in the other
        # scope. A positional alias would collapse two different IDs there.
        a, b = self.before, self.after
        return (a.root is not None and b.root is not None and
                a.root not in b.packages and b.root not in a.packages)

    def summary(self) -> dict:
        counts = {
            "added": len(self.added), "removed": len(self.removed),
            "edges_added": len(self.added_edges), "edges_removed": len(self.removed_edges),
            "version_changes": len(self.changed_versions), "role_changes": len(self.roles),
            "checksum_changes": len(self.checksums),
        }
        return {
            "changed": self.before.root != self.after.root or any(counts.values()),
            "before": self.before.summary(), "after": self.after.summary(), "counts": counts,
        }


def diff(
    old: Lockfile, new: Lockfile, old_root: Package | None, new_root: Package | None, *,
    summary: bool = False, trace: Iterable[str] = (), review: bool = False,
    by_branch: bool = False, coexistence: bool = False, impact: bool = False, routes: bool = False,
    dominators: bool = False, bridges: bool = False,
    cycles: bool = False, order: bool = False, limit: int | None = 20,
) -> dict:
    delta = Comparison(old, new, old_root, new_root)
    return comparison_report(delta, summary=summary, trace=trace, review=review, by_branch=by_branch,
                             coexistence=coexistence, impact=impact, routes=routes,
                             dominators=dominators, bridges=bridges, cycles=cycles, order=order,
                             limit=limit)


def comparison_report(
    delta: Comparison, *, summary: bool = False, trace: Iterable[str] = (),
    review: bool = False, by_branch: bool = False, impact: bool = False,
    routes: bool = False, dominators: bool = False, bridges: bool = False, coexistence: bool = False,
    cycles: bool = False, order: bool = False, limit: int | None = 20,
) -> dict:
    """Render one or more compatible views of an already resolved comparison."""
    before, after = delta.before, delta.after
    old, new = before.graph, after.graph
    old_root, new_root = before.root, after.root
    result = delta.summary()
    names = list(trace)
    if names:
        result["traces"] = traces(names, TraceIndex(old, old_root, before.packages),
                                  TraceIndex(new, new_root, after.packages))
    if review:
        result["review"] = review_report(delta, limit)
    branches = BranchIndex(delta) if by_branch and coexistence else None
    if by_branch:
        result["by_branch"] = branch_report(delta, limit, set(names), index=branches)
    if coexistence:
        result["coexistence"] = coexistence_report(delta, limit, set(names), index=branches)
    if impact:
        result["impact"] = change_impact(delta, limit, set(names))
    if routes:
        result["routes"] = route_report(delta, limit, set(names))
    index = RemovalIndex(delta) if dominators and bridges else None
    if dominators:
        result["dominators"] = dominator_report(delta, limit, set(names), index=index)
    if bridges:
        result["bridges"] = dominator_report(delta, limit, set(names), links=True, index=index)
    if cycles:
        result["cycles"] = cycle_report(delta, limit, set(names))
    if order:
        from .order_diff import order_report

        result["order"] = order_report(delta, limit, set(names))
    if any((summary, review, by_branch, coexistence, impact, routes, dominators, bridges, cycles, order)):
        return result
    return full_report(delta, result.get("traces"))


Change = Package | Edge | str


def _matches(item: Change, names: set[str]) -> bool:
    if isinstance(item, Package):
        return item.name in names
    if isinstance(item, str):
        return item in names
    return item[0].name in names or item[1].name in names


def _order(item: Change) -> tuple:
    if isinstance(item, Package):
        return item.order()
    if isinstance(item, str):
        return (item,)
    return item[0].order(), item[1].order()


def _record(delta: Comparison, kind: str, item: Change) -> dict:
    a, b = delta.before, delta.after
    if isinstance(item, str):
        return {"name": item, "before": sorted(a.versions[item], key=version_key),
                "after": sorted(b.versions[item], key=version_key)}
    if isinstance(item, tuple):
        return {"from": item[0].record(), "to": item[1].record()}
    if kind == "checksum_changes":
        return {"package": item.record(), "before": a.graph.checksums[item],
                "after": b.graph.checksums[item]}
    if kind == "role_changes":
        return {"package": item.record(), "before": a.role(item), "after": b.role(item)}
    return item.record()


def change_sections(delta: Comparison, names: set[str], remaining: int | None
                    ) -> Iterator[tuple[str, int, list[dict]]]:
    """Match raw IDs first. Expand only rows that fit the global history budget."""
    for kind, items in (
        ("added", delta.added), ("removed", delta.removed),
        ("edges_added", delta.added_edges), ("edges_removed", delta.removed_edges),
        ("version_changes", delta.changed_versions), ("checksum_changes", delta.checksums),
        ("role_changes", delta.roles),
    ):
        if names:
            items = [item for item in items if _matches(item, names)]
        if remaining is None:
            selected = sorted(items, key=_order)
        else:
            selected = nsmallest(remaining, items, key=_order)
            remaining -= len(selected)
        yield kind, len(items), [_record(delta, kind, item) for item in selected]


def full_report(delta: Comparison, trace_rows: list[dict] | None = None) -> dict:
    """The complete ordinary diff, reusing any traces prepared for the review."""
    result = delta.summary()
    if trace_rows:
        result["traces"] = trace_rows
    for kind, _, rows in change_sections(delta, set(), None):
        result[kind] = rows
    return result
