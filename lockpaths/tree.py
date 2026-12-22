"""Deterministic, nonrecursive dependency trees that show every link once."""

from __future__ import annotations

from typing import Callable, Iterator

from .graph import distances, scope_of
from .model import InputError, Lockfile, Package


def tree(
    graph: Lockfile, root: Package | None, *, invert: Package | None = None,
    depth: int | None = None, limit: int | None = None,
) -> dict:
    if invert is not None:
        scope = scope_of(graph, root)
        if invert not in scope:
            raise InputError("reverse tree target is outside this root")
        start = invert
        edges = {p: tuple(q for q in graph.parents[p] if q in scope) for p in scope}
    else:
        start = root or graph.root(None)
        root = start
        edges = graph.dependencies
    parents = {}
    reached = distances(start, edges, parents=parents)
    edge_count = sum(len(edges[p]) for p in reached)
    pending = [(start, None, 0, True)]
    shown, ancestors, stack, rows = set(), set(), [], []
    while pending and (limit is None or len(rows) < limit):
        current, parent, level, last = pending.pop()
        while len(stack) > level:
            ancestors.remove(stack.pop())
        if parent is None:
            kind = "root"
        elif current in ancestors:
            kind = "cycle"
        elif parents[current] != parent:
            kind = "shared"
        else:
            kind = "package"
        expandable = kind in ("package", "root")
        hidden = 0
        if expandable and edges[current]:
            if depth is not None and level >= depth:
                hidden = len(edges[current])
            else:
                ancestors.add(current)
                stack.append(current)
                for index, child in enumerate(reversed(edges[current])):
                    pending.append((child, current, level + 1, index == 0))
        shown.add(current)
        rows.append({
            "package": current.record(), "parent": parent.record() if parent else None,
            "depth": level, "kind": kind, "last": last, "hidden_children": hidden,
        })
    omitted = edge_count - len(rows) + 1
    return {
        "direction": "reverse" if invert else "forward",
        "root": root.record() if root else None, "start": start.record(),
        "package_count": len(reached), "edge_count": edge_count,
        "rows": rows, "truncated": omitted > 0,
        "omitted_edges": omitted, "omitted_packages": len(reached) - len(shown),
    }


def tree_lines(
    report: dict, label: Callable[[dict], str], *, ascii_only: bool = False,
) -> Iterator[str]:
    branch, end, trunk = ("|-- ", "\\-- ", "|   ") if ascii_only else ("├── ", "└── ", "│   ")
    if report["direction"] == "reverse":
        yield "Reverse dependencies (children are consumers)"
    # One continuation flag per indentation level suffices. The parent IDs
    # in the structured report are for readers that reconstruct the tree.
    guides = []
    for row in report["rows"]:
        level = row["depth"]
        prefix = ""
        if level:
            del guides[level - 1:]
            prefix = "".join(guides) + (end if row["last"] else branch)
            guides.append("    " if row["last"] else trunk)
        note = ""
        if row["kind"] in ("cycle", "shared"):
            note = f" [{row['kind']}]"
        elif row["hidden_children"]:
            note = f" [hidden links: {row['hidden_children']}]"
        yield prefix + label(row["package"]) + note
    if report["truncated"]:
        yield (f"Tree truncated. Links omitted: {report['omitted_edges']} | "
               f"unseen packages: {report['omitted_packages']}. Adjust --depth or --limit.")
