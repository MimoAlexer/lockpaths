"""GitHub-flavored Markdown for manual review of two Cargo.lock snapshots."""

from __future__ import annotations

import re
from typing import Iterator

from .change_impact import reasons, root_note
from .cycle_format import cycle_lines
from .dominator_diff import EXPLANATIONS
from .review_format import SECTIONS, STATES, alias_note, cells, history_caption


def _span(value: str) -> str:
    if not value:
        return ""
    longest = max((len(m[0]) for m in re.finditer(r"`+", value)), default=0)
    fence = "`" * (longest + 1)
    # A Markdown parser removes one leading and trailing space from nonblank
    # span contents. Padding separates literal boundary backticks from fences.
    edges = value.startswith("`") or value.endswith("`")
    spaces = value.startswith(" ") and value.endswith(" ") and not value.isspace()
    pad = " " if edges or spaces else ""
    return fence + pad + value + pad + fence


def literal(value: str) -> str:
    """Keep pipe characters outside a table's code spans, including after backslashes."""
    if not value:
        return "(none)"
    return "&#124;".join(_span(fragment) for fragment in value.split("|"))


def _id(package: dict) -> str:
    return f"{package['name']}@{package['version']}::{package['source'] or 'local'}"


def _joined(packages: list[dict]) -> str:
    return ", ".join(literal(_id(p)) for p in packages) or "(none)"


def _header(data: dict) -> Iterator[str]:
    yield "# Cargo.lock comparison"
    if data.get("from_history"):
        yield ""
        yield history_caption(data)
    yield ""
    yield "**Changes detected.**" if data["changed"] else "**No changes.**"
    yield ""
    yield "| Snapshot | Selected root | Packages | Edges |"
    yield "| --- | --- | ---: | ---: |"
    for side in ("before", "after"):
        entry = data[side]
        scope = literal(_id(entry["root"])) if entry["root"] else "Whole file"
        yield f"| {side.title()} | {scope} | {entry['packages']} | {entry['edges']} |"
    yield ""
    count = data["counts"]
    yield (f"**Package IDs** +{count['added']} / -{count['removed']}  "
           f"**Edges** +{count['edges_added']} / -{count['edges_removed']}")
    yield ""
    yield (f"**Version sets changed** {count['version_changes']}  "
           f"**Role changes** {count['role_changes']}  "
           f"**Checksum changes** {count['checksum_changes']}")
    if data.get("sources_aliased"):
        yield ""
        yield alias_note(data)


def _edge_list(edges: list[dict]) -> str:
    return ", ".join(
        f"{literal(_id(edge['from']))} → {literal(_id(edge['to']))}" for edge in edges
    ) or "(none)"


def _section(key: str, section: dict) -> Iterator[str]:
    title = f"{SECTIONS[key]} ({section['total']})"
    folded = key in ("packages", "relationships")
    yield ""
    if folded:
        yield "<details>"
        yield f"<summary>{title}</summary>"
    else:
        yield f"## {title}"
    yield ""
    if key == "relationships":
        for row in section["rows"]:
            pair = literal(f"{row['consumer']} → {row['dependency']}")
            yield f"- {pair} ({STATES[row['state']]})"
            yield f"  - **Before** {_edge_list(row['before'])}"
            yield f"  - **After** {_edge_list(row['after'])}"
    else:
        yield "| Package | Before | After |"
        yield "| --- | --- | --- |"
        for row in section["rows"]:
            subject, before, after, state = cells(key, row, _id)
            suffix = f" ({state})" if state else ""
            yield f"| {literal(subject)}{suffix} | {literal(before)} | {literal(after)} |"
    if section["omitted"]:
        yield ""
        yield f"**Rows omitted** {section['omitted']}. Use `--limit all` to include every row."
    if folded:
        yield ""
        yield "</details>"


