"""Model removals within one existing resolution, without editing any file."""

from __future__ import annotations

from collections import defaultdict
from typing import Iterable

from .graph import (
    Adjacency, Edge, distances, edge_records, path_records, project, records, version_sets,
)
from .model import InputError, Lockfile, Package, ordered, version_key


def _stats(depth: dict[Package, int], edges: Adjacency, versions: dict[str, set[str]]) -> dict:
    direct = sum(d == 1 for d in depth.values())
    return {
        "packages": len(depth), "edges": sum(len(edges[p]) for p in depth),
        "direct": direct, "transitive": len(depth) - direct - 1,
        "duplicate_names": sum(len(values) > 1 for values in versions.values()),
    }


def simulate(
    graph: Lockfile, root: Package, *, avoid: Iterable[Package] = (),
    avoid_edges: Iterable[Edge] = (), limit: int = 20, summary: bool = False,
) -> dict:
    skipped, blocked = set(avoid), set(avoid_edges)
    if not skipped and not blocked:
        raise InputError("simulate requires at least one --avoid PACKAGE or --avoid-edge FROM TO")
    if root in skipped:
        raise InputError("cannot exclude the selected root")
    before = distances(root, graph.dependencies)
    forward, _ = project(graph, skipped, blocked, before)
    parents: dict[Package, Package] = {}
    after = distances(root, forward, parents=parents)
    lost = before.keys() - after.keys()
    old_versions, new_versions = version_sets(set(before)), version_sets(set(after))
    changed_names = sorted(
        name for name, versions in old_versions.items()
        if len(versions) > 1 and versions != new_versions.get(name, set())
    )
    # Retained dependencies with a lost incoming edge are the useful witnesses.
    # An entire disconnected cycle may still have incoming edges within itself.
    lost_parents: dict[Package, set[Package]] = defaultdict(set)
    for parent in before:
        for child in graph.dependencies[parent]:
            if child in after and child != root and (parent in lost or (parent, child) in blocked):
                lost_parents[child].add(parent)
    deeper = {p for p, depth in after.items() if depth != before[p]}
    redundant = {(p, q) for p, q in blocked if p in skipped or q in skipped}
    result = {
        "root": root.record(),
        "before": _stats(before, graph.dependencies, old_versions),
        "after": _stats(after, forward, new_versions),
        "excluded_packages": records(skipped),
        "excluded_edges": edge_records(blocked),
        "redundant_edges": edge_records(redundant),
        "counts": {
            "lost": len(lost), "excluded": len(skipped), "disconnected": len(lost - skipped),
            "retained": len(lost_parents),
            "lost_links_to_retained": sum(map(len, lost_parents.values())),
            "depth_changes": len(deeper), "duplicate_changes": len(changed_names),
        },
    }
    if summary:
        return result
    retained = sorted(lost_parents, key=lambda p: (after[p], p.order()))
    result.update(
        lost=[
            {**p.record(), "reason": "excluded" if p in skipped else "disconnected",
             "before_distance": before[p]}
            for p in ordered(lost)
        ],
        retained=[
            {**p.record(), "lost_parents": records(lost_parents[p]),
             "before_distance": before[p], "after_distance": after[p]}
            for p in retained
        ],
        paths=[path_records(root, p, parents) for p in retained[:limit]],
        truncated=len(retained) > limit, omitted=max(0, len(retained) - limit),
        depth_changes=[
            {"package": p.record(), "before": before[p], "after": after[p]}
            for p in ordered(deeper)
        ],
        duplicate_changes=[],
    )
    for name in changed_names:
        versions = new_versions.get(name, set())
        result["duplicate_changes"].append({
            "name": name, "before": sorted(old_versions[name], key=version_key),
            "after": sorted(versions, key=version_key),
            "status": "removed" if not versions else "resolved" if len(versions) == 1 else "reduced",
        })
    return result
