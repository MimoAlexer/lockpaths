"""Human-readable presentations of the structured report data."""

from __future__ import annotations

from collections import defaultdict
from typing import Callable, Iterable, Iterator

from .change_impact import reasons, root_note
from .cycle_format import cycle_lines
from .dominator_diff import EXPLANATIONS
from .model import Package
from .review_format import history_caption, review_lines
from .tree import tree_lines
from .workspace_format import workspace_diff_lines


def _limit_hint(data: dict) -> str:
    if len(data["paths"]) >= 1000:
        return "Reached the maximum --limit of 1000."
    return "Increase --limit to see more."


def text_lines(
    command: str, data: dict, identities: Iterable[Package], *, ascii_only: bool = False
) -> Iterator[str]:
    if "before_build" in data:
        yield history_caption(data)
    if command == "verify" and "database_version" in data:
        yield f"Consistent SQLite history | Lockpaths {data['history_version']}"
        yield (f"{data['build_count']} builds | {data['changed_transitions']} of "
               f"{data['verified_transitions']} transitions changed")
        counts = data['rows']
        yield (f"{counts['packages']} package IDs | {counts['memberships']} membership intervals | "
               f"{counts['edges']} edge intervals")
        if data["returned_to_baseline"]:
            yield "The final graph returned to the first build."
        if data["database_sources_aliased"]:
            yield "The database uses source aliases."
        elif data["sources_aliased"]:
            yield "This report uses aliases. The database retains its original source strings."
        if data.get("lineage_count"):
            yield f"Source histories: {data['lineage_count']}"
        if "verified_generations" in data:
            yield (f"Source comparisons passed for {data['verified_generations']} of "
                   f"{data['lineage_count']} recorded generations.")
        for check in data.get("source_checks", ()):
            alias = " | aliases assigned" if check["aliasing_applied"] else ""
            yield (f"  Generation {check['generation']} | {check['builds_checked']} builds checked | "
                   f"{check['narrowed_builds']} selected roots changed{alias}")
        for level, source in enumerate(data.get("lineage", ()), 1):
            numbers = ", ".join(str(i) for i in source["source_builds"])
            yield f"  Source {level} | builds {numbers} | SHA-256 {source['sha256']}"
        for row in data.get("builds", ()):
            root = Package(**row["root"]).selector if row["root"] else "whole file"
            state = "baseline" if row["changed"] is None else "changed" if row["changed"] else "unchanged"
            yield (f"  {row['snapshot_id']}  {row['file']!r} | {root} | "
                   f"{row['packages']} packages | {row['edges']} edges | {state}")
        return
    if command == "verify":
        yield f"Consistent review bundle | Lockpaths {data['version']}"
        yield (f"Checked {data['files_checked']} file digests, package and edge tables, "
               "and ordinary dependency changes.")
        for key in ("before", "after"):
            section = data[key]
            yield f"{key.title()} | {section['packages']} packages | {section['edges']} links"
        if data["archive_sources_aliased"]:
            yield "The archive uses source aliases."
        elif data["sources_aliased"]:
            yield "This summary uses aliases. The archive retains its original source strings."
        return
    if command == "history" and "database" in data:
        yield f"Created {data['database']} | SQLite | {data['bytes']} bytes"
        yield " | ".join(f"{count} {name}" for name, count in data["rows"].items())
        if data.get("lineage"):
            source = data["lineage"][0]
            yield "Selected builds " + ", ".join(str(i) for i in source["source_builds"])
            yield f"Source SHA-256  {source['sha256']}"
        yield "Changes detected." if data["changed"] else "No changes."
        yield f"SHA-256  {data['sha256']}"
        return
    if command == "bundle":
        yield f"Created {data['output']} | {data['file_count']} files | {data['bytes']} bytes"
        yield "Changes detected." if data["changed"] else "No changes."
        yield f"SHA-256  {data['sha256']}"
        return
    if command == "demo":
        if "examples" in data:
            yield "Synthetic lockfiles (demo --emit NAME)"
            for item in data["examples"]:
                yield f"  {item['name']:14} {item['description']}"
        else:
            yield "Lockpaths demo | before.lock and after.lock | synthetic data"
            packages = tuple(identities)
            for name, report in data["reports"].items():
                yield ""
                yield f"[{name}]"
                yield from text_lines(name, report, packages)
        return

    sources: dict[tuple[str, str], set] = defaultdict(set)
    for p in identities:
        sources[p.name, p.version].add(p.source)

    def label(p: dict | None) -> str:
        if p is None:
            return "whole file"
        name, version, source = p["name"], p["version"], p["source"]
        short = f"{name}@{version}"
        if len(sources[name, version]) > 1 or (source or "").startswith("git+"):
            return short + "::" + (source or "local")
        return short

    if command == "order":
        from .order import order_lines

        yield from order_lines(data, label)
        return
    if command == "chain-diff":
        from .chain_diff import chain_diff_lines

        yield from chain_diff_lines(data, label)
        return
    if command == "path-diff":
        target = label(data["target"])
        if "after_target" in data:
            target += " (before) and " + label(data["after_target"]) + " (after)"
        if "consumers" in data:
            yield from _consumer_changes(data, label, target)
        else:
            yield f"Shortest routes to {target} | {data['state']}"
            for side in ("before", "after"):
                point = data[side]
                depth = f"depth {point['distance']}" if point["distance"] else "outside the dependency set"
                unit = "path" if point["count"] == "1" else "paths"
                yield f"{side.title()} | {label(point['root'])} | {point['count']} {unit} | {depth}"
        if data.get("target_changed"):
            yield "Paired targets differ. Retained paths show the earlier target."
        yield f"Lost {data['lost']} | retained {data['retained']} | gained {data['gained']}"
        yield f"{data['kind'].title()} paths | offset {data['offset']} | shown {len(data['paths'])}"
        if not data["paths"]:
            yield "No paths at this offset." if data[data["kind"]] != "0" else "This route set is empty."
        for path in data["paths"]:
            yield "  " + " -> ".join(map(label, path))
        if data["next_offset"] is not None:
            yield f"Continue with --kind {data['kind']} --offset {data['next_offset']}"
    elif command == "roots":
        version = data["lock_version"] if data["lock_version"] is not None else "unknown"
        yield f"Lock format {version} | {data['package_count']} packages"
        inferred = data["inferred"]
        heading = "Selected root: " if data.get("selected_root") else "Inferred root: "
        yield heading + (label(inferred) if inferred else "none (use --root)")
        for package in data["local"]:
            yield f"  {label(package)}  ({package['required_by']} incoming)"
    elif command == "dominators":
        yield from _dominator_lines(data, label)
    elif command == "cover":
        from .cover import cover_lines

        yield from cover_lines(data, label)
    elif command == "footprint":
        yield from _footprint_lines(data, label)
    elif command == "tree":
        yield from tree_lines(data, label, ascii_only=ascii_only)
    elif command == "deps":
        yield f"Dependencies of {label(data['root'])}"
        for key in ("direct", "transitive"):
            yield f"{key.title()} ({len(data[key])})"
            for p in data[key]:
                depth = f"  (depth {p['distance']})" if "distance" in p else ""
                yield f"  {label(p)}{depth}"
        if data["outside_scope"]:
            yield f"Outside this root: {data['outside_scope']}"
    elif command == "cycle":
        from .cycle_format import cycle_path_lines

        yield from cycle_path_lines(data, label)
    elif command == "why":
        yield f"{label(data['root'])} -> {label(data['target'])}"
        if "baseline_distance" in data:
            depth = data["baseline_distance"]
            yield f"Original depth: {depth if depth is not None else 'unreachable'}"
            for package in data["excluded_packages"]:
                yield f"  Excluding {label(package)}"
            for edge in data["excluded_edges"]:
                yield f"  Excluding {label(edge['from'])} -> {label(edge['to'])}"
        if "branches" in data:
            branches = data["branches"]
            yield f"First hops reaching target: {branches['reaching']} of {branches['total']}"
            for row in branches["rows"]:
                yield (f"  {label(row['branch'])}  depth {row['distance']} "
                       f"(+{row['extra_hops']}) | shortest paths {row['shortest_count']}")
        if "via" in data:
            depth = data["unrestricted_distance"]
            best = depth if depth is not None else "unreachable"
            yield f"Selected first hop: {label(data['via'])} | best depth across branches: {best}"
        alternate = data.get("alternatives", False)
        if alternate:
            yield f"Shortest path count: {data['shortest_count']}"
        elif "shortest_count" in data:
            yield f"Shortest path count: {data['shortest_count']} | offset {data['offset']}"
        if data["distance"] is None:
            yield "No path through this first hop." if "via" in data else "No path from this root."
            return
        yield "Required by: " + (", ".join(map(label, data["required_by"])) or "none")
        if alternate:
            extra = data["max_extra_hops"]
            bound = f", maximum depth {data['distance'] + extra}" if extra is not None else ""
            yield f"Simple paths (shortest first{bound})"
        else:
            yield f"Shortest paths (depth {data['distance']})"
        for path in data["paths"]:
            prefix = f"  [depth {len(path) - 1}] " if alternate else "  "
            yield prefix + " -> ".join(map(label, path))
        if not data["paths"]:
            yield "  No paths at this offset."
        if data.get("next_offset") is not None:
            yield f"More shortest paths exist. Continue with --offset {data['next_offset']}."
        elif data["truncated"]:
            notice = "More eligible paths exist. " if alternate else "More shortest paths exist. "
            yield notice + _limit_hint(data)
        if data.get("mandatory") is not None:
            required = data["mandatory"]
            yield "On every route (including longer routes)"
            yield "  Intermediate packages: " + (", ".join(map(label, required["packages"])) or "none")
            yield f"  Mandatory edges ({len(required['edges'])})"
            for edge in required["edges"]:
                yield f"    {label(edge['from'])} -> {label(edge['to'])}"
    elif command == "disjoint":
        yield from _disjoint_lines(data, label)
    elif command == "impact":
        yield f"Consumers of {label(data['target'])} | scope: {label(data['root'])}"
        if not data["target_in_scope"]:
            yield "Target is outside this root."
            return
        if "route_page" in data:
            yield from _consumer_lines(data, label)
            return
        for key in ("direct", "transitive"):
            yield f"{key.title()} ({len(data[key])})"
            for consumer in data[key]:
                depth = consumer["distance"]
                yield f"  {label(consumer)}  (depth {depth})"
        yield f"Local consumer paths ({len(data['paths'])} of {data['local_count']})"
        for path in data["paths"]:
            yield "  " + " -> ".join(map(label, path))
        if data["omitted"]:
            unit = "path" if data["omitted"] == 1 else "paths"
            yield f"{data['omitted']} more local {unit}. " + _limit_hint(data)
    elif command == "simulate":
        yield from _simulation_lines(data, label)
    elif command == "history":
        yield from _history_lines(data, label)
    elif command == "stats":
        yield from _stats_lines(data, label)
    elif command == "workspace-diff":
        yield from workspace_diff_lines(data, label)
    elif command == "workspace":
        yield from _workspace_lines(data, label)
    elif command == "sources":
        yield from _source_lines(data)
    elif command == "duplicates":
        yield f"Scope: {label(data['root'])} | {data['package_count']} packages"
        if "names" in data:
            yield "Names: " + ", ".join(data["names"])
        if "explanations" in data:
            yield from _duplicate_lines(data, label)
            return
        for key, title in (("duplicates", "Multiple versions"), ("source_variants", "Multiple sources")):
            yield f"{title} ({len(data[key])})"
            for group in data[key]:
                for p in group["packages"]:
                    parents = ", ".join(map(label, p["required_by"])) or "none in scope"
                    yield f"  {label(p)}  required by {parents}"
    else:
        for key in ("before", "after"):
            scope = data[key]
            packages = "package" if scope["packages"] == 1 else "packages"
            edges = "edge" if scope["edges"] == 1 else "edges"
            yield (f"{key.title()}: {label(scope['root'])} | "
                   f"{scope['packages']} {packages}, {scope['edges']} {edges}")
        counts = data["counts"]
        if "added" not in data:
            yield (f"Packages (-{counts['removed']}, +{counts['added']}) | "
                   f"edges (-{counts['edges_removed']}, +{counts['edges_added']})")
            yield (f"Version sets changed: {counts['version_changes']} | "
                   f"roles: {counts['role_changes']} | checksums: {counts['checksum_changes']}")
        if "order" in data:
            from .order_format import order_diff_lines

            yield from order_diff_lines(data["order"], label)
        if "cycles" in data:
            yield from cycle_lines(data["cycles"], label)
        if "bridges" in data:
            yield from _loss_lines(data["bridges"], label, links=True)
            if data["changed"] and not data["bridges"]["changes"]["total"]:
                yield "The selected graphs differ. All bridge loss sets are unchanged."
        if "dominators" in data:
            yield from _loss_lines(data["dominators"], label)
            if data["changed"] and not data["dominators"]["changes"]["total"]:
                yield "The selected graphs differ. All single-package loss sets are unchanged."
        if "routes" in data:
            yield from _route_lines(data["routes"], label)
            if data["changed"] and not data["routes"]["changes"]["total"]:
                yield "The selected graphs differ. All shortest dependency routes are unchanged."
        if "impact" in data:
            yield from _impact_lines(data["impact"], label)
        if "by_branch" in data:
            yield from _branch_lines(data["by_branch"], label)
        if "coexistence" in data:
            yield from _coexistence_lines(data["coexistence"], label)
        if "review" in data and data["changed"]:
            yield from review_lines(data["review"], label)
        if data.get("partial_trace_context"):
            yield "Outside-scope information is limited to the saved graphs for " + ", ".join(
                data["partial_trace_context"])
        for trace in data.get("traces", []):
            yield from _trace_lines(trace, label)
        if not data["changed"]:
            yield "No changes."
            return
        if "added" not in data:
            return
        for change in data["version_changes"]:
            yield (f"Versions {change['name']}: {', '.join(change['before'])}"
                   f" -> {', '.join(change['after'])}")
        for key, title in (("role_changes", "Role"), ("checksum_changes", "Checksum")):
            for change in data[key]:
                yield (f"{title} {label(change['package'])}: "
                       f"{change['before'] or '(missing)'} -> {change['after'] or '(missing)'}")
        for sign, key in (("-", "removed"), ("+", "added")):
            for package in data[key]:
                yield f"  {sign} {label(package)}"
        yield f"Edges (-{len(data['edges_removed'])}, +{len(data['edges_added'])})"
        for sign, key in (("-", "edges_removed"), ("+", "edges_added")):
            for edge in data[key]:
                yield f"  {sign} {label(edge['from'])} -> {label(edge['to'])}"