def _trace(trace: dict) -> Iterator[str]:
    yield ""
    yield "## Trace " + literal(trace["name"])
    for side in ("before", "after"):
        data = trace[side]
        yield ""
        yield f"**{side.title()}** ({data['state'].replace('_', ' ')})"
        yield ""
        for p in data["packages"]:
            if p["path"]:
                path = " → ".join(literal(_id(q)) for q in p["path"])
                yield f"- {path} ({p['role']}, depth {p['distance']})"
            else:
                yield "- " + literal(_id(p))
            yield "  - **Direct dependents** " + _joined(p["required_by"])
            yield "  - **Direct dependencies** " + _joined(p["dependencies"])
            if p["checksum"] is not None:
                yield "  - **Recorded checksum** " + literal(p["checksum"])
        if data["outside_scope"]:
            yield "- **Outside this root** " + _joined(data["outside_scope"])
    if trace["consumer_changes"]:
        yield ""
        yield "| Consumer | Before | After |"
        yield "| --- | --- | --- |"
        for row in trace["consumer_changes"]:
            yield (f"| {literal(_id(row['consumer']))} | {_joined(row['before'])} | "
                   f"{_joined(row['after'])} |")


def _consumer_changes(data: dict, target: str) -> list[str]:
    consumers = data["consumers"]
    lines = [
        "# Consumer routes to " + target, "",
        f"Origins {literal(consumers['origins'])}  ·  Changed consumers {consumers['changed']} "
        f"of {consumers['total']}", "",
        f"Lost {data['lost']}  ·  Retained {data['retained']}  ·  Gained {data['gained']}", "",
        "| Build | Scope | Target in scope | Consumers | Paths |",
        "| --- | --- | --- | ---: | ---: |",
    ]
    for side in ("before", "after"):
        point = data[side]
        scope = literal(_id(point["root"])) if point["root"] else "Whole file"
        present = "yes" if point["target_in_scope"] else "no"
        lines.append(f"| {side.title()} | {scope} | {present} | {point['consumer_count']} | {point['count']} |")
    if consumers.get("rows"):
        lines.extend(["", "## Consumers", "",
                      f"| Before | After | State | Lost | Retained | Gained | {data['kind'].title()} offset |",
                      "| --- | --- | --- | ---: | ---: | ---: | ---: |"])
        for row in consumers["rows"]:
            def name(side):
                return literal(_id(row[side]["package"])) if row[side] else "—"

            state = row["state"] + (" (root)" if row["selected_root"] else "")
            lines.append(f"| {name('before')} | {name('after')} | {state} | {row['lost']} | "
                         f"{row['retained']} | {row['gained']} | {row['offset'] or '—'} |")
    return lines


def path_markdown(data: dict) -> str:
    """Show exact route counts and one page of evidence."""
    target = literal(_id(data["target"]))
    if "after_target" in data:
        target += " (before) and " + literal(_id(data["after_target"])) + " (after)"
    if "consumers" in data:
        lines = _consumer_changes(data, target)
    else:
        lines = ["# Shortest routes to " + target, "",
                 f"**{data['state'].title()}**  ·  Lost {data['lost']}  ·  Retained {data['retained']}  ·  Gained {data['gained']}",
                 "", "| Build | Root | Depth | Paths |", "| --- | --- | ---: | ---: |"]
        for side in ("before", "after"):
            point = data[side]
            depth = point["distance"] or "—"
            lines.append(f"| {side.title()} | {literal(_id(point['root']))} | {depth} | {point['count']} |")
    if data.get("from_history"):
        lines[1:1] = ["", history_caption(data)]
    if data.get("target_changed"):
        lines.extend(["", "Paired targets differ. Retained paths show the earlier target."])
    lines.extend(["", f"## {data['kind'].title()} paths", "",
                  f"Offset {data['offset']}  ·  Shown {len(data['paths'])}", ""])
    if not data["paths"]:
        lines.append("No paths at this offset." if data[data["kind"]] != "0" else "This route set is empty.")
    for path in data["paths"]:
        lines.append("- " + " → ".join(literal(_id(p)) for p in path))
    if data["next_offset"] is not None:
        follow = f"--kind {data['kind']} --offset {data['next_offset']}"
        lines.extend(["", "Continue with " + literal(follow) + "."])
    return "\n".join(lines).rstrip()


