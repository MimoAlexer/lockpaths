"""Exact differences of shortest routes from many consumers to one target."""

from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass
from itertools import islice
from typing import Iterator

from .comparison import Comparison, Snapshot
from .consumer_routes import origins
from .graph import decimal_count, distances, shortest_suffixes
from .model import InputError, Package, ordered
from .path_diff import KINDS, matched_paths, paired_targets
from .route_diff import STATES, classify_routes


class _Side:
    """All shortest suffix counts from one reverse BFS."""

    def __init__(self, snapshot: Snapshot, target: Package, mode: str):
        self.snapshot = snapshot
        self.root = snapshot.root
        self.target = target
        self.forward = snapshot.graph.dependencies
        self.remaining = distances(target, snapshot.graph.parents, snapshot.packages)
        self.counts = shortest_suffixes(self.forward, self.remaining)
        starts = self.remaining.keys() - {target}
        self.eligible = origins(snapshot.graph, snapshot.packages, mode, starts)

    def describe(self, node: Package | None) -> dict | None:
        if node is None:
            return None
        return {"package": node.record(), "distance": self.remaining[node],
                "count": decimal_count(self.counts[node])}

    def summary(self, count: int) -> dict:
        return {
            "root": self.root.record() if self.root else None,
            "target_in_scope": self.target in self.snapshot.packages,
            "consumer_count": len(self.eligible), "count": decimal_count(count),
        }


def _overlap(left: _Side, right: _Side, p: Package | None, q: Package | None,
             shared: dict[Package, int]) -> int:
    """Compare exact shared suffixes, allowing aligned starts and terminal IDs."""
    if p is None or q is None or left.remaining[p] != right.remaining[q]:
        return 0
    closer = left.remaining[p] - 1
    return sum(shared[child] for child in left.forward[p]
               if child in shared and left.remaining[child] == closer
               and (q, right.target if child == left.target else child) in right.snapshot.edges)


def _shared_suffixes(left: _Side, right: _Side) -> dict[Package, int]:
    """Count identical shortest suffixes beginning at each exact package."""
    if left.target not in left.remaining or right.target not in right.remaining:
        return {}
    shared = {left.target: 1}
    # Key the one terminal suffix by the left ID. No nonterminal can
    # share a suffix with the right terminal, whose distance is zero.
    for p in left.remaining:
        if p == left.target or p == right.target or p not in right.remaining:
            continue
        n = _overlap(left, right, p, p, shared)
        if n:
            shared[p] = n
    return shared


@dataclass(frozen=True, slots=True)
class _Match:
    before: Package | None
    after: Package | None
    selected_root: bool
    retained: int


def _pairs(a: _Side, b: _Side, shared: dict[Package, int]) -> Iterator[_Match]:
    # Remove only the starting root of its own side. A renamed application
    # can remain a separate dependency in the opposite build.
    first = a.root if a.root in a.eligible else None
    second = b.root if b.root in b.eligible else None
    if first or second:
        yield _Match(first, second, True, _overlap(a, b, first, second, shared))
    left = a.eligible - {a.root}
    right = b.eligible - {b.root}
    for p in ordered(left | right):
        old = p if p in left else None
        new = p if p in right else None
        yield _Match(old, new, False, shared.get(p, 0) if old and new else 0)


def _page(
    a: _Side, b: _Side, shared: dict[Package, int], blocks: list[_Match], ends: list[int],
    kind: str, offset: int, limit: int,
) -> list[list[dict]]:
    """Find the containing consumer block, then skip within its shortest routes."""
    side, peer = (b, a) if kind == "gained" else (a, b)
    if kind == "gained" and a.target != b.target:
        # Only the terminal key changes when iterating from the later side.
        shared = {b.target if p == a.target else p: n for p, n in shared.items()}
    paths = []
    for index in range(bisect_right(ends, offset), len(blocks)):
        pair = blocks[index]
        start, other = pair.before, pair.after
        if kind == "gained":
            start, other = other, start
        within = max(offset - (ends[index - 1] if index else 0), 0)
        routes = matched_paths(
            start, side.target, side.forward, other, peer.snapshot.edges,
            side.remaining, -1, side.counts, shared, retained=kind == "retained",
            offset=within, matching=pair.retained > 0, peer_target=peer.target,
        )
        paths.extend(islice(routes, limit - len(paths)))
        if len(paths) == limit:
            break
    return paths


def consumer_diff(
    delta: Comparison, target: Package, *, mode: str = "all", kind: str = "lost",
    offset: int = 0, limit: int = 10, paths_only: bool = False,
    after_target: Package | None = None,
) -> dict:
    """Attribute changes to individual consumers, independently of root shortest paths."""
    if kind not in KINDS or offset < 0 or not 1 <= limit <= 1000:
        raise InputError("invalid route kind, offset or page size")
    if target not in delta.before.packages and target not in delta.after.packages:
        raise InputError("target must be recorded in at least one selected graph")
    later, alignment = paired_targets(delta, target, after_target, rooted=False)
    a = _Side(delta.before, target, mode)
    b = _Side(delta.after, later, mode)
    common = _shared_suffixes(a, b)
    totals = dict.fromkeys(KINDS, 0)
    states = dict.fromkeys(STATES, 0)
    rows, blocks, ends = [], [], []
    for pair in _pairs(a, b, common):
        p, q, kept = pair.before, pair.after, pair.retained
        lost, gained = a.counts.get(p, 0) - kept, b.counts.get(q, 0) - kept
        counts = {"lost": lost, "retained": kept, "gained": gained}
        state = classify_routes(a.remaining.get(p), b.remaining.get(q), lost, gained)
        states[state] += 1
        if not paths_only:
            rows.append({
                "selected_root": pair.selected_root, "state": state,
                "before": a.describe(p), "after": b.describe(q),
                **{key: decimal_count(value) for key, value in counts.items()},
                "offset": decimal_count(totals[kind]) if counts[kind] else None,
            })
        for key, value in counts.items():
            totals[key] += value
        if counts[kind]:
            blocks.append(pair)
            ends.append(totals[kind])

    paths = _page(a, b, common, blocks, ends, kind, offset, limit)
    end = offset + len(paths)
    total = sum(states.values())
    affected = total - states["unchanged"]
    consumers = {"origins": mode, "total": total, "changed": affected, "states": states}
    if not paths_only:
        consumers["rows"] = rows
    return {
        "target": target.record(), **alignment, "changed": bool(affected), "consumers": consumers,
        "before": a.summary(totals["lost"] + totals["retained"]),
        "after": b.summary(totals["gained"] + totals["retained"]),
        **{key: decimal_count(value) for key, value in totals.items()},
        "kind": kind, "offset": decimal_count(offset), "limit": limit,
        "next_offset": decimal_count(end) if end < totals[kind] else None,
        "paths": paths,
    }
