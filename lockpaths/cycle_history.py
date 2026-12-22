"""Pairwise cyclic components and exact cyclic intervals across a build sequence."""

from __future__ import annotations

from collections import Counter

from .comparison import Comparison
from .cycle_diff import CycleIndex, cycle_changes
from .graph import Edge
from .lifetimes import Presence, lifetime_report
from .model import Package


def _step(left: CycleIndex, right: CycleIndex, delta: Comparison) -> dict:
    # Pairing is local to this comparison. A root absent from one adjacent
    # graph may reappear later as an ordinary package. Keep the raw index.
    aligned = delta.can_align_roots
    if aligned:
        right = right.aligned_to(delta.before.root)
    result = cycle_changes(left, right, 0, set())
    return {key: result[key] for key in ("changed", "edges", "packages", "states")} | {
        "root_changed": delta.before.root != delta.after.root, "roots_aligned": aligned,
    }


class CycleHistory:
    """Use one SCC pass per graph. Keep evidence only for requested lifetimes."""

    def __init__(self, names: set[str], limit: int | None, summary: bool):
        self.names = names
        self.limit = limit
        self.summary = summary
        self.packages: dict[Package, Presence] = {}
        self.edges: dict[Edge, Presence] = {}
        self.snapshots = []
        self.transitions = []
        self.totals = {key: Counter() for key in ("edges", "packages", "states")}
        self.first = self.previous = None

    def _observe(self, side: CycleIndex) -> None:
        index = len(self.snapshots) + 1
        self.snapshots.append({"index": index, **side.summary()})

        def mark(table, key):
            if key in table:
                table[key].observe(index, keep_gaps=not self.summary)
            else:
                table[key] = Presence(index, index)

        for p in side.by_key:
            if not self.names or p.name in self.names:
                mark(self.packages, p)
        for edge in side.edges:
            if not self.names or edge[0].name in self.names or edge[1].name in self.names:
                mark(self.edges, edge)

    def observe(self, delta: Comparison, step: int) -> None:
        if self.previous is None:
            self.first = self.previous = CycleIndex(delta.before)
            self._observe(self.first)
        current = CycleIndex(delta.after)
        self._observe(current)
        change = _step(self.previous, current, delta)
        self.transitions.append({"from": step, "to": step + 1, **change})
        for key, counter in self.totals.items():
            counter.update(change[key])
        self.previous = current

    def report(self, delta: Comparison) -> dict:
        net = _step(self.first, self.previous, delta)
        changed = sum(step["changed"] for step in self.transitions)
        return {
            "changed": bool(changed), "changed_steps": changed,
            "returned_to_baseline": bool(changed) and not net["changed"],
            "snapshots": self.snapshots, "transitions": self.transitions, "net": net,
            "totals": {k: dict(counter) for k, counter in self.totals.items()},
            "lifetimes": lifetime_report(self.packages, self.edges, len(self.snapshots),
                                         self.names, self.limit, self.summary),
        }