def _disjoint_lines(data: dict, label: Callable[[dict], str]) -> Iterator[str]:
    yield f"{label(data['root'])} -> {label(data['target'])}"
    if "baseline_distance" in data:
        for package in data["excluded_packages"]:
            yield f"  Excluding {label(package)}"
        for edge in data["excluded_edges"]:
            yield f"  Excluding {label(edge['from'])} -> {label(edge['to'])}"
    kind = "edges" if data["mode"] == "edges" else "intermediate packages"
    yield f"Maximum routes sharing no {kind}: {data['maximum']}"
    if not data["maximum"]:
        if data.get("baseline_distance") is not None:
            yield "The exclusions disconnected the target. The separating cut is empty."
        else:
            yield "No path from this root. The separating cut is empty."
        return
    if data["paths"] and len(data["paths"][0]) - 1 > data["distance"]:
        yield (f"The shortest route has {data['distance']} hops. "
               f"The shortest in this maximum set has {len(data['paths'][0]) - 1}.")
    for path in data["paths"]:
        yield "  " + " -> ".join(map(label, path))
    if data["omitted"]:
        yield f"  {data['omitted']} more (use --limit all)"
    cut = data["cut"]
    yield f"Minimum separating cut ({cut['size']})"
    if data["mode"] == "packages" and data["direct"]:
        yield "  The direct link cannot be blocked by intermediate packages alone."
    for p in cut["packages"]:
        yield f"  Package  {label(p)}"
    for edge in cut["edges"]:
        yield f"  Link     {label(edge['from'])} -> {label(edge['to'])}"


