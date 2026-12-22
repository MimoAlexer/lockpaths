"""Streaming continuity of dependency-first component chains across builds."""

from __future__ import annotations

from collections import Counter

from .graph import decimal_count
from .model import Lockfile, Package
from .order import OrderGraph
from .order_diff import OrderPair, STATES, chain_counts, critical_edges


class OrderHistory:
    """Keep the baseline, previous graph and one shrinking intersection."""

    def __init__(self, names: set[str], limit: int | None, summary: bool):
        self.names = names
        self.limit = 0 if summary else limit
        self.summary = summary
        self.snapshots = []
        self.steps = []
        self.events = []
        self.matched = 0
        self.event_count = 0
        self.lost = self.gained = 0
        self.states = Counter()

    def observe(self, graph: Lockfile, root: Package | None, index: int) -> None:
        current = OrderGraph(graph, root)
        self.snapshots.append({"index": index, **current.summary()})
        if index == 1:
            self.first = current
            self.mapping = {g: g for g in current.members if not current.slack[g]}
            self.links = critical_edges(current)
        else:
            pair = OrderPair(self.previous, current)
            row = self._measure(pair, index)
            self.steps.append({"from": index - 1, "to": index, **row})
            self.states.update(row["states"])
            self.lost += self.previous.total - pair.retained
            self.gained += current.total - pair.retained
            # Link keys stay in baseline coordinates. The mapping includes
            # only groups matched at every intermediate position so far.
            self.links = {(g, u) for g, u in self.links
                          if (self.mapping[g], self.mapping[u]) in pair.links}
            self.mapping = {g: pair.common[u] for g, u in self.mapping.items() if u in pair.common}
        self.previous = current

    def _measure(self, pair: OrderPair, index: int | None = None) -> dict:
        states = dict.fromkeys(STATES, 0)
        events = 0
        packages = pair.packages()
        if index is not None and (self.limit is None or len(self.events) < self.limit):
            packages = sorted(packages, key=lambda p: (p[0] or p[1]).order())
        for old, new in packages:
            state, fields = pair.classify(old, new)
            states[state] += 1
            if state == "unchanged":
                lost, _, gained = pair.participation(old, new)
                if not (lost or gained):
                    continue
            events += 1
            if index is None:
                continue
            self.event_count += 1
            if self.names and not any(p and p.name in self.names for p in (old, new)):
                continue
            self.matched += 1
            if self.limit is None or len(self.events) < self.limit:
                self.events.append({"from": index - 1, "to": index,
                                    **pair.row(old, new, state, fields),
                                    **pair.package_counts(old, new)})
        shifts = sum(states.values()) - states["unchanged"]
        counts = pair.counts()
        return {**counts, "states": states, "position_changes": shifts, "event_count": events,
                "changed": bool(shifts or counts["chains_changed"])}

    def report(self) -> dict:
        endpoints = OrderPair(self.first, self.previous)
        net = self._measure(endpoints)
        # Pairwise root alignment is not transitive. A chain also needs to
        # match directly between the endpoints to be counted as continuous.
        eligible = {g for g, u in self.mapping.items() if endpoints.common.get(g) == u}
        links = {(g, u) for g, u in self.links
                 if g in eligible and u in eligible and (g, u) in endpoints.links}
        continuous, _, _ = chain_counts(self.first, eligible, links)
        changed_steps = sum(row["changed"] for row in self.steps)
        events = {"total": self.event_count, "matching": self.matched,
                  "omitted": self.matched - len(self.events)}
        if not self.summary:
            events["rows"] = self.events
        return {
            "snapshots": self.snapshots, "transitions": self.steps, "net": net,
            "changed_steps": changed_steps, "changed": bool(changed_steps),
            "returned_to_baseline": bool(changed_steps and not net["changed"]),
            "totals": {"states": dict(self.states), "lost": decimal_count(self.lost),
                       "gained": decimal_count(self.gained)},
            "continuous": decimal_count(continuous), "restored": decimal_count(endpoints.retained - continuous),
            "names": sorted(self.names), "events": events,
        }

