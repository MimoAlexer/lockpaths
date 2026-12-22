"""Track duplicate versions and same-version origins within aligned first hops."""

from __future__ import annotations

from collections import Counter
from itertools import groupby
from typing import TYPE_CHECKING

from .branch_diff import BranchIndex, BranchScope
from .graph import bit_indices
from .model import InputError, Package, ordered

if TYPE_CHECKING:
    from .comparison import Comparison


def _overlap(packages: list[Package], masks: dict[Package, int]) -> tuple[int, int]:
    """Bits seen under two versions and bits seen twice in one version."""
    any_version = multiple = twins = 0
    for _, ids in groupby(packages, key=lambda p: p.version):
        this_version = 0
        for package in ids:
            present = masks.get(package, 0)
            twins |= this_version & present
            this_version |= present
        multiple |= any_version & this_version
        any_version |= this_version
    return multiple, twins


def _totals() -> dict:
    return dict.fromkeys(("before", "after", "gained", "lost", "retained"), 0)


def _accumulate(counts: dict, before: int, after: int) -> None:
    counts["before"] += before.bit_count()
    counts["after"] += after.bit_count()
    counts["gained"] += (after & ~before).bit_count()
    counts["lost"] += (before & ~after).bit_count()
    counts["retained"] += (before & after).bit_count()


def _describe(side: BranchScope, index: int, packages: list[Package]) -> dict | None:
    branch = side.branches[index]
    if branch is None:
        return None
    bit = 1 << index
    reached = [p for p in packages if side.masks.get(p, 0) & bit]
    counts = Counter(p.version for p in reached)
    return {
        "branch": branch.record(), "packages": [p.record() for p in reached],
        "versions": list(counts), "source_twins": [version for version, n in counts.items() if n > 1],
    }


def _transition(before: int, after: int, bit: int) -> str:
    if before & bit:
        return "retained" if after & bit else "lost"
    return "gained" if after & bit else "none"


def coexistence_report(delta: Comparison, limit: int | None, trace: set[str], *,
                       index: BranchIndex | None = None) -> dict:
    """Count pairs of a first hop and a name, independent of display limits."""
    if not delta.before.root or not delta.after.root:
        raise InputError("--coexistence requires --root")
    if limit is not None and limit < 1:
        raise InputError("the coexistence comparison limit must be positive")
    index = index or BranchIndex(delta)
    left, right = index.left, index.right
    versions, sources = _totals(), _totals()
    total = names = changed_names = 0
    rows, targets = [], []
    focused: dict[str, int] = {}
    all_ids = ordered(left.scope | right.scope)
    for name, ids in groupby(all_ids, key=lambda p: p.name):
        group = list(ids)
        if len(group) < 2:
            continue
        old_v, old_s = _overlap(group, left.masks)
        new_v, new_s = _overlap(group, right.masks)
        relevant = old_v | old_s | new_v | new_s
        if not relevant:
            continue
        names += 1
        _accumulate(versions, old_v, new_v)
        _accumulate(sources, old_s, new_s)
        moved = 0
        for p in group:
            moved |= left.masks.get(p, 0) ^ right.masks.get(p, 0)
        changed = moved & relevant
        if not changed:
            continue
        changed_names += 1
        total += changed.bit_count()
        if name in trace:
            targets.extend(group)
            focused[name] = changed
        # Only expand individual branches for displayed changes. Totals
        # above remain exact even when millions of pairs share a mask.
        for i in bit_indices(changed):
            if limit is not None and len(rows) >= limit:
                break
            pair = index.pairs[i]
            rows.append({
                "name": name, "match": pair.match, "ambiguous": pair.ambiguous,
                "multi_version": _transition(old_v, new_v, 1 << i),
                "source_twins": _transition(old_s, new_s, 1 << i),
                "before": _describe(left, i, group), "after": _describe(right, i, group),
            })
    result = {
        "limit": limit, "names": names, "changed_names": changed_names,
        "multi_version": versions, "source_twins": sources,
        "changes": {"total": total, "rows": rows, "omitted": total - len(rows)},
    }
    if trace:
        result["witnesses"] = {
            "before": left.witnesses(targets, limit, only=focused),
            "after": right.witnesses(targets, limit, only=focused),
        }
    return result
