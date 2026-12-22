"""Turn the grouped review into readable comparisons while retaining exact endpoints."""

from __future__ import annotations

from typing import Callable, Iterator


def history_caption(data: dict) -> str:
    """Label the requested endpoints of a comparison, including reverse pairs."""
    scope = "saved selections" if data["capture_relative"] else "whole builds"
    return f"SQLite history | build {data['before_build']} to build {data['after_build']} | {scope}"


def alias_note(data: dict) -> str:
    if data.get("database_sources_aliased"):
        return "Source aliases match the saved history."
    return "Source aliases apply only to this comparison."


SECTIONS = {
    "direct": "Direct dependencies",
    "duplicates": "Duplicate version groups",
    "sources": "Sources at unchanged versions",
    "checksums": "Recorded checksums",
    "roles": "Direct and transitive roles",
    "packages": "Package identities by name",
    "relationships": "Consumer relationships",
}
STATES = {
    "added": "added",
    "removed": "removed",
    "target_changed": "dependency IDs changed",
    "consumer_changed": "consumer IDs changed",
    "both_changed": "both ID sets changed",
    "rewired": "same IDs, different links",
}


def cells(key: str, row: dict, label: Callable[[dict], str]) -> tuple[str, str, str, str]:
    """Return subject, before, after and an optional description of the change."""
    if key == "relationships":
        def links(side: str) -> str:
            return ", ".join(f"{label(e['from'])} -> {label(e['to'])}" for e in row[side])

        title = f"{row['consumer']} -> {row['dependency']}"
        return title, links("before"), links("after"), STATES[row["state"]]
    if key == "duplicates":
        return row["name"], ", ".join(row["before"]), ", ".join(row["after"]), row["state"]
    if key in ("roles", "checksums"):
        return label(row["package"]), row["before"] or "", row["after"] or "", ""
    name = row["name"]
    if key == "sources":
        name += "@" + row["version"]

    def describe(side: str) -> str:
        if key == "sources":
            return ", ".join(p["source"] or "local" for p in row[side])
        return ", ".join(map(label, row[side]))

    return name, describe("before"), describe("after"), ""


def review_lines(review: dict, label: Callable[[dict], str]) -> Iterator[str]:
    for key, title in SECTIONS.items():
        section = review[key]
        if section is None or not section["total"]:
            continue
        yield f"{title} ({section['total']})"
        for row in section["rows"]:
            subject, left, right, state = cells(key, row, label)
            if state:
                subject += f"  [{state}]"
            if key == "relationships":
                yield f"  {subject}"
                yield f"    before  {left or '(none)'}"
                yield f"    after   {right or '(none)'}"
            else:
                yield f"  {subject}: {left or '(none)'} -> {right or '(none)'}"
        if section["omitted"]:
            yield f"  {section['omitted']} more (use --limit all)"
