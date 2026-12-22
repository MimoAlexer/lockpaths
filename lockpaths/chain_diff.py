"""Seek individual lost, retained or gained longest dependency chains."""

from __future__ import annotations

from itertools import pairwise
from typing import Callable, Iterator

from .comparison import Comparison
from .graph import decimal_count
from .model import OptionError
from .order import ChainSelection, OrderGraph, chain_page
from .order_diff import OrderPair
from .review_format import alias_note, history_caption


class ChainDifference(ChainSelection):
    """Filter completions by whether their prefix remains in the common graph."""

    def __init__(self, pair: OrderPair, *, retained: bool):
        super().__init__(pair.before, None)
        self.pair = pair
        self.retained = retained
        self.total = pair.retained if retained else self.total - pair.retained

    def options(self, current: int | None, shared: bool) -> Iterator[tuple[int, bool, int]]:
        for g in self.following(current):
            # Once the prefix differs, later matching groups cannot restore it.
            intact = shared and (g in self.pair.common if current is None
                                 else (current, g) in self.pair.links)
            common = self.pair.suffixes[g] if intact else 0
            count = common if self.retained else self.suffix_count(g) - common
            if count:
                yield g, intact, count


def _explain(pair: OrderPair, page: dict) -> None:
    """Test witnesses against all opposite groups and links, including noncritical ones."""
    side, other, match = pair.before, pair.after, pair.match
    for row in page["chain_groups"]:
        if row["other_group_id"] is not None:
            continue
        missing, survivors = [], set()
        for package in side.members[row["group_id"]]:
            peer = other.root if pair.aligned and package == side.root else package
            if peer in other.owner:
                survivors.add(other.owner[peer])
            else:
                missing.append(package.record())
        row.update(missing_members=missing, other_group_ids=sorted(survivors))

    links = {(g, u) for g, users in other.users.items() for u in users}
    explanations = []
    for path in page["chains"]:
        unmatched = [g for g in path if g not in match]
        absent = [
            {"from": g, "to": u, "other_from": match[g], "other_to": match[u]}
            for g, u in pairwise(path)
            if g in match and u in match and (match[g], match[u]) not in links
        ]
        gap = None if unmatched or absent else other.depth - len(path)
        state = ("groups_changed" if unmatched else "links_changed" if absent
                 else "shorter" if gap else "retained")
        explanations.append({"state": state, "unmatched_groups": unmatched,
                             "missing_links": absent, "length_gap": gap})
    page["explanations"] = explanations


def chain_diff(delta: Comparison, *, kind: str = "lost", offset: int = 0, limit: int = 10,
               explain: bool = False) -> dict:
    """Compare exact group sequences. A retained example uses the earlier IDs."""
    if kind not in ("lost", "retained", "gained"):
        raise OptionError("expected lost, retained or gained")
    a = OrderGraph(delta.before.graph, delta.before.root)
    b = OrderGraph(delta.after.graph, delta.after.root)
    # For gained chains the later order is the enumeration side. Reversing
    # the pair keeps the same component bijection and retained count.
    pair = OrderPair(b, a) if kind == "gained" else OrderPair(a, b)
    page = chain_page(ChainDifference(pair, retained=kind == "retained"), offset, limit)
    for group in page["chain_groups"]:
        group["other_group_id"] = pair.match.get(group["group_id"])
    if explain:
        _explain(pair, page)
    return {
        "before": a.summary(), "after": b.summary(), "roots_aligned": pair.aligned,
        "changed": a.total != pair.retained or b.total != pair.retained,
        "lost": decimal_count(a.total - pair.retained), "retained": decimal_count(pair.retained),
        "gained": decimal_count(b.total - pair.retained), "kind": kind,
        "side": "after" if kind == "gained" else "before", **page,
    }


