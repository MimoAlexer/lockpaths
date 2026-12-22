"""Check the history event stream against independent adjacent CLI-style diffs."""

from collections import Counter
from itertools import pairwise
import unittest

from lockpaths.comparison import diff
from lockpaths.history import history
from lockpaths.model import Lockfile, Package


DESKTOP = Package("desktop", "1.0.0")
CLIENT = Package("client", "1.0.0")
UPGRADE = Package("desktop", "2.0.0")


def build(root, newer):
    version = "2.0.0" if newer else "1.0.0"
    return Lockfile({"version": 4, "package": [
        dict(root.record(), dependencies=["adapter", "bits"] if newer else ["adapter", "codec-tools"]),
        {"name": "adapter", "version": "1.0.0", "dependencies": ["codec"]},
        {"name": "codec", "version": version, "dependencies": ["bits"]},
        {"name": "bits", "version": "1.0.0", "source": "registry+https://example.invalid/",
         "checksum": ("a" if newer else "b") * 64, "dependencies": ["adapter"]},
        {"name": "codec-tools", "version": version},
        {"name": "docs", "version": "1.0.0", "dependencies": ["codec-tools"]},
    ]})


def affected_names(kind, change):
    if kind == "root_changes":
        return {change["before"]["name"], change["after"]["name"]}
    if kind in ("edges_added", "edges_removed"):
        return {change["from"]["name"], change["to"]["name"]}
    if kind in ("role_changes", "checksum_changes"):
        return {change["package"]["name"]}
    return {change["name"]}


def adjacent_events(builds, roots):
    rows = []
    for step, ((old, left), (new, right)) in enumerate(pairwise(zip(builds, roots, strict=True)), 1):
        report = diff(old, new, left, right)
        categories = [*report["counts"], "root_changes"]
        report["root_changes"] = [] if left == right else [
            {"before": left.record(), "after": right.record()}]
        for kind in categories:
            rows.extend({"step": step, "kind": kind, "change": item} for item in report[kind])
    return categories, rows


class HistoryEventsOracleTests(unittest.TestCase):
    def check_sequence(self, builds, expected_roots, root=None, **options):
        categories, rows = adjacent_events(builds, expected_roots)
        for names in ((), ("codec",), ("client",), ("desktop", "bits"), ("docs",), ("absent",)):
            with self.subTest(names=names):
                expected = [row for row in rows if not names or
                            affected_names(row["kind"], row["change"]).intersection(names)]
                counts = Counter(row["kind"] for row in expected)
                section = history(iter(builds), root, events=True, names=names,
                                  limit=None, **options)["events"]
                self.assertIsNone(section["limit"])
                self.assertCountEqual(section["names"], names)
                self.assertEqual((section["total"], section["omitted"]), (len(expected), 0))
                self.assertEqual(section["counts"], {key: counts[key] for key in categories})
                self.assertCountEqual(section["rows"], expected)

    def test_fallback_and_root_version_change_across_an_idle_step(self):
        old, new = build(DESKTOP, False), build(CLIENT, True)
        self.check_sequence([old, new, new, build(UPGRADE, True), old],
                            [DESKTOP, CLIENT, CLIENT, UPGRADE, DESKTOP], "desktop",
                            root_at={2: "client", 3: "client"})

    def test_complete_override_map_and_rollback(self):
        old = build(DESKTOP, False)
        self.check_sequence([old, build(CLIENT, True), old], [DESKTOP, CLIENT, DESKTOP],
                            root_at={1: "desktop", 2: "client", 3: "desktop"})

    def test_whole_file_includes_outside_consumers(self):
        old = build(DESKTOP, False)
        self.check_sequence([old, build(CLIENT, True), old], [None, None, None])
