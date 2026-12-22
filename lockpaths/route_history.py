"""Continuous and restored shortest paths across an ordered sequence of builds."""

from __future__ import annotations

from typing import Mapping

from .consumer_history import ConsumerHistory, Origin
from .consumer_routes import ORIGINS, origins
from .graph import decimal_count, distances
from .model import InputError, Lockfile, Package
from .route_diff import classify_routes

# Real nodes are Package objects. These two strings therefore cannot collide
# with package names, sources or earlier endpoint IDs used as intermediates.
START = "start"
END = "end"
Node = Package | Origin | str


class _Routes:
    """A normalized shortest-path DAG stored in reverse topological order."""

    def __init__(self, root: Package | None, target: Package | None,
                 length: int | None, *, multi: bool = False):
        self.root, self.target = root, target
        self.length = length
        self.in_scope = length is not None
        self.multi = multi
        self.minimum = self.maximum = None
        self.children: dict[Node, dict[Node, None]] = {}
        self.counts: dict[Node, int] = {END: 1} if length or multi else {}

    @property
    def total(self) -> int:
        return self.counts.get(START, 0)

    def _add(self, p: Node, children: dict[Node, None]) -> None:
        if children:
            self.children[p] = children
            self.counts[p] = sum(self.counts[q] for q in children)

    @classmethod
    def build(cls, graph: Lockfile, root: Package, target: Package | None,
              depths: dict[Package, int]) -> _Routes:
        length = depths.get(target)
        result = cls(root, target, length)
        if length is not None:
            # Forward BFS inserted every child at the next depth after its parent.
            # Keep only those next-depth children that already lead to the target.
            for p in reversed(depths):
                if depths[p] >= length:
                    continue
                children = {}
                for q in graph.dependencies[p]:
                    node = END if q == target else q
                    if depths[q] == depths[p] + 1 and node in result.counts:
                        children[node] = None
                result._add(START if p == root else p, children)
        return result

    @classmethod
    def from_consumers(
        cls, graph: Lockfile, root: Package | None, target: Package | None,
        scope: set[Package], mode: str
    ) -> _Routes:
        result = cls(root, target, None, multi=True)
        if target is None or target not in scope:
            return result
        result.in_scope = True
        remaining = distances(target, graph.parents, scope)
        # A shortest suffix must strictly decrease reverse distance. The
        # target can therefore never reappear as a positive-depth package.
        for p, hops in remaining.items():
            if hops == 0:
                continue
            result._add(p, {END if q == target else q: None for q in graph.dependencies[p]
                            if remaining.get(q) == hops - 1})
        eligible = origins(graph, scope, mode, remaining.keys() - {target})
        if eligible:
            result.minimum = min(remaining[p] for p in eligible)
            result.maximum = max(remaining[p] for p in eligible)
        starts = {}
        # A consumer may also be an intermediate package, where it must
        # retain its exact ID even if it is the selected root of this build.
        for p in sorted(eligible, key=lambda q: (q != root, q.order())):
            origin = Origin(None if p == root else p)
            result.children[origin] = result.children[p]
            result.counts[origin] = result.counts[p]
            starts[origin] = None
        result._add(START, starts)
        return result

    def starts(self) -> dict[Origin, int]:
        return {p: self.counts[p] for p in self.children.get(START, ()) if isinstance(p, Origin)}

    def intersection(self, other: _Routes) -> _Routes:
        """Preserve the earlier endpoints and tie order on common routes."""
        if self.length != other.length or not self.total or not other.total:
            return _Routes(self.root, self.target, None, multi=self.multi)
        kept = _Routes(self.root, self.target, self.length, multi=self.multi)
        for p, children in self.children.items():
            opposite = other.children.get(p)
            if opposite:
                kept._add(p, {q: None for q in children if q in opposite and q in kept.counts})
        return kept

    def witness(self, excluding: _Routes | None = None) -> list[dict] | None:
        """Choose the first path outside a subset by subtracting suffix counts."""
        if self.total == (excluding.total if excluding else 0):
            return None
        path = [] if self.multi else [self.root.record()]
        p = START
        while p != END:
            for q in self.children[p]:
                common = excluding and q in excluding.children.get(p, ())
                if common and excluding.counts[q] == self.counts[q]:
                    continue
                if not common:
                    excluding = None
                p = q
                if isinstance(p, Origin):
                    package = p.package or self.root
                else:
                    package = self.target if p == END else p
                path.append(package.record())
                break
            else:  # A positive suffix count must have a next hop.
                raise AssertionError("missing route witness")
        return path


