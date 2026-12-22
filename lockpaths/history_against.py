"""Match every selected graph against an explicitly supplied source history."""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from operator import itemgetter
from pathlib import Path

from .history_check import verify_history
from .history_lineage import project_lineage, read_lineage
from .history_reader import HistoryReader, _active, open_history
from .model import InputError, OptionError
from .sources import source_aliases


def _check(condition: bool, message: str) -> None:
    if not condition:
        raise InputError(f"source comparison failed: {message}")


def _at(spans: list[tuple], position: int) -> tuple | None:
    """Last interval starting at or before this build, if it still covers it."""
    index = bisect_right(spans, position, key=itemgetter(0)) - 1
    return spans[index] if index >= 0 and position <= spans[index][1] else None


class _SourceIndex:
    """Index interval rows once. Selected build order may include arbitrary repeats."""

    def __init__(self, parent: HistoryReader, selection: list[int], alias: bool):
        self.packages = parent.packages()
        self.members = defaultdict(list)
        self.links = defaultdict(list)
        selected = sorted(set(selection))
        labels = set()
        for key, start, end, checksum in parent.db.execute("""
            SELECT package_id, first, last, checksum FROM memberships ORDER BY package_id, first
        """):
            i = bisect_left(selected, start)
            if i < len(selected) and selected[i] <= end:
                self.members[key].append((start, end, checksum))
                if alias:
                    labels.add(self.packages[key])
        # Display aliases are assigned over all selected parent builds before
        # any root narrowing. An omitted earlier source can leave a gap.
        self.aliases = source_aliases(labels)
        events = defaultdict(Counter)
        for a, b, start, end in parent.db.execute("""
            SELECT dependent_id, dependency_id, first, last
              FROM edges ORDER BY dependent_id, dependency_id, first
        """):
            i = bisect_left(selected, start)
            if i < len(selected) and selected[i] <= end:
                self.links[a, b].append((start, end))
                events[a][start] += 1
                events[a][end + 1] -= 1
        self.degrees = {}
        for key, changes in events.items():
            degree = 0
            timeline = []
            for position in sorted(changes):
                degree += changes[position]
                timeline.append((position, degree))
            self.degrees[key] = timeline

    def degree(self, package: int, position: int) -> int:
        changes = self.degrees.get(package, ())
        i = bisect_right(changes, position, key=itemgetter(0)) - 1
        return changes[i][1] if i >= 0 else 0

    def check_identities(self, child: HistoryReader) -> None:
        for key, p in child.packages().items():
            _check(key in self.packages, f"missing source package {key}")
            q = self.packages[key]
            expected = self.aliases.get(q.source, q.source)
            _check((p.name, p.version, p.source) == (q.name, q.version, expected),
                   f"identity mismatch for package {key}")

    def check_build(self, target, source, members, edges) -> None:
        index = source["snapshot_id"]
        label = f"build {target['snapshot_id']} against source build {index}"
        for field in ("file", "lock_version"):
            _check(target[field] == source[field], f"{label} has a different {field}")
        if target["root_id"] is None:
            _check(source["root_id"] is None and len(members) == source["packages"],
                   f"{label} is not the complete source graph")
        # A checked child graph is reachable from its root. If all its links
        # exist and every outgoing degree agrees (including zero), it is the
        # exact dependency closure. Incoming links from other roots do not count.
        degrees = Counter()
        for edge in edges:
            _check(_at(self.links.get(edge, ()), index) is not None,
                   f"{label} has a link missing in the source")
            degrees[edge[0]] += 1
        for key, (_, _, checksum) in members.items():
            record = _at(self.members.get(key, ()), index)
            _check(record is not None, f"{label} contains an unrecorded package {key}")
            _check(record[2] == checksum, f"{label} differs in checksum text for package {key}")
            _check(degrees[key] == self.degree(key, index),
                   f"{label} is missing a dependency of package {key}")


def _compare(child: HistoryReader, parent: HistoryReader, path: Path) -> dict:
    records = read_lineage(child)
    _check(bool(records), "no source recorded")
    first = records[0]
    _check(first["build_count"] == parent.size, "source build count differs")
    order = first["source_builds"]
    expected = project_lineage(parent, path, order)
    _check(first["sha256"] == expected[0]["sha256"], "source SHA-256 differs")
    _check(records == expected, "source metadata or inherited positions differ")
    alias = child.aliased and not parent.aliased
    index = _SourceIndex(parent, order, alias)
    index.check_identities(child)
    counts = {"memberships": 0, "edges": 0}
    rows = _active(child, "memberships", counts), _active(child, "edges", counts)
    narrowed = 0
    for i, (original, members, edges) in enumerate(zip(order, *rows, strict=True), 1):
        target, source = child.snapshot(i), parent.snapshot(original)
        index.check_build(target, source, members, edges)
        narrowed += target["root_id"] != source["root_id"]
    return {"sha256": first["sha256"], "builds_checked": len(order),
            "narrowed_builds": narrowed, "aliasing_applied": alias}


def check_sources(child: Path, parents: list[Path], depth: int) -> dict:
    """The first child has passed verify_history. Check each following file once."""
    if len(parents) > depth:
        raise OptionError(f"--against supplied more than the {depth} recorded source histories")
    checks = []
    for generation, parent in enumerate(parents, 1):
        try:
            verify_history(parent)
            with open_history(child) as current, open_history(parent) as source:
                item = _compare(current, source, parent)
            checks.append({"generation": generation, **item})
        except InputError as exc:
            raise InputError(f"generation {generation}: {exc}") from exc
        child = parent
    return {"verified_generations": len(checks), "source_checks": checks}
