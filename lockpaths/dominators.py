"""All single-package disconnections via the rooted dominator tree."""

from __future__ import annotations

from itertools import islice

from .graph import Adjacency, Edge, distances, path_records, records
from .model import InputError, Lockfile, Package, ordered


def _preorder(root: Package, edges: Adjacency):
    """Produce genuine depth-first preorder, numbering the root one."""
    # Slot zero is a null link. Its dummy package is never visited.
    vertex = [root, root]
    index = {root: 1}
    parent = [0, 0]
    stack = [(1, iter(edges[root]))]
    while stack:
        source, neighbors = stack[-1]
        child = next(neighbors, None)
        if child is None:
            stack.pop()
        elif child not in index:
            index[child] = len(vertex)
            vertex.append(child)
            parent.append(source)
            stack.append((index[child], iter(edges[child])))
    return vertex, index, parent


def immediate_dominators(
    root: Package, forward: Adjacency, reverse: Adjacency,
) -> dict[Package, Package]:
    """Map each reachable non-root ID to its closest strict dominator.

    Iterative Lengauer–Tarjan with simple linking and path compression.
    The insertion order is DFS preorder, with each dominator before its children.
    """
    vertex, index, parent = _preorder(root, forward)
    size = len(vertex)
    semi = list(range(size))
    label = semi.copy()
    ancestor = [0] * size
    result = [0] * size
    waiting: list[list[int]] = [[] for _ in range(size)]

    def evaluate(v: int) -> int:
        # The current forest root is excluded from a nontrivial path minimum.
        # Compress from the top down so each parent's best label is available.
        if not ancestor[ancestor[v]]:
            return label[v]
        chain = []
        u = v
        while ancestor[ancestor[u]]:
            chain.append(u)
            u = ancestor[u]
        for u in reversed(chain):
            a = ancestor[u]
            if semi[label[a]] < semi[label[u]]:
                label[u] = label[a]
            ancestor[u] = ancestor[a]
        return label[v]

    # In reverse DFS order, every already-linked subtree has its semidominator.
    for w in range(size - 1, 1, -1):
        for p in reverse[vertex[w]]:
            v = index.get(p)
            if v is not None:
                semi[w] = min(semi[w], semi[evaluate(v)])
        waiting[semi[w]].append(w)
        ancestor[w] = parent[w]
        for v in waiting[parent[w]]:
            u = evaluate(v)
            result[v] = u if semi[u] < semi[v] else parent[w]
        waiting[parent[w]].clear()

    # A provisional ID other than the semidominator refers to an earlier
    # vertex whose immediate dominator has already been finalized.
    for w in range(2, size):
        if result[w] != semi[w]:
            result[w] = result[result[w]]
    return {vertex[i]: vertex[result[i]] for i in range(2, size)}


class DominatorTree:
    """Preorder intervals support constant-time subtree size and containment."""

    def __init__(self, root: Package, forward: Adjacency, reverse: Adjacency):
        self.root = root
        self.parent = immediate_dominators(root, forward, reverse)
        children: dict[Package, list[Package]] = {root: []}
        for p, parent in self.parent.items():
            children[parent].append(p)
            children[p] = []
        self.order: list[Package] = []
        self.start: dict[Package, int] = {}
        self.size: dict[Package, int] = {}
        pending = [root]
        while pending:
            p = pending.pop()
            self.start[p] = len(self.order)
            self.order.append(p)
            self.size[p] = 1
            pending.extend(reversed(children[p]))
        for p in reversed(self.parent):
            self.size[self.parent[p]] += self.size[p]

    def descendants(self, p: Package) -> list[Package]:
        start = self.start[p]
        return self.order[start + 1:start + self.size[p]]

    def ancestors(self, p: Package) -> list[Package]:
        result = []
        while p != self.root:
            p = self.parent[p]
            result.append(p)
        result.reverse()
        return result

    def dominates(self, a: Package, b: Package) -> bool:
        """Does every path to b visit a? Both endpoints must be reachable."""
        return self.start[a] <= self.start[b] < self.start[a] + self.size[a]

    def bridges(self, reverse: Adjacency) -> dict[Edge, int]:
        """For each reachability bridge, count all packages it disconnects."""
        bridges = {}
        for child in self.parent:
            # The first visit to child must arrive from outside its subtree.
            # Back edges and self-loops can never serve as that first entry.
            sole_parent = None
            for p in reverse[child]:
                if p not in self.start or self.dominates(child, p):
                    continue
                if sole_parent is not None:
                    break
                sole_parent = p
            else:
                if sole_parent is not None:
                    bridges[sole_parent, child] = self.size[child]
        return bridges


