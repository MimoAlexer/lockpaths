"""Present the same cycle evidence in a terminal or a Markdown review."""

from __future__ import annotations

from typing import Callable, Iterator


def cycle_lines(data: dict, label: Callable[[dict], str], *, markdown: bool = False) -> Iterator[str]:
    joiner = " → " if markdown else " -> "
    sep = "  ·  " if markdown else " | "
    bullet = "- " if markdown else "  "
    if markdown:
        yield ""
        yield "## Cyclic dependencies"
        yield ""
    else:
        yield "Cyclic dependencies"
    a, b = data["before"], data["after"]
    packages, edges = data["packages"], data["edges"]
    yield sep.join((f"Groups {a['groups']} -> {b['groups']}",
                    f"Packages {a['packages']} -> {b['packages']} (-{packages['lost']}, +{packages['gained']})",
                    f"Links {a['edges']} -> {b['edges']} (-{edges['lost']}, +{edges['gained']})"))
    if markdown:
        yield ""
    if data["root_changed"]:
        if data["roots_aligned"]:
            yield "The selected roots share a position when comparing cycles."
        else:
            yield "A selected root occurs in the other scope. Cycle membership follows exact IDs."
        if markdown:
            yield ""
    changes = data["changes"]
    if data["changed"]:
        scope = " in scope" if data["rooted"] else ""
        yield (f"Existing links entering cycles {edges['became_cyclic']}, "
               f"leaving cycles {edges['ceased_cyclic']}. "
               f"Cyclic links{scope} added {edges['added']}, removed {edges['removed']}.")
        if markdown:
            yield ""
        yield sep.join(f"{key.capitalize()} {value}" for key, value in data["states"].items() if value)
        if data["names"]:
            if markdown:
                yield ""
            yield f"Traced changes {changes['matching']} of {changes['total']}"
    else:
        yield "No change to cyclic links."
    for row in changes["rows"]:
        if markdown:
            yield ""
        yield ("### " if markdown else "") + row["state"].capitalize()
        if markdown:
            yield ""
        for side in ("before", "after"):
            for group in row[side]:
                yield bullet + side.title() + " members " + ", ".join(map(label, group["members"]))
                yield bullet + side.title() + " example " + joiner.join(map(label, group["witness"]))
        for key, kept, edited in (("edges_lost", "Left cycle", "Removed"),
                                  ("edges_gained", "Entered cycle", "Added")):
            for edge in row[key]:
                action = kept if edge["existing"] else edited
                if data["rooted"] and not edge["parent_in_both"]:
                    action = "Parent left scope for" if key == "edges_lost" else "Parent entered scope for"
                yield bullet + action + " " + label(edge["from"]) + joiner + label(edge["to"])
    if changes["omitted"]:
        if markdown:
            yield ""
        yield f"More matching changes omitted {changes['omitted']}. Increase --limit or use --limit all."
    if "focus" in data:
        if markdown:
            yield ""
        yield ("### " if markdown else "") + "Cycles through traced packages"
        if markdown:
            yield ""
        for side, section in data["focus"].items():
            if not section["total"]:
                yield bullet + side.title() + " has no matching package in scope."
            for row in section["rows"]:
                path = row["witness"]
                example = joiner.join(map(label, path)) if path else label(row["package"]) + " is acyclic"
                yield bullet + side.title() + " " + example
            if section["omitted"]:
                yield bullet + side.title() + f" has {section['omitted']} more matches. Use --limit all."


def cycle_path_lines(data: dict, label: Callable[[dict], str]) -> Iterator[str]:
    yield f"Cycles through {label(data['anchor'])} | scope {label(data['root'])}"
    if "baseline_distance" in data:
        original = data["baseline_distance"]
        yield f"Original shortest cycle length {original if original is not None else 'none'}"
        for package in data["excluded_packages"]:
            yield "  Excluding " + label(package)
        for edge in data["excluded_edges"]:
            yield f"  Excluding {label(edge['from'])} -> {label(edge['to'])}"
    if "cut" in data:
        yield from _cycle_cut_lines(data, label)
        return
    if "branches" in data:
        branches = data["branches"]
        yield f"First hops with a return path {branches['reaching']} of {branches['total']}"
        for row in branches["rows"]:
            yield (f"  {label(row['branch'])}  length {row['distance']} "
                   f"(+{row['extra_hops']}) | shortest cycles {row['shortest_count']}")
    if "via" in data:
        shortest = data["unrestricted_distance"]
        best = shortest if shortest is not None else "none"
        yield f"Selected first hop {label(data['via'])} | shortest length across branches {best}"
    if data["distance"] is None:
        yield "No return path through this first hop." if "via" in data else "No return path."
        return
    yield f"Shortest cycles {data['shortest_count']} | length {data['distance']}"
    if data.get("alternatives"):
        extra = data["max_extra_hops"]
        bound = f" up to length {data['distance'] + extra}" if extra is not None else ""
        yield "Simple cycles in increasing length order" + bound
    else:
        yield f"Offset {data['offset']}"
    for path in data["paths"]:
        yield f"  [length {len(path) - 1}] " + " -> ".join(map(label, path))
    if not data["paths"]:
        yield "  No cycles at this offset."
    if data.get("next_offset") is not None:
        yield f"Continue with --offset {data['next_offset']}."
    elif data["truncated"]:
        hint = "Increase --limit." if len(data["paths"]) < 1000 else "Reached the limit of 1000."
        yield "More eligible cycles exist. " + hint
    if data.get("mandatory") is not None:
        required = data["mandatory"]
        branch = " via " + label(data["via"]) if "via" in data else " through this package"
        scope = " after exclusions" if "baseline_distance" in data else ""
        yield f"On every cycle{branch}{scope}, including longer cycles"
        yield "  Intermediate packages " + (", ".join(map(label, required["packages"])) or "none")
        yield f"  Mandatory links ({len(required['edges'])})"
        for edge in required["edges"]:
            yield f"    {label(edge['from'])} -> {label(edge['to'])}"


def _cycle_cut_lines(data: dict, label: Callable[[dict], str]) -> Iterator[str]:
    unit = "links" if data["mode"] == "edges" else "intermediate packages"
    yield f"Maximum independent cycles {data['maximum']} | no shared {unit}"
    if not data["maximum"]:
        yield "No return path. The separating cut is empty."
        return
    for path in data["paths"]:
        yield "  " + " -> ".join(map(label, path))
    if data["omitted"]:
        yield f"  {data['omitted']} more (use --limit all)"
    cut = data["cut"]
    selection = "remaining " if "baseline_distance" in data else ""
    yield f"Minimum cut for all {selection}cycles through {label(data['anchor'])} ({cut['size']})"
    if data["mode"] == "packages" and data["self_loop"]:
        yield "  The self-loop has no intermediate package, so its link is included."
    for p in cut["packages"]:
        yield f"  Package  {label(p)}"
    for edge in cut["edges"]:
        yield f"  Link     {label(edge['from'])} -> {label(edge['to'])}"