def _removal_label(row: dict, label: Callable[[dict], str]) -> str:
    if "package" in row:
        return label(row["package"])
    before, after = row["before_link"], row["after_link"]
    link = before or after
    source = label(link["from"])
    if before and after and before["from"] != after["from"]:
        source += f" (now {label(after['from'])})"
    return source + " -> " + label(link["to"])


def _loss_lines(
    data: dict, label: Callable[[dict], str], *, links: bool = False,
) -> Iterator[str]:
    if links:
        yield (f"Reachability bridges {data['before']} -> {data['after']} | "
               f"changed links {data['changes']['total']}")
        yield "Removing a bridge disconnects its destination. Zero means a bypass exists."
    else:
        yield ("Single package removals | other IDs lost | "
               f"changed candidates {data['changes']['total']}")
    yield " | ".join(f"{k.replace('_', ' ')} {v}" for k, v in data["counts"].items())
    if not links and (data["counts"]["added"] or data["counts"]["removed"]):
        yield "Added, removed and absent refer to removal candidates. Each selected root is excluded."
    for row in data["changes"]["rows"]:
        a = row["before"] if row["before"] is not None else "absent"
        b = row["after"] if row["after"] is not None else "absent"
        yield (f"  {_removal_label(row, label)}  ({row['state'].replace('_', ' ')})  {a} -> {b} | "
               f"lost in both {row['lost_in_both']}")
        if row["before_only"] or row["after_only"]:
            yield (f"    Before only {row['before_only']} ({row['left_scope']} left scope) | "
                   f"after only {row['after_only']} ({row['entered_scope']} entered scope)")
    if data["changes"]["omitted"]:
        yield f"  {data['changes']['omitted']} more (use --limit all)"
    for item in data["examples"]["rows"]:
        yield (f"  Remove {_removal_label(item, label)} | {label(item['affected'])} | "
               f"{EXPLANATIONS[item['state']]}")
    if data["examples"]["omitted"]:
        yield f"  {data['examples']['omitted']} more removal effects (use --limit all)"
    if links:
        for item in data["bypasses"]["rows"]:
            yield f"  {item['side'].title()} bypass for {_removal_label(item, label)}"
            yield "    " + " -> ".join(map(label, item["path"]))
        if data["bypasses"]["omitted"]:
            yield f"  {data['bypasses']['omitted']} more bypasses (use --limit all)"


