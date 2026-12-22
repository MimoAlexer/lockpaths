"""Exhaustive small graphs, long-chain behavior, and user-facing path order."""

from __future__ import annotations

from itertools import permutations
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

from lockpaths.alternatives import ranked_paths
from lockpaths.graph import distances
from lockpaths.model import InputError, Lockfile, Package
from lockpaths.reports import why
from tools.benchmark_paths import layered_graph

ROOT = Path(__file__).resolve().parents[1]
DETOURS = "examples/detours.lock"


class RankedTests(unittest.TestCase):
    def test_every_four_node_digraph_against_permuted_sequences(self):
        nodes = tuple(Package(n, "1.0.0") for n in "rabt")
        start, a, b, end = nodes
        possible = tuple(permutations(nodes, 2))
        options = [(start, *middle, end) for k in range(3) for middle in permutations((a, b), k)]
        connected = 0
        for mask in range(1 << len(possible)):
            links = {e for i, e in enumerate(possible) if mask & (1 << i)}
            expected = [list(path) for path in options
                        if all(e in links for e in zip(path, path[1:]))]
            if not expected:
                continue
            connected += 1
            forward = {p: tuple(q for q in (a, b, start, end) if (p, q) in links) for p in nodes}
            reverse = {p: tuple(q for q in nodes if (q, p) in links) for p in nodes}
            depth = distances(end, reverse, set(distances(start, forward)))
            self.assertEqual(ranked_paths(expected[0], forward, depth, 8, None), expected, mask)
            self.assertEqual(ranked_paths(expected[0], forward, depth, 2, None), expected[:2], mask)
            short = [p for p in expected if len(p) <= len(expected[0]) + 1]
            self.assertEqual(ranked_paths(expected[0], forward, depth, 8, 1), short, mask)
        self.assertEqual(connected, 3072)

    def test_many_paths_at_a_single_depth_avoid_deviation_search(self):
        size = 300
        graph = Lockfile.from_bytes(layered_graph(size))
        root, sink = graph.select("app"), graph.select("sink")
        with patch("lockpaths.reports.ranked_paths", side_effect=AssertionError("unexpected search")):
            page = why(graph, root, sink, 3, alternatives=True)
        self.assertTrue(page["truncated"])
        self.assertEqual(page["shortest_count"], str(1 << size))
        self.assertEqual(page["paths"], why(graph, root, sink, 3)["paths"])

    def test_first_thousand_on_complete_graph_match_permutations(self):
        from tools.benchmark_alternatives import expected, fixture

        graph = Lockfile.from_bytes(fixture())
        result = why(graph, graph.select("app"), graph.select("sink"), 1000, alternatives=True)
        self.assertTrue(result["truncated"])
        self.assertEqual([[p["name"] for p in path] for path in result["paths"]], expected(1000))

    def test_long_chain_back_edges_do_not_create_routes(self):
        size = 5200
        names = [f"p{i:04d}" for i in range(size)]
        graph = Lockfile({"package": [
            {"name": s, "version": "1.0.0",
             "dependencies": names[max(0, i - 1):i] + names[i+1:i+2]}
            for i, s in enumerate(names)
        ]})
        data = why(graph, graph.select(names[0]), graph.select(names[-1]), 4, alternatives=True)
        self.assertFalse(data["truncated"])
        route, = data["paths"]
        self.assertEqual([p["name"] for p in route], names)

    def test_unbounded_mandatory_analysis_is_independent_of_hop_budget(self):
        g = Lockfile.load(ROOT / DETOURS)
        root, sink = g.select("app"), g.select("sink")
        result = why(g, root, sink, 1, alternatives=True, max_extra_hops=0, mandatory=True)
        self.assertEqual([p["name"] for p in result["mandatory"]["packages"]],
                         ["gateway", "wire"])
        self.assertFalse(result["truncated"])
        with self.assertRaisesRegex(InputError, "--offset"):
            why(g, root, sink, 1, alternatives=True, offset=0)


class AlternativeCommandTests(unittest.TestCase):
    def cli(self, *args, status=0, text=False):
        options = [] if text else ["--json"]
        proc = subprocess.run([sys.executable, "-B", "-S", "-m", "lockpaths", "why",
                               DETOURS, "sink", "--root", "app", *args, *options], cwd=ROOT,
                              capture_output=True, encoding="utf-8", timeout=15)
        self.assertEqual(proc.returncode, status, (proc.stdout, proc.stderr))
        if status == 2:
            self.assertFalse(proc.stdout)
            self.assertNotIn("Traceback", proc.stderr)
            return proc.stderr
        self.assertFalse(proc.stderr)
        return proc.stdout if text else json.loads(proc.stdout)

    def test_depth_then_lexicographic_ties_and_eligibility(self):
        all_routes = self.cli("--alternatives")
        self.assertEqual(all_routes["shortest_count"], "1")
        self.assertEqual([len(p) - 1 for p in all_routes["paths"]], [4, 5, 5, 6])
        self.assertEqual([p[2]["name"] for p in all_routes["paths"]], ["fast", "bulk", "fast", "bulk"])
        self.assertNotIn("next_offset", all_routes)
        for limit, extra, expected, more in [(1, 0, 1, False), (2, 1, 2, True),
                                               (3, 1, 3, False), (3, 2, 3, True)]:
            data = self.cli("--alternatives", "--limit", str(limit), "--max-extra-hops", str(extra))
            self.assertEqual(data["paths"], all_routes["paths"][:expected])
            self.assertEqual(data["truncated"], more)
        text = self.cli("--alternatives", "--limit", "2", text=True)
        self.assertIn("[depth 5]", text)
        self.assertIn("More eligible paths exist.", text)
        self.assertNotIn("offset", text)

    def test_branch_and_exclusion_combination_scope(self):
        data = self.cli("--alternatives", "--branches", "--via", "gateway",
                        "--avoid", "fast", "--max-extra-hops", "1", "--mandatory")
        self.assertEqual((data["baseline_distance"], data["distance"]), (4, 5))
        self.assertEqual([len(p) - 1 for p in data["paths"]], [5, 6])
        self.assertEqual(data["branches"]["rows"][0]["distance"], 5)
        self.assertIn("adapter", [p["name"] for p in data["mandatory"]["packages"]])

    def test_invalid_modes_do_not_affect_ordinary_pages(self):
        for flags in (("--alternatives", "--offset", "0"), ("--max-extra-hops", "2"),
                      ("--alternatives", "--max-extra-hops", "-1")):
            self.assertTrue(self.cli(*flags, status=2))
        normal = self.cli("--offset", "0")
        self.assertEqual(normal["offset"], "0")
        self.assertNotIn("alternatives", normal)
