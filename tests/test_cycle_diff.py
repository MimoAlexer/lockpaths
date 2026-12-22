"""Cycle reporting via live and archived comparisons, including root renames."""

import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from lockpaths.bundle import bundle
from lockpaths.comparison import Comparison, comparison_report, diff
from lockpaths.cycle_diff import cycle_report
from lockpaths.markdown import markdown
from lockpaths.model import InputError, Lockfile
from lockpaths.stats import cycle_group


ROOT = Path(__file__).resolve().parents[1]
PAIR = ("examples/cycles.lock", "examples/cycles-next.lock")


def graph(rows):
    return Lockfile({"package": [{"name": key, "version": "1.0.0", "dependencies": list(links)}
                                for key, links in rows.items()]})


def change(a, b, *trace):
    old, new = graph(a), graph(b)
    return diff(old, new, old.select("old"), new.select("new"), trace=trace, cycles=True)


def names(path):
    return [p["name"] for p in path]


class CycleTests(unittest.TestCase):
    def cli(self, *args, files=PAIR, status=0, raw=False):
        command = [sys.executable, "-B", "-S", "-m", "lockpaths", "diff", *files, *args]
        if not raw:
            command.append("--json")
        process = subprocess.run(command, cwd=ROOT, capture_output=True, timeout=30, encoding="utf-8")
        self.assertEqual(process.returncode, status, (process.stderr, process.stdout[:200]))
        if status == 2:
            self.assertNotIn("Traceback", process.stderr)
            self.assertFalse(process.stdout)
            return process.stderr
        self.assertFalse(process.stderr)
        return process.stdout if raw else json.loads(process.stdout)

    def test_entering_and_leaving_a_cycle_are_distinct_from_edits(self):
        data = self.cli("--cycles", "--limit", "all", "--cycle-exit-code", status=1)["cycles"]
        self.assertEqual(data["edges"], dict(gained=4, lost=3, retained=4, became_cyclic=1,
                                             ceased_cyclic=1, added=3, removed=2))
        self.assertEqual(data["packages"], dict(gained=1, lost=2, retained=4))
        merge, dissolution, formation = data["changes"]["rows"]
        self.assertEqual([row["state"] for row in (merge, dissolution, formation)],
                         ["merged", "dissolved", "formed"])
        self.assertEqual([(e["from"]["name"], e["to"]["name"]) for e in merge["edges_gained"]
                          if e["existing"]], [("c", "sink")])
        self.assertTrue(dissolution["edges_lost"][0]["existing"])
        self.assertEqual(names(formation["after"][0]["witness"]), ["lonely", "lonely"])

    def test_traces_and_cap_do_not_change_count_or_status(self):
        result = self.cli("--cycles", "--limit", "1", "--trace", "test", "--trace", "lonely",
                          "--exit-code", status=1)["cycles"]
        group = result["changes"]
        self.assertEqual((group["total"], group["matching"], group["omitted"]), (3, 2, 1))
        self.assertEqual(group["rows"][0]["state"], "dissolved")
        self.assertEqual(result["focus"]["before"]["omitted"], 1)
        self.assertIsNone(result["focus"]["before"]["rows"][0]["witness"])
        other = self.cli("--cycles", "--trace", "app", "--cycle-exit-code", status=1)["cycles"]
        self.assertEqual(other["changes"]["matching"], 0)
        self.assertTrue(other["changed"])

    def test_scoped_and_archived_trace_use_shortest_cycle_through_anchor(self):
        args = ("--cycles", "--trace", "b", "--alias-sources")
        data = self.cli(*args, "--root", "app")["cycles"]
        self.assertEqual(data["changes"]["total"], 1)
        for key, middle in (("before", "c"), ("after", "sink")):
            self.assertEqual(names(data["focus"][key]["rows"][0]["witness"]), ["b", middle, "b"])
        old, new = [Lockfile.load(ROOT / name) for name in PAIR]
        with TemporaryDirectory() as directory:
            output = Path(directory).resolve() / "paired cycles.zip"
            bundle(Comparison(old, new, old.select("app"), new.select("app")), output,
                   alias=True, trace=["b"])
            self.assertEqual(self.cli(*args, files=(output, "--from-bundle"))["cycles"], data)
            before = self.cli(*args, "--root", "app", "--markdown", raw=True)
            after = self.cli(*args, "--markdown", files=(output, "--from-bundle"), raw=True)
            self.assertEqual(before, after)
            self.assertIn("### Merged", before)

    def test_aligned_roots_and_equal_size_rewiring(self):
        left = {"old": ["a"], "a": ["b", "a"], "b": ["old"]}
        same = {"new": ["a"], "a": ["b", "a"], "b": ["new"]}
        equal = change(left, same)
        self.assertTrue(equal["changed"])
        self.assertFalse(equal["cycles"]["changed"])
        self.assertEqual(equal["cycles"]["states"]["unchanged"], 1)
        changed = change(left, {"new": ["a"], "a": ["b"], "b": ["new", "b"]}, "a")["cycles"]
        self.assertTrue(changed["roots_aligned"])
        self.assertEqual(changed["states"]["rewired"], 1)
        self.assertEqual(changed["edges"]["retained"], 3)
        self.assertEqual(names(changed["focus"]["after"]["rows"][0]["witness"]), ["a", "b", "new", "a"])
        self.assertEqual(names(changed["focus"]["before"]["rows"][0]["witness"]), ["a", "a"])

    def test_surviving_root_ids_cannot_be_coalesced(self):
        data = change({"old": ["new"], "new": ["old"]}, {"new": ["old"], "old": ["new"]})
        self.assertTrue(data["changed"])
        self.assertFalse(data["cycles"]["roots_aligned"])
        self.assertFalse(data["cycles"]["changed"])
        self.assertIn("exact IDs", markdown(data))

    def test_a_link_whose_parent_left_the_scope_may_remain_in_the_file(self):
        args = ("--cycles", "--root", "test")
        text = self.cli(*args, raw=True)
        self.assertIn("1 package, 0 edges", text)
        self.assertIn("Parent left scope for lab@1.0.0 -> test@1.0.0", text)
        self.assertIn("Removed test@1.0.0 -> lab@1.0.0", text)
        reverse = self.cli(*args, files=PAIR[::-1])["cycles"]
        parent, other = reverse["changes"]["rows"][0]["edges_gained"]
        self.assertFalse(parent["parent_in_both"])
        self.assertTrue(other["parent_in_both"])

    def test_only_global_changes(self):
        args = ("--cycles", "--root", "app")
        files = ("examples/before.lock", "examples/after.lock")
        data = self.cli(*args, "--cycle-exit-code", files=files)
        self.assertTrue(data["changed"])
        self.assertFalse(data["cycles"]["changed"])
        self.assertIn("No change to cyclic links", self.cli(*args, "--exit-code", files=files,
                                                             status=1, raw=True))

    def test_invalid_arguments(self):
        self.assertIn("--cycle-exit-code requires --cycles",
                      self.cli("--cycle-exit-code", "--alias-sources", status=2))
        for args in (("--cycle-exit-code",), ("--cycles", "--impact"), ("--cycles", "--limit", "0"),
                     ("--cycles", "--cycle-exit-code", "--exit-code")):
            self.cli(*args, status=2)
        old, new = [Lockfile.load(ROOT / name) for name in PAIR]
        with self.assertRaises(InputError):
            cycle_report(Comparison(old, new, None, None), 0, set())

    def test_large_comparison_only_expands_shown_groups(self):
        n = 3000
        graph_a = graph({f"a{i}": [f"a{i}"] for i in range(n)})
        graph_b = graph({f"a{i}": [] for i in range(n)})
        with patch("lockpaths.cycle_diff.cycle_group", wraps=cycle_group) as render:
            delta = Comparison(graph_a, graph_b, None, None)
            data = comparison_report(delta, cycles=True, limit=2)["cycles"]
            self.assertEqual(data["changes"]["omitted"], n - 2)
            self.assertEqual(render.call_count, 2)
        ring = graph({f"a{i}": [f"a{(i + 1) % n}"] for i in range(n)})
        data = diff(graph_b, ring, None, None, cycles=True)["cycles"]
        path = data["changes"]["rows"][0]["after"][0]["witness"]
        self.assertEqual(len(path), n + 1)
        self.assertEqual(path[0], path[-1])