def _route_lines(data: dict, label: Callable[[dict], str]) -> Iterator[str]:
    counts = data["counts"]
    yield (f"Shortest routes | dependencies {data['before']} -> {data['after']} | "
           f"IDs with route changes {data['changes']['total']}")
    yield (f"Shorter {counts['shorter']} | longer {counts['longer']} | "
           f"rerouted {counts['rerouted']} | expanded {counts['expanded']} | "
           f"reduced {counts['reduced']}")
    yield (f"Added {counts['added']} | removed {counts['removed']} | "
           f"unchanged {counts['unchanged']}")
    for row in data["changes"]["rows"]:
        a, b = row["before"], row["after"]
        yield (f"  {label(row['package'])}  ({row['state']})  "
               f"depth {a['distance'] or '-'} -> {b['distance'] or '-'} | "
               f"paths {a['count']} -> {b['count']}")
        yield f"    retained {row['retained']} | lost {row['lost']} | gained {row['gained']}"
    if data["changes"]["omitted"]:
        yield f"  {data['changes']['omitted']} more (use --limit all)"
    if data["witnesses"]["total"]:
        yield "Lost and gained refer to shortest paths. A longer route may still exist."
    for row in data["witnesses"]["rows"]:
        yield f"Shortest path changes for {label(row['package'])}"
        for key in ("lost", "gained"):
            if row[key]:
                yield f"  {key}  " + " -> ".join(map(label, row[key]))
    if data["witnesses"]["omitted"]:
        count = data["witnesses"]["omitted"]
        yield f"  Route examples omitted: {count} (use --limit all). Full traces follow."


def _consumer_changes(data: dict, label: Callable[[dict], str], target: str) -> Iterator[str]:
    consumers = data["consumers"]
    yield f"Consumer routes to {target} | {consumers['origins']}"
    for side in ("before", "after"):
        point = data[side]
        scope = label(point["root"])
        note = " | target outside scope" if not point["target_in_scope"] else ""
        noun = "consumer" if point["consumer_count"] == 1 else "consumers"
        unit = "path" if point["count"] == "1" else "paths"
        yield (f"{side.title()} | {scope} | {point['consumer_count']} {noun} | "
               f"{point['count']} {unit}{note}")
    yield f"Changed consumers {consumers['changed']} of {consumers['total']}"
    for row in consumers.get("rows", ()):
        left, right = row["before"], row["after"]
        name = label((left or right)["package"])
        if left and right and left["package"] != right["package"]:
            name += " -> " + label(right["package"])
        if row["selected_root"]:
            name += " (root)"
        start = row["offset"]
        page = f" | {data['kind']} offset {start}" if start is not None else ""
        yield (f"  {name} | {row['state']} | lost {row['lost']} | "
               f"retained {row['retained']} | gained {row['gained']}{page}")


def _consumer_lines(data: dict, label: Callable[[dict], str]) -> Iterator[str]:
    page = data["route_page"]
    yield f"Direct {data['direct_count']} | transitive {data['transitive_count']}"
    for key in ("direct", "transitive"):
        for row in data.get(key, ()):
            start = row["path_offset"]
            status = f"offset {start}" if start is not None else "outside route selection"
            yield (f"  {label(row)}  depth {row['distance']} | "
                   f"shortest {row['shortest_count']} | {status}")
    for item in page["unreachable"]:
        yield f"  No path from {label(item)}."
    origins = {"entries": "entry packages", "local": "local consumers",
               "selected": "selected consumers", "all": "all consumers"}
    yield (f"Shortest paths from {origins[page['origins']]} ({page['consumer_count']})"
           f" | total {page['shortest_count']} | offset {page['offset']}")
    for path in data["paths"]:
        yield "  " + " -> ".join(map(label, path))
    if not data["paths"]:
        yield "  No paths at this offset." if page["shortest_count"] != "0" else "  No matching paths."
    if page["next_offset"] is not None:
        yield f"Continue with --offset {page['next_offset']}."


def _impact_lines(data: dict, label: Callable[[dict], str]) -> Iterator[str]:
    if data["root_changed"]:
        yield root_note(data)
    for side in ("before", "after"):
        view = data[side]
        yield (f"{side.title()} | change sites {view['sites']['total']} | "
               f"upstream consumers {view['consumers']['total']} | "
               f"unaffected {view['unaffected']}")
        for key, title in (("sites", "Change sites"), ("consumers", "Upstream consumers"),
                           ("witnesses", "Paths to nearest change")):
            section = view[key]
            if section["total"]:
                yield f"  {title}"
            for row in section["rows"]:
                if key == "sites":
                    yield f"    {label(row['package'])}  {reasons(row)}"
                elif key == "consumers":
                    step = f"{label(row['package'])} -> {label(row['next'])}"
                    if row["distance"] == 1:
                        yield f"    {step}  (direct)"
                    else:
                        yield f"    {step}  ({row['distance']} hops to {label(row['site'])})"
                else:
                    yield "    " + " -> ".join(map(label, row["path"])) + f"  ({reasons(row)})"
            if section["omitted"]:
                yield f"    {section['omitted']} more (use --limit all)"


