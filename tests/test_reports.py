"""Regression tests for graph algorithms and structural comparisons."""

import unittest
from pathlib import Path

from lockpaths import reports
from lockpaths.model import Lockfile

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def graph(edges, **fields):
    return Lockfile({"package": [
        dict(name=name, version="1.0.0", dependencies=children, **fields.get(name, {}))
        for name, children in edges.items()
    ]})


class ReportTests(unittest.TestCase):
    def test_deep_chain_is_iterative(self):
        count = 1800
        g = graph({f"p{i}": [f"p{i + 1}"] if i + 1 < count else [] for i in range(count)})
        report = reports.why(g, g.root(None), g.select("p1799"), 1)
        self.assertEqual(len(report["paths"][0]), count)
        self.assertEqual(report["distance"], count - 1)
        self.assertFalse(report["truncated"])

    def test_layered_diamonds_do_not_expand_all_paths(self):
        # 2**65 distinct shortest paths, of which only three are needed.
        edges = {"app": ["a0", "b0"], "sink": []}
        for level in range(65):
            for side in "ab":
                edges[f"{side}{level}"] = (
                    [f"a{level+1}", f"b{level+1}"] if level < 64 else ["sink"]
                )
        g = graph(edges)
        report = reports.why(g, g.root(None), g.select("sink"), 3)
        self.assertTrue(report["truncated"])
        self.assertEqual(report["distance"], 66)
        self.assertEqual(len(report["paths"]), 3)
        self.assertEqual(report["paths"][0][-2]["name"], "a64")
        self.assertEqual(report["paths"][1][-2]["name"], "b64")

    def test_path_precedence_cycles_and_scope(self):
        g = graph({"app": ["a", "b"], "a": ["b", "c"], "b": ["app"], "c": [],
                   "outside": ["b"]})
        r = g.select("app")
        deps = reports.deps(g, r)
        self.assertEqual([p["name"] for p in deps["direct"]], ["a", "b"])
        self.assertEqual([p["name"] for p in deps["transitive"]], ["c"])
        self.assertEqual(deps["outside_scope"], 1)
        why = reports.why(g, r, g.select("b"), 4)
        self.assertEqual([p["name"] for p in why["required_by"]], ["a", "app"])
        self.assertEqual(why["distance"], 1)
        self.assertEqual(reports.why(g, r, r, 1)["paths"], [[r.record()]])
        none = reports.why(g, r, g.select("outside"), 1)
        self.assertEqual(none["paths"], [])
        self.assertIsNone(none["distance"])
        self.assertFalse(none["truncated"])

    def test_versions_distinct_from_sources(self):
        g = Lockfile.load(EXAMPLES / "workspace.lock")
        report = reports.duplicates(g, None)
        self.assertEqual(report["duplicates"], [])
        self.assertEqual(report["source_variants"][0]["name"], "bridge")
        self.assertFalse(reports.duplicates(g, g.select("editor"))["source_variants"])
        g = Lockfile.load(EXAMPLES / "before.lock")
        group, = reports.duplicates(g, g.select("app"))["duplicates"]
        self.assertEqual(group["versions"], ["1.0.0", "2.0.0"])
        self.assertEqual([len(p["required_by"]) for p in group["packages"]], [2, 1])

    def test_demo_diff(self):
        old, new = [Lockfile.load(EXAMPLES / f"{v}.lock") for v in ("before", "after")]
        d = reports.diff(old, new, old.root(None), new.root(None))
        self.assertTrue(d["changed"])
        self.assertEqual(len(d["edges_added"]), 4)
        self.assertEqual(len(d["edges_removed"]), 4)
        self.assertEqual(d["role_changes"], [
            {"package": new.select("bits").record(), "before": "transitive", "after": "direct"}
        ])
        self.assertEqual(d["version_changes"], [
            {"name": "codec", "before": ["1.0.0", "2.0.0"], "after": ["2.0.0"]}
        ])
        self.assertEqual([p["name"] for p in d["removed"]], ["codec", "stamp"])
        self.assertEqual([p["name"] for p in d["added"]], ["stamp"])
        self.assertFalse(reports.diff(new, new, None, None)["changed"])

    def test_rewiring_without_version_changes(self):
        old = graph({"root": ["a", "b"], "a": ["b"], "b": []})
        new = graph({"b": ["a"], "root": ["b", "a"], "a": []})
        d = reports.diff(old, new, None, None)
        self.assertTrue(d["changed"])
        self.assertEqual(d["added"] + d["removed"] + d["version_changes"], [])
        self.assertEqual(d["edges_added"][0]["from"]["name"], "b")
        self.assertEqual(d["edges_removed"][0]["from"]["name"], "a")

    def test_checksum_change_and_scoped_diff(self):
        edges = {"app": ["inside"], "inside": [], "outside": []}
        old = graph(edges, outside={"checksum": "left"})
        new = graph(edges, outside={"checksum": "right"})
        d = reports.diff(old, new, None, None)
        self.assertTrue(d["changed"])
        self.assertEqual(d["checksum_changes"][0]["before"], "left")
        self.assertEqual(d["checksum_changes"][0]["after"], "right")
        self.assertFalse(reports.diff(old, new, old.select("app"), new.select("app"))["changed"])

    def test_reordering_is_not_a_change(self):
        old = graph({"root": ["a", "b"], "a": [], "b": []})
        new = graph({"b": [], "root": ["b", "a"], "a": []})
        self.assertFalse(reports.diff(old, new, None, None)["changed"])
        self.assertEqual(reports.deps(old, old.root(None)), reports.deps(new, new.root(None)))
