"""Offline graph export. DOT and JSON share one directed graph description."""

from __future__ import annotations

from collections import Counter
import json
from typing import Callable, Iterable

from .graph import Edge, distances, edge_records, project, records, scope_of, version_sets
from .model import InputError, Lockfile, Package, ordered
from .routes import mandatory_on_path


def diagram(
    graph: Lockfile, root: Package | None = None, target: Package | None = None, *,
    avoid: Iterable[Package] = (), avoid_edges: Iterable[Edge] = (),
) -> dict:
    """Choose the original display scope before marking simulated changes."""
    skipped, blocked = set(avoid), set(avoid_edges)
    if root is None and (skipped or blocked):
        root = graph.root(None)
    if root in skipped:
        raise InputError("cannot exclude the selected root")
    scope = scope_of(graph, root)
    if target and target not in scope:
        raise InputError("target outside the selected root")
    visible = set(distances(target, graph.parents, scope)) if target else scope
    forward, reverse = project(graph, skipped, blocked, scope)
    parent = {}
    depth = distances(root, forward, parents=parent) if root else {}
    reachable = set(depth) if root else scope
    remaining = {}
    required, required_edges = set(), set()
    distance = None
    if root and target and target in reachable:
        remaining = distances(target, reverse, reachable)
        distance = depth[target]
        path = [target]
        while path[-1] != root:
            path.append(parent[path[-1]])
        vertices, links = mandatory_on_path(forward, list(reversed(path)))
        required, required_edges = set(vertices), set(links)

    # Assign stable local IDs in the complete snapshot before any filtering.
    ids = {p: f"n{i}" for i, p in enumerate(ordered(graph.dependencies))}
    versions = version_sets(scope)
    identities = Counter((p.name, p.version) for p in scope)
    retained = set()
    edges = []
    for p in ordered(visible):
        for child in graph.dependencies[p]:
            if child not in visible:
                continue
            edge = p, child
            if edge in blocked:
                state = "cut"
            elif p not in reachable or child not in reachable:
                state = "disconnected"
            else:
                state = "active"
            if state != "active" and child in reachable and child != root:
                retained.add(child)
            on_shortest = (
                state == "active" and distance is not None and child in remaining
                and depth[p] + 1 + remaining[child] == distance
            )
            edges.append({
                "from": ids[p], "to": ids[child], "state": state,
                "shortest": on_shortest, "mandatory": edge in required_edges,
            })

    nodes = []
    for p in ordered(visible):
        state = "active"
        if p in skipped:
            state = "excluded"
        elif p not in reachable:
            state = "disconnected"
        elif p in retained:
            state = "retained"
        nodes.append({
            **p.record(), "id": ids[p], "root": p == root, "target": p == target,
            "state": state, "mandatory": p in required,
            "multiple_versions": len(versions[p.name]) > 1,
            "source_variant": identities[p.name, p.version] > 1,
        })
    return {
        "root": root.record() if root else None,
        "target": target.record() if target else None,
        "distance": distance, "nodes": nodes, "edges": edges,
        "excluded_packages": records(skipped), "excluded_edges": edge_records(blocked),
    }


def _attributes(attributes: dict[str, str]) -> str:
    # No user-controlled names in DOT identifiers or attributes. Quoted strings
    # escape backslashes and quotes, including Graphviz's own \N substitutions.
    return ", ".join(f"{key}={json.dumps(value, ensure_ascii=False)}"
                     for key, value in attributes.items())


def _node(node: dict) -> dict[str, str]:
    heading = f"{node['name']}@{node['version']}"
    source = node["source"] or "local"
    lines = [heading]
    if node["source_variant"]:
        lines.append(source)
    tags = []
    style = {"fillcolor": "#FFFFFF", "color": "#94A3B8", "fontcolor": "#203248"}
    if node["multiple_versions"]:
        tags.append("multiple versions")
        style.update(fillcolor="#FFF5D8", color="#B68117", fontcolor="#734702")
    if node["mandatory"]:
        tags.append("on every route")
        style.update(fillcolor="#E9E4FF", color="#7455BE", fontcolor="#39246C")
    if node["root"]:
        tags.append("root")
        style.update(fillcolor="#173753", color="#173753", fontcolor="#FFFFFF")
    if node["target"]:
        tags.append("target")
        style.update(fillcolor="#176D70", color="#176D70", fontcolor="#FFFFFF")
    if node["state"] == "retained":
        tags.append("retained")
        style.update(fillcolor="#D6F4EA", color="#21765B", fontcolor="#134D40")
    elif node["state"] == "excluded":
        tags.append("excluded")
        style.update(fillcolor="#FEE3DA", color="#C1432A", fontcolor="#932B18",
                     penwidth="1.8", style="rounded,filled,dashed")
    elif node["state"] == "disconnected":
        tags.append("disconnected")
        style.update(fillcolor="#F1F4F7", color="#8594A6", fontcolor="#516074",
                     style="rounded,filled,dashed")
    if tags:
        lines.append(" / ".join(tags))
    return {"label": "\n".join(lines), "tooltip": f"{heading}::{source}", **style}


def _edge(edge: dict) -> dict[str, str]:
    if edge["state"] == "cut":
        return {"style": "dashed", "color": "#C1432A", "penwidth": "2",
                "label": "cut", "fontcolor": "#AA3A26"}
    if edge["state"] == "disconnected":
        return {"style": "dotted", "color": "#8594A6", "tooltip": "disconnected"}
    if edge["mandatory"]:
        return {"color": "#6746AB", "penwidth": "3", "tooltip": "every route"}
    if edge["shortest"]:
        return {"color": "#147D75", "penwidth": "2.4", "tooltip": "shortest route"}
    return {"color": "#677E94"}


def render_dot(
    data: dict, node_style: Callable[[dict], dict], edge_style: Callable[[dict], dict], *,
    caption: str | None = None, rank_key: str | None = None,
) -> str:
    """Format a diagram using styles supplied by each graph report."""
    lines = [
        "digraph lockpaths {",
        '  graph [rankdir=LR, bgcolor="white", nodesep="0.34", ranksep="0.62", '
        'pad="0.22", outputorder=edgesfirst];',
        '  node [shape=box, style="rounded,filled", fontname="DejaVu Sans", '
        'fontsize="11", penwidth="1.25", margin="0.16,0.10"];',
        '  edge [fontname="DejaVu Sans", fontsize="10", arrowsize="0.72", penwidth="1.25"];',
    ]
    if caption:
        style = {"label": caption, "fontname": "DejaVu Sans", "fontsize": "11",
                 "fontcolor": "#334D68", "labelloc": "t", "labeljust": "l"}
        lines.append(f"  graph [{_attributes(style)}];")
    for node in data["nodes"]:
        lines.append(f"  {node['id']} [{_attributes(node_style(node))}];")
    if rank_key is not None:
        levels = {}
        for node in data["nodes"]:
            levels.setdefault(node[rank_key], []).append(node["id"])
        for level in sorted(levels):
            if len(levels[level]) > 1:
                lines.append("  { rank=same; " + "; ".join(levels[level]) + "; }")
    for edge in data["edges"]:
        lines.append(f"  {edge['from']} -> {edge['to']} [{_attributes(edge_style(edge))}];")
    lines.append("}")
    return "\n".join(lines)


def dot(data: dict) -> str:
    """Emit Graphviz text. Rendering it is optional and external to the CLI."""
    return render_dot(data, _node, _edge)