def _trace_lines(trace: dict, label: Callable[[dict], str]) -> Iterator[str]:
    def joined(ids: list[dict]) -> str:
        return ", ".join(map(label, ids)) or "none"

    yield f"Trace {trace['name']}"
    for point in ("before", "after"):
        side = trace[point]
        yield f"  {point.title()} ({side['state'].replace('_', ' ')})"
        for package in side["packages"]:
            role = f"  ({package['role']})" if package["role"] else ""
            if package["path"]:
                yield "    " + " -> ".join(map(label, package["path"])) + role
            else:
                yield "    " + label(package)
            yield f"      Direct dependents: {joined(package['required_by'])}"
            yield f"      Direct dependencies: {joined(package['dependencies'])}"
            if package["checksum"] is not None:
                yield f"      Checksum: {package['checksum']}"
        if side["outside_scope"]:
            yield f"    Outside this root: {joined(side['outside_scope'])}"
    if trace["consumer_changes"]:
        yield "  Changed in-scope links"
        for change in trace["consumer_changes"]:
            yield (f"    {label(change['consumer'])}: "
                   f"{joined(change['before'])} -> {joined(change['after'])}")


def _simulation_lines(data: dict, label: Callable[[dict], str]) -> Iterator[str]:
    yield f"Simulated removals from {label(data['root'])}"
    for p in data["excluded_packages"]:
        yield f"  Exclude {label(p)}"
    for edge in data["excluded_edges"]:
        note = " (already excluded by package)" if edge in data["redundant_edges"] else ""
        yield f"  Exclude {label(edge['from'])} -> {label(edge['to'])}{note}"
    for point in ("before", "after"):
        stats = data[point]
        yield (f"{point.title()}: direct {stats['direct']} | transitive {stats['transitive']} | "
               f"edges {stats['edges']} | names with multiple versions {stats['duplicate_names']}")
    counts = data["counts"]
    yield (f"Lost dependencies: {counts['lost']} ({counts['excluded']} excluded, "
           f"{counts['disconnected']} disconnected)")
    for p in data.get("lost", []):
        yield f"  {label(p)}  ({p['reason']})"
    yield (f"Still reachable after losing a parent: {counts['retained']} "
           f"(incoming links lost: {counts['lost_links_to_retained']})")
    for path in data.get("paths", []):
        yield "  " + " -> ".join(map(label, path))
    if data.get("omitted"):
        unit = "path" if data["omitted"] == 1 else "paths"
        yield f"  {data['omitted']} more {unit}. " + _limit_hint(data)
    yield f"Longer routes ({counts['depth_changes']})"
    for change in data.get("depth_changes", []):
        yield f"  {label(change['package'])}: {change['before']} -> {change['after']} edges"
    yield f"Duplicate version groups changed ({counts['duplicate_changes']})"
    for item in data.get("duplicate_changes", []):
        after = ", ".join(item["after"]) or "none"
        yield f"  {item['name']}: {', '.join(item['before'])} -> {after}  ({item['status']})"


def _source_lines(data: dict) -> Iterator[str]:
    def origin(source: str | None) -> str:
        return source or "local or unspecified"

    yield (f"Packages: {data['package_count']} | distinct source IDs: {data['source_count']} | "
           f"edges: {data['edge_count']}")
    yield "Packages by kind: " + ", ".join(f"{k} {n}" for k, n in data["kind_counts"].items())
    for group in data["groups"]:
        yield f"  {origin(group['source'])}"
        counts = f"    packages {group['package_count']}"
        if group["direct"] is not None:
            counts += f" | direct {group['direct']} | transitive {group['transitive']}"
        yield counts
        yield (f"    edges: internal {group['internal_edges']} | "
               f"incoming {group['incoming_edges']} | outgoing {group['outgoing_edges']}")
        if "packages" in group:
            yield "    " + ", ".join(f"{p['name']}@{p['version']}" for p in group["packages"])
    yield f"Cross-source links ({data['cross_source_edges']})"
    for link in data["links"]:
        yield (f"  {origin(link['from_source'])} -> {origin(link['to_source'])}"
               f"  ({link['edge_count']})")
    yield f"Names spanning sources ({len(data['split_names'])})"
    for item in data["split_names"]:
        yield f"  {item['name']}  ({item['source_count']} source IDs)"


def _workspace_lines(data: dict, label: Callable[[dict], str]) -> Iterator[str]:
    roots = data["roots"]
    counts = data["counts"]
    yield f"Selected roots ({len(roots)})"
    for i, row in enumerate(roots):
        yield (f"  [{i}] {label(row['root'])}  direct {row['direct']} | "
               f"transitive {row['transitive']} | exclusive {row['exclusive']}")
    yield (f"Distinct dependencies: {counts['dependencies']} | common {counts['common']} | "
           f"partial {counts['partial']} | exclusive {counts['exclusive']}")
    yield f"Mixed direct/transitive roles: {counts['mixed_roles']} | outside: {counts['outside']}"
    yield "Different versions or sources: " + (", ".join(data["variant_names"]) or "none")
    if "dependencies" in data:
        yield "D = direct, T = transitive, - = unused"
        indexes = range(len(roots))
        compact = len(roots) <= 10
        if compact:
            yield "  " + "  ".join(map(str, indexes)) + "  dependency"
        for group in ("common", "partial", "exclusive"):
            for row in data["dependencies"]:
                if row["sharing"] != group:
                    continue
                if compact:
                    marks = "  ".join(
                        "D" if i in row["direct_in"] else "T" if i in row["transitive_in"] else "-"
                        for i in indexes
                    )
                else:
                    marks = " ".join(
                        f"{token}[{','.join(map(str, row[key]))}]"
                        for token, key in (("D", "direct_in"), ("T", "transitive_in")) if row[key]
                    )
                yield f"  {marks}  {label(row['package'])}  ({group})"
    for trace in data.get("traces", []):
        yield f"Trace {trace['name']}"
        for row in trace["roots"]:
            if not row["packages"]:
                yield f"  {label(row['root'])}  (no matching route)"
            for p in row["packages"]:
                yield "  " + " -> ".join(map(label, p["path"])) + f"  ({p['role']})"


