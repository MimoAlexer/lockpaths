"""Render order comparisons for the terminal and Markdown reviews."""

from __future__ import annotations

from typing import Callable, Iterator

FIELD_NAMES = {"members": "group membership", "cyclic": "cycle", "layer": "layer",
               "slack": "slack", "longest_through": "chain count", "mandatory": "on every chain"}


def _position(point):
    if point is None:
        return "absent"
    parts = [f"layer {point['layer']}", f"slack {point['slack']}"]
    if point["cyclic"]:
        parts.append("self-loop" if point["member_count"] == 1 else f"cycle of {point['member_count']}")
    count = point["longest_through"]
    status = count + (" chain" if count == "1" else " chains")
    parts.append(status + " (all)" if point["mandatory"] else status)
    return ", ".join(parts)


def order_diff_lines(data: dict, label: Callable[[dict], str], *, markdown: bool = False) -> Iterator[str]:
    a, b = data["before"], data["after"]
    arrow = " → " if markdown else " -> "
    sep = "  ·  " if markdown else " | "
    if markdown:
        yield ""
        yield "## Dependency order"
        yield ""
        yield "| Build | Layers | Groups | Cycles | Longest chains | Groups on every chain |"
        yield "| --- | ---: | ---: | ---: | ---: | ---: |"
        for side, point in (("Before", a), ("After", b)):
            yield (f"| {side} | {point['layer_count']} | {point['group_count']} | "
                   f"{point['cyclic_group_count']} | {point['longest_count']} | "
                   f"{point['mandatory_group_count']} |")
        yield ""
    else:
        yield sep.join(("Dependency order", f"layers {a['layer_count']} -> {b['layer_count']}",
                        f"groups {a['group_count']} -> {b['group_count']}",
                        f"longest chains {a['longest_count']} -> {b['longest_count']}"))
    yield sep.join((f"Longest chains lost {data['lost']}", f"retained {data['retained']}",
                    f"gained {data['gained']}"))
    if data["roots_aligned"]:
        if markdown:
            yield ""
        yield "The selected roots share a position in the order comparison."
    elif a["root"] != b["root"] and a["root"] and b["root"]:
        if markdown:
            yield ""
        yield "A selected root occurs in the other scope. Group matching uses exact package IDs."
    if markdown:
        yield ""
    states = data["states"]
    yield "Package positions" + sep + sep.join(f"{k} {n}" for k, n in states.items() if n)
    if not data["changed"]:
        if markdown:
            yield ""
        yield "Dependency positions and longest chains are unchanged."

    for key in ("changes", "traced"):
        if key not in data or not data[key]["total"]:
            continue
        section = data[key]
        heading = "Changed positions" if key == "changes" else "Global longest chains containing traced packages"
        if markdown:
            yield ""
            yield "### " + heading
            yield ""
            if key == "changes":
                yield "| Package | Change | Before | After | Changed fields |"
                yield "| --- | --- | --- | --- | --- |"
            else:
                yield "| Package | Position | Lost | Retained | Gained |"
                yield "| --- | --- | ---: | ---: | ---: |"
        else:
            yield heading
        for row in section["rows"]:
            before, after = row["before"], row["after"]
            name = label((before or after)["package"])
            if before and after and before["package"] != after["package"]:
                name += arrow + label(after["package"])
            state = row["state"]
            if key == "traced":
                if markdown:
                    yield (f"| {name} | {state} | {row['lost']} | {row['retained']} | "
                           f"{row['gained']} |")
                else:
                    yield (f"  {name} | position {state} | lost {row['lost']} | "
                           f"retained {row['retained']} | gained {row['gained']}")
                continue
            fields = ", ".join(FIELD_NAMES[f] for f in row["fields"])
            if markdown:
                yield (f"| {name} | {state} | {_position(before)} | {_position(after)} | "
                       f"{fields or 'membership'} |")
            else:
                note = f" ({fields})" if fields else ""
                yield f"  {name} | {state}{note} | {_position(before)} -> {_position(after)}"
        if section["omitted"]:
            if markdown:
                yield ""
            noun = "row" if section["omitted"] == 1 else "rows"
            yield f"{section['omitted']} more {noun} (use --limit all)"



def order_history_lines(data: dict, label: Callable[[dict], str]) -> Iterator[str]:
    def change(row):
        aligned = " | roots aligned" if row["roots_aligned"] else ""
        return (f"positions changed {row['position_changes']} | longest chains "
                f"lost {row['lost']} | retained {row['retained']} | gained {row['gained']}{aligned}")

    yield "Dependency order across builds"
    for point in data["snapshots"]:
        yield (f"  [{point['index']}] layers {point['layer_count']} | groups {point['group_count']} | "
               f"longest chains {point['longest_count']} | on every chain {point['mandatory_group_count']}")
    for row in data["transitions"]:
        yield f"  [{row['from']} -> {row['to']}] " + change(row)
    totals = data["totals"]
    yield (f"Steps with order changes {data['changed_steps']} | "
           f"longest chains lost {totals['lost']} | gained {totals['gained']}")
    yield "First to last | " + change(data["net"])
    yield f"Continuous longest chains {data['continuous']} | restored {data['restored']}"
    if data["returned_to_baseline"]:
        yield "The last build restored the original dependency positions and longest chains."
    elif not data["changed"] and data["net"]["changed"]:
        yield "Adjacent comparisons were unchanged. The endpoints use a different root match."
    events = data["events"]
    if data["names"]:
        yield f"Matching package events {events['matching']} of {events['total']}"
    else:
        yield f"Package events {events['total']}"
    for row in events.get("rows", ()):
        old, new = row["before"], row["after"]
        name = label((old or new)["package"])
        if old and new and old["package"] != new["package"]:
            name += " -> " + label(new["package"])
        state = row["state"] if row["state"] != "unchanged" else "position unchanged"
        yield (f"  [{row['from']} -> {row['to']}] {name} | {state} | "
               f"{_position(old)} -> {_position(new)}")
        yield f"    Global chains lost {row['lost']} | retained {row['retained']} | gained {row['gained']}"
    if "rows" in events and events["omitted"]:
        noun = "event" if events["omitted"] == 1 else "events"
        yield f"{events['omitted']} more {noun} (use --limit all)"

