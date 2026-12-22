"""Page through shortest routes from a selection of consumers to one ID."""

from __future__ import annotations

from itertools import islice
from typing import Iterable

from .graph import decimal_count, records, shortest_paths, shortest_suffixes
from .model import InputError, Lockfile, Package

ORIGINS = ("local", "entries", "all")


def origins(graph: Lockfile, scope: set[Package], mode: str, packages: Iterable[Package]
            ) -> set[Package]:
    """Filter starting IDs only. Intermediate IDs remain available for routes."""
    if mode == "all":
        return set(packages)
    if mode == "local":
        return {p for p in packages if p.source is None}
    if mode == "entries":
        return {p for p in packages if not any(q in scope for q in graph.parents[p])}
    raise InputError("unknown route origins")


class ConsumerRoutes:
    """One reverse distance table shared by every eligible starting package."""

    def __init__(
        self, graph: Lockfile, scope: set[Package], target: Package, remaining: dict[Package, int],
        consumers: list[Package], mode: str | None, selected: Iterable[Package]
    ):
        selected = list(selected)
        if selected:
            if mode is not None:
                raise InputError("choose --routes or --consumer")
            eligible = set(selected)
            if target in eligible:
                raise InputError("the target cannot be its own --consumer")
            if not eligible <= scope:
                raise InputError("--consumer must be inside the selected scope")
            if len(eligible) != len(selected):
                raise InputError("duplicate --consumer package")
            self.mode = "selected"
        else:
            self.mode = mode or "local"
            eligible = origins(graph, scope, self.mode, consumers)
        self.unreachable = eligible - remaining.keys()
        self.graph = graph
        self.target = target
        self.remaining = remaining
        self.suffixes = shortest_suffixes(graph.dependencies, remaining)
        self.starts: dict[Package, int] = {}
        self.total = 0
        for p in consumers:
            if p in eligible:
                self.starts[p] = self.total
                self.total += self.suffixes[p]

    def describe(self, p: Package) -> dict:
        return {
            "shortest_count": decimal_count(self.suffixes[p]),
            "path_offset": decimal_count(self.starts[p]) if p in self.starts else None,
        }

    def page(self, offset: int, limit: int) -> dict:
        if offset < 0 or not 1 <= limit <= 1000:
            raise InputError("invalid consumer route offset or page size")
        paths = []
        if offset < self.total:
            for p, start in self.starts.items():
                # Skip whole consumers before skipping subtrees within one.
                local = max(offset - start, 0)
                if local >= self.suffixes[p]:
                    continue
                candidates = shortest_paths(p, self.target, self.graph.dependencies, self.remaining,
                                            suffixes=self.suffixes, offset=local)
                for path in islice(candidates, limit - len(paths)):
                    paths.append([q.record() for q in path])
                if len(paths) == limit:
                    break
        end = offset + len(paths)
        return {
            "paths": paths, "truncated": end < self.total,
            "route_page": {
                "origins": self.mode, "consumer_count": len(self.starts),
                "unreachable": records(self.unreachable),
                "shortest_count": decimal_count(self.total), "limit": limit,
                "offset": decimal_count(offset),
                "next_offset": decimal_count(end) if end < self.total else None,
            },
        }
