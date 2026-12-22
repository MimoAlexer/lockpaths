"""Check impact boundaries, path output and exact CLI statuses."""

from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path

from lockpaths.model import Lockfile
from lockpaths.reports import diff

ROOT = Path(__file__).resolve().parents[1]
OLD = "examples/impact-before.lock"
NEW = "examples/impact-after.lock"


def graph(edges, version="1.0.0", checksum=None):
    rows = []
    for package, children in edges.items():
        row = {"name": package, "version": version if package == "root" else "1.0.0",
               "dependencies": list(children)}
        if package == checksum:
            row["checksum"] = "recorded"
        rows.append(row)
    return Lockfile({"package": rows})


def names(sequence):
    return [p["name"] for p in sequence]


class ChangeImpactTests(unittest.TestCase):
    def invoke(self, *args, pair=(OLD, NEW), status=0):
        proc = subprocess.run(
            [sys.executable, "-B", "-S", "-m", "lockpaths", "diff", *pair, "--impact", *args],
            cwd=ROOT, capture_output=True, encoding="utf-8", timeout=15,
        )
        self.assertEqual(proc.returncode, status, (proc.stdout, proc.stderr))
        if status == 2:
            self.assertFalse(proc.stdout)
            self.assertTrue(proc.stderr)
            self.assertNotIn("Traceback", proc.stderr)
            return proc.stderr
        self.assertFalse(proc.stderr)
        return json.loads(proc.stdout) if "--json" in args else proc.stdout

    def test_cycle_does_not_leak_across_the_changed_root(self):
        data = self.invoke("--root", "studio", "--limit", "1", "--alias-sources",
                           "--trace", "render", "--json", "--exit-code", status=1)
        self.assertNotIn(".invalid", json.dumps(data))
        self.assertTrue(data["changed"])
        self.assertTrue(data["impact"]["root_changed"])
        self.assertNotIn("edges_added", data)
        for side in ("before", "after"):
            report = data["impact"][side]
            site, = report["sites"]["rows"]
            self.assertEqual(site["package"]["name"], "brush")
            self.assertEqual(site["reasons"], ["dependencies"])
            self.assertEqual(report["unaffected"], 2)
            consumer, = report["consumers"]["rows"]
            self.assertEqual(consumer["role"], "root")
            self.assertEqual(consumer["next"]["name"], "editor")
            self.assertEqual(consumer["distance"], 3)
            self.assertEqual(report["consumers"]["omitted"], 2)
            self.assertEqual(report["witnesses"]["omitted"], 1)
            self.assertEqual(names(report["witnesses"]["rows"][0]["path"]),
                             ["studio", "editor", "render", "brush"])

    def test_all_witnesses_text_and_markdown(self):
        args = ["--root", "studio", "--limit", "all", "--trace", "render", "--alias-sources"]
        data = self.invoke(*args, "--json")
        self.assertIsNone(data["impact"]["limit"])
        for side in ("before", "after"):
            report = data["impact"][side]
            self.assertEqual([r["package"]["name"] for r in report["consumers"]["rows"]],
                             ["studio", "editor", "render"])
            self.assertEqual(names(report["witnesses"]["rows"][1]["path"]), ["render", "brush"])
        text = self.invoke(*args)
        self.assertIn("Before | change sites 1 | upstream consumers 3 | unaffected 2", text)
        self.assertIn("editor@1.0.0 -> render@1.0.0 -> brush@1.0.0", text)
        md = self.invoke("--root", "studio", "--markdown", "--limit", "1", "--alias-sources")
        self.assertIn("## After impact", md)
        self.assertIn("**Rows omitted** 2", md)
        self.assertNotIn(".invalid", md)
        self.assertNotIn("## Package IDs", md)

    def test_root_rename_alone_preserves_the_dependency_view(self):
        old = graph({"first": ["first", "lib"], "lib": ["first"]})
        new = graph({"last": ["last", "lib"], "lib": ["last"]})
        data = diff(old, new, old.select("first"), new.select("last"), impact=True)
        self.assertTrue(data["changed"])
        for side in ("before", "after"):
            self.assertEqual(data["impact"][side]["unaffected"], 2)
            self.assertEqual(data["impact"][side]["sites"]["total"], 0)
        # Without a root, exact identity changes are visible at both ends.
        whole = diff(old, new, None, None, impact=True)["impact"]
        self.assertFalse(whole["root_changed"])
        self.assertEqual(whole["before"]["sites"]["total"], 2)
        self.assertEqual(whole["after"]["sites"]["total"], 2)

    def test_changing_root_when_both_ids_are_present(self):
        g = graph({"first": ["last"], "last": ["first"]})
        result = diff(g, g, g.select("first"), g.select("last"), impact=True)["impact"]
        self.assertTrue(result["root_changed"])
        self.assertFalse(result["roots_aligned"])
        for side in ("before", "after"):
            self.assertEqual(result[side]["sites"]["total"], 0)
            self.assertEqual(result[side]["unaffected"], 2)

    def test_reselecting_root_does_not_rewrite_unchanged_incoming_edges(self):
        result = self.invoke("--root", "studio", "--after-root", "editor",
                             "--trace", "asset", "--json", pair=(OLD, OLD))
        self.assertTrue(result["changed"])
        self.assertFalse(result["impact"]["roots_aligned"])
        for side in ("before", "after"):
            self.assertEqual(result["impact"][side]["sites"]["total"], 0)
            self.assertEqual(result["impact"][side]["unaffected"], 6)

    def test_one_surviving_root_preserves_exact_identity(self):
        g = graph({"top": ["middle"], "middle": ["bottom"], "bottom": []})
        data = diff(g, g, g.select("top"), g.select("middle"), impact=True)["impact"]
        self.assertFalse(data["roots_aligned"])
        site, = data["before"]["sites"]["rows"]
        self.assertEqual(site["package"]["name"], "top")
        self.assertEqual(site["reasons"], ["left_scope"])
        self.assertEqual(data["after"]["unaffected"], 2)

    def test_self_reference_and_root_checksum_change(self):
        edges = {"root": ["root", "one"], "one": ["root"]}
        a, b = graph(edges), graph(edges, checksum="root")
        result = diff(a, b, a.select("root"), b.select("root"), impact=True)["impact"]
        for side in ("before", "after"):
            self.assertEqual(result[side]["unaffected"], 1)
            route, = result[side]["witnesses"]["rows"]
            self.assertEqual(route["reasons"], ["checksum"])
            self.assertEqual(names(route["path"]), ["root"])

    def test_deep_chain_report_is_compact(self):
        count = 2600
        nodes = [f"p{i:04}" for i in range(count)]
        edges = {node: nodes[i+1:i+2] for i, node in enumerate(nodes)}
        old, new = graph(edges), graph(edges, checksum=nodes[-1])
        report = diff(old, new, old.select(nodes[0]), new.select(nodes[0]),
                      impact=True, limit=None)["impact"]["after"]
        self.assertEqual(report["consumers"]["total"], count - 1)
        self.assertEqual(report["consumers"]["rows"][0]["distance"], count - 1)
        self.assertNotIn("path", report["consumers"]["rows"][0])
        self.assertEqual(names(report["witnesses"]["rows"][0]["path"]), nodes)

    def test_no_changes_and_incompatible_display_modes(self):
        data = self.invoke("--exit-code", "--json", pair=(OLD, OLD))
        self.assertFalse(data["changed"])
        self.assertEqual(data["impact"]["after"]["unaffected"], 6)
        for args in (["--summary"], ["--by-branch"], ["--review"], ["--limit", "0"]):
            with self.subTest(args=args):
                self.invoke(*args, status=2)
