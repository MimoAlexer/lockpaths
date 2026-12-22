"""Collect the ordinary adjacent diff rows in build order, with a global cap."""

from __future__ import annotations

from .comparison import Comparison, change_sections


class EventLog:
    def __init__(self, names: set[str], limit: int | None):
        self.names = names
        self.limit = limit
        self.counts = {"root_changes": 0}
        self.rows: list[dict] = []

    def _remaining(self) -> int | None:
        return None if self.limit is None else self.limit - len(self.rows)

    def observe(self, delta: Comparison, step: int) -> None:
        before, after = delta.before.root, delta.after.root
        if before != after and (not self.names or before.name in self.names or after.name in self.names):
            self.counts["root_changes"] += 1
            if self._remaining() != 0:
                self.rows.append({
                    "step": step, "kind": "root_changes",
                    "change": {"before": before.record(), "after": after.record()},
                })
        for kind, count, changes in change_sections(delta, self.names, self._remaining()):
            self.counts[kind] = self.counts.get(kind, 0) + count
            self.rows.extend({"step": step, "kind": kind, "change": item} for item in changes)

    def report(self) -> dict:
        total = sum(self.counts.values())
        return {"names": sorted(self.names), "limit": self.limit, "counts": self.counts,
                "total": total, "rows": self.rows, "omitted": total - len(self.rows)}
