"""Exercise closed paths through one anchor at both API and CLI boundaries."""

from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from lockpaths.cli import main
from lockpaths.cycle_paths import SplitAnchor, cycle_paths
from lockpaths.model import InputError, Lockfile
from tools.benchmark_paths import layered_graph


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
PAIR = (EXAMPLES / "return.lock", "editor")
SELF = (EXAMPLES / "cycles-next.lock", "sink")


def names(rows):
    return [p["name"] for p in rows]


class CyclePathTests(unittest.TestCase):
    def cli(self, *args, pair=PAIR, raw=False, error=False):
        command = ["cycle", *map(str, pair), *args]
        if not raw:
            command.append("--json")
        output, diagnostic = StringIO(), StringIO()
        with redirect_stderr(diagnostic), redirect_stdout(output):
            try:
                status = main(command)
            except SystemExit as exc:
                status = exc.code
        if error:
            self.assertEqual(status, 2)
            self.assertFalse(output.getvalue())
            self.assertNotIn("Traceback", diagnostic.getvalue())
            return diagnostic.getvalue()
        self.assertEqual(status, 0, diagnostic.getvalue())
        self.assertFalse(diagnostic.getvalue())
        return output.getvalue() if raw else json.loads(output.getvalue())

    def test_shortest_count_longer_returns_and_mandatory_closing_link(self):
        data = self.cli("--root", "studio", "--alternatives", "--mandatory", "--branches")
        self.assertEqual(data["root"]["name"], "studio")
        self.assertEqual(data["anchor"]["name"], "editor")
        self.assertEqual(data["shortest_count"], "2")
        self.assertEqual([len(p) - 1 for p in data["paths"]], [3, 3, 4, 5])
        self.assertEqual(names(data["returning"]), ["dispatch"])
        self.assertEqual(names(data["mandatory"]["packages"]), ["dispatch"])
        self.assertEqual([r["extra_hops"] for r in data["branches"]["rows"]], [0, 0, 1])
        self.assertEqual(data["branches"]["total"], 4)
        self.assertEqual([p["name"] for p in data["mandatory"]["edges"][0].values()],
                         ["dispatch", "editor"])
        bounded = self.cli("--alternatives", "--max-extra-hops", "1", "--limit", "3")
        self.assertEqual([len(p) - 1 for p in bounded["paths"]], [3, 3, 4])
        self.assertFalse(bounded["truncated"])

    def test_via_no_return_empty_page_and_cut_cases(self):
        via = self.cli("--via", "filter", "--branches", "--mandatory")
        self.assertEqual((via["distance"], via["unrestricted_distance"]), (4, 3))
        self.assertEqual(names(via["mandatory"]["packages"]), ["filter", "render", "dispatch"])
        blocked = self.cli("--via", "metrics", "--mandatory", "--branches")
        self.assertEqual(blocked["branches"]["reaching"], 3)
        self.assertIsNone(blocked["mandatory"])
        self.assertEqual(blocked["shortest_count"], "0")
        self.assertEqual(blocked["paths"], [])
        page = self.cli("--offset", "20", "--mandatory")
        self.assertFalse(page["truncated"])
        self.assertFalse(page["paths"])
        self.assertEqual(names(page["mandatory"]["packages"]), ["dispatch"])
        self.assertIn("No cycles at this offset", self.cli("--offset", "20", raw=True))
        self.assertIn("No return path", self.cli("--avoid-edge", "dispatch", "editor", raw=True))
        cut = self.cli("--avoid-edge", "editor", "capture", "--avoid", "preview")
        self.assertEqual((cut["baseline_distance"], cut["distance"]), (3, 4))
        self.assertEqual(cut["excluded_edges"][0]["from"], cut["anchor"])

    def test_self_loop_is_one_link_and_can_be_selected_or_removed(self):
        direct = self.cli("--via", "sink", "--mandatory", pair=SELF)
        self.assertEqual(names(direct["paths"][0]), ["sink", "sink"])
        self.assertEqual(direct["distance"], 1)
        self.assertEqual(direct["mandatory"]["edges"], [{"from": direct["anchor"], "to": direct["anchor"]}])
        both = self.cli("--alternatives", "--mandatory", "--max-extra-hops", "0", pair=SELF)
        self.assertEqual(both["paths"], direct["paths"])
        self.assertEqual(both["mandatory"], {"packages": [], "edges": []})
        cut = self.cli("--avoid-edge", "sink", "sink", pair=SELF)
        self.assertEqual((cut["baseline_distance"], cut["distance"]), (1, 2))

    def test_unreachable_selection_and_invalid_combinations(self):
        for options in (("--root", "metrics"), ("--avoid", "editor"), ("--via", "studio"),
                        ("--via", "capture", "--avoid-edge", "editor", "capture"),
                        ("--avoid-edge", "capture", "editor"), ("--avoid", "studio"),
                        ("--max-extra-hops", "1"), ("--offset", "0", "--alternatives")):
            self.cli(*options, error=True)
        for invalid in ({"limit": 0}, {"limit": 1001}, {"offset": -1}, {"alternatives": True, "offset": 1}):
            graph = Lockfile.load(PAIR[0])
            with self.assertRaises(InputError):
                cycle_paths(graph, graph.select("editor"), **invalid)

    def test_errors_only_offer_available_choices_and_name_the_restriction(self):
        other = (EXAMPLES / "coexist-before.lock", "editor")
        self.assertIn("direct dependency", self.cli("--via", "font", pair=other, error=True))
        self.assertIn("reachable graph", self.cli("--avoid", "tool", pair=other, error=True))
        bad = self.cli("--avoid-edge", "editor", "studio", pair=(PAIR[0], "studio"), error=True)
        self.assertIn("no edge from", bad)
        g = Lockfile.load(PAIR[0])
        root = g.select("studio")
        with self.assertRaisesRegex(InputError, "no edge from"):
            cycle_paths(g, root, avoid_edges=[(g.select("editor"), root)])
        text = self.cli("--via", "filter", "--mandatory", "--branches", raw=True)
        self.assertIn("On every cycle via filter@1.0.0", text)
        self.assertIn("shortest length across branches 3", text)

    def test_split_keeps_real_origin_records_and_all_incidence(self):
        raw = {"package": [
            {"name": "tool", "version": "1.0.0", "source": "git+https://repo.invalid/tool#a",
             "dependencies": ["tool 1.0.0 (git+https://repo.invalid/tool#a)", "shared"]},
            {"name": "shared", "version": "1.0.0", "dependencies": ["tool"]},
        ]}
        graph = Lockfile(raw)
        anchor = graph.select("tool")
        split = SplitAnchor(graph, anchor)
        self.assertNotEqual(split.start, anchor)
        self.assertEqual(split.start.record(), anchor.record())
        self.assertEqual(split.dependencies[anchor], ())
        self.assertEqual(split.parents[split.start], ())
        self.assertEqual({(p, q) for p, qs in split.dependencies.items() for q in qs},
                         {(p, q) for q, ps in split.parents.items() for p in ps})
        self.assertIn(anchor, graph.dependencies[anchor])
        report = cycle_paths(graph, anchor, alternatives=True)
        self.assertEqual(report["paths"][0], [anchor.record()] * 2)
        self.assertEqual(names(report["paths"][1]), ["tool", "shared", "tool"])

    def test_last_page_of_exponential_layered_cycle_and_long_return(self):
        n = 1100
        graph = Lockfile.from_bytes(layered_graph(n, cycle=True))
        anchor = graph.select("app")
        with patch("lockpaths.reports.ranked_paths", side_effect=AssertionError):
            last = cycle_paths(graph, anchor, limit=1, offset=2**n - 1, mandatory=True)
            first = cycle_paths(graph, anchor, limit=1, alternatives=True)
        self.assertEqual(last["shortest_count"], str(2**n))
        self.assertEqual(names(last["paths"][0]), ["app", *(f"b{i}" for i in range(n)), "sink", "app"])
        self.assertEqual(names(last["mandatory"]["packages"]), ["sink"])
        self.assertIsNone(last["next_offset"])
        self.assertTrue(first["truncated"])