def _stats_lines(data: dict, label: Callable[[dict], str]) -> Iterator[str]:
    yield f"Scope: {label(data['root'])}"
    yield (f"Package IDs: {data['package_count']} | names: {data['name_count']} | "
           f"source IDs: {data['source_count']} | edges: {data['edge_count']}")
    yield (f"Without incoming links: {data['entry_count']} | leaves: {data['leaf_count']} | "
           f"names with multiple versions: {data['duplicate_names']}")
    yield (f"Weak components: {data['weak_components']} | strong components: {data['strong_components']}")
    if data["depths"] is not None:
        levels = ", ".join(f"{row['depth']}={row['packages']}" for row in data["depths"])
        yield "Packages by minimum depth: " + levels
        yield "Farthest by minimum depth: " + " -> ".join(map(label, data["farthest_path"]))
    for key, heading in (("top_dependencies", "Most direct dependents"),
                         ("top_consumers", "Most direct dependencies")):
        yield heading
        if not data[key]:
            yield "  none"
        for row in data[key]:
            yield f"  {row['count']:>4}  {label(row['package'])}"
    yield f"Cyclic groups: {data['cycle_count']} | member packages: {data['cyclic_packages']}"
    for item in data["cycles"]:
        yield f"  Members: {', '.join(map(label, item['members']))}"
        yield f"  Example: {' -> '.join(map(label, item['witness']))}"


def _history_lines(data: dict, label: Callable[[dict], str]) -> Iterator[str]:
    def changes(counts: dict) -> str:
        return (f"packages -{counts['removed']} +{counts['added']} | "
                f"edges -{counts['edges_removed']} +{counts['edges_added']} | "
                f"versions {counts['version_changes']} | roles {counts['role_changes']} | "
                f"checksums {counts['checksum_changes']}")

    yield f"Snapshots ({len(data['snapshots'])})"
    for row in data["snapshots"]:
        name = row.get("file", "")
        title = name if name.isprintable() else repr(name)
        if "source_builds" in data:
            original = data["source_builds"][row["index"] - 1]
            title = f"build {original}  {title}"
        yield (f"  [{row['index']}] {title} | {label(row['root'])} | "
               f"packages {row['packages']} | edges {row['edges']} | "
               f"duplicate names {row['duplicate_names']}")
    roots = [row["root"] for row in data["snapshots"]]
    root_changes = 0
    for step in data["transitions"]:
        moved = roots[step["from"] - 1] != roots[step["to"] - 1]
        root_changes += int(moved)
        note = " | root changed" if moved else ""
        yield f"  {step['from']} -> {step['to']}: {changes(step['counts'])}{note}"
    total_note = f" | root changes {root_changes}" if root_changes else ""
    endpoint_note = " | root changed" if roots[0] != roots[-1] else ""
    yield "Across steps: " + changes(data["totals"]) + total_note
    yield "First to last: " + changes(data["net"]["counts"]) + endpoint_note
    if data["returned_to_baseline"]:
        yield "Returned to baseline after intermediate changes."
    elif not data["changed"]:
        yield "No lockfile graph changes." if "route_history" in data else "No changes."
    for key, title in (("transient", "Temporary IDs"), ("reintroduced", "Reintroduced IDs")):
        yield f"{title} ({data[key + '_count']})"
        for p in data.get(key, []):
            yield "  " + label(p)
    if "route_history" in data:
        yield from _route_history_lines(data["route_history"], label)
    if "order_history" in data:
        from .order_format import order_history_lines

        yield from order_history_lines(data["order_history"], label)
    if "cycle_history" in data:
        yield from _cycle_history_lines(data["cycle_history"], label)
    if "lifetimes" in data:
        yield from _lifetime_lines(data["lifetimes"], label)
    if "events" in data:
        yield from _event_lines(data["events"], label)
    for trace in data.get("traces", []):
        yield f"Trace {trace['name']}"
        for point in trace["snapshots"]:
            prefix = f"  [{point['index']}] "
            if not point["packages"]:
                yield prefix + point["state"].replace("_", " ")
            for p in point["packages"]:
                if p["path"]:
                    yield prefix + " -> ".join(map(label, p["path"])) + f"  ({p['role']})"
                else:
                    yield prefix + label(p)


def _cycle_history_lines(data: dict, label: Callable[[dict], str]) -> Iterator[str]:
    def describe(step: dict) -> str:
        edges = step["edges"]
        states = ", ".join(f"{key} {value}" for key, value in step["states"].items() if value)
        pairing = " | roots aligned" if step["roots_aligned"] else ""
        return (f"cyclic links -{edges['lost']} +{edges['gained']} | "
                f"existing links entering {edges['became_cyclic']}, leaving {edges['ceased_cyclic']} | "
                f"{states or 'no cyclic groups'}{pairing}")

    yield "Cyclic dependencies across builds"
    for point in data["snapshots"]:
        yield (f"  [{point['index']}] groups {point['groups']} | packages {point['packages']} | "
               f"links {point['edges']}")
    for step in data["transitions"]:
        yield f"  [{step['from']} -> {step['to']}] " + describe(step)
    total = data["totals"]["edges"]
    yield (f"Steps with changes to cyclic links {data['changed_steps']} | "
           f"lost {total['lost']} | gained {total['gained']}")
    yield "First to last | " + describe(data["net"])
    if data["returned_to_baseline"]:
        yield "The last build restored the original set of cyclic links."
    if not data["changed"] and data["net"]["changed"]:
        yield "The endpoint roots could not use the same pairing as the adjacent builds."
    yield "Cyclic intervals by exact ID, including each root version"
    yield from _lifetime_lines(data["lifetimes"], label)