def chain_markdown(data: dict) -> str:
    from .chain_diff import chain_diff_lines

    return "\n".join(chain_diff_lines(data, lambda p: literal(_id(p)), markdown=True)).rstrip()


def markdown(data: dict) -> str:
    """Render the already scoped, optionally aliased result. All dynamic text is literal."""
    lines = list(_header(data))
    if "review" in data:
        for key in SECTIONS:
            section = data["review"][key]
            if section and section["total"]:
                lines.extend(_section(key, section))
    if "order" in data:
        from .order_format import order_diff_lines

        lines.extend(order_diff_lines(data["order"], lambda p: literal(_id(p)), markdown=True))
    if "cycles" in data:
        lines.extend(cycle_lines(data["cycles"], lambda p: literal(_id(p)), markdown=True))
    if "bridges" in data:
        lines.extend(_loss_table(data["bridges"], links=True))
        if data["changed"] and not data["bridges"]["changes"]["total"]:
            lines.extend(["", "The selected graphs differ. All bridge loss sets are unchanged."])
    if "dominators" in data:
        lines.extend(_loss_table(data["dominators"]))
        if data["changed"] and not data["dominators"]["changes"]["total"]:
            lines.extend(["", "The selected graphs differ. All single-package loss sets are unchanged."])
    if "routes" in data:
        lines.extend(_route_table(data["routes"]))
        if data["changed"] and not data["routes"]["changes"]["total"]:
            lines.extend(["", "The selected graphs differ. All shortest dependency routes are unchanged."])
    if "impact" in data:
        lines.extend(_impact_tables(data["impact"]))
    if "by_branch" in data:
        lines.extend(_branch_tables(data["by_branch"]))
    if "coexistence" in data:
        lines.extend(_coexistence_tables(data["coexistence"]))
    if data.get("partial_trace_context"):
        names = ", ".join(map(literal, data["partial_trace_context"]))
        lines.extend(["", "Outside-scope information is limited to the saved graphs for " + names + "."])
    for trace in data.get("traces", []):
        lines.extend(_trace(trace))
    return "\n".join(lines).rstrip()


def _omission(row: dict) -> str:
    if "package" in row:
        return literal(_id(row["package"]))
    before, after = row["before_link"], row["after_link"]
    link = before or after
    source = literal(_id(link["from"]))
    if before and after and before["from"] != after["from"]:
        source += " (now " + literal(_id(after["from"])) + ")"
    return source + " → " + literal(_id(link["to"]))


def _loss_table(data: dict, *, links: bool = False) -> Iterator[str]:
    yield ""
    if links:
        yield "## Reachability bridges"
        yield ""
        yield f"**Before** {data['before']}  **After** {data['after']}"
        yield ""
        yield "Removing a bridge disconnects its destination. Zero means a bypass exists."
    else:
        yield "## Single package removals"
        yield ""
        yield "Each loss count excludes the package being removed."
        if data["counts"]["added"] or data["counts"]["removed"]:
            yield "Added, removed and absent refer to removal candidates. Each selected root is excluded."
    yield ""
    yield "  ".join(f"**{key.replace('_', ' ').title()}** {v}" for key, v in data["counts"].items())
    changes = data["changes"]
    if changes["rows"]:
        yield ""
        yield "| Remove | State | Lost before | Lost after | Both | Before only | After only | Left scope | Entered scope |"
        yield "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"
        for row in changes["rows"]:
            a = row["before"] if row["before"] is not None else "absent"
            b = row["after"] if row["after"] is not None else "absent"
            yield (f"| {_omission(row)} | {row['state'].replace('_', ' ')} | {a} | {b} | "
                   f"{row['lost_in_both']} | {row['before_only']} | {row['after_only']} | "
                   f"{row['left_scope']} | {row['entered_scope']} |")
    if changes["omitted"]:
        yield ""
        yield f"**Rows omitted** {changes['omitted']}. Use `--limit all` for all rows."
    examples = data["examples"]
    if examples["rows"]:
        yield ""
        yield "| Remove | Affected ID | Change |"
        yield "| --- | --- | --- |"
        for item in examples["rows"]:
            yield (f"| {_omission(item)} | {literal(_id(item['affected']))} | "
                   f"{EXPLANATIONS[item['state']]} |")
    if examples["omitted"]:
        yield ""
        yield f"**Removal effects omitted** {examples['omitted']}. Use `--limit all`."
    if links and data["bypasses"]["rows"]:
        yield ""
        yield "| Build | Omitted link | Shortest surviving route |"
        yield "| --- | --- | --- |"
        for item in data["bypasses"]["rows"]:
            path = " → ".join(literal(_id(p)) for p in item["path"])
            yield f"| {item['side'].title()} | {_omission(item)} | {path} |"
        if data["bypasses"]["omitted"]:
            yield ""
            yield f"**Bypasses omitted** {data['bypasses']['omitted']}. Use `--limit all`."


