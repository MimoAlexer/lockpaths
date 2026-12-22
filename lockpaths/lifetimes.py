"""Run-length histories of exact package IDs and directed links."""

from __future__ import annotations

from dataclasses import dataclass
from heapq import nsmallest
from typing import Iterable, Iterator

from .graph import Edge
from .model import Package


STATES = ("interrupted", "transient", "introduced", "retired", "persistent")
Identity = Package | Edge


@dataclass(slots=True)
class Presence:
    """One row of aggregate state, plus gap endpoints when requested."""

    first: int
    last: int
    runs: int = 1
    present: int = 1
    gaps: list[tuple[int, int]] | None = None

    def observe(self, index: int, *, keep_gaps: bool = False) -> None:
        if self.last + 1 < index:
            self.runs += 1
            if keep_gaps:
                if self.gaps is None:
                    self.gaps = []
                self.gaps.append((self.last, index))
        self.present += 1
        self.last = index

    def state(self, size: int) -> str:
        if self.first == 1:
            if self.last != size:
                return "retired"
            return "interrupted" if self.runs > 1 else "persistent"
        return "introduced" if self.last == size else "transient"

    def additions(self) -> int:
        return self.runs - int(self.first == 1)

    def removals(self, size: int) -> int:
        return self.runs - int(self.last == size)

    def intervals(self) -> Iterator[tuple[int, int]]:
        first = self.first
        for last, following in self.gaps or ():
            yield first, last
            first = following
        yield first, self.last

    def row(self, size: int) -> dict:
        spans = [{"first": first, "last": last} for first, last in self.intervals()]
        return {
            "state": self.state(size), "spans": spans, "present": self.present,
            "additions": self.additions(), "removals": self.removals(size),
            "reintroduced": self.runs > 1,
        }


def _identity_order(item: Identity) -> tuple:
    if isinstance(item, Package):
        return item.order()
    return item[0].order(), item[1].order()


def _section(items: Iterable[tuple[Identity, Presence]], size: int,
             limit: int | None, summary: bool) -> dict:
    counts = dict.fromkeys(STATES, 0)
    totals = dict.fromkeys(("total", "additions", "removals", "reintroduced"), 0)

    def candidates() -> Iterator[tuple[Identity, Presence]]:
        for item, seen in items:
            totals["total"] += 1
            totals["additions"] += seen.additions()
            totals["removals"] += seen.removals(size)
            totals["reintroduced"] += int(seen.runs > 1)
            counts[seen.state(size)] += 1
            if not summary:
                yield item, seen

    def order(pair: tuple[Identity, Presence]) -> tuple:
        item, seen = pair
        # Changes and repeated disappearances come before stable records.
        return STATES.index(seen.state(size)), -seen.runs, _identity_order(item)

    selected = (sorted(candidates(), key=order) if limit is None or summary
                else nsmallest(limit, candidates(), key=order))
    rows = []
    for item, seen in selected:
        identity = ({"package": item.record()} if isinstance(item, Package) else
                    {"from": item[0].record(), "to": item[1].record()})
        rows.append({**identity, **seen.row(size)})
    return {**totals, "counts": counts, "rows": rows, "omitted": totals["total"] - len(rows)}


def lifetime_report(packages: dict[Package, Presence], edges: dict[Edge, Presence],
                    size: int, names: set[str], limit: int | None, summary: bool) -> dict:
    selected = ((p, seen) for p, seen in packages.items() if not names or p.name in names)
    return {
        "names": sorted(names), "limit": 0 if summary else limit,
        "packages": _section(selected, size, limit, summary),
        "edges": _section(edges.items(), size, limit, summary),
    }
