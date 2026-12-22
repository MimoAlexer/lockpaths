"""Compare explicitly selected roots in one resolution without guessing membership."""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Iterable

from .graph import bit_indices, distances, path_records, records
from .model import InputError, Lockfile, Package, ordered, valid_name


def workspace(
    graph: Lockfile, roots: Iterable[Package], *, summary: bool = False, trace: Iterable[str] = (),
) -> dict:
    selected = list(dict.fromkeys(roots))
    if len(selected) < 2:
        raise InputError("workspace needs at least two distinct --root selectors")
    names = list(dict.fromkeys(trace))
    if not all(valid_name(name) for name in names):
        raise InputError("--trace expects a bare package name")
    wanted = {name: ordered(graph.by_name.get(name, [])) for name in names}
    traces = {name: [] for name in names}
    consumers, direct = defaultdict(int), defaultdict(int)
    root_rows = []
    for i, root in enumerate(selected):
        parents = {}
        depth = distances(root, graph.dependencies, parents=parents if names else None)
        bit = 1 << i
        direct_count = 0
        for p, d in depth.items():
            if d == 0:
                continue
            consumers[p] |= bit
            if d == 1:
                direct[p] |= bit
                direct_count += 1
        root_rows.append({
            "root": root.record(), "direct": direct_count,
            "transitive": len(depth) - direct_count - 1, "exclusive": 0,
        })
        for name, targets in wanted.items():
            entries = [
                {**p.record(), "role": ("root", "direct", "transitive")[min(depth[p], 2)],
                 "distance": depth[p], "path": path_records(root, p, parents)}
                for p in targets if p in depth
            ]
            traces[name].append({"root": root.record(), "packages": entries})

    outside = graph.dependencies.keys() - consumers.keys() - set(selected)
    groups = Counter()
    uses_by_name = defaultdict(set)
    rows = []
    mixed = 0
    for p in ordered(consumers):
        owners = consumers[p]
        uses_by_name[p.name].add(owners)
        count = owners.bit_count()
        if count == 1:
            sharing = "exclusive"
            root_rows[owners.bit_length() - 1]["exclusive"] += 1
        elif count == len(selected):
            sharing = "common"
        else:
            sharing = "partial"
        groups[sharing] += 1
        direct_mask = direct.get(p, 0)
        transitive_mask = owners ^ direct_mask
        if direct_mask and transitive_mask:
            mixed += 1
        if not summary:
            rows.append({
                "package": p.record(), "sharing": sharing,
                "direct_in": list(bit_indices(direct_mask)),
                "transitive_in": list(bit_indices(transitive_mask)),
            })
    # If every ID with this name is used by the same roots, the nonempty
    # per-root sets of versions and sources must all be identical.
    variants = [name for name, masks in uses_by_name.items() if len(masks) > 1]
    result = {
        "roots": root_rows,
        "counts": {
            "dependencies": len(consumers), "common": groups["common"],
            "partial": groups["partial"], "exclusive": groups["exclusive"],
            "mixed_roles": mixed, "outside": len(outside), "variant_names": len(variants),
        },
        "variant_names": variants,
    }
    if not summary:
        result.update(dependencies=rows, outside=records(outside))
    if names:
        result["traces"] = [{"name": name, "roots": traces[name]} for name in names]
    return result
