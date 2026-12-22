"""Check two-build omission reports, limits, rendering and deep-tree behavior."""

import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

from lockpaths.comparison import diff
from lockpaths.dominators import DominatorTree
from lockpaths.model import Lockfile
from tools.benchmark_dominators import chain, verify

ROOT = Path(__file__).resolve().parents[1]
BEFORE = ROOT / "examples/loss-before.lock"
AFTER = ROOT / "examples/loss-after.lock"


class RemovalComparisonCLI(unittest.TestCase):
    def run_diff(self, *flags, old=BEFORE, new=AFTER, root="studio", code=0, payload=None,
                 kind="json"):
        argv = [sys.executable, "-B", "-S", "-m", "lockpaths", "diff", old, new,
                "--dominators", *flags]
        if root:
            argv.extend(["--root", root])
        if kind != "text":
            argv.append("--" + kind)
        result = subprocess.run(argv, cwd=ROOT, input=payload, capture_output=True,
                                text=True, timeout=20)
        self.assertEqual(result.returncode, code, (result.stdout, result.stderr))
        if code == 2:
            self.assertFalse(result.stdout)
            self.assertNotIn("Traceback", result.stderr)
            return result.stderr
        self.assertFalse(result.stderr)
        if kind == "json":
            data = json.loads(result.stdout)
            self.assertEqual((data["command"], data["schema_version"]), ("diff", 1))
            return data["dominators"]
        return result.stdout

    def test_equal_counts_with_partially_overlapping_sets(self):
        data = self.run_diff("--trace", "capture", "--alias-sources", "--exit-code", code=1)
        self.assertEqual((data["before"], data["after"]), (9, 9))
        self.assertNotIn(".invalid", json.dumps(data))
        self.assertEqual(data["counts"], {"expanded": 1, "reduced": 1, "mixed": 2,
                                          "removed": 1, "added": 1, "unchanged": 4})
        row = data["changes"]["rows"][0]
        self.assertEqual(row["package"]["name"], "capture")
        self.assertEqual((row["before"], row["after"], row["lost_in_both"]), (3, 3, 1))
        self.assertEqual((row["before_only"], row["after_only"]), (2, 2))
        example = {e["state"]: e["affected"]["name"] for e in data["examples"]["rows"]}
        self.assertEqual(example, {"left_scope": "codec", "escaped": "pixels",
                                   "newly_dependent": "audio", "entered_scope": "codec"})
        for key in example:
            self.assertEqual(row[key], 1)

    def test_row_and_example_limits_are_independent(self):
        data = self.run_diff("--limit", "1", "--trace", "export")
        self.assertEqual((data["changes"]["total"], data["changes"]["omitted"]), (6, 5))
        self.assertEqual((data["examples"]["total"], data["examples"]["omitted"]), (2, 1))
        self.assertEqual(data["changes"]["rows"][0]["package"]["name"], "capture")
        self.assertEqual(data["examples"]["rows"][0]["package"]["name"], "export")
        self.assertEqual(data["examples"]["rows"][0]["affected"]["name"], "audio")

    def test_swapping_builds_exchanges_loss_sets(self):
        flags = ("--trace", "capture", "--trace", "catalog", "--limit", "all")
        data = self.run_diff(*flags)
        reverse = self.run_diff(*flags, old=AFTER, new=BEFORE)
        for a, b in zip(data["changes"]["rows"], reverse["changes"]["rows"], strict=True):
            self.assertEqual(a["package"], b["package"])
            self.assertEqual(a["lost_in_both"], b["lost_in_both"])
            for x, y in (("before", "after"), ("before_only", "after_only"),
                         ("left_scope", "entered_scope"), ("escaped", "newly_dependent")):
                self.assertEqual(a[x], b[y])

    def test_text_markdown_and_source_aliases(self):
        flags = ("--trace", "capture", "--limit", "1", "--alias-sources")
        text = self.run_diff(*flags, kind="text")
        self.assertIn("(mixed)  3 -> 3 | lost in both 1", text)
        self.assertIn("3 more removal effects", text)
        md = self.run_diff(*flags, kind="markdown")
        self.assertIn("## Single package removals", md)
        self.assertIn("| mixed | 3 | 3 | 1 | 2 | 2 | 1 | 1 |", md)
        self.assertIn("**Rows omitted** 5", md)
        self.assertIn("**Removal effects omitted** 3", md)
        self.assertNotIn(".invalid", md + text)

    def test_remapped_root_does_not_change_any_dependency_loss_set(self):
        raw = BEFORE.read_text(encoding="utf-8").replace('"studio"', '"editor"')
        flags = ("--after-root", "editor", "--exit-code")
        data = self.run_diff(*flags, new="-", payload=raw, code=1)
        self.assertEqual(data["counts"]["unchanged"], 9)
        self.assertEqual(data["changes"]["total"], 0)
        for kind in ("text", "markdown"):
            self.assertIn("loss sets are unchanged",
                          self.run_diff(*flags, new="-", payload=raw, code=1, kind=kind))
        identical = self.run_diff("--exit-code", new=BEFORE)
        self.assertEqual(identical["changes"], data["changes"])

    def test_repeated_affected_ids_count_as_distinct_removal_effects(self):
        args = ("--trace", "draw", "--trace", "capture", "--trace", "export")
        full = self.run_diff(*args)["examples"]
        ids = {(i["affected"]["name"], i["affected"]["source"]) for i in full["rows"]}
        self.assertEqual((full["total"], len(ids)), (7, 5))
        text = self.run_diff(*args, "--limit", "1", kind="text")
        self.assertIn("6 more removal effects", text)
        md = self.run_diff(*args, "--limit", "1", kind="markdown")
        self.assertIn("**Removal effects omitted** 6", md)

    def test_root_rotation_explains_added_and_removed_candidates(self):
        flags = ("--after-root", "notes", "--trace", "capture")
        for kind in ("text", "markdown"):
            report = self.run_diff(*flags, root="capture", new=BEFORE, kind=kind)
            self.assertIn("Each selected root is excluded.", report)
        data = self.run_diff(*flags, root="capture", new=BEFORE)
        self.assertEqual((data["counts"]["added"], data["counts"]["removed"]), (1, 1))

    def test_missing_root_and_incompatible_views(self):
        self.assertIn("requires --root", self.run_diff(root=None, code=2))
        self.assertIn("--routes", self.run_diff("--routes", code=2))
        self.assertIn("--limit", self.run_diff("--limit", "0", code=2))


