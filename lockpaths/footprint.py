"""Find the direct edges that bring each dependency into one root's scope."""

from __future__ import annotations

from collections import Counter
from typing import Iterable

from .graph import bit_indices, branch_masks, distances, scope_of
from .model import InputError, Lockfile, Package, ordered


def branch_paths(
    graph: Lockfile, root: Package, target: Package, scope: set[Package],
    branches: Iterable[Package], limit: int | None,
) -> dict:
    # One reverse traversal suffices for all branches, even when their best
    # routes to the same target have different lengths.
    toward = {}
    depth = distances(target, graph.parents, scope, parents=toward)
    contributing = ordered(branches)
    contributing.sort(key=depth.get)
    paths = []
    for start in contributing[:limit]:
        path = [root.record(), start.record()]
        while start != target:
            start = toward[start]
            path.append(start.record())
        paths.append(path)
    return {
        "package": target.record(), "branches": [p.record() for p in contributing],
        "paths": paths, "omitted": len(contributing) - len(paths),
    }


def footprint(
    graph: Lockfile, root: Package, *, summary: bool = False,
    target: Package | None = None, limit: int = 20,
) -> dict:
    """Count which dependencies a single root edge contributes and would lose."""
    scope = scope_of(graph, root) - {root}
    if target == root:
        raise InputError("the root is not a dependency of itself in a footprint")
    if target is not None and target not in scope:
        raise InputError(f"target outside the selected root: {target.selector}")

    branches = graph.dependencies[root]
    owners = branch_masks(graph, scope, branches)
    rows = [
        {"branch": p.record(), "total": 0, "exclusive": 0, "shared": 0,
         "retained": p == root or owners[p].bit_count() > 1}
        for p in branches
    ]
    exclusive = 0
    labels = {}
    for mask, count in Counter(owners.values()).items():
        category = "exclusive" if mask.bit_count() == 1 else "shared"
        if category == "exclusive":
            exclusive += count
        if not summary:
            labels[mask] = []
        for i in bit_indices(mask):
            rows[i]["total"] += count
            rows[i][category] += count
            if not summary:
                labels[mask].append(rows[i]["branch"])
    result = {
        "root": root.record(), "dependencies": len(scope),
        "exclusive": exclusive, "shared": len(scope) - exclusive,
        "branches": rows,
    }
    if not summary:
        result["packages"] = [
            {"package": p.record(), "branches": labels[owners[p]]} for p in ordered(scope)
        ]
    if target is not None:
        selected = (branches[i] for i in bit_indices(owners[target]))
        result["target"] = branch_paths(graph, root, target, scope, selected, limit)
    return result
