"""A stable picture of a package's original cyclic component and surviving returns."""

from __future__ import annotations

from collections import Counter
from typing import Iterable

from .cycle_paths import _prepare
from .diagram import render_dot
from .first_hop import restrict_first_hop
from .graph import (
    Edge, decimal_count, distances, edge_records, project, records, scope_of,
    shortest_suffixes, version_sets,
)
from .model import InputError, Lockfile, Package, ordered
from .routes import mandatory_on_path


def cycle_diagram(
    graph: Lockfile, anchor: Package, *, root: Package | None = None, via: Package | None = None,
    avoid: Iterable[Package] = (), avoid_edges: Iterable[Edge] = (),
) -> dict:
    """Keep the original SCC visible while computing paths on a split anchor."""
    split, skipped, blocked = _prepare(graph, anchor, root, avoid, avoid_edges)
    start = split.start
    if via is not None and via not in graph.dependencies[anchor]:
        raise InputError("--via must select a direct dependency of the cycle anchor")
    closure = scope_of(graph, anchor)
    visible = set(distances(anchor, graph.parents, closure))
    # Only in-scope edges can be removed. A return to a previously acyclic
    # anchor cannot be created by edge or package omissions.
    forward, reverse = project(split, skipped, {split.edge(e) for e in blocked}, closure | {start})
    if via is not None:
        forward, reverse = restrict_first_hop(start, via, forward, reverse)

    allowed = visible | {start}
    parent = {}
    depth = distances(start, forward, allowed, parents=parent)
    remaining = distances(anchor, reverse, allowed)
    distance = depth.get(anchor)
    prefix, suffix = {}, {}
    required, required_links = set(), set()
    if distance is not None:
        # Reverse BFS insertion order is preserved by this filter. Count each
        # shortest input prefix times every eligible return suffix at the join.
        reachable = {p: d for p, d in remaining.items() if p in depth}
        suffix = shortest_suffixes(forward, reachable, depth=depth, length=distance)
        prefix[start] = 1
        for p, d in depth.items():
            if p in suffix and p != start:
                prefix[p] = sum(prefix[q] for q in reverse[p] if q in prefix and depth[q] == d - 1)
        path = [anchor]
        while path[-1] != start:
            path.append(parent[path[-1]])
        mandatory, links = mandatory_on_path(forward, list(reversed(path)))
        required = set(mandatory)
        required_links = set(links)

    ids = {p: f"n{i}" for i, p in enumerate(ordered(graph.dependencies))}
    versions = version_sets(visible)
    identities = Counter((p.name, p.version) for p in visible)
    nodes, edges = [], []
    for p in ordered(visible):
        u = start if p == anchor else p
        state = "active"
        if p in skipped:
            state = "excluded"
        elif p != anchor and not (p in depth and p in remaining):
            state = "disconnected"
        count = prefix.get(u, 0) * suffix.get(u, 0)
        nodes.append({
            **p.record(), "id": ids[p], "anchor": p == anchor, "state": state,
            "from_anchor": depth.get(u), "to_anchor": remaining.get(p),
            "mandatory": p in required, "shortest": count > 0, "shortest_count": decimal_count(count),
            "multiple_versions": len(versions[p.name]) > 1,
            "source_variant": identities[p.name, p.version] > 1,
        })
        for q in graph.dependencies[p]:
            if q not in visible:
                continue
            if (p, q) in blocked:
                status = "cut"
            elif p in skipped or q in skipped:
                status = "excluded"
            elif p == anchor and via is not None and q != via:
                status = "other_branch"
            elif u not in depth or q not in remaining:
                status = "disconnected"
            else:
                status = "active"
            count = 0
            if status == "active" and depth[u] + 1 + remaining[q] == distance:
                count = prefix[u] * suffix[q]
            edges.append({
                "from": ids[p], "to": ids[q], "state": status, "return_link": q == anchor,
                "mandatory": (u, q) in required_links, "shortest": count > 0,
                "shortest_count": decimal_count(count),
            })
    return {
        "diagram": True, "anchor": anchor.record(), "root": root.record() if root else None,
        "via": via.record() if via else None,
        "distance": distance, "shortest_count": decimal_count(suffix.get(start, 0)),
        "nodes": nodes, "edges": edges, "excluded_packages": records(skipped),
        "excluded_edges": edge_records(blocked),
    }