def _route_table(data: dict) -> Iterator[str]:
    yield ""
    yield "## Shortest route changes"
    yield ""
    yield "  ".join(f"**{key.title()}** {count}" for key, count in data["counts"].items())
    changes = data["changes"]
    if changes["rows"]:
        yield ""
        yield "| Dependency | State | Depth | Paths | Retained | Lost | Gained |"
        yield "| --- | --- | --- | --- | ---: | ---: | ---: |"
        for row in changes["rows"]:
            a, b = row["before"], row["after"]
            yield (f"| {literal(_id(row['package']))} | {row['state']} | "
                   f"{a['distance'] or '-'} → {b['distance'] or '-'} | "
                   f"{a['count']} → {b['count']} | {row['retained']} | "
                   f"{row['lost']} | {row['gained']} |")
    if changes["omitted"]:
        yield ""
        yield f"**Rows omitted** {changes['omitted']}. Use `--limit all` for all rows."
    if data["witnesses"]["total"]:
        yield ""
        yield "Lost and gained refer to shortest paths. A longer route may still exist."
    for row in data["witnesses"]["rows"]:
        yield ""
        yield "**Shortest paths for** " + literal(_id(row["package"]))
        yield ""
        for key in ("lost", "gained"):
            if row[key]:
                path = " → ".join(literal(_id(p)) for p in row[key])
                yield f"- **{key.title()}** {path}"
    if data["witnesses"]["omitted"]:
        yield ""
        yield f"**Route examples omitted** {data['witnesses']['omitted']}. Use `--limit all`. Full traces follow."


def _impact_tables(data: dict) -> Iterator[str]:
    if data["root_changed"]:
        yield ""
        yield root_note(data)
    for side in ("before", "after"):
        view = data[side]
        yield ""
        yield f"## {side.title()} impact"
        yield ""
        yield (f"**Change sites** {view['sites']['total']}  "
               f"**Upstream consumers** {view['consumers']['total']}  "
               f"**Unaffected** {view['unaffected']}")
        for key in ("sites", "consumers", "witnesses"):
            section = view[key]
            if not section["total"]:
                continue
            yield ""
            if key == "sites":
                yield "| Change site | Reason |"
                yield "| --- | --- |"
            elif key == "consumers":
                yield "| Consumer | Distance | Next hop | Nearest change |"
                yield "| --- | ---: | --- | --- |"
            else:
                yield "**Paths to nearest change**"
                yield ""
            for row in section["rows"]:
                if key == "witnesses":
                    path = " → ".join(literal(_id(p)) for p in row["path"])
                    yield f"- {path} ({reasons(row)})"
                elif key == "consumers":
                    yield (f"| {literal(_id(row['package']))} | {row['distance']} | "
                           f"{literal(_id(row['next']))} | {literal(_id(row['site']))} |")
                else:
                    yield f"| {literal(_id(row['package']))} | {reasons(row)} |"
            if section["omitted"]:
                yield ""
                yield f"**Rows omitted** {section['omitted']}. Use `--limit all` for all rows."


