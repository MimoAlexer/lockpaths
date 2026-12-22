"""GitHub-flavored Markdown for comparing explicitly selected applications."""

from __future__ import annotations

from typing import Iterator

from .markdown import _id, literal
from .review_format import alias_note, history_caption
from .workspace_format import indexes, roles, state_label


def _name(side: dict | None) -> str:
    return literal(_id(side["root"])) if side else "Not selected"


def _metric(row: dict, field: str) -> str:
    def number(entry: dict | None) -> str:
        return str(entry[field]) if entry else "–"

    old, new = number(row["before"]), number(row["after"])
    return old if old == new else f"{old} → {new}"


def _roots(rows: list[dict]) -> Iterator[str]:
    yield "## Selected applications"
    yield ""
    yield "| ID | Before | After | Direct | Transitive | Edges |"
    yield "| ---: | --- | --- | ---: | ---: | ---: |"
    for i, row in enumerate(rows):
        stats = " | ".join(_metric(row, k) for k in ("direct", "transitive", "edges"))
        yield f"| {i} | {_name(row['before'])} | {_name(row['after'])} | {stats} |"
    if any(r["changed"] for r in rows):
        yield ""
        yield "### Application changes"
        yield ""
        yield "| ID | Root ID | Dependencies | Links | Role switches | Checksums |"
        yield "| ---: | --- | ---: | ---: | ---: | ---: |"
        for i, row in enumerate(rows):
            if row["changed"]:
                count = row["counts"]
                if row["before"] is None:
                    root = "New selection"
                elif row["after"] is None:
                    root = "Retired selection"
                else:
                    root = ("Changed" if row["before"]["root"] != row["after"]["root"]
                            else "Same")
                yield (f"| {i} | {root} | +{count['added']} / -{count['removed']} | "
                       f"+{count['edges_added']} / -{count['edges_removed']} | "
                       f"{count['role_changes']} | {count['checksum_changes']} |")


def _details(data: dict) -> Iterator[str]:
    for key, title in (("dependencies", "Dependency changes"), ("edges", "Link changes")):
        section = data.get(key)
        if not section or not section["total"]:
            continue
        yield ""
        yield f"## {title} ({section['total']})"
        yield ""
        if key == "dependencies":
            yield "D means direct and T means transitive. Brackets contain application IDs."
            yield ""
            yield "| Dependency | Before | After | Change |"
            yield "| --- | --- | --- | --- |"
        else:
            yield "The last two columns list the applications that reach each link."
            yield ""
            yield "| Consumer | Dependency | Before | After |"
            yield "| --- | --- | --- | --- |"
        for row in section["rows"]:
            if key == "dependencies":
                yield (f"| {literal(_id(row['package']))} | {literal(roles(row['before']))} | "
                       f"{literal(roles(row['after']))} | {state_label(row)} |")
            else:
                yield (f"| {literal(_id(row['from']))} | {literal(_id(row['to']))} | "
                       f"{literal(indexes(row['before']))} | {literal(indexes(row['after']))} |")
        if section["omitted"]:
            yield ""
            yield f"**Rows omitted** {section['omitted']}. Use `--limit all` for all rows."


def _traces(data: dict) -> Iterator[str]:
    for trace in data.get("traces", []):
        yield ""
        yield "## Trace " + literal(trace["name"])
        yield ""
        yield "| Application | Snapshot | Role | Shortest route |"
        yield "| ---: | --- | --- | --- |"
        for index, pair in enumerate(trace["roots"]):
            for side in ("before", "after"):
                matches = pair[side]
                if not matches:
                    reason = "Not selected" if matches is None else "No matching route"
                    yield f"| {index} | {side.title()} | – | {reason} |"
                else:
                    for entry in matches:
                        path = " → ".join(literal(_id(p)) for p in entry["path"])
                        yield f"| {index} | {side.title()} | {entry['role']} | {path} |"


def workspace_markdown(data: dict) -> str:
    counts = data["counts"]
    lines = [
        "# Cargo.lock workspace comparison", "",
        f"**Applications changed** {counts['roots_changed']} of {len(data['roots'])}  "
        f"**Distinct dependencies** {counts['before']} → {counts['after']}  "
        f"**Links changed** {counts['edges_changed']}", "",
        f"**Added** {counts['added']}  **Removed** {counts['removed']}  "
        f"**Moved** {counts['moved']}  **Coverage changed** {counts['coverage_changed']}", "",
        f"**Same users** · Role changes {counts['role_changed']} · "
        f"Checksum only {counts['checksum_only']} · Unchanged {counts['unchanged']}", "",
    ]
    if data.get("from_history"):
        lines[1:1] = ["", history_caption(data)]
    if data.get("sources_aliased"):
        lines.extend([alias_note(data), ""])
    lines.extend(_roots(data["roots"]))
    lines.extend(_details(data))
    lines.extend(_traces(data))
    return "\n".join(lines)
