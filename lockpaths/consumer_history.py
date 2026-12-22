"""Accumulate per-consumer route changes without retaining previous lockfiles."""

from __future__ import annotations

from dataclasses import dataclass
from heapq import nsmallest

from .graph import decimal_count
from .model import Package


@dataclass(frozen=True, slots=True)
class Origin:
    """An exact starting package, or a separate aligned application slot."""

    package: Package | None

    def order(self) -> tuple:
        return (1, self.package.order()) if self.package else (0,)


@dataclass(slots=True)
class _Activity:
    first: int
    last: int
    first_id: Package
    last_id: Package
    present: int = 1
    changed_steps: int = 0
    lost: int = 0
    gained: int = 0


class ConsumerHistory:
    def __init__(self, mode: str):
        self.mode = mode
        self.activity: dict[Origin, _Activity] = {}
        self.previous: dict[Origin, int] = {}

    def observe(
        self, index: int, root: Package | None, current: dict[Origin, int], kept: dict[Origin, int]
    ) -> None:
        for slot in current:
            package = slot.package or root
            if slot not in self.activity:
                self.activity[slot] = _Activity(index, index, package, package)
            else:
                row = self.activity[slot]
                row.present += 1
                row.last_id, row.last = package, index

        if index > 1:
            for slot in current.keys() | self.previous.keys():
                common = kept.get(slot, 0)
                lost = self.previous.get(slot, 0) - common
                gained = current.get(slot, 0) - common
                if lost or gained:
                    row = self.activity[slot]
                    row.changed_steps += 1
                    row.lost += lost
                    row.gained += gained
        self.previous = current

    def report(
        self, length: int, continuous: dict[Origin, int], endpoints: dict[Origin, int],
        summary: bool, limit: int | None
    ) -> dict:
        result = {
            "origins": self.mode, "total": len(self.activity),
            "changed": sum(row.changed_steps > 0 for row in self.activity.values()),
            "always_reaching": sum(row.present == length for row in self.activity.values()),
            "continuous": len(continuous),
            "restored": sum(n > continuous.get(key, 0) for key, n in endpoints.items()),
        }
        result["limit"] = 0 if summary else limit
        result["omitted"] = len(self.activity)
        if not summary:
            rows = []
            slots = (sorted(self.activity, key=Origin.order) if limit is None else
                     nsmallest(limit, self.activity, key=Origin.order))
            for slot in slots:
                row = self.activity[slot]
                stable = continuous.get(slot, 0)
                rows.append({
                    "selected_root": slot.package is None, "first": row.first, "last": row.last,
                    "present": row.present, "first_consumer": row.first_id.record(),
                    "last_consumer": row.last_id.record(), "changed_steps": row.changed_steps,
                    "lost": decimal_count(row.lost), "gained": decimal_count(row.gained),
                    "continuous": decimal_count(stable),
                    "restored": decimal_count(endpoints.get(slot, 0) - stable),
                })
            result["rows"] = rows
            result["omitted"] -= len(rows)
        return result