class LargeRemovalComparison(unittest.TestCase):
    def test_long_nested_intervals_without_descendant_expansion(self):
        length = 5200
        old = Lockfile.from_bytes(chain(length))
        new = Lockfile.from_bytes(chain(length, True))
        with patch.object(DominatorTree, "descendants", side_effect=AssertionError):
            report = diff(old, new, old.select("app"), new.select("app"), dominators=True,
                          limit=2, trace=["p1"])
        verify(report, length)
        self.assertEqual(report["dominators"]["counts"]["unchanged"], 2)

    def test_every_changed_candidate_includes_only_two_swapped_leaves(self):
        length = 65
        old = Lockfile.from_bytes(chain(length))
        new = Lockfile.from_bytes(chain(length, True))
        report = diff(old, new, old.select("app"), new.select("app"), dominators=True,
                      limit=None, trace=[f"p{i}" for i in range(1, length + 1)])["dominators"]
        self.assertEqual(report["examples"]["total"], 2 * length)
        by_candidate = {}
        for item in report["examples"]["rows"]:
            by_candidate.setdefault(item["package"]["name"], []).append(item["affected"]["name"])
        self.assertEqual(len(by_candidate), length)
        self.assertTrue(all(names == ["red", "blue"] for names in by_candidate.values()))
