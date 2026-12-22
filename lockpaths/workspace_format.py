"""Text presentation of per-application scope and role changes."""

from __future__ import annotations

from typing import Callable, Iterator


def indexes(values: list[int]) -> str:
    return "[" + ",".join(map(str, values)) + "]" if values else "-"


def roles(row: dict) -> str:
    return " ".join(token + indexes(row[k]) for k, token in
                    (("direct_in", "D"), ("transitive_in", "T")) if row[k]) or "-"


def state_label(change: dict) -> str:
    state = change["state"].replace("_", " ")
    if change["checksum_changed"] and change["state"] != "checksum_only":
        state += ", checksum"
    return state


def _size(side: dict | None) -> str:
    if side is None:
        return "not selected"
    return f"{side['direct']} direct, {side['transitive']} transitive, {side['edges']} edges"


def workspace_diff_lines(data: dict, label: Callable[[dict], str]) -> Iterator[str]:
    counts, roots = data["counts"], data["roots"]
    yield (f"Applications changed: {counts['roots_changed']} of {len(roots)} | "
           f"distinct dependencies {counts['before']} -> {counts['after']}")
    for index, row in enumerate(roots):
        a, b = row["before"], row["after"]
        left = label(a["root"]) if a else "-"
        right = label(b["root"]) if b else "-"
        heading = left if left == right else f"{left} -> {right}"
        yield f"  [{index}] {heading}  ({'changed' if row['changed'] else 'unchanged'})"
        stats = _size(a)
        if _size(b) != stats:
            stats += " -> " + _size(b)
        yield f"    {stats}"
        if row["changed"]:
            c = row["counts"]
            yield (f"    dependencies -{c['removed']} +{c['added']} | roles {c['role_changes']} | "
                   f"edges -{c['edges_removed']} +{c['edges_added']} | checksums {c['checksum_changes']}")
    yield (f"Added {counts['added']} | removed {counts['removed']} | moved {counts['moved']} | "
           f"coverage changed {counts['coverage_changed']} | links changed {counts['edges_changed']}")
    yield (f"Same users | roles changed {counts['role_changed']} | checksum only {counts['checksum_only']} | "
           f"unchanged {counts['unchanged']}")
    for key, title in (("dependencies", "Dependency changes"), ("edges", "Link changes")):
        section = data.get(key)
        if not section or not section["total"]:
            continue
        yield f"{title} ({section['total']})"
        if key == "dependencies":
            yield "  D = direct, T = transitive, [n] = application index, - = unused"
        for change in section["rows"]:
            if key == "dependencies":
                state = state_label(change)
                yield (f"  {label(change['package'])}  {roles(change['before'])} -> "
                       f"{roles(change['after'])}  ({state})")
            else:
                yield (f"  {label(change['from'])} -> {label(change['to'])}  "
                       f"used by {indexes(change['before'])} -> {indexes(change['after'])}")
        if section["omitted"]:
            yield f"  {section['omitted']} more (use --limit all)"
    for trace in data.get("traces", []):
        yield f"Trace {trace['name']}"
        for i, pair in enumerate(trace["roots"]):
            for side in ("before", "after"):
                matches = pair[side]
                prefix = f"  [{i}] {side}  "
                if not matches:
                    yield prefix + ("not selected" if matches is None else "no matching route")
                else:
                    for match in matches:
                        path = " -> ".join(map(label, match["path"]))
                        yield prefix + f"{path}  ({match['role']})"
