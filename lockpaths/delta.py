"""View a two-snapshot dependency comparison as a directed union graph."""

from __future__ import annotations

from collections import Counter, defaultdict

from .comparison import Comparison
from .diagram import render_dot
from .graph import Edge
from .model import InputError, Lockfile, Package, ordered
from .review_format import history_caption


def _seeds(delta: Comparison) -> set[Package]:
    changed = delta.added | delta.removed | delta.roles | delta.checksums
    for edges in (delta.added_edges, delta.removed_edges):
        for parent, child in edges:
            changed.update((parent, child))
    if delta.before.root != delta.after.root:
        changed.update(root for root in (delta.before.root, delta.after.root) if root is not None)
    return changed


def _expand(seeds: set[Package], edges: set[Edge], context: int) -> set[Package]:
    """Find nearby consumers and dependencies, respecting both original scopes."""
    if context == 0 or not seeds:
        return seeds
    adjacent = defaultdict(set)
    for parent, child in edges:
        adjacent[parent].add(child)
        adjacent[child].add(parent)
    visible = set(seeds)
    frontier = seeds
    for _ in range(context):
        frontier = {q for p in frontier for q in adjacent[p] if q not in visible}
        if not frontier:
            break
        visible.update(frontier)
    return visible


def _state(item, added: set, removed: set) -> str:
    if item in added:
        return "added"
    return "removed" if item in removed else "unchanged"


def graph_diff(
    old: Lockfile, new: Lockfile, old_root: Package | None = None,
    new_root: Package | None = None, *, context: int | None = 0,
) -> dict:
    """Return the induced directed union around changes. None shows the full union."""
    if context is not None and context < 0:
        raise InputError("expected nonnegative context")
    return comparison_graph(Comparison(old, new, old_root, new_root), context=context)


def comparison_graph(delta: Comparison, *, context: int | None) -> dict:
    """Build the same graph for callers with a shared comparison."""
    packages = delta.before.packages | delta.after.packages
    edges = delta.before.edges | delta.after.edges
    seeds = _seeds(delta)
    visible = packages if context is None else _expand(seeds, edges, context)
    nodes = ordered(packages)
    ids = {p: f"n{i}" for i, p in enumerate(nodes)}
    variants = Counter((p.name, p.version) for p in nodes)
    selected = [
        {
            "id": ids[p], **p.record(), "state": _state(p, delta.added, delta.removed),
            "role_before": delta.before.role(p), "role_after": delta.after.role(p),
            "role_changed": p in delta.roles, "checksum_changed": p in delta.checksums,
            "source_variant": variants[p.name, p.version] > 1, "context_only": p not in seeds,
        }
        for p in nodes if p in visible
    ]
    shown = [(p, q) for p, q in edges if p in visible and q in visible]
    shown.sort(key=lambda pair: (pair[0].order(), pair[1].order()))
    return {
        **delta.summary(), "context": context, "nodes": selected,
        "edges": [{"from": ids[p], "to": ids[q],
                   "state": _state((p, q), delta.added_edges, delta.removed_edges)}
                  for p, q in shown],
        "omitted_packages": len(packages) - len(selected),
        "omitted_edges": len(edges) - len(shown),
    }


def _node(node: dict) -> dict[str, str]:
    heading = f"{node['name']}@{node['version']}"
    source = node["source"] or "local"
    label = [heading]
    if node["source_variant"]:
        label.append(source)
    tags = []
    if node["state"] != "unchanged":
        tags.append(node["state"])
    before, after = node["role_before"], node["role_after"]
    if before == after == "root":
        tags.append("root")
    elif before == "root":
        tags.append("old root")
    elif after == "root":
        tags.append("new root")
    if node["role_changed"]:
        tags.append(f"{before} to {after}")
    if node["checksum_changed"]:
        tags.append("checksum changed")
    if tags:
        label.append(" / ".join(tags))

    if node["state"] == "added":
        colors = ("#D8F5EB", "#11735B", "#105641")
    elif node["state"] == "removed":
        colors = ("#FEE7DF", "#BA4726", "#842914")
    elif tags and tags != ["root"]:
        colors = ("#FFF2CC", "#AD731B", "#704608")
    elif tags:
        colors = ("#173753", "#173753", "#FFFFFF")
    else:
        colors = ("#FFFFFF", "#90A3B6", "#203248")
    return {
        "label": "\n".join(label), "tooltip": f"{heading}::{source}",
        "fillcolor": colors[0], "color": colors[1], "fontcolor": colors[2],
        "style": "rounded,filled,dashed" if node["state"] == "removed" else "rounded,filled",
    }


def _edge(edge: dict) -> dict[str, str]:
    if edge["state"] == "unchanged":
        return {"color": "#8295A9", "tooltip": "unchanged"}
    added = edge["state"] == "added"
    color = "#10725C" if added else "#B94523"
    return {"label": edge["state"], "fontcolor": color, "color": color,
            "style": "solid" if added else "dashed", "penwidth": "2"}


def diff_dot(data: dict) -> str:
    counts = data["counts"]
    if data["changed"]:
        caption = (f"Packages  +{counts['added']}  -{counts['removed']}     |     "
                   f"Edges  +{counts['edges_added']}  -{counts['edges_removed']}")
        if data["omitted_packages"]:
            caption += f"     |     {data['omitted_packages']} unchanged packages hidden"
    else:
        caption = "No changes in the selected snapshots"
    if data.get("from_history"):
        caption = history_caption(data) + "\n" + caption
    return render_dot(data, _node, _edge, caption=caption)