def _coexistence_tables(data: dict) -> Iterator[str]:
    yield ""
    yield "## Duplicate dependencies within each branch"
    yield ""
    yield (f"{data['names']} names have overlap in at least one build. "
           f"{data['changed_names']} names have changed branch membership.")
    yield ""
    yield "| Branch and name pairs | Before | After | Gained | Lost | Retained |"
    yield "| --- | ---: | ---: | ---: | ---: | ---: |"
    for key, title in (("multi_version", "Multiple versions"), ("source_twins", "Same-version sources")):
        row = data[key]
        yield (f"| {title} | {row['before']} | {row['after']} | {row['gained']} | "
               f"{row['lost']} | {row['retained']} |")
    changes = data["changes"]
    if changes["total"]:
        yield ""
        yield "| Name | Multiple versions | Same-version sources | Before | After |"
        yield "| --- | --- | --- | --- | --- |"
        for row in changes["rows"]:
            cells = []
            for key in ("before", "after"):
                group = row[key]
                cells.append("Branch absent" if group is None else
                             literal(_id(group["branch"])) + " → " + _joined(group["packages"]))
            note = " (unpaired variant)" if row["ambiguous"] else ""
            yield (f"| {literal(row['name'])}{note} | {row['multi_version']} | "
                   f"{row['source_twins']} | {cells[0]} | {cells[1]} |")
    if changes["omitted"]:
        yield ""
        yield f"**Changed pairs omitted** {changes['omitted']}. Use `--limit all` to list them."
    for side, group in data.get("witnesses", {}).items():
        yield ""
        yield f"**Paths for changed pairs {side}** ({len(group['paths'])} of {group['total']})"
        yield ""
        for path in group["paths"]:
            yield "- " + " → ".join(literal(_id(p)) for p in path)


def _branch_tables(data: dict) -> Iterator[str]:
    yield ""
    yield "## First-hop changes"
    yield ""
    counts = data["counts"]
    yield (f"**Distinct dependencies** {data['before']} → {data['after']}  "
           f"**Added** {counts['added']}  **Removed** {counts['removed']}  "
           f"**Moved** {counts['moved']}  **Coverage changed** {counts['coverage_changed']}  "
           f"**Branch ID only** {counts['identity_only']}  **Unchanged** {counts['unchanged']}")
    yield ""
    yield "Branch totals overlap. Exclusive counts describe packages reached by only one branch."
    yield ""
    yield "| Before branch | After branch | Total | Exclusive | Lost | Gained |"
    yield "| --- | --- | ---: | ---: | ---: | ---: |"
    for row in data["branches"]:
        pair = [literal(_id(row[k])) if row[k] else "(none)" for k in ("before", "after")]
        if row["ambiguous"]:
            pair[0 if row["before"] else 1] += " (unpaired variant)"
        yield (f"| {pair[0]} | {pair[1]} | {row['before_total']} → {row['after_total']} | "
               f"{row['before_exclusive']} → {row['after_exclusive']} | "
               f"{row['lost']} | {row['gained']} |")
    changes = data["changes"]
    if changes["rows"]:
        yield ""
        yield "| Dependency | Change | Before via | After via |"
        yield "| --- | --- | --- | --- |"
        for row in changes["rows"]:
            state = row["state"].replace("_", " ")
            note = ", unpaired variant" if row["ambiguous"] else ""
            yield (f"| {literal(_id(row['package']))} | {state}{note} | "
                   f"{_joined(row['before'])} | {_joined(row['after'])} |")
    if changes["omitted"]:
        yield ""
        yield f"**Dependency rows omitted** {changes['omitted']}"
    for side, group in data.get("witnesses", {}).items():
        yield ""
        yield f"### First-hop paths {side} ({len(group['paths'])} of {group['total']})"
        yield ""
        for path in group["paths"]:
            yield "- " + " → ".join(literal(_id(p)) for p in path)
