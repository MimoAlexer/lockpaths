"""Compare direct branch footprints without pairing ambiguous variants."""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import TYPE_CHECKING, Iterable, Iterator

from .footprint import branch_paths
from .graph import bit_indices, branch_masks, records
from .model import InputError, Package, ordered

if TYPE_CHECKING:
    from .comparison import Comparison, Snapshot

# Prioritize retained IDs that moved for the bounded detail display.
STATES = ("moved", "coverage_changed", "added", "removed", "identity_only", "unchanged")


@dataclass(frozen=True)
class Pair:
    before: Package | None
    after: Package | None
    match: str
    ambiguous: bool = False

    def row(self) -> dict:
        return {
            "before": self.before.record() if self.before else None,
            "after": self.after.record() if self.after else None,
            "match": self.match, "ambiguous": self.ambiguous,
            "before_total": 0, "after_total": 0, "before_exclusive": 0, "after_exclusive": 0,
            "gained": 0, "lost": 0,
        }


def _pairs(delta: Comparison) -> Iterator[Pair]:
    def grouped(snapshot: Snapshot) -> dict[str, set[Package]]:
        by_name = defaultdict(set)
        for p in snapshot.direct - {snapshot.root}:
            by_name[p.name].add(p)
        return by_name

    left, right = grouped(delta.before), grouped(delta.after)
    for name in sorted(left.keys() | right.keys()):
        a, b = left[name], right[name]
        if len(a) == len(b) == 1 and a != b:
            yield Pair(next(iter(a)), next(iter(b)), "unique_name")
            continue
        for p in ordered(a & b):
            yield Pair(p, p, "exact")
        ambiguous = bool(a and b)
        for p in ordered(a - b):
            yield Pair(p, None, "removed", ambiguous)
        for p in ordered(b - a):
            yield Pair(None, p, "added", ambiguous)


def _state(old: int, new: int, changed_ids: int) -> str:
    if not old:
        return "added"
    if not new:
        return "removed"
    if old == new:
        return "identity_only" if old & changed_ids else "unchanged"
    return "coverage_changed" if old & new else "moved"


class BranchScope:
    def __init__(self, snapshot: Snapshot, branches: tuple[Package | None, ...]):
        self.snapshot = snapshot
        self.scope = snapshot.packages - {snapshot.root}
        self.branches = branches
        self.masks = branch_masks(snapshot.graph, self.scope, branches)

    def via(self, package: Package, *, include: int = -1) -> Iterator[Package]:
        for i in bit_indices(self.masks.get(package, 0) & include):
            branch = self.branches[i]
            if branch is not None:
                yield branch

    def witnesses(self, packages: Iterable[Package], limit: int | None, *,
                  only: dict[str, int] | None = None) -> dict:
        """Use a separate path budget for each side, independent of the row budget."""
        paths = []
        total = 0
        for p in packages:
            include = only.get(p.name, 0) if only is not None else -1
            count = (self.masks.get(p, 0) & include).bit_count()
            total += count
            if not count or (limit is not None and len(paths) >= limit):
                continue
            remaining = None if limit is None else limit - len(paths)
            examples = branch_paths(self.snapshot.graph, self.snapshot.root, p,
                                    self.scope, self.via(p, include=include), remaining)
            paths.extend(examples["paths"])
        return {"total": total, "paths": paths, "omitted": total - len(paths)}


class BranchIndex:
    """One branch alignment and two reachability indexes per comparison."""

    def __init__(self, delta: Comparison):
        self.pairs = list(_pairs(delta))
        self.left = BranchScope(delta.before, tuple(p.before for p in self.pairs))
        self.right = BranchScope(delta.after, tuple(p.after for p in self.pairs))


def _totals(rows: list[dict], buckets: Counter) -> None:
    for (old, new), count in buckets.items():
        for key, mask in (("before", old), ("after", new)):
            exclusive = mask.bit_count() == 1
            for i in bit_indices(mask):
                rows[i][key + "_total"] += count
                if exclusive:
                    rows[i][key + "_exclusive"] += count
        for i in bit_indices(new & ~old):
            rows[i]["gained"] += count
        for i in bit_indices(old & ~new):
            rows[i]["lost"] += count


def branch_report(delta: Comparison, limit: int | None, trace: set[str], *,
                  index: BranchIndex | None = None) -> dict:
    if delta.before.root is None or delta.after.root is None:
        raise InputError("--by-branch requires --root")
    if limit is not None and limit < 1:
        raise InputError("the branch comparison limit must be positive")
    index = index or BranchIndex(delta)
    pairs, left, right = index.pairs, index.left, index.right
    changed_ids = sum(1 << i for i, pair in enumerate(pairs) if pair.match == "unique_name")
    ambiguous = sum(1 << i for i, pair in enumerate(pairs) if pair.ambiguous)
    buckets = Counter()
    by_state = {state: [] for state in STATES}
    for p in ordered(left.scope | right.scope):
        old, new = left.masks.get(p, 0), right.masks.get(p, 0)
        buckets[old, new] += 1
        by_state[_state(old, new, changed_ids)].append(p)
    branches = [pair.row() for pair in pairs]
    _totals(branches, buckets)
    changes, targets = [], []
    total = 0
    for state, group in by_state.items():
        if state == "unchanged":
            continue
        total += len(group)
        for p in group:
            if p.name in trace:
                targets.append(p)
            if limit is not None and len(changes) >= limit:
                continue
            affected = (left.masks.get(p, 0) | right.masks.get(p, 0)) & ambiguous
            changes.append({
                "package": p.record(), "state": state, "ambiguous": bool(affected),
                "before": records(left.via(p)), "after": records(right.via(p)),
            })
    result = {
        "before": len(left.scope), "after": len(right.scope), "limit": limit,
        "branches": branches, "counts": {k: len(v) for k, v in by_state.items()},
        "changes": {"total": total, "omitted": total - len(changes), "rows": changes},
    }
    if trace:
        result["witnesses"] = {"before": left.witnesses(targets, limit),
                               "after": right.witnesses(targets, limit)}
    return result
