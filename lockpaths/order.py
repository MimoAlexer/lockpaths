"""Dependency-first layers and exact longest-chain counts on the component DAG."""

from __future__ import annotations

from bisect import bisect_right
from collections import Counter
from itertools import accumulate
from typing import Callable, Iterable, Iterator

from .graph import decimal_count, scope_of, strong_components
from .model import InputError, Lockfile, OptionError, Package, ordered
from .stats import is_cyclic


def _longest(sequence: Iterable[int], neighbors: dict[int, tuple[int, ...]]):
    """A group with no earlier neighbor forms one chain of length one."""
    length, ways = {}, {}
    for key in sequence:
        adjacent = neighbors[key]
        best = max((length[n] for n in adjacent), default=0)
        length[key] = best + 1
        ways[key] = sum(ways[n] for n in adjacent if length[n] == best) if adjacent else 1
    return length, ways


class OrderGraph:
    """A vertex per strongly connected component, with parallel links collapsed."""

    def __init__(self, graph: Lockfile, root: Package | None):
        self.root = root
        scope = scope_of(graph, root)
        components = list(strong_components(graph, scope))
        groups = sorted(components, key=lambda group: min(p.order() for p in group))
        self.members = {i: ordered(g) for i, g in enumerate(groups, 1)}
        self.owner = {p: i for i, group in self.members.items() for p in group}
        self.cyclic = {i for i, g in enumerate(groups, 1) if is_cyclic(graph, g)}
        self.internal = Counter()
        self.edge_count = 0
        deps = {i: set() for i in self.members}
        users = {i: set() for i in self.members}
        for p, key in self.owner.items():
            for q in graph.dependencies[p]:
                self.edge_count += 1
                other = self.owner[q]
                if key == other:
                    self.internal[key] += 1
                else:
                    deps[key].add(other)
                    users[other].add(key)
        self.deps = {i: tuple(sorted(values)) for i, values in deps.items()}
        self.users = {i: tuple(sorted(values)) for i, values in users.items()}
        # Kosaraju yields consumer before dependency. Numeric display IDs
        # instead follow package order, independent of traversal tie breaks.
        topological = [self.owner[next(iter(group))] for group in components]
        self.consumer_first = topological
        self.layer, self.prefixes = _longest(reversed(topological), self.deps)
        self.height, self.suffixes = _longest(topological, self.users)
        self.depth = max(self.layer.values())
        self.total = sum(self.prefixes[i] for i in self.members if self.layer[i] == self.depth)
        self.slack = {i: self.depth - self.height[i] - self.layer[i] + 1 for i in self.members}
        self.through = {i: 0 if self.slack[i] else self.prefixes[i] * self.suffixes[i]
                        for i in self.members}

    def row(self, key: int, *, summary: bool = False) -> dict:
        through = self.through[key]
        data = {
            "group_id": key, "member_count": len(self.members[key]), "cyclic": key in self.cyclic,
            "internal_edges": self.internal[key], "layer": self.layer[key],
            "latest_layer": self.layer[key] + self.slack[key], "slack": self.slack[key],
            "dependency_count": len(self.deps[key]), "consumer_count": len(self.users[key]),
            "longest_through": decimal_count(through),
            "critical": bool(through), "mandatory": through == self.total,
        }
        if not summary:
            data.update(members=[p.record() for p in self.members[key]],
                        dependencies=list(self.deps[key]), consumers=list(self.users[key]))
        return data

    def chain(self, key: int | None = None) -> list[int]:
        """Construct a longest chain optionally constrained to pass through key."""
        if key is None:
            key = next(i for i in self.members if self.height[i] == self.depth)
        chain = [key]
        while self.deps[chain[-1]]:
            current = chain[-1]
            chain.append(next(d for d in self.deps[current] if self.layer[d] == self.layer[current] - 1))
        chain.reverse()
        while self.users[chain[-1]]:
            current = chain[-1]
            chain.append(next(p for p in self.users[current] if self.height[p] == self.height[current] - 1))
        return chain

    def summary(self) -> dict:
        widths = Counter(self.layer.values())
        return {
            "root": self.root.record() if self.root else None, "package_count": len(self.owner),
            "group_count": len(self.members), "cyclic_group_count": len(self.cyclic),
            "edge_count": self.edge_count, "group_edge_count": sum(map(len, self.deps.values())),
            "layer_count": self.depth, "peak_width": max(widths.values()),
            "longest_count": decimal_count(self.total),
            "critical_group_count": sum(v > 0 for v in self.through.values()),
            "mandatory_group_count": sum(v == self.total for v in self.through.values()),
        }


