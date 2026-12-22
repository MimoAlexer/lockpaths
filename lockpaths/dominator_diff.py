"""Compare exact single-package loss sets with a preorder range sweep."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Iterator

from .dominators import DominatorTree, bypass_path
from .model import InputError, Package, ordered

if TYPE_CHECKING:
    from .comparison import Comparison, Snapshot

STATES = ("expanded", "reduced", "mixed", "added", "removed", "unchanged")
BRIDGE_STATES = ("became_bridge", "bypassed", *STATES)
EXPLANATIONS = {
    "escaped": "in both builds, affected only before",
    "newly_dependent": "in both builds, affected only after",
    "left_scope": "left the dependency set",
    "entered_scope": "entered the dependency set",
}


class _Fenwick:
    """Count inserted point positions in a half-open interval."""

    def __init__(self, n: int):
        self.values = [0] * (n + 1)

    def insert(self, position: int) -> None:
        i = position + 1
        while i < len(self.values):
            self.values[i] += 1
            i += i & -i

    def prefix(self, stop: int) -> int:
        count = 0
        while stop:
            count += self.values[stop]
            stop -= stop & -stop
        return count


def _interval(tree: DominatorTree, p: Package, include_self: bool = False) -> tuple[int, int]:
    """A bridge also disconnects its destination. Never include the root."""
    if p not in tree.parent:
        return 0, 0
    start = tree.start[p]
    return start + (0 if include_self else 1), start + tree.size[p]


def _intersections(left: DominatorTree, right: DominatorTree) -> dict[Package, int]:
    # Each shared dependency gives one point (left preorder, right preorder).
    # For every shared omission, count points in its two descendant intervals.
    events: dict[int, list[tuple[Package, int, int, int]]] = {}
    shared = left.parent.keys() & right.parent.keys()
    overlap = dict.fromkeys(shared, 0)
    for p in shared:
        if left.size[p] == 1 or right.size[p] == 1:
            continue
        start, end = _interval(left, p)
        low, high = _interval(right, p)
        events.setdefault(start, []).append((p, low, high, -1))
        events.setdefault(end, []).append((p, low, high, 1))
    if not events:
        return overlap
    active = _Fenwick(len(right.order))
    for i in range(len(left.order) + 1):
        # Query before inserting i, including one final event past the end.
        for p, low, high, sign in events.get(i, ()):
            overlap[p] += sign * (active.prefix(high) - active.prefix(low))
        if i < len(left.order) and left.order[i] in shared:
            active.insert(right.start[left.order[i]])
    return overlap


class _Side:
    """Per-snapshot scope counts and a lazy index for bounded witnesses."""

    def __init__(self, tree: DominatorTree, opposite: DominatorTree, links: bool):
        self.links = links
        self.tree = tree
        self.opposite = opposite
        self.absent = [0]
        for p in tree.order:
            self.absent.append(self.absent[-1] + (p not in opposite.parent))
        self.example_index = None

    def scope_only(self, p: Package) -> int:
        a, b = _interval(self.tree, p, self.links)
        return self.absent[b] - self.absent[a]

    def examples(self, p: Package, before: bool, other_losses: bool) -> Iterator[dict]:
        if self.example_index is None:
            self.example_index = _OutsideIndex(self.tree, self.opposite)
        start, end = _interval(self.tree, p, self.links)
        low, high = _interval(self.opposite, p, self.links) if other_losses else (0, 0)
        for i in self.example_index.outside(start, end, low, high):
            other = self.tree.order[i]
            if other not in self.opposite.parent:
                state = "left_scope" if before else "entered_scope"
            else:
                state = "escaped" if before else "newly_dependent"
            yield {"affected": other.record(), "state": state}


class _OutsideIndex:
    """Locate actual changed IDs without scanning large identical subtrees."""

    def __init__(self, tree: DominatorTree, opposite: DominatorTree):
        self.size = 1 << (len(tree.order) - 1).bit_length()
        values = [opposite.start[p] if p in opposite.parent else -1 for p in tree.order]
        self.low = [0] * self.size + values + [-1] * (self.size - len(values))
        self.high = self.low.copy()
        for i in range(self.size - 1, 0, -1):
            self.low[i] = min(self.low[2 * i], self.low[2 * i + 1])
            self.high[i] = max(self.high[2 * i], self.high[2 * i + 1])

    def outside(self, start: int, end: int, low: int, high: int) -> Iterator[int]:
        pending = [(1, 0, self.size)]
        while pending:
            i, a, b = pending.pop()
            if end <= a or b <= start:
                continue
            if low <= self.low[i] and self.high[i] < high:
                continue
            if i >= self.size:
                yield a
                continue
            mid = (a + b) // 2
            pending.append((2 * i + 1, mid, b))
            pending.append((2 * i, a, mid))


def _state(before: int | None, after: int | None, old_only: int, new_only: int,
           links: bool) -> str:
    if before is None:
        return "added"
    if after is None:
        return "removed"
    if links and before == 0:
        return "became_bridge"
    if links and after == 0:
        return "bypassed"
    if old_only and new_only:
        return "mixed"
    if old_only:
        return "reduced"
    return "expanded" if new_only else "unchanged"


@dataclass(frozen=True)
class _Removal:
    identity: dict
    before: int | None
    after: int | None
    subtree: Package
    traced: bool
    source: Package | None = None


def _packages(a: DominatorTree, b: DominatorTree, trace: set[str]) -> Iterator[_Removal]:
    for p in ordered(a.parent.keys() | b.parent.keys()):
        before = a.size[p] - 1 if p in a.parent else None
        after = b.size[p] - 1 if p in b.parent else None
        yield _Removal({"package": p.record()}, before, after, p, p.name in trace)


# Bridges never end at the root. Normalize only an outgoing root position.
_Link = tuple[Package | None, Package]


class _Bridges:
    def __init__(self, side: Snapshot, tree: DominatorTree):
        self.root = tree.root
        self.edges = side.edges
        self.losses = {
            (None if p == self.root else p, q): count
            for (p, q), count in tree.bridges(side.graph.parents).items()
        }

    def lookup(self, key: _Link) -> tuple[dict | None, int | None]:
        p, q = key
        # A selected root on one side can be an ordinary dependency on
        # the other. Never let its raw ID match both roles on this side.
        if self.root == p or self.root == q:
            return None, None
        source = p if p is not None else self.root
        if (source, q) not in self.edges:
            return None, None
        return {"from": source.record(), "to": q.record()}, self.losses.get(key, 0)


def _links(a: _Bridges, b: _Bridges, trace: set[str]) -> Iterator[_Removal]:
    keys = a.losses.keys() | b.losses.keys()
    for key in sorted(keys, key=lambda k: (k[0].order() if k[0] else (), k[1].order())):
        old, before = a.lookup(key)
        new, after = b.lookup(key)
        matched = any(link and (link["from"]["name"] in trace or link["to"]["name"] in trace)
                      for link in (old, new))
        yield _Removal({"before_link": old, "after_link": new}, before, after, key[1], matched, key[0])


class RemovalIndex:
    """Share both trees and their interval sweep when building several views."""

    def __init__(self, delta: Comparison):
        old, new = delta.before, delta.after
        if old.root is None or new.root is None:
            raise InputError("removal comparisons require --root")
        self.a = DominatorTree(old.root, old.graph.dependencies, old.graph.parents)
        self.b = DominatorTree(new.root, new.graph.dependencies, new.graph.parents)
        self.intersections = _intersections(self.a, self.b)


def dominator_report(
    delta: Comparison, limit: int | None, trace: set[str], *, links: bool = False,
    index: RemovalIndex | None = None,
) -> dict:
    old, new = delta.before, delta.after
    if old.root is None or new.root is None:
        view = "bridges" if links else "dominators"
        raise InputError(f"--{view} requires --root")
    index = index or RemovalIndex(delta)
    a, b = index.a, index.b
    left, right = _Side(a, b, links), _Side(b, a, links)
    intersections = index.intersections
    if links:
        old_bridges, new_bridges = _Bridges(old, a), _Bridges(new, b)
        removals = _links(old_bridges, new_bridges, trace)
        sizes = len(old_bridges.losses), len(new_bridges.losses)
    else:
        removals = _packages(a, b, trace)
        sizes = len(a.parent), len(b.parent)
    counts = dict.fromkeys(BRIDGE_STATES if links else STATES, 0)
    total = example_total = bypass_total = 0
    rows, examples, bypasses = [], [], []
    for item in removals:
        p, before, after = item.subtree, item.before, item.after
        # A package omission loses strict descendants. A bridge omission
        # also loses its destination, but only on sides where it is a bridge.
        both = intersections.get(p, 0) + int(links) if before and after else 0
        old_only, new_only = (before or 0) - both, (after or 0) - both
        state = _state(before, after, old_only, new_only, links)
        counts[state] += 1
        if state == "unchanged":
            continue
        total += 1
        if limit is None or len(rows) < limit:
            left_scope = left.scope_only(p) if before else 0
            entered_scope = right.scope_only(p) if after else 0
            rows.append({
                **item.identity, "state": state, "before": before, "after": after,
                "lost_in_both": both, "before_only": old_only, "after_only": new_only,
                "left_scope": left_scope, "entered_scope": entered_scope,
                "escaped": old_only - left_scope, "newly_dependent": new_only - entered_scope,
            })
        if item.traced:
            if links and state in ("became_bridge", "bypassed"):
                bypass_total += 1
                if limit is None or len(bypasses) < limit:
                    side = old if state == "became_bridge" else new
                    edge = (item.source or side.root, p)
                    route = bypass_path(side.graph, side.root, edge)
                    bypasses.append({**item.identity,
                                     "side": "before" if side is old else "after",
                                     "distance": len(route) - 1, "path": route})
            example_total += old_only + new_only
            for side, is_before, count, other in (
                (left, True, old_only, after), (right, False, new_only, before),
            ):
                if not count or (limit is not None and len(examples) >= limit):
                    continue
                for example in side.examples(p, is_before, bool(other)):
                    examples.append({**item.identity, **example})
                    if limit is not None and len(examples) >= limit:
                        break
    report = {
        "before": sizes[0], "after": sizes[1], "limit": limit, "counts": counts,
        "changes": {"total": total, "rows": rows, "omitted": total - len(rows)},
        "examples": {"total": example_total, "rows": examples,
                     "omitted": example_total - len(examples)},
    }
    if links:
        report["bypasses"] = {"total": bypass_total, "rows": bypasses,
                              "omitted": bypass_total - len(bypasses)}
    return report