def _route_history_lines(data: dict, label: Callable[[dict], str]) -> Iterator[str]:
    def delta(step: dict) -> str:
        note = " | paired targets differ" if step["target_changed"] else ""
        return (f"{step['state']} | lost {step['lost']} | "
                f"retained {step['retained']} | gained {step['gained']}{note}")

    yield "Shortest routes across builds"
    for row in data["snapshots"]:
        target = label(row["target"]) + " | " if row["target"] else ""
        status = row["status"].replace("_", " ")
        if "consumer_count" in row:
            depth = f"consumers {row['consumer_count']}"
            if row["min_distance"] is not None:
                depth += f" | depth {row['min_distance']} to {row['max_distance']}"
            elif row["status"] != "present":
                depth += f" | {status}"
        else:
            depth = f"depth {row['distance']}" if row["distance"] is not None else status
        yield f"  [{row['index']}] {target}{depth} | paths {row['count']}"
    for step in data["transitions"]:
        yield f"  [{step['from']} -> {step['to']}] " + delta(step)
        for kind, path in step.get("witnesses", {}).items():
            if path:
                yield f"    {kind}  " + " -> ".join(map(label, path))
    totals = data["totals"]
    yield (f"Changed steps {data['changed_steps']} | target changes {totals['target_changes']} | "
           f"lost {totals['lost']} | gained {totals['gained']}")
    yield "First to last routes | " + delta(data["net"])
    yield f"Continuous {data['continuous']} | restored {data['restored']}"
    for kind in ("continuous", "restored"):
        path = data.get(kind + "_path")
        if path:
            yield f"  {kind}  " + " -> ".join(map(label, path))
    if data["returned_to_baseline"]:
        if data["net"]["state"] == "unavailable":
            yield "Matching routes appeared only in intermediate builds."
        else:
            yield "The last build restored the original shortest route set."
    if "consumers" in data:
        group = data["consumers"]
        yield (f"Consumers ({group['origins']}) | total {group['total']} | changed {group['changed']} | "
               f"reached in every build {group['always_reaching']}")
        yield (f"Consumers with a continuous route {group['continuous']} | "
               f"with a restored route {group['restored']}")
        for row in group.get("rows", ()):
            title = label(row["first_consumer"])
            if row["first_consumer"] != row["last_consumer"]:
                title += " -> " + label(row["last_consumer"])
            if row["selected_root"]:
                title += " (root)"
            yield (f"  {title} | builds {row['present']} | changed steps {row['changed_steps']} | "
                   f"lost {row['lost']} | gained {row['gained']} | "
                   f"continuous {row['continuous']} | restored {row['restored']}")
        if group["omitted"] and group["limit"]:
            yield f"  {group['omitted']} more consumers (use --limit all)"


def _event_lines(data: dict, label: Callable[[dict], str]) -> Iterator[str]:
    focus = " | " + ", ".join(data["names"]) if data["names"] else ""
    yield f"Change events ({data['total']}){focus}"
    counts = data["counts"]
    yield (f"  Root changes {counts['root_changes']} | packages -{counts['removed']} +{counts['added']} | "
           f"links -{counts['edges_removed']} +{counts['edges_added']} | "
           f"versions {counts['version_changes']} | checksums {counts['checksum_changes']} | "
           f"roles {counts['role_changes']}")
    for row in data["rows"]:
        step, kind, change = row["step"], row["kind"], row["change"]
        if kind == "root_changes":
            text = f"root {label(change['before'])} -> {label(change['after'])}"
        elif kind in ("added", "removed"):
            text = f"package {kind} {label(change)}"
        elif kind in ("edges_added", "edges_removed"):
            text = f"link {kind[6:]} {label(change['from'])} -> {label(change['to'])}"
        elif kind == "version_changes":
            text = (f"versions {change['name']}  {', '.join(change['before'])} -> "
                    f"{', '.join(change['after'])}")
        else:
            key = "role" if kind == "role_changes" else "checksum"
            text = (f"{key} {label(change['package'])}  {change['before'] or '(missing)'} -> "
                    f"{change['after'] or '(missing)'}")
        yield f"  [{step} -> {step + 1}] {text}"
    if data["omitted"] and data["limit"]:
        yield f"  {data['omitted']} more (use --limit all)"


def _lifetime_lines(data: dict, label: Callable[[dict], str]) -> Iterator[str]:
    if data["names"]:
        yield "Lifetimes for names and incident links | " + ", ".join(data["names"])
    for key, title in (("packages", "Package IDs"), ("edges", "Directed links")):
        group = data[key]
        yield (f"{title} ({group['total']}) | additions {group['additions']} | "
               f"removals {group['removals']} | reintroduced {group['reintroduced']}")
        yield "  " + " | ".join(f"{name} {n}" for name, n in group["counts"].items())
        for row in group["rows"]:
            item = (label(row["package"]) if "package" in row else
                    label(row["from"]) + " -> " + label(row["to"]))
            spans = ", ".join(str(span["first"]) if span["first"] == span["last"]
                              else f"{span['first']}-{span['last']}" for span in row["spans"])
            yield f"  {item}  ({row['state']})  builds {spans}"
        if group["omitted"] and data["limit"]:
            yield f"  {group['omitted']} more (use --limit all)"


def _bridge_lines(data: dict, label: Callable[[dict], str]) -> Iterator[str]:
    yield f"Single link removals from {label(data['root'])}"
    yield f"Links {data['edges']} | removals that disconnect IDs {data['with_losses']}"
    if data["rows"]:
        yield "IDs lost | dependency link"
    for row in data["rows"]:
        yield f"  {row['disconnected']:>4} | {label(row['from'])} -> {label(row['to'])}"
    if data["omitted"]:
        yield f"  {data['omitted']} more (use --limit all)"
    if "edge" in data:
        edge = data["edge"]
        yield f"Without {label(edge['from'])} -> {label(edge['to'])}"
        if edge["alternate"] is not None:
            yield (f"  Target depth {edge['before_distance']} -> {edge['after_distance']} | "
                   "all IDs remain reachable")
            yield "  Surviving route: " + " -> ".join(map(label, edge["alternate"]))
        else:
            yield f"  IDs disconnected ({len(edge['disconnected'])})"
            for p in edge["disconnected"]:
                yield f"    {label(p)}"


