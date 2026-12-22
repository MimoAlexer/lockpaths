"""Compare matched applications across two builds using one bit per root pair."""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Iterable

from .graph import bit_indices, branch_masks, distances, path_records
from .model import InputError, Lockfile, Package, ordered, valid_name

Pair = tuple[Package | None, Package | None]
STATES = ("added", "removed", "moved", "coverage_changed", "role_changed",
          "checksum_only", "unchanged")
METRICS = ("added", "removed", "role_changes", "edges_added", "edges_removed",
           "checksum_changes")


def _resolve(graph: Lockfile, selector: str | None, side: str) -> Package | None:
    if selector is None:
        return None
    try:
        return graph.select(selector)
    except InputError as exc:
        raise InputError(f"{side}: {exc}") from exc


def resolve_pairs(old: Lockfile, new: Lockfile,
                  selectors: Iterable[tuple[str | None, str | None]]) -> list[Pair]:
    return [(_resolve(old, left, "before"), _resolve(new, right, "after"))
            for left, right in selectors]


class _Membership:
    """The owner's bit is present for edges, but absent for its own dependency row."""

    def __init__(self, graph: Lockfile, roots: tuple[Package | None, ...], side: str):
        self.graph = graph
        self.roots = roots
        self.direct: dict[Package, int] = defaultdict(int)
        seeds = {}
        for index, root in enumerate(roots):
            if root is None:
                continue
            if root in seeds:
                raise InputError(f"{side}: duplicate workspace root {root.selector}")
            if root not in graph.dependencies:
                raise InputError(f"{side}: unknown workspace root {root.selector}")
            bit = seeds[root] = 1 << index
            for child in graph.dependencies[root]:
                if child != root:
                    self.direct[child] |= bit
        self.scope = branch_masks(graph, set(graph.dependencies), roots)
        self.used = {p: mask & ~seeds.get(p, 0) for p, mask in self.scope.items()
                     if mask & ~seeds.get(p, 0)}

    def roles(self, p: Package) -> dict:
        direct = self.direct.get(p, 0)
        return {"direct_in": list(bit_indices(direct)),
                "transitive_in": list(bit_indices(self.used.get(p, 0) ^ direct))}

    def sizes(self) -> list[dict | None]:
        totals = [{"root": p.record(), "direct": 0, "transitive": 0, "edges": 0}
                  if p else None for p in self.roots]
        direct, transitive, edges = Counter(), Counter(), Counter()
        for p, mask in self.scope.items():
            if mask:
                edges[mask] += len(self.graph.dependencies[p])
                first = self.direct.get(p, 0)
                direct[first] += 1
                transitive[self.used.get(p, 0) ^ first] += 1
        for key, counts in (("direct", direct), ("transitive", transitive), ("edges", edges)):
            _distribute(totals, key, counts)
        return totals


def _distribute(totals: list, key: str, groups: Counter) -> None:
    # Shared subgraphs often have thousands of packages with the same mask.
    # Expand each distinct nonempty mask just once for this metric.
    for mask, count in groups.items():
        for i in bit_indices(mask):
            totals[i][key] += count


def _state(a: int, b: int, changed_roles: int, checksum: bool) -> str:
    if not a:
        return "added"
    if not b:
        return "removed"
    if not a & b:
        return "moved"
    if a != b:
        return "coverage_changed"
    if changed_roles:
        return "role_changed"
    return "checksum_only" if checksum else "unchanged"


def _section(rows: list[dict], total: int) -> dict:
    return {"total": total, "omitted": total - len(rows), "rows": rows}


