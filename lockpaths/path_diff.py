"""Page through the difference or intersection of two shortest-route sets."""

from __future__ import annotations

from itertools import islice
from typing import Iterator

from .comparison import Comparison, Snapshot
from .graph import Adjacency, Edge, decimal_count, distances
from .model import InputError, Package
from .route_diff import classify_routes


KINDS = ("lost", "retained", "gained")


def paired_targets(
    delta: Comparison, target: Package, after_target: Package | None, *, rooted: bool
) -> tuple[Package, dict]:
    """Require explicit endpoints on their respective sides when pairing."""
    if after_target is None:
        return target, {}
    for side, point, label in ((delta.before, target, "before"),
                               (delta.after, after_target, "after")):
        if point not in side.packages or (rooted and point == side.root):
            raise InputError(f"{label} target must be inside its selected dependency scope")
    return after_target, {
        "after_target": after_target.record(), "target_changed": target != after_target,
    }


def matched_paths(
    root: Package, target: Package, forward: Adjacency, peer_root: Package | None,
    peer_edges: set[Edge], depth: dict[Package, int], slope: int,
    total: dict[Package, int], shared: dict[Package, int],
    *, retained: bool, offset: int, matching: bool, peer_target: Package,
) -> Iterator[list[dict]]:
    """Skip complete path subtrees on a shortest-route DAG.

    Root distance increases toward a target in an ordinary path comparison.
    Reverse distance decreases toward it for a multi-consumer comparison.
    Once prefixes differ, shared suffixes cannot make the full paths equal.
    """
    path = [root]
    stack = [(iter(forward[root]), matching)]
    while stack:
        edges, matching = stack[-1]
        p = path[-1]
        q = next(edges, None)
        if q is None:
            path.pop()
            stack.pop()
            continue
        if q not in total or depth[q] != depth[p] + slope:
            continue
        peer_id = peer_root if p == root else p
        # Map endpoints by position. An endpoint's ID occurring in
        # the middle of the other build remains an ordinary exact ID.
        peer_child = peer_target if q == target else q
        common = matching and q in shared and (peer_id, peer_child) in peer_edges
        overlap = shared[q] if common else 0
        size = overlap if retained else total[q] - overlap
        if offset >= size:
            offset -= size
            continue
        if q == target:
            yield [v.record() for v in (*path, q)]
        else:
            path.append(q)
            stack.append((iter(forward[q]), common))


class _Suffixes:
    """Shortest suffix counts, conditional on whether the prefix still matches.

    Breadth-first depths make each side's shortest edges acyclic. A shared
    prefix can extend only across a matching edge at the same depth on the
    other side. Once a prefix diverges, even a later rejoin cannot restore it.
    """

    def __init__(self, side: Snapshot, peer: Snapshot, target: Package, peer_target: Package,
                 depth: dict[Package, int], opposite: dict[Package, int]):
        self.root, self.target = side.root, target
        self.peer_target = peer_target
        self.peer_root, self.peer_edges = peer.root, peer.edges
        self.forward = side.graph.dependencies
        self.depth = depth
        self.distance = depth.get(target) or None
        self.total: dict[Package, int] = {}
        self.shared: dict[Package, int] = {}
        if self.distance is None:
            return

        self.total[target] = 1
        if opposite.get(peer_target) == self.distance:
            self.shared[target] = 1
        # BFS insertion order guarantees that deeper nodes are visited first.
        for p in reversed(depth):
            if depth[p] >= self.distance:
                continue
            peer_id = self.peer_root if p == self.root else p
            in_step = opposite.get(peer_id) == depth[p]
            total = shared = 0
            for q in self.forward[p]:
                if depth[q] == depth[p] + 1 and q in self.total:
                    total += self.total[q]
                    peer_child = peer_target if q == target else q
                    if in_step and (peer_id, peer_child) in self.peer_edges:
                        shared += self.shared.get(q, 0)
            if total:
                self.total[p] = total
                if shared:
                    self.shared[p] = shared

    @property
    def count(self) -> int:
        return self.total.get(self.root, 0)

    def describe(self) -> dict:
        return {"root": self.root.record(), "distance": self.distance,
                "count": decimal_count(self.count)}

    def paths(self, *, retained: bool, offset: int) -> Iterator[list[dict]]:
        """Skip whole child subtrees without scanning the paths they contain."""
        if not self.count:
            return
        yield from matched_paths(
            self.root, self.target, self.forward, self.peer_root, self.peer_edges,
            self.depth, 1, self.total, self.shared, retained=retained, offset=offset,
            matching=self.root in self.shared, peer_target=self.peer_target,
        )


def path_diff(delta: Comparison, target: Package, *, kind: str = "lost",
              offset: int = 0, limit: int = 10, after_target: Package | None = None) -> dict:
    """Return one ordered page and exact counts for this dependency only."""
    old, new = delta.before, delta.after
    if not old.root or not new.root:
        raise InputError("path-diff requires --root or a review ZIP with saved roots")
    if kind not in KINDS or offset < 0 or not 1 <= limit <= 1000:
        raise InputError("invalid route kind, offset or page size")
    later, alignment = paired_targets(delta, target, after_target, rooted=True)
    a = distances(old.root, old.graph.dependencies)
    b = distances(new.root, new.graph.dependencies)
    left = _Suffixes(old, new, target, later, a, b)
    right = _Suffixes(new, old, later, target, b, a)
    if not left.count and not right.count:
        raise InputError("target must be reachable as a dependency in at least one selection")

    retained = left.shared.get(old.root, 0)
    lost, gained = left.count - retained, right.count - retained
    counts = {"lost": lost, "retained": retained, "gained": gained}
    selected = right if kind == "gained" else left
    paths = []
    if offset < counts[kind]:
        page = selected.paths(retained=kind == "retained", offset=offset)
        paths = list(islice(page, limit))
    end = offset + len(paths)
    return {
        "target": target.record(), **alignment, "before": left.describe(), "after": right.describe(),
        "changed": bool(lost or gained),
        "state": classify_routes(left.distance, right.distance, lost, gained),
        **{key: decimal_count(value) for key, value in counts.items()},
        "kind": kind, "offset": decimal_count(offset), "limit": limit,
        "next_offset": decimal_count(end) if end < counts[kind] else None,
        "paths": paths,
    }