class ChainSelection:
    """A shared dependency-first traversal for indexed pages and diagrams."""

    def __init__(self, dag: OrderGraph, target: int | None):
        self.dag = dag
        self.target = target
        self.total, self.length = dag.total, dag.depth
        self.toward = Counter()
        if target is None:
            self.starts = tuple(g for g in dag.members if dag.height[g] == self.length)
            return

        self.total = dag.prefixes[target] * dag.suffixes[target]
        self.length -= dag.slack[target]
        # Include all suffix choices in each block on the way to the target.
        # This prevents longer routes bypassing a slack group from leaking in.
        self.toward[target] = dag.suffixes[target]
        for g in dag.consumer_first:
            if g in self.toward:
                for d in dag.deps[g]:
                    if dag.layer[d] + 1 == dag.layer[g]:
                        self.toward[d] += self.toward[g]
        self.starts = tuple(g for g in dag.members if g in self.toward and dag.layer[g] == 1)

    def following(self, current: int | None) -> tuple[int, ...]:
        """Eligible next choices after a qualifying prefix, in numeric ID order."""
        if current is None:
            return self.starts
        dag = self.dag
        if current in self.toward and current != self.target:
            return tuple(u for u in dag.users[current]
                         if u in self.toward and dag.layer[u] == dag.layer[current] + 1)
        return tuple(u for u in dag.users[current] if dag.height[u] + 1 == dag.height[current])

    def suffix_count(self, key: int) -> int:
        return self.toward.get(key, self.dag.suffixes[key])

    def options(self, current: int | None, shared: bool) -> Iterator[tuple[int, bool, int]]:
        """Each choice specifies a group, prefix state and number of completions."""
        for g in self.following(current):
            yield g, shared, self.suffix_count(g)


def chain_page(selection: ChainSelection, offset: int, limit: int) -> dict:
    """Index blocks of equal-prefix chains. Only visit blocks used by this page."""
    if type(offset) is not int or offset < 0:
        raise OptionError("expected a nonnegative chain offset")
    if type(limit) is not int or not 1 <= limit <= 1000:
        raise OptionError("expected a chain limit from 1 to 1000")
    dag, total, length = selection.dag, selection.total, selection.length
    blocks = {}

    def choices(current, shared):
        key = current, shared
        if key not in blocks:
            items = tuple(selection.options(current, shared))
            blocks[key] = items, tuple(accumulate(size for _, _, size in items))
        return blocks[key]

    paths = []
    end = min(offset + limit, total)
    for rank in range(offset, end):
        path = []
        group, shared = None, True
        for _ in range(length):
            items, ends = choices(group, shared)
            index = bisect_right(ends, rank)
            if index:
                rank -= ends[index - 1]
            group, shared, _ = items[index]
            path.append(group)
        paths.append(path)
    shown = sorted({g for path in paths for g in path})
    return {
        "chain_length": length, "chain_count": decimal_count(total), "chains": paths,
        "offset": decimal_count(offset), "limit": limit,
        "next_offset": decimal_count(end) if end < total else None,
        "chain_groups": [
            {"group_id": g, "members": [p.record() for p in dag.members[g]],
             "cyclic": g in dag.cyclic, "layer": dag.layer[g]} for g in shown
        ],
    }