def bypass_path(graph: Lockfile, root: Package, edge: Edge) -> list[dict]:
    """Find a shortest surviving route for a link already known to have a bypass."""
    source, child = edge
    forward = dict(graph.dependencies)
    forward[source] = tuple(q for q in forward[source] if q != child)
    parents = {}
    distances(root, forward, parents=parents)
    return path_records(root, child, parents)


def _edge_report(
    graph: Lockfile, root: Package, tree: DominatorTree, depth: dict[Package, int],
    edge: Edge | None, limit: int | None,
) -> dict:
    if edge is not None:
        source, child = edge
        if source not in depth or child not in depth:
            raise InputError("edge outside the selected root")
        if child not in graph.dependencies[source]:
            raise InputError(f"no edge from {source.selector} to {child.selector}")

    losses = tree.bridges(graph.parents)
    total = sum(len(graph.dependencies[p]) for p in depth)
    ranked = sorted(losses, key=lambda e: (-losses[e], e[0].order(), e[1].order()))
    cap = total if limit is None else min(limit, total)
    # At most V-1 bridges need sorting. Stream zero-loss links in package
    # order only when the display has room left, even in a dense graph.
    if len(ranked) < cap:
        zeroes = ((p, q) for p in ordered(depth) for q in graph.dependencies[p]
                  if (p, q) not in losses)
        ranked.extend(islice(zeroes, cap - len(ranked)))
    rows = [
        {"from": p.record(), "to": q.record(), "disconnected": losses.get((p, q), 0)}
        for p, q in ranked[:cap]
    ]
    report = {
        "root": root.record(), "mode": "edges", "dependencies": len(depth) - 1,
        "edges": total, "with_losses": len(losses), "rows": rows,
        "omitted": total - len(rows),
    }
    if edge is not None:
        after = alternate = None
        disconnected = []
        if edge in losses:
            disconnected = records([child, *tree.descendants(child)])
        else:
            # Only a focused, non-bridge link needs an additional traversal.
            alternate = bypass_path(graph, root, edge)
            after = len(alternate) - 1
        report["edge"] = {
            "from": source.record(), "to": child.record(),
            "before_distance": depth[child], "after_distance": after,
            "disconnected": disconnected, "alternate": alternate,
        }
    return report


def dominators(
    graph: Lockfile, root: Package, *, target: Package | None = None,
    limit: int | None = 20, edges: bool = False, edge: Edge | None = None,
) -> dict:
    if target is not None and (edges or edge is not None):
        raise InputError("--target cannot be combined with --edges or --edge")
    depth = distances(root, graph.dependencies)
    if target == root:
        raise InputError("select a dependency other than the root for --target")
    if target is not None and target not in depth:
        raise InputError(f"target outside the selected root: {target.selector}")
    tree = DominatorTree(root, graph.dependencies, graph.parents)
    if edges or edge is not None:
        return _edge_report(graph, root, tree, depth, edge, limit)
    ranked = ordered(tree.parent)
    ranked.sort(key=tree.size.get, reverse=True)
    rows = [
        {"package": p.record(), "immediate_dominator": tree.parent[p].record(),
         "disconnected": tree.size[p] - 1, "distance": depth[p]}
        for p in ranked[:limit]
    ]
    report = {
        "root": root.record(), "mode": "packages", "dependencies": len(ranked),
        "with_losses": sum(tree.size[p] > 1 for p in ranked),
        "rows": rows, "omitted": len(ranked) - len(rows),
    }
    if target is not None:
        report["target"] = {
            "package": target.record(),
            "ancestors": [p.record() for p in tree.ancestors(target)],
            "disconnected": records(tree.descendants(target)),
        }
    return report
