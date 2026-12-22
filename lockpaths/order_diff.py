"""Exact comparisons of component chains and dependency positions across builds."""

from __future__ import annotations

from collections import Counter
from typing import TYPE_CHECKING

from .graph import decimal_count
from .model import Package
from .order import OrderGraph

if TYPE_CHECKING:
    from .comparison import Comparison


STATES = ("added", "removed", "earlier", "later", "adjusted", "unchanged")


def _members(dag: OrderGraph, substitute: Package | None = None) -> dict[frozenset[Package], int]:
    """Use full component identities. Local group numbers cannot survive edits."""
    return {frozenset(substitute if substitute and p == dag.root else p for p in members): g
            for g, members in dag.members.items()}


def critical_edges(dag: OrderGraph) -> set[tuple[int, int]]:
    return {(g, u) for g in dag.members if not dag.slack[g] for u in dag.users[g]
            if not dag.slack[u] and dag.layer[g] + 1 == dag.layer[u]}


def chain_counts(dag: OrderGraph, groups: set[int], links: set[tuple[int, int]]):
    """Count full-height paths and participation inside a subset of the critical DAG."""
    prefixes = Counter()
    suffixes = Counter()
    for g in reversed(dag.consumer_first):
        if g in groups:
            if dag.layer[g] == 1:
                prefixes[g] = 1
            for u in dag.users[g]:
                if (g, u) in links:
                    prefixes[u] += prefixes[g]
    total = 0
    through = {}
    for g in dag.consumer_first:
        if g in groups:
            if dag.layer[g] == dag.depth:
                suffixes[g] = 1
                total += prefixes[g]
            else:
                suffixes[g] = sum(suffixes[u] for u in dag.users[g] if (g, u) in links)
            through[g] = prefixes[g] * suffixes[g]
    return total, through, suffixes


class OrderPair:
    """Align whole components and intersect both DAGs of longest chains."""

    def __init__(self, before: OrderGraph, after: OrderGraph):
        self.before, self.after = a, b = before, after
        self.aligned = (a.root is not None and b.root is not None
                        and a.root not in b.owner and b.root not in a.owner)
        left, right = _members(a), _members(b, a.root if self.aligned else None)
        self.match = {g: right[part] for part, g in left.items() if part in right}
        # Global longest chains must share the same length and the same
        # component at each position, with every intervening link intact.
        self.common = {}
        self.links = set()
        if a.depth == b.depth:
            self.common = {g: u for g, u in self.match.items()
                           if not a.slack[g] and not b.slack[u] and a.layer[g] == b.layer[u]}
            other = critical_edges(b)
            self.links = {(g, u) for g, u in critical_edges(a)
                          if (self.common.get(g), self.common.get(u)) in other}
        self.retained, self.shared, self.suffixes = chain_counts(a, set(self.common), self.links)

    def counts(self) -> dict:
        left, right, shared = self.before.total, self.after.total, self.retained
        return {
            "roots_aligned": self.aligned,
            "lost": decimal_count(left - shared), "retained": decimal_count(shared),
            "gained": decimal_count(right - shared), "chains_changed": left != shared or right != shared,
        }

    def packages(self):
        """Match exact packages, except for an unambiguous positional root pair."""
        a, b = self.before, self.after
        for p in a.owner:
            if self.aligned and p == a.root:
                yield p, b.root
            else:
                yield p, p if p in b.owner else None
        for p in b.owner:
            if p not in a.owner and not (self.aligned and p == b.root):
                yield None, p

    def classify(self, old: Package | None, new: Package | None):
        if old is None:
            return "added", []
        if new is None:
            return "removed", []
        a, b = self.before, self.after
        i, j = a.owner[old], b.owner[new]
        fields = []
        if self.match.get(i) != j:
            fields.append("members")
        if (i in a.cyclic) != (j in b.cyclic):
            fields.append("cyclic")
        if a.layer[i] != b.layer[j]:
            fields.append("layer")
        if a.slack[i] != b.slack[j]:
            fields.append("slack")
        if a.through[i] != b.through[j]:
            fields.append("longest_through")
        if (a.through[i] == a.total) != (b.through[j] == b.total):
            fields.append("mandatory")
        if a.layer[i] != b.layer[j]:
            return ("earlier" if b.layer[j] < a.layer[i] else "later"), fields
        return ("adjusted" if fields else "unchanged"), fields

    def row(self, old, new, state, fields) -> dict:
        return {"before": _position(self.before, old), "after": _position(self.after, new),
                "state": state, "fields": fields}

    def participation(self, old: Package | None, new: Package | None) -> tuple[int, int, int]:
        a, b = self.before, self.after
        left = a.through[a.owner[old]] if old else 0
        right = b.through[b.owner[new]] if new else 0
        shared = self.shared.get(a.owner.get(old), 0) if old and new else 0
        return left - shared, shared, right - shared

    def package_counts(self, old: Package | None, new: Package | None) -> dict:
        lost, retained, gained = self.participation(old, new)
        return {"lost": decimal_count(lost), "retained": decimal_count(retained),
                "gained": decimal_count(gained)}


def _position(dag: OrderGraph, package: Package | None):
    if package is None:
        return None
    g = dag.owner[package]
    return {
        "package": package.record(), "group_id": g, "member_count": len(dag.members[g]),
        "cyclic": g in dag.cyclic, "layer": dag.layer[g], "latest_layer": dag.layer[g] + dag.slack[g],
        "slack": dag.slack[g], "critical": bool(dag.through[g]),
        "mandatory": dag.through[g] == dag.total, "longest_through": decimal_count(dag.through[g]),
    }


def order_report(delta: Comparison, limit: int | None, trace: set[str]) -> dict:
    before = OrderGraph(delta.before.graph, delta.before.root)
    after = OrderGraph(delta.after.graph, delta.after.root)
    pair = OrderPair(before, after)
    report = {"before": before.summary(), "after": after.summary(), **pair.counts(), "limit": limit}
    states = dict.fromkeys(STATES, 0)
    rows, matches = [], []
    matched = 0
    for old, new in sorted(pair.packages(), key=lambda p: (p[0] or p[1]).order()):
        state, fields = pair.classify(old, new)
        states[state] += 1
        selected = any(p and p.name in trace for p in (old, new))
        matched += selected
        show = state != "unchanged" and (limit is None or len(rows) < limit)
        trace_row = selected and (limit is None or len(matches) < limit)
        if show or trace_row:
            row = pair.row(old, new, state, fields)
            if show:
                rows.append(row)
            if trace_row:
                matches.append({**row, **pair.package_counts(old, new)})
    changes = sum(states.values()) - states["unchanged"]
    report.update(states=states, changed=bool(changes or report["chains_changed"]),
                  changes={"total": changes, "rows": rows, "omitted": changes - len(rows)})
    if trace:
        report["traced"] = {"total": matched, "rows": matches, "omitted": matched - len(matches)}
    return report

