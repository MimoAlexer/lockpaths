"""Cycle history at the CLI and across renamed or colliding application roots."""

import json
from pathlib import Path
from subprocess import run
import sys
import unittest
from unittest.mock import patch

from lockpaths.comparison import diff
from lockpaths.graph import strong_components
from lockpaths.history import history
from lockpaths.model import InputError, Lockfile
from tools.benchmark_history import graph as fixture


ROOT = Path(__file__).resolve().parents[1]
BEFORE, AFTER = "examples/cycles.lock", "examples/cycles-next.lock"


def graph(**rows):
    return Lockfile({"package": [{"name": name, "version": "1.0.0", "dependencies": list(deps)}
                                 for name, deps in rows.items()]})


class CycleHistoryTests(unittest.TestCase):
    def cli(self, *args, status=0, raw=False):
        command = [sys.executable, "-B", "-S", "-m", "lockpaths", "history", *args]
        if not raw:
            command.append("--json")
        proc = run(command, cwd=ROOT, encoding="utf-8", capture_output=True, timeout=30)
        self.assertEqual(proc.returncode, status, (proc.stdout[:200], proc.stderr))
        if status == 2:
            self.assertFalse(proc.stdout)
            self.assertNotIn("Traceback", proc.stderr)
            return proc.stderr
        self.assertFalse(proc.stderr)
        return proc.stdout if raw else json.loads(proc.stdout)

    def test_cyclic_intervals_are_different_from_edge_presence(self):
        args = (BEFORE, AFTER, BEFORE, "--name", "lab")
        regular = self.cli(*args, "--lifetimes")["lifetimes"]
        self.assertEqual(regular["edges"]["counts"]["persistent"], 1)
        result = self.cli(*args, "--cycles", "--cycle-exit-code", status=1)["cycle_history"]
        self.assertEqual(result["changed_steps"], 2)
        self.assertTrue(result["returned_to_baseline"])
        self.assertEqual(result["totals"]["edges"]["ceased_cyclic"], 2)
        links = result["lifetimes"]["edges"]
        self.assertEqual(links["counts"]["interrupted"], 2)
        self.assertEqual(links["rows"][0]["spans"], [{"first": 1, "last": 1}, {"first": 3, "last": 3}])
        text = self.cli(*args, "--cycles", raw=True)
        self.assertIn("original set of cyclic links", text)
        self.assertIn("lab@1.0.0 -> test@1.0.0  (interrupted)  builds 1, 3", text)

    def test_summaries_and_filters_do_not_change_global_status(self):
        args = (BEFORE, "--cycles", AFTER, "--name", "lab", BEFORE, "--root", "app")
        result = self.cli(*args, "--summary", "--cycle-exit-code", status=1)["cycle_history"]
        self.assertEqual(result["lifetimes"]["edges"]["total"], 0)
        self.assertEqual(result["totals"]["states"]["split"], 1)
        self.assertEqual(result["totals"]["states"]["dissolved"], 0)
        controls = ("examples/before.lock", "examples/after.lock", "--root", "app", "--cycles")
        data = self.cli(*controls, "--cycle-exit-code", "--alias-sources", "--trace", "stamp")
        self.assertNotIn(".invalid", json.dumps(data))
        self.assertTrue(data["changed"])
        self.assertFalse(data["cycle_history"]["changed"])
        self.cli(*controls, "--exit-code", status=1)

    def test_root_alignment_is_pairwise_and_can_differ_at_endpoints(self):
        seq = [graph(a="x", x="a"), graph(b="x", x="b"), graph(c="xa", x="c", a="")]
        with patch("lockpaths.cycle_diff.strong_components", wraps=strong_components) as walks:
            data = history(iter(seq), "a", root_at={2: "b", 3: "c"}, cycles=True)["cycle_history"]
            self.assertEqual(walks.call_count, 3)
        self.assertFalse(data["changed"])
        self.assertTrue(all(s["roots_aligned"] for s in data["transitions"]))
        self.assertFalse(data["net"]["roots_aligned"])
        self.assertEqual(data["net"]["states"]["exchanged"], 1)
        self.assertTrue(data["net"]["changed"])
        self.assertEqual(data["lifetimes"]["edges"]["total"], 6)
        self.assertEqual(data["lifetimes"]["packages"]["counts"]["persistent"], 1)

    def test_acyclic_renamed_root_still_maps_surviving_link(self):
        a, b = graph(a="x", x="a"), graph(b="x", x="")
        result = history([a, b, a], "a", root_at={2: "b"}, cycles=True)["cycle_history"]
        old, new = result["transitions"]
        self.assertEqual(old["edges"]["ceased_cyclic"], 1)
        self.assertEqual(new["edges"]["became_cyclic"], 1)
        self.assertEqual(result["net"]["states"]["unchanged"], 1)

    def test_adjacent_pair_matches_diff_including_self_loop_and_ordinary_root(self):
        seq = [graph(a="ax", x="a"), graph(b="bx", x="b"),
               graph(b="ax", a="b", x="a"), graph(a="ax", x="a")]
        roots = "abba"
        result = history(seq, root_at=dict(enumerate(roots, 1)), cycles=True)["cycle_history"]
        for i, j, event in [(0, 1, result["transitions"][0]), (1, 2, result["transitions"][1]),
                            (2, 3, result["transitions"][2]), (0, 3, result["net"])]:
            reference = diff(seq[i], seq[j], seq[i].select(roots[i]), seq[j].select(roots[j]),
                             cycles=True)["cycles"]
            for key in ("states", "edges", "packages", "roots_aligned", "changed"):
                self.assertEqual(event[key], reference[key])

    def test_limits_avoid_unnecessary_paths(self):
        seq = [Lockfile.from_bytes(fixture(800, state, True)) for state in (True, False, True)]
        with patch("lockpaths.cycle_diff.cycle_group", side_effect=AssertionError):
            data = history(seq, root="app", cycles=True, limit=2)["cycle_history"]
            summary = history(seq, root="app", cycles=True, summary=True)["cycle_history"]
        self.assertEqual(data["lifetimes"]["edges"]["omitted"], 1598)
        self.assertEqual(summary["lifetimes"]["packages"]["omitted"], 801)
        self.assertEqual(summary["totals"], data["totals"])

    def test_invalid_views_and_status(self):
        self.assertIn("--cycle-exit-code requires --cycles",
                      self.cli(BEFORE, AFTER, "--cycle-exit-code", "--alias-sources", status=2))
        for invalid in (("--events",), ("--lifetimes",), ("--table", "edges"),
                        ("--route-exit-code",), ("--cycle-exit-code", "--exit-code")):
            self.cli(BEFORE, AFTER, "--cycles", *invalid, status=2)
        with self.assertRaises(InputError):
            history([], cycles=True, routes="p")
