"""Explain selected crate names across two snapshots, preserving exact IDs."""

from __future__ import annotations

from collections import defaultdict
from typing import Iterable

from .graph import distances, path_records
from .model import InputError, Lockfile, Package, ordered, valid_name


class TraceIndex:
    """One shortest-path tree per rooted snapshot, shared by every traced name."""

    def __init__(self, graph: Lockfile, root: Package | None, scope: set[Package]):
        self.graph = graph
        self.root = root
        self.scope = scope
        self.parent: dict[Package, Package] = {}
        if root is not None:
            distances(root, graph.dependencies, parents=self.parent)

    def path(self, p: Package) -> list[dict] | None:
        return path_records(self.root, p, self.parent) if self.root else None

    def describe(self, name: str) -> tuple[dict, dict[Package, set[Package]]]:
        incoming: dict[Package, set[Package]] = defaultdict(set)
        visible, outside = [], []
        known = set(self.graph.by_name.get(name, ()))
        known.update(self.graph.recorded_outside.get(name, ()))
        for p in ordered(known):
            if p not in self.scope:
                outside.append(p.record())
                continue
            path = self.path(p)
            distance, role = None, None
            if path is not None:
                distance = len(path) - 1
                role = ("root", "direct", "transitive")[min(distance, 2)]
            parents = [q for q in self.graph.parents[p] if q in self.scope]
            for q in parents:
                incoming[q].add(p)
            visible.append({
                **p.record(), "role": role, "distance": distance, "path": path,
                "checksum": self.graph.checksums[p],
                "required_by": [q.record() for q in parents],
                "dependencies": [q.record() for q in self.graph.dependencies[p]],
            })
        state = "present" if visible else "outside_scope" if outside else self.graph.missing_state
        return {"state": state, "packages": visible, "outside_scope": outside}, incoming


def traces(names: Iterable[str], old: TraceIndex, new: TraceIndex) -> list[dict]:
    result = []
    for name in dict.fromkeys(names):
        if not valid_name(name):
            raise InputError("--trace expects a bare package name so it can follow version changes")
        left, previous = old.describe(name)
        right, current = new.describe(name)
        changes = []
        for p in ordered(previous.keys() | current.keys()):
            was, now = previous.get(p, set()), current.get(p, set())
            if was != now:
                changes.append({
                    "consumer": p.record(),
                    "before": [q.record() for q in ordered(was)],
                    "after": [q.record() for q in ordered(now)],
                })
        result.append({"name": name, "before": left, "after": right, "consumer_changes": changes})
    return result