def _count(value: str) -> str:
    return value if len(value) <= 16 else f"{value[:6]}... ({len(value)} digits)"


def _node(node: dict) -> dict:
    title = f"{node['name']}@{node['version']}"
    origin = node["source"] or "local"
    label = [title]
    if node["source_variant"]:
        label.append(origin)
    style = {"fillcolor": "#FFFFFF", "color": "#839AAF", "fontcolor": "#23445C"}
    if node["anchor"]:
        label.append("cycle anchor")
        style.update(fillcolor="#173753", color="#173753", fontcolor="#FFFFFF")
    elif node["state"] == "excluded":
        label.append("excluded")
        style.update(fillcolor="#FEE3DA", color="#BB442A", fontcolor="#862912",
                     style="rounded,filled,dashed")
    elif node["state"] == "disconnected":
        if node["from_anchor"] is None:
            label.append("disconnected" if node["to_anchor"] is None else "unreachable from anchor")
        else:
            label.append("no path back")
        style.update(fillcolor="#F1F4F7", color="#96A8B7", fontcolor="#516074",
                     style="rounded,filled,dashed")
    elif node["mandatory"]:
        label.append("on every cycle")
        style.update(fillcolor="#E9E4FF", color="#7455BE", fontcolor="#39246C")
    elif node["shortest"]:
        style.update(fillcolor="#E7F7F2", color="#147D75", fontcolor="#0C4E48")
    counts = _count(node["shortest_count"])
    return {"label": "\n".join(label), "tooltip": f"{title}::{origin} | shortest cycles {counts}", **style}


def _edge(edge: dict, total: str, compact: bool) -> dict:
    style = {"constraint": "false"} if edge["return_link"] else {}
    state = edge["state"]
    if state == "cut":
        style.update(style="dashed", color="#C1432A", penwidth="2", label="cut", fontcolor="#AA3A26")
    elif state == "other_branch":
        style.update(style="dashed", color="#9BAFC1", tooltip="outside selected first hop")
    elif state != "active":
        style.update(style="dotted", color="#9BAFC1", tooltip=state)
    elif edge["mandatory"]:
        style.update(color="#6746AB", penwidth="3.2", tooltip="every cycle")
        if compact:
            style.update(label="every cycle", fontcolor="#502D91")
    elif edge["shortest"]:
        count = edge["shortest_count"]
        style.update(color="#147D75", penwidth="2.4", tooltip="shortest cycles " + _count(count))
        if compact:
            style.update(label=f"{count}/{total}" if len(total) <= 6 else "shortest",
                         fontcolor="#00635C")
    else:
        style.update(color="#677E94", tooltip="component context")
    return style


def cycle_dot(data: dict) -> str:
    caption = "No return path"
    total = data["shortest_count"]
    if data["distance"] is not None:
        noun = "shortest cycle" if total == "1" else "shortest cycles"
        length = data["distance"]
        unit = "link" if length == 1 else "links"
        caption = f"{_count(total)} {noun} of {length} {unit}"
    if data["via"]:
        via = data["via"]
        caption += f"     |     Via  {via['name']}@{via['version']}"
        if via["source"] is not None:
            caption += f"::{via['source']}"
    compact = len(data["edges"]) <= 32
    if data["distance"] is not None:
        optional = any(e["shortest"] and not e["mandatory"] for e in data["edges"])
        if optional and compact and len(total) <= 6:
            caption += "     |     Fractions show each link's share of shortest cycles"
        elif not compact or len(total) > 6:
            caption += "     |     Purple for every cycle, teal for shortest cycles"
    return render_dot(data, _node, lambda edge: _edge(edge, data["shortest_count"], compact),
                      caption=caption)
