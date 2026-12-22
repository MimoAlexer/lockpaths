"""Distinguish version groups, source twins, and the branches that reach them."""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Iterable

from .graph import bit_indices, branch_masks, distances, path_records, records, scope_of
from .model import InputError, Lockfile, Package, ordered, valid_name


def _overlaps(by_branch: dict[Package, list[Package]]) -> list[dict]:
    result = []
    for branch in ordered(by_branch):
        ids = by_branch[branch]
        if len(ids) > 1:
            # Each ID differs in version, source, or both. Insertion order is
            # package order, so the version lists retain SemVer precedence.
            counts = Counter(p.version for p in ids)
            result.append({
                "branch": branch.record(), "versions": list(counts),
                "source_variant_versions": [v for v, count in counts.items() if count > 1],
            })
    return result


def duplicates(
    graph: Lockfile, root: Package | None, *, explain: bool = False,
    names: Iterable[str] = (), limit: int = 20,
) -> dict:
    selected = dict.fromkeys(names)
    if not all(valid_name(name) for name in selected):
        raise InputError("--name expects a bare package name")
    parents = {}
    if explain:
        if root is None:
            raise InputError("--explain requires --root to select a starting package")
        depth = distances(root, graph.dependencies, parents=parents)
        scope = set(depth)
    else:
        scope = scope_of(graph, root)
    by_name: dict[str, list[Package]] = defaultdict(list)
    by_id: dict[tuple[str, str], list[Package]] = defaultdict(list)
    for p in ordered(scope):
        if not selected or p.name in selected:
            by_name[p.name].append(p)
            by_id[p.name, p.version].append(p)

    def details(group: list[Package]) -> list[dict]:
        return [
            {**p.record(), "required_by": records(q for q in graph.parents[p] if q in scope)}
            for p in group
        ]

    groups = []
    for name, packages in by_name.items():
        versions = list(dict.fromkeys(p.version for p in packages))
        if len(versions) > 1:
            groups.append({"name": name, "versions": versions, "packages": details(packages)})
    result = {
        "root": root.record() if root else None,
        "package_count": len(scope),
        "duplicates": groups,
        "source_variants": [
            {"name": name, "version": version, "packages": details(group)}
            for (name, version), group in by_id.items() if len(group) > 1
        ],
    }
    if selected:
        result["names"] = list(selected)
    if not explain:
        return result

    branches = graph.dependencies[root]
    candidates = {name: group for name, group in by_name.items() if len(group) > 1}
    masks = branch_masks(graph, scope - {root}, branches) if candidates else {}
    explanations = []
    total = 0
    for name, packages in candidates.items():
        rows = []
        via = defaultdict(list)
        for p in packages:
            hops = [branches[i] for i in bit_indices(masks.get(p, 0))]
            for branch in hops:
                via[branch].append(p)
            rows.append({
                **p.record(), "distance": depth[p],
                "role": ("root", "direct", "transitive")[min(depth[p], 2)],
                "branches": [q.record() for q in hops],
                "path": path_records(root, p, parents) if total < limit else None,
            })
            total += 1
        explanations.append({"name": name, "packages": rows, "overlaps": _overlaps(via)})
    result.update(explanations=explanations, omitted_paths=max(0, total - limit))
    return result