def _dependencies(left: _Membership, right: _Membership, metrics: dict,
                  limit: int | None) -> tuple[dict, dict]:
    rows, counts = [], dict.fromkeys(STATES, 0)
    for p in ordered(left.used.keys() | right.used.keys()):
        a, b = left.used.get(p, 0), right.used.get(p, 0)
        roles = (left.direct.get(p, 0) ^ right.direct.get(p, 0)) & a & b
        metrics["added"][b & ~a] += 1
        metrics["removed"][a & ~b] += 1
        metrics["role_changes"][roles] += 1
        checksum = bool(a and b and left.graph.checksums[p] != right.graph.checksums[p])
        state = _state(a, b, roles, checksum)
        counts[state] += 1
        if state != "unchanged" and (limit is None or len(rows) < limit):
            rows.append({"package": p.record(), "state": state, "checksum_changed": checksum,
                         "before": left.roles(p), "after": right.roles(p)})
    total = sum(counts.values()) - counts["unchanged"]
    return counts, _section(rows, total)


def _edges(left: _Membership, right: _Membership, metrics: dict, limit: int | None) -> dict:
    rows, total = [], 0
    for p in ordered(left.scope.keys() | right.scope.keys()):
        a, b = left.scope.get(p, 0), right.scope.get(p, 0)
        if not a and not b:
            continue
        if a & b and left.graph.checksums[p] != right.graph.checksums[p]:
            metrics["checksum_changes"][a & b] += 1
        old = left.graph.dependencies[p] if a else ()
        new = right.graph.dependencies[p] if b else ()
        if a == b and old == new:
            continue
        prior, now = set(old), set(new)
        for q in ordered(prior | now):
            was, present = a if q in prior else 0, b if q in now else 0
            if was == present:
                continue
            total += 1
            metrics["edges_added"][present & ~was] += 1
            metrics["edges_removed"][was & ~present] += 1
            if limit is None or len(rows) < limit:
                rows.append({"from": p.record(), "to": q.record(),
                             "before": list(bit_indices(was)), "after": list(bit_indices(present))})
    return _section(rows, total)


def _traces(names: list[str], left: _Membership, right: _Membership) -> list[dict]:
    result = [{"name": name, "roots": [{} for _ in left.roots]} for name in names]
    for key, side in (("before", left), ("after", right)):
        wanted = [ordered(side.graph.by_name.get(name, [])) for name in names]
        for index, root in enumerate(side.roots):
            parents = {}
            depth = distances(root, side.graph.dependencies, parents=parents) if root else {}
            for group, targets in zip(result, wanted, strict=True):
                group["roots"][index][key] = [
                    {**p.record(), "distance": depth[p], "path": path_records(root, p, parents),
                     "role": ("root", "direct", "transitive")[min(2, depth[p])]}
                    for p in targets if p in depth
                ] if root else None
    return result


def workspace_diff(old: Lockfile, new: Lockfile, pairs: Iterable[Pair], *,
                   limit: int | None = 20, summary: bool = False, trace: Iterable[str] = ()) -> dict:
    selected = list(pairs)
    if len(selected) < 2:
        raise InputError("workspace-diff needs at least two root selections")
    if (None, None) in selected:
        raise InputError("a root selection must have at least one side")
    names = list(dict.fromkeys(trace))
    if not all(valid_name(name) for name in names):
        raise InputError("--trace expects a bare package name")
    left = _Membership(old, tuple(p for p, _ in selected), "before")
    right = _Membership(new, tuple(p for _, p in selected), "after")
    metrics = {k: Counter() for k in METRICS}
    bound = 0 if summary else limit
    counts, packages = _dependencies(left, right, metrics, bound)
    edges = _edges(left, right, metrics, bound)
    totals = [dict.fromkeys(METRICS, 0) for _ in selected]
    for key, groups in metrics.items():
        _distribute(totals, key, groups)
    roots = []
    for (a, b), before, after, count in zip(selected, left.sizes(), right.sizes(), totals, strict=True):
        roots.append({"before": before, "after": after, "counts": count,
                      "changed": a != b or any(count.values())})
    changed = sum(row["changed"] for row in roots)
    result = {
        "changed": bool(changed), "roots": roots,
        "counts": {"roots_changed": changed, "before": len(left.used), "after": len(right.used),
                   "dependencies_changed": packages["total"], "edges_changed": edges["total"],
                   **counts},
    }
    if not summary:
        result.update(dependencies=packages, edges=edges, limit=limit)
    if names:
        result["traces"] = _traces(names, left, right)
    return result