def dependency_order(graph: Lockfile, root: Package | None = None, *, target: Package | None = None,
                     layer: int | None = None, critical: bool = False, summary: bool = False,
                     chains: bool = False, offset: int | None = None,
                     limit: int | None = None) -> dict:
    """Group packages by earliest layer, including all members of every cycle."""
    if not chains and (offset is not None or limit is not None):
        raise OptionError("--offset and --limit require --chains")
    if chains:
        if summary or layer is not None or critical:
            raise OptionError("--chains cannot be combined with --summary, --layer or --critical")
    if summary and (layer is not None or critical):
        raise OptionError("--summary omits the groups selected by --layer or --critical")
    dag = OrderGraph(graph, root)
    if layer is not None and (type(layer) is not int or not 1 <= layer <= dag.depth):
        raise OptionError(f"select an order layer from 1 to {dag.depth}")
    result = dag.summary()
    key = None
    if not (summary or chains):
        keys = [i for i in dag.members if (layer is None or dag.layer[i] == layer)
                and (not critical or dag.through[i])]
        keys.sort(key=dag.layer.get)
        result.update(groups=[dag.row(i) for i in keys], longest_chain=dag.chain(),
                      selected_layer=layer, critical_only=critical)
    if target is not None:
        if target not in dag.owner:
            raise InputError("the order target is outside the selected scope")
        key = dag.owner[target]
        focus = {
            "target": target.record(), **dag.row(key, summary=summary or chains),
            "max_length": dag.depth - dag.slack[key],
            "max_count": decimal_count(dag.prefixes[key] * dag.suffixes[key]),
        }
        if not (summary or chains):
            focus["chain"] = dag.chain(key)
        result["focus"] = focus
    if chains:
        result.update(chain_page(ChainSelection(dag, key), 0 if offset is None else offset,
                                 10 if limit is None else limit))
    return result


def order_lines(data: dict, label: Callable[[dict], str]) -> Iterator[str]:
    def sequence(ids):
        return " -> ".join(f"#{i}" for i in ids)

    yield f"Dependency order | {label(data['root'])}"
    yield (f"{data['package_count']} packages | {data['group_count']} groups | "
           f"{data['layer_count']} layers | widest layer {data['peak_width']}")
    yield (f"Longest chains {data['longest_count']} | critical groups {data['critical_group_count']} "
           f"| mandatory groups {data['mandatory_group_count']}")
    cycles = data["cyclic_group_count"]
    if cycles:
        noun = "cyclic group has" if cycles == 1 else "cyclic groups have"
        yield f"{cycles} {noun} no internal dependency order."
    if data.get("critical_only") or data.get("selected_layer"):
        filters = []
        if data.get("critical_only"):
            filters.append("critical only")
        if data.get("selected_layer"):
            filters.append(f"layer {data['selected_layer']}")
        yield f"Showing {len(data['groups'])} of {data['group_count']} groups ({', '.join(filters)})"
    layer = None
    for group in data.get("groups", ()):
        if group["layer"] != layer:
            layer = group["layer"]
            yield f"Layer {layer}"
        names = ", ".join(map(label, group["members"]))
        status = " | cycle" if group["cyclic"] else ""
        if group["mandatory"]:
            status += " | on every longest chain"
        elif group["critical"]:
            status += f" | on {group['longest_through']} of {data['longest_count']} longest chains"
        else:
            status += f" | slack {group['slack']}"
        yield f"  #{group['group_id']}  {names}{status}"
    if "longest_chain" in data and data.get("selected_layer") is None:
        yield "One longest chain, dependencies first"
        yield "  " + sequence(data["longest_chain"])
    if "focus" in data:
        if data.get("critical_only") or data.get("selected_layer"):
            yield "Target (full scope)"
        f = data["focus"]
        yield (f"{label(f['target'])} | group #{f['group_id']} | earliest {f['layer']} | "
               f"latest {f['latest_layer']} | slack {f['slack']}")
        yield f"  On {f['longest_through']} of {data['longest_count']} longest chains in scope"
        yield f"  Longest through this group | length {f['max_length']} | count {f['max_count']}"
        if "chain" in f and not (data.get("critical_only") or data.get("selected_layer")):
            yield "  " + sequence(f["chain"])
    if "chains" in data:
        selection = f" through #{data['focus']['group_id']}" if "focus" in data else ""
        yield (f"Longest chains{selection}, dependencies first | length {data['chain_length']} | "
               f"showing {len(data['chains'])} of {data['chain_count']} | offset {data['offset']}")
        for chain in data["chains"]:
            yield "  " + sequence(chain)
        if data["next_offset"] is not None:
            yield f"Next page with --offset {data['next_offset']}"
        if data["chain_groups"]:
            yield "Groups on this page"
            for group in data["chain_groups"]:
                names = ", ".join(map(label, group["members"]))
                status = " | cycle" if group["cyclic"] else ""
                yield f"  #{group['group_id']}  {names}{status}"
