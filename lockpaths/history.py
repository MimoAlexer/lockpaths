"""Compare ordered snapshots using the same identity and counting rules as diff."""

from __future__ import annotations

from collections import Counter
from typing import Iterable, Mapping

from .graph import Edge, distances, records, version_sets
from .lifetimes import Presence, lifetime_report
from .model import InputError, Lockfile, Package, valid_name
from .comparison import Comparison
from .cycle_history import CycleHistory
from .history_events import EventLog
from .history_tables import HistoryData, HistoryTable
from .trace import TraceIndex
from .route_history import RouteHistory


def _change(delta: Comparison) -> dict:
    data = delta.summary()
    return {"changed": data["changed"], "counts": data["counts"]}


def history(
    graphs: Iterable[Lockfile], root: str | None = None, *,
    summary: bool = False, trace: Iterable[str] = (),
    lifetimes: bool = False, names: Iterable[str] = (), limit: int | None = 20,
    root_at: Mapping[int, str] | None = None, events: bool = False,
    table: str | None = None, routes: str | None = None, cycles: bool = False, order: bool = False,
    target_at: Mapping[int, str] | None = None, consumers: str | None = None,
) -> dict | HistoryTable:
    """Process input in order. Only the first, previous and current graphs are needed."""
    timelines = {name: [] for name in trace}
    if not all(valid_name(name) for name in timelines):
        raise InputError("--trace expects a bare package name")
    overrides = dict(root_at or {})
    if any(type(i) is not int or i < 1 or not isinstance(value, str) or not value
           for i, value in overrides.items()):
        raise InputError("--root-at needs a positive snapshot index and a selector")
    if order and (lifetimes or events or routes is not None or table or cycles):
        raise InputError("--order requires its own history view")
    if cycles and (lifetimes or events or routes is not None or table):
        raise InputError("--cycles requires its own history view")
    if lifetimes and events:
        raise InputError("--events and --lifetimes are separate history views")
    targets = dict(target_at or {})
    if targets and routes is None:
        raise InputError("--target-at requires --routes")
    if any(type(i) is not int or i < 1 or not isinstance(s, str) or not s
           for i, s in targets.items()):
        raise InputError("--target-at needs a positive snapshot index and a selector")
    if routes is not None and (lifetimes or events or table):
        raise InputError("--routes requires its own history view")
    if consumers is not None and routes is None:
        raise InputError("--consumers requires --routes")
    route_history = RouteHistory(routes, targets, summary, consumers, limit) if routes is not None else None
    wanted = set(names)
    capture = HistoryData(table) if table is not None else None
    if capture and (lifetimes or events or wanted or timelines or summary):
        raise InputError("--table requires a complete history without filters, traces or --summary")
    if wanted and not (lifetimes or events or cycles or order):
        raise InputError("--name requires --lifetimes or --events or --cycles or --order")
    if not all(valid_name(name) for name in wanted):
        raise InputError("--name expects a bare package name")
    if limit is not None and limit < 1:
        raise InputError("the history limit must be positive")
    cycle_history = CycleHistory(wanted, limit, summary) if cycles else None
    order_history = None
    if order:
        from .order_history import OrderHistory

        order_history = OrderHistory(wanted, limit, summary)
    log = EventLog(wanted, 0 if summary else limit) if events else None
    presence: dict[Package, Presence] = {}
    links: dict[Edge, Presence] = {}
    keep_gaps = lifetimes and not summary
    export_links = table in ("edges", "database")
    save_links = lifetimes or export_links
    snapshots, transitions = [], []
    first = previous = None
    first_root = previous_root = None
    totals = Counter()
    for index, graph in enumerate(graphs, 1):
        try:
            selector = overrides.get(index, root)
            if selector is not None:
                selected = graph.select(selector)
            elif graph.partial_capture:
                selected = graph.captured_root
            elif overrides:
                raise InputError("specify --root or provide --root-at for every snapshot")
            else:
                selected = None
        except InputError as exc:
            raise InputError(f"snapshot {index}: {exc}") from exc
        depths = distances(selected, graph.dependencies) if selected else None
        scope = set(depths if depths is not None else graph.dependencies)
        if route_history is not None:
            try:
                route_history.observe(graph, selected, depths, scope)
            except InputError as exc:
                raise InputError(f"snapshot {index}: {exc}") from exc
        if order_history is not None:
            order_history.observe(graph, selected, index)
        if capture is not None:
            capture.observe(graph, depths)
        for p in scope:
            if p in presence:
                presence[p].observe(index, keep_gaps=keep_gaps and (not wanted or p.name in wanted))
            else:
                presence[p] = Presence(index, index)
            if save_links:
                for q in graph.dependencies[p]:
                    if wanted and p.name not in wanted and q.name not in wanted:
                        continue
                    edge = p, q
                    if edge in links:
                        links[edge].observe(index, keep_gaps=keep_gaps or export_links)
                    else:
                        links[edge] = Presence(index, index)
        snapshots.append({
            "index": index, "root": selected.record() if selected else None,
            "packages": len(scope), "edges": sum(len(graph.dependencies[p]) for p in scope),
            "duplicate_names": sum(len(v) > 1 for v in version_sets(scope).values()),
        })
        if timelines:
            lookup = TraceIndex(graph, selected, scope)
            for name, entries in timelines.items():
                point, _ = lookup.describe(name)
                entries.append({"index": index, **point})
        if previous is None:
            first, first_root = graph, selected
        else:
            delta = Comparison(previous, graph, previous_root, selected)
            if log is not None:
                log.observe(delta, index - 1)
            if cycle_history is not None:
                cycle_history.observe(delta, index - 1)
            change = _change(delta)
            del delta
            transitions.append({"from": index - 1, "to": index, **change})
            totals.update(change["counts"])
        previous, previous_root = graph, selected
    if not transitions:
        raise InputError("history needs at least two lockfiles in chronological order")
    if overrides and max(overrides) > len(snapshots):
        raise InputError("--root-at index exceeds the number of snapshots")
    endpoints = Comparison(first, previous, first_root, previous_root)
    net = _change(endpoints)
    changed = any(step["changed"] for step in transitions)
    transient = [p for p, seen in presence.items() if seen.first > 1 and seen.last < len(snapshots)]
    reintroduced = [p for p, seen in presence.items() if seen.runs > 1]
    result = {
        "changed": changed, "returned_to_baseline": changed and not net["changed"],
        "snapshots": snapshots, "transitions": transitions, "totals": dict(totals), "net": net,
        "transient_count": len(transient), "reintroduced_count": len(reintroduced),
    }
    if capture is not None:
        return HistoryTable(capture, result, presence, links)
    if order_history is not None:
        result["order_history"] = order_history.report()
    elif cycle_history is not None:
        result["cycle_history"] = cycle_history.report(endpoints)
    elif route_history is not None:
        result["route_history"] = route_history.report()
    elif lifetimes:
        result["lifetimes"] = lifetime_report(presence, links, len(snapshots), wanted, limit, summary)
    elif log is not None:
        result["events"] = log.report()
    elif not summary:
        result.update(transient=records(transient), reintroduced=records(reintroduced))
    if timelines:
        result["traces"] = [{"name": name, "snapshots": rows} for name, rows in timelines.items()]
    return result