def _reasons(details: dict, other: str, markdown: bool) -> Iterator[str]:
    def quoted(value):
        return f"`{value}`" if markdown else value

    other = "the second build" if other == "after" else "the first build"
    if details["unmatched_groups"]:
        ids = ", ".join(quoted(f"#{g}") for g in details["unmatched_groups"])
        yield f"No equivalent group in {other} for {ids}."
    for link in details["missing_links"]:
        original = quoted(f"#{link['from']} -> #{link['to']}")
        peer = quoted(f"#{link['other_from']} -> #{link['other_to']}")
        yield f"Link {original} has no counterpart {peer} in {other}."
    if details["state"] == "shorter":
        gap = details["length_gap"]
        noun = "group" if gap == 1 else "groups"
        yield f"This sequence is present in {other}. Its longest chains have {gap} more {noun}."
    elif details["state"] == "retained":
        yield "The complete group sequence is longest in both builds."


def chain_diff_lines(data: dict, label: Callable[[dict], str], *, markdown=False) -> Iterator[str]:
    if markdown:
        yield "# Longest dependency chains"
        yield ""
        if data.get("from_history"):
            yield history_caption(data)
            yield ""
        if data.get("sources_aliased"):
            yield alias_note(data)
            yield ""
    divider = "  ·  " if markdown else " | "
    for side in ("before", "after"):
        point = data[side]
        root = label(point["root"]) if point["root"] else "whole file"
        yield divider.join((side.title(), root, f"{point['layer_count']} layers",
                            f"longest chains {point['longest_count']}"))
        if markdown:
            yield ""
    yield divider.join((f"Lost {data['lost']}", f"retained {data['retained']}", f"gained {data['gained']}"))
    if data["roots_aligned"]:
        if markdown:
            yield ""
        yield "Selected roots share a position when comparing groups."
    if markdown:
        yield ""
    yield ("## " if markdown else "") + data["kind"].title() + " chains"
    if markdown:
        yield ""
    yield divider.join((f"Group IDs from {data['side']}", f"length {data['chain_length']}",
                        f"showing {len(data['chains'])} of {data['chain_count']}",
                        f"offset {data['offset']}"))
    if markdown:
        yield ""
    if not data["chains"]:
        yield "No chains in this set." if data["chain_count"] == "0" else "No chains at this offset."
    other = "after" if data["side"] == "before" else "before"
    for index, path in enumerate(data["chains"]):
        numbers = " -> ".join(f"#{i}" for i in path)
        yield f"- `{numbers}`" if markdown else "  " + numbers
        if "explanations" in data:
            for reason in _reasons(data["explanations"][index], other, markdown):
                yield ("  - " if markdown else "    ") + reason
    if data["next_offset"] is not None:
        if markdown:
            yield ""
        arg = "--offset " + data["next_offset"]
        yield "Next page with " + (f"`{arg}`" if markdown else arg)
    if data["chain_groups"]:
        if markdown:
            yield ""
            yield f"| Group | Members | Earliest layer | Match in {other} |"
            yield "| --- | --- | ---: | --- |"
        else:
            yield "Groups on this page"
        for g in data["chain_groups"]:
            members = ", ".join(map(label, g["members"]))
            note = " (cycle)" if g["cyclic"] else ""
            peer = f"#{g['other_group_id']}" if g["other_group_id"] else "none"
            if markdown and g["other_group_id"]:
                peer = f"`{peer}`"
            if "missing_members" in g:
                notes = []
                if g["missing_members"]:
                    notes.append("absent " + ", ".join(map(label, g["missing_members"])))
                if g["other_group_ids"]:
                    ids = [f"#{i}" for i in g["other_group_ids"]]
                    notes.append("members in " + ", ".join(f"`{i}`" if markdown else i for i in ids))
                peer += " (" + ", ".join(notes) + ")"
            if markdown:
                yield f"| `#{g['group_id']}`{note} | {members} | {g['layer']} | {peer} |"
            else:
                yield f"  #{g['group_id']}{note}  {members} | layer {g['layer']} | {other} {peer}"

