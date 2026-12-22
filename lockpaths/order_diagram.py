"""Dependency-first component diagrams with exact chain participation."""

from __future__ import annotations

from collections import Counter

from .diagram import render_dot
from .graph import decimal_count
from .model import InputError, Lockfile, Package, ordered
from .order import ChainSelection, OrderGraph


def _membership(selection: ChainSelection):
    # Count prefixes in topological order. Only reachable nodes may start a
    # qualifying continuation, especially when a slack target is requested.
    prefixes = Counter(selection.starts)
    nodes, links = {}, {}
    for key in reversed(selection.dag.consumer_first):
        if key not in prefixes:
            continue
        total = prefixes[key]
        nodes[key] = total * selection.suffix_count(key)
        for user in selection.following(key):
            prefixes[user] += total
            links[key, user] = total * selection.suffix_count(user)
    return nodes, links


def order_diagram(graph: Lockfile, root: Package | None = None, *, target: Package | None = None,
                  hide_context: bool = False) -> dict:
    """Count group and link use across global or target-constrained longest chains."""
    dag = OrderGraph(graph, root)
    if target is not None and target not in dag.owner:
        raise InputError("the order target is outside the selected scope")
    focus = dag.owner.get(target)
    selection = ChainSelection(dag, focus)
    shares, link_shares = _membership(selection)
    multiplicity = Counter((dag.owner[d], user)
                           for p, user in dag.owner.items() for d in graph.dependencies[p]
                           if user != dag.owner[d])

    def status(count):
        return {"selected": count > 0, "every_chain": count == selection.total,
                "chain_count": decimal_count(count)}

    # Keep source variants distinguishable even when --hide-context removes
    # every other package with the same name and version from the drawing.
    names = Counter((p.name, p.version) for p in dag.owner)
    seen = Counter()
    variants = {}
    for p in ordered(dag.owner):
        key = p.name, p.version
        seen[key] += 1
        variants[p] = seen[key] if names[key] > 1 else 0
    nodes, edges = [], []
    for g, members in dag.members.items():
        if hide_context and g not in shares:
            continue
        nodes.append({
            "id": f"g{g}", "group_id": g, "members": [p.record() for p in members],
            "variant_indices": [variants[p] for p in members],
            "cyclic": g in dag.cyclic, "internal_edges": dag.internal[g],
            "layer": dag.layer[g], "slack": dag.slack[g], "latest_layer": dag.layer[g] + dag.slack[g],
            "root": g == dag.owner.get(root), "target": g == focus, **status(shares.get(g, 0)),
        })
        for user in dag.users[g]:
            if hide_context and (g, user) not in link_shares:
                continue
            edges.append({"from": f"g{g}", "to": f"g{user}", "package_links": multiplicity[g, user],
                          **status(link_shares.get((g, user), 0))})
    return {
        **dag.summary(), "diagram": True, "direction": "dependency_to_consumer",
        "target": target.record() if target else None, "hide_context": hide_context,
        "chain_count": decimal_count(selection.total), "chain_length": selection.length,
        "nodes": nodes, "edges": edges,
    }


def _short(value: str, length: int) -> str:
    return value if len(value) <= length else value[:length-3] + "..."


def order_dot(data: dict) -> str:
    total = data["chain_count"]
    compact = len(data["edges"]) <= 32

    def node_style(node):
        title = f"#{node['group_id']}   /   Layer {node['layer']}"
        if node["cyclic"]:
            title += "   /   Cycle"
        lines = [title]
        members = list(zip(node["members"], node["variant_indices"], strict=True))
        members.sort(key=lambda item: (item[0] != data["target"], item[0] != data["root"]))
        for p, variant in members[:4]:
            selected = [role for role in ("root", "target") if p == data[role]]
            prefix = (" + ".join(selected) + "  ") if selected and len(members) > 1 else ""
            lines.append(prefix + _short(f"{p['name']}@{p['version']}", 62))
            if variant or (selected and p["source"]):
                origin = _short(p["source"] or "local", 62)
                lines.append(f"source {variant} / {origin}" if variant else origin)
        if len(node["members"]) > 4:
            lines.append(f"+ {len(node['members']) - 4} more in cycle")
        tags = []
        if node["root"]:
            tags.append("root")
        if node["target"]:
            tags.append("target")
        if node["every_chain"]:
            tags.append("every chain")
            style = dict(fillcolor="#EDE6FF", color="#6746AB", fontcolor="#39246C")
        elif node["selected"]:
            tags.append(f"{node['chain_count']}/{total} chains" if len(total) <= 6 else "on some chains")
            style = dict(fillcolor="#DAF4ED", color="#167363", fontcolor="#0A554B")
        else:
            tags.append("context")
            style = dict(fillcolor="#F2F5F8", color="#94A3B8", fontcolor="#384F66")
        if node["slack"]:
            tags.append(f"slack {node['slack']}")
        if node["target"]:
            style.update(fillcolor="#163B58", color="#163B58", fontcolor="#FFFFFF", penwidth="2.4")
        if node["cyclic"]:
            style.update(peripheries="2")
        lines.append(" / ".join(tags))
        return {"label": "\n".join(lines), **style}

    def edge_style(edge):
        labels = []
        if edge["every_chain"]:
            style = dict(color="#6746AB", penwidth="3", fontcolor="#502D91")
            labels.append("every chain")
        elif edge["selected"]:
            style = dict(color="#147D75", penwidth="2.3", fontcolor="#00635C")
            if len(total) <= 6:
                labels.append(f"{edge['chain_count']}/{total}")
        else:
            style = dict(color="#889EB2", fontcolor="#526B7D", style="dashed")
        if edge["package_links"] > 1:
            labels.append(f"{edge['package_links']} links")
        if labels and compact:
            style["label"] = "\n".join(labels)
        return style

    number = total if len(total) <= 16 else f"{total[:6]}... ({len(total)} digits)"
    noun = "chain" if total == "1" else "chains"
    target = data["target"]
    focus = f" through {_short(target['name'], 48)}@{_short(target['version'], 24)}" if target else ""
    unit = "group" if data["chain_length"] == 1 else "groups"
    caption = (f"Dependencies first     |     {number} longest {noun}{focus}     |     "
               f"{data['chain_length']} {unit} per chain")
    return render_dot(data, node_style, edge_style, caption=caption, rank_key="layer")