def _compare(a: _Routes, b: _Routes, kept: _Routes, summary: bool) -> dict:
    lost, gained = a.total - kept.total, b.total - kept.total
    if not a.total and not b.total:
        state = "unavailable"
    elif a.multi:
        # Many origins can have different depths. Classify their aggregate
        # route set by presence and change, without comparing a single depth.
        if not a.total or not b.total:
            state = "added" if b.total else "removed"
        elif lost and gained:
            state = "rerouted"
        else:
            state = "reduced" if lost else "expanded" if gained else "unchanged"
    else:
        state = classify_routes(a.length, b.length, lost, gained)
    result = {
        "changed": bool(lost or gained), "state": state,
        "target_changed": a.in_scope and b.in_scope and a.target != b.target,
        "lost": decimal_count(lost), "retained": decimal_count(kept.total),
        "gained": decimal_count(gained),
    }
    if not summary:
        result["witnesses"] = {"lost": a.witness(kept), "gained": b.witness(kept)}
    return result


class RouteHistory:
    """Track paths shared by every build separately from first-to-last overlap."""

    def __init__(self, selector: str, overrides: Mapping[int, str], summary: bool,
                 consumers: str | None = None, limit: int | None = 20):
        if consumers is not None and consumers not in ORIGINS:
            raise InputError("unknown consumer selection")
        self.consumers = ConsumerHistory(consumers) if consumers else None
        self.selector = selector
        self.overrides = overrides
        self.summary = summary
        self.limit = limit
        self.points: list[dict] = []
        self.steps: list[dict] = []
        self.first = self.previous = self.continuous = None
        self.lost = self.gained = 0

    def observe(self, graph: Lockfile, root: Package | None,
                depths: dict[Package, int] | None, scope: set[Package]) -> None:
        if self.consumers is None and (root is None or depths is None):
            raise InputError("--routes requires --root or --root-at for every snapshot")
        index = len(self.points) + 1
        selector = self.overrides.get(index, self.selector)
        candidates = graph.candidates(selector)
        visible = [p for p in candidates if p in scope]
        if visible:
            if self.consumers is None and root in visible:
                visible.remove(root)
                if not visible:
                    raise InputError("the route target must differ from the selected root")
            target = graph.select(selector, visible)
            status = "present"
        else:
            if index in self.overrides:
                raise InputError("--target-at must resolve inside this snapshot's scope")
            target = candidates[0] if len(candidates) == 1 else None
            status = "outside_scope" if candidates else graph.missing_state
        point = {"index": index, "status": status, "target": target.record() if target else None}
        if self.consumers:
            current = _Routes.from_consumers(graph, root, target, scope, self.consumers.mode)
            point.update(consumer_count=len(current.children.get(START, ())),
                         min_distance=current.minimum, max_distance=current.maximum)
        else:
            current = _Routes.build(graph, root, target, depths)
            point["distance"] = current.length
        self.points.append({**point, "count": decimal_count(current.total)})
        common = None
        if self.previous is None:
            self.first = self.continuous = current
        else:
            common = self.previous.intersection(current)
            change = _compare(self.previous, current, common, self.summary)
            self.steps.append({"from": index - 1, "to": index, **change})
            self.lost += self.previous.total - common.total
            self.gained += current.total - common.total
            self.continuous = common if index == 2 else self.continuous.intersection(current)
        if self.consumers:
            self.consumers.observe(index, root, current.starts(), common.starts() if common else {})
        self.previous = current

    def report(self) -> dict:
        if any(i > len(self.points) for i in self.overrides):
            raise InputError("--target-at index exceeds the number of snapshots")
        if not any(row["status"] == "present" for row in self.points):
            raise InputError("--routes target must be reachable in at least one snapshot")
        kept = self.first.intersection(self.previous)
        net = _compare(self.first, self.previous, kept, self.summary)
        changed_steps = sum(step["changed"] for step in self.steps)
        result = {
            "snapshots": self.points, "transitions": self.steps, "net": net,
            "changed": bool(changed_steps), "changed_steps": changed_steps,
            "returned_to_baseline": bool(changed_steps and not net["changed"]),
            "totals": {"lost": decimal_count(self.lost), "gained": decimal_count(self.gained),
                       "target_changes": sum(step["target_changed"] for step in self.steps)},
            "continuous": decimal_count(self.continuous.total),
            "restored": decimal_count(kept.total - self.continuous.total),
        }
        if self.consumers:
            result["consumers"] = self.consumers.report(
                len(self.points), self.continuous.starts(), kept.starts(), self.summary, self.limit)
        if not self.summary:
            result["continuous_path"] = self.continuous.witness()
            result["restored_path"] = kept.witness(self.continuous)
        return result
