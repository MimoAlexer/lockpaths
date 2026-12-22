"""Minimum sets of direct edges preserving the root's complete reachability."""

from __future__ import annotations

from collections import ChainMap, Counter
from dataclasses import dataclass
from math import prod
from typing import Callable, Iterator

from .graph import decimal_count, distances, path_records, records, scope_of, strong_components
from .model import InputError, Lockfile, Package, ordered


@dataclass(frozen=True, slots=True)
class EntryGroup:
    """A source component after removing the root, and its possible first hops."""

    members: tuple[Package, ...]
    candidates: tuple[Package, ...]


class Cover:
    """A product of independent choices, one per source of the component DAG."""

    def __init__(self, graph: Lockfile, root: Package):
        self.graph, self.root = graph, root
        self.branches = tuple(ordered(graph.dependencies[root]))
        # A path that comes back to root must reuse a root edge to make
        # progress. Such paths cannot establish independent coverage.
        self.scope = scope_of(graph, root) - {root}
        direct = set(self.branches)
        groups = []
        for component in strong_components(graph, self.scope):
            if any(parent in self.scope and parent not in component
                   for member in component for parent in graph.parents[member]):
                continue
            members = tuple(ordered(component))
            candidates = tuple(p for p in members if p in direct)
            # Every source in this reachable subgraph must be entered directly.
            assert candidates
            groups.append(EntryGroup(members, candidates))
        self.groups = sorted(groups, key=lambda group: group.members[0].order())
        self.owner = {p: i for i, group in enumerate(self.groups, 1) for p in group.candidates}
        self.slots = [g.candidates for g in self.groups]
        self.selected = {slot[0] for slot in self.slots}
        self.total = prod(map(len, self.slots))

    def kind(self, branch: Package) -> str:
        i = self.owner.get(branch)
        if i is None:
            return "covered"
        return "required" if len(self.groups[i - 1].candidates) == 1 else "choice"

    def summary(self) -> dict:
        counts = Counter(self.kind(p) for p in self.branches)
        return {
            "root": self.root.record(), "dependencies": len(self.scope), "direct": len(self.branches),
            "minimum": len(self.slots), "plan_count": decimal_count(self.total),
            "counts": {key: counts[key] for key in ("required", "choice", "covered")},
        }

    def path(self, target: Package, selected: set[Package]) -> list[dict]:
        parents = {}
        forward = ChainMap({self.root: tuple(ordered(selected))}, self.graph.dependencies)
        distances(self.root, forward, parents=parents)
        return path_records(self.root, target, parents)

    def explain(self, target: Package) -> dict:
        if target != self.root and target not in self.scope:
            raise InputError(f"target outside the selected root: {target.selector}")
        kind = (self.kind(target) if target in self.branches
                else "root" if target == self.root else "transitive")
        row = {"package": target.record(), "kind": kind, "selected": target in self.selected,
               "group_id": self.owner.get(target), "path": self.path(target, self.selected)}
        if target in self.branches:
            i = self.owner.get(target)
            uses = self.total // len(self.groups[i - 1].candidates) if i else 0
            row["selected_in"] = decimal_count(uses)
        if kind == "choice" and target in self.selected:
            # The first choice itself can be reached via another first hop.
            replacement = self.groups[self.owner[target] - 1].candidates[1]
            row["alternative"] = {
                "instead": replacement.record(),
                "path": self.path(target, (self.selected - {target}) | {replacement}),
            }
        return row


def cover(graph: Lockfile, root: Package, *, summary: bool = False,
          target: Package | None = None) -> dict:
    """Report all choices compactly and show one deterministic minimum cover."""
    solution = Cover(graph, root)
    data = solution.summary()
    if not summary:
        data["selected"] = records(solution.selected)
        data["groups"] = [
            {"group_id": i, "members": records(group.members),
             "candidates": records(group.candidates), "chosen": group.candidates[0].record(),
             "kind": solution.kind(group.candidates[0])}
            for i, group in enumerate(solution.groups, 1)
        ]
        data["branches"] = [
            {"branch": p.record(), "kind": solution.kind(p), "selected": p in solution.selected,
             "group_id": solution.owner.get(p)} for p in solution.branches
        ]
    if target is not None:
        data["target"] = solution.explain(target)
    return data


def cover_lines(data: dict, label: Callable[[dict], str]) -> Iterator[str]:
    def names(items):
        return ", ".join(map(label, items)) or "none"

    yield f"Reachability cover of {label(data['root'])} | {data['dependencies']} dependencies"
    yield (f"Minimum {data['minimum']} of {data['direct']} direct links"
           f" | minimum plans {data['plan_count']}")
    counts = data["counts"]
    yield (f"Required {counts['required']} | interchangeable {counts['choice']}"
           f" | already covered {counts['covered']}")
    if "selected" in data:
        yield "One minimum selection"
        yield "  " + names(data["selected"])
        for g in data["groups"]:
            action = "require" if g["kind"] == "required" else "choose one of"
            yield f"  #{g['group_id']}  {action}  " + names(g["candidates"])
        covered = [b["branch"] for b in data["branches"] if b["kind"] == "covered"]
        if covered:
            yield "Already reachable without these direct links"
            yield "  " + names(covered)
    if "target" in data:
        target = data["target"]
        kind = target["kind"]
        if target["package"] == data["root"] and kind == "covered":
            kind = "root (self-link covered at zero hops)"
        yield f"Target {label(target['package'])} | {kind}"
        if "selected_in" in target:
            yield f"  Direct link used in {target['selected_in']} of {data['plan_count']} minimum plans"
        yield "  " + " -> ".join(map(label, target["path"]))
        if "alternative" in target:
            alt = target["alternative"]
            yield f"With {label(alt['instead'])} selected instead"
            yield "  " + " -> ".join(map(label, alt["path"]))
    yield "Reachability only. A build may still need every direct dependency."
