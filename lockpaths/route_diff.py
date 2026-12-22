"""Compare exact shortest route sets across snapshots without enumerating paths."""

from __future__ import annotations

from collections import deque
from typing import TYPE_CHECKING

from .graph import decimal_count, distances
from .model import InputError, Package, ordered

if TYPE_CHECKING:
    from .comparison import Comparison, Snapshot

STATES = ("shorter", "longer", "rerouted", "expanded", "reduced", "added", "removed", "unchanged")
State = tuple[Package, bool]


class _Prefixes:
    """Group shortest prefixes by endpoint and whether the other side shares them."""

    def __init__(self, side: Snapshot, other: Snapshot, depth: dict[Package, int],
                 opposite: dict[Package, int], witnesses: bool):
        self.root = side.root
        self.depth = depth
        self.counts: dict[State, int] = {(side.root, True): 1}
        self.previous: dict[State, State] = {}
        pending = deque(self.counts)
        while pending:
            state = pending.popleft()
            p, shared = state
            # Only the initial positions correspond. An old root used as a
            # dependency in the new graph retains its exact ID there.
            peer = other.root if p == side.root else p
            for q in side.graph.dependencies[p]:
                if depth[q] != depth[p] + 1:
                    continue
                common = (shared and opposite.get(q) == depth[q] and (peer, q) in other.edges)
                child = (q, common)
                if child not in self.counts:
                    pending.append(child)
                    self.counts[child] = 0
                    if witnesses:
                        self.previous[child] = state
                self.counts[child] += self.counts[state]
        # If this root is a positive-depth dependency on the other side it
        # must have zero dependency paths here, rather than one empty path.
        del self.counts[side.root, True]

    def distance(self, p: Package) -> int | None:
        return self.depth.get(p) if p != self.root else None

    def describe(self, p: Package) -> dict:
        total = self.counts.get((p, False), 0) + self.counts.get((p, True), 0)
        return {"distance": self.distance(p), "count": decimal_count(total)}

    def exclusive_path(self, p: Package) -> list[dict] | None:
        state = (p, False)
        if state not in self.counts:
            return None
        path = [p.record()]
        while state[0] != self.root:
            state = self.previous[state]
            path.append(state[0].record())
        return list(reversed(path))


def classify_routes(before: int | None, after: int | None, lost: int, gained: int) -> str:
    if before is None:
        return "added"
    if after is None:
        return "removed"
    if before != after:
        return "shorter" if after < before else "longer"
    if lost and gained:
        return "rerouted"
    if lost:
        return "reduced"
    return "expanded" if gained else "unchanged"


def route_report(delta: Comparison, limit: int | None, trace: set[str]) -> dict:
    old, new = delta.before, delta.after
    if old.root is None or new.root is None:
        raise InputError("--routes requires --root")
    a = distances(old.root, old.graph.dependencies)
    b = distances(new.root, new.graph.dependencies)
    left = _Prefixes(old, new, a, b, bool(trace))
    right = _Prefixes(new, old, b, a, bool(trace))
    counts = dict.fromkeys(STATES, 0)
    rows, paths = [], []
    total = traced = 0
    for p in ordered((a.keys() - {old.root}) | (b.keys() - {new.root})):
        lost = left.counts.get((p, False), 0)
        gained = right.counts.get((p, False), 0)
        state = classify_routes(left.distance(p), right.distance(p), lost, gained)
        counts[state] += 1
        if state == "unchanged":
            continue
        total += 1
        if limit is None or len(rows) < limit:
            rows.append({
                "package": p.record(), "state": state,
                "before": left.describe(p), "after": right.describe(p),
                "retained": decimal_count(left.counts.get((p, True), 0)),
                "lost": decimal_count(lost), "gained": decimal_count(gained),
            })
        if p.name in trace:
            traced += 1
            if limit is None or len(paths) < limit:
                paths.append({"package": p.record(), "lost": left.exclusive_path(p),
                              "gained": right.exclusive_path(p)})
    return {
        "before": len(a) - 1, "after": len(b) - 1, "limit": limit, "counts": counts,
        "changes": {"total": total, "rows": rows, "omitted": total - len(rows)},
        "witnesses": {"total": traced, "rows": paths, "omitted": traced - len(paths)},
    }