def _dominator_lines(data: dict, label: Callable[[dict], str]) -> Iterator[str]:
    if data["mode"] == "edges":
        yield from _bridge_lines(data, label)
        return
    yield f"Single package removals from {label(data['root'])}"
    yield (f"Dependencies {data['dependencies']} | "
           f"removals that disconnect other IDs {data['with_losses']}")
    if data["rows"]:
        yield "Other IDs lost | package | closest unavoidable ancestor"
    for item in data["rows"]:
        yield (f"  {item['disconnected']:>4} | {label(item['package'])} | "
               f"{label(item['immediate_dominator'])}")
    if data["omitted"]:
        yield f"  {data['omitted']} more (use --limit all)"
    if "target" in data:
        target = data["target"]
        yield f"Focus on {label(target['package'])}"
        yield "  On every route, in order: " + ", ".join(map(label, target["ancestors"]))
        yield f"  Other IDs disconnected ({len(target['disconnected'])})"
        for package in target["disconnected"]:
            yield f"    {label(package)}"


def _footprint_lines(data: dict, label: Callable[[dict], str]) -> Iterator[str]:
    yield f"Direct dependency footprints of {label(data['root'])}"
    yield (f"Distinct dependencies: {data['dependencies']} | exclusive {data['exclusive']} | "
           f"shared {data['shared']}")
    yield "Exclusive IDs lose all routes if only that direct edge is removed."
    for row in data["branches"]:
        branch = label(row["branch"])
        status = "retained" if row["retained"] else "lost"
        yield (f"  {branch}  total {row['total']} | exclusive {row['exclusive']} | "
               f"shared {row['shared']} | branch {status}")
    if "packages" in data:
        yield "Dependency <- contributing direct packages"
        for row in data["packages"]:
            yield f"  {label(row['package'])} <- " + ", ".join(map(label, row["branches"]))
    if "target" in data:
        target = data["target"]
        yield f"Routes to {label(target['package'])} via {len(target['branches'])} direct edges"
        for path in target["paths"]:
            yield "  " + " -> ".join(map(label, path))
        if target["omitted"]:
            yield f"  {target['omitted']} more routes (increase --limit)"


def _duplicate_lines(data: dict, label: Callable[[dict], str]) -> Iterator[str]:
    yield (f"Names with multiple versions: {len(data['duplicates'])} | "
           f"versions with multiple sources: {len(data['source_variants'])}")
    for item in data["explanations"]:
        yield f"{item['name']} ({len(item['packages'])} package IDs)"
        for p in item["packages"]:
            via = ", ".join(map(label, p["branches"]))
            placement = "selected root" if p["role"] == "root" else f"{p['role']} via {via}"
            yield f"  {label(p)}  {placement}"
            if p["path"] is not None:
                yield "    " + " -> ".join(map(label, p["path"]))
        for row in item["overlaps"]:
            branch = label(row["branch"])
            if len(row["versions"]) > 1:
                yield f"  {branch} reaches versions " + ", ".join(row["versions"])
            if row["source_variant_versions"]:
                versions = ", ".join(row["source_variant_versions"])
                yield f"  {branch} reaches multiple sources of {versions}"
    if data["omitted_paths"]:
        yield f"Shortest paths omitted: {data['omitted_paths']} (see --limit)"


def _coexistence_lines(data: dict, label: Callable[[dict], str]) -> Iterator[str]:
    yield (f"Branch and package name pairs | {data['names']} names with overlap | "
           f"{data['changed_names']} names changed")
    for key, title in (("multi_version", "Multiple versions"), ("source_twins", "Same-version sources")):
        row = data[key]
        yield (f"{title} | {row['before']} -> {row['after']} | gained {row['gained']} | "
               f"lost {row['lost']} | retained {row['retained']}")
    changes = data["changes"]
    yield f"Changed pairs ({changes['total']})"
    for row in changes["rows"]:
        note = " [unpaired variant]" if row["ambiguous"] else ""
        yield (f"  {row['name']}{note} | versions {row['multi_version']} | "
               f"same-version sources {row['source_twins']}")
        for key in ("before", "after"):
            group = row[key]
            if group is None:
                yield f"    {key.title()} | branch absent"
            else:
                ids = ", ".join(map(label, group["packages"])) or "none"
                yield f"    {key.title()} via {label(group['branch'])} | {ids}"
    if changes["omitted"]:
        yield f"  {changes['omitted']} more (use --limit all)"
    for side, group in data.get("witnesses", {}).items():
        yield f"Paths for changed pairs {side} ({len(group['paths'])} of {group['total']})"
        for path in group["paths"]:
            yield "  " + " -> ".join(map(label, path))


def _branch_lines(data: dict, label: Callable[[dict], str]) -> Iterator[str]:
    def via(values: list[dict]) -> str:
        return ", ".join(map(label, values)) or "(none)"

    counts = data["counts"]
    yield (f"Distinct dependencies: {data['before']} -> {data['after']} | "
           f"added {counts['added']} | removed {counts['removed']}")
    yield (f"Retained: moved {counts['moved']} | coverage changed {counts['coverage_changed']} | "
           f"branch ID only {counts['identity_only']} | unchanged {counts['unchanged']}")
    yield "Branch footprints (totals overlap)"
    for row in data["branches"]:
        left = label(row["before"]) if row["before"] else "(none)"
        right = label(row["after"]) if row["after"] else "(none)"
        heading = left if row["match"] == "exact" else f"{left} -> {right}"
        if row["ambiguous"]:
            heading += " [unpaired variant]"
        yield f"  {heading}"
        yield (f"    total {row['before_total']} -> {row['after_total']} | "
               f"exclusive {row['before_exclusive']} -> {row['after_exclusive']} | "
               f"lost {row['lost']} | gained {row['gained']}")
    changes = data["changes"]
    yield f"Dependency first-hop changes ({changes['total']})"
    for row in changes["rows"]:
        state = row["state"].replace("_", " ")
        note = ", unpaired variant" if row["ambiguous"] else ""
        yield (f"  {label(row['package'])} [{state}{note}]  "
               f"{via(row['before'])} -> {via(row['after'])}")
    if changes["omitted"]:
        yield f"  {changes['omitted']} more (use --limit all)"
    for side, group in data.get("witnesses", {}).items():
        yield f"First-hop paths {side} ({len(group['paths'])} of {group['total']})"
        for path in group["paths"]:
            yield "  " + " -> ".join(map(label, path))
