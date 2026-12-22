"""Dependency-first layer boundaries, exact ties and deterministic focus witnesses."""

from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import unittest

from lockpaths.cli import main
from lockpaths.model import Lockfile
from lockpaths.order import dependency_order
from tools.benchmark_paths import layered_graph


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


class DependencyOrderTests(unittest.TestCase):
    def cli(self, *args, fixture="layers", error=False, text=False):
        out, err = StringIO(), StringIO()
        argv = ["order", str(EXAMPLES / f"{fixture}.lock"), *map(str, args)]
        if not text:
            argv.append("--json")
        with redirect_stdout(out), redirect_stderr(err):
            try:
                code = main(argv)
            except SystemExit as exc:
                code = exc.code
        if error:
            self.assertEqual(code, 2)
            self.assertFalse(out.getvalue())
            self.assertNotIn("Traceback", err.getvalue())
            return err.getvalue()
        self.assertEqual(code, 0, err.getvalue())
        self.assertFalse(err.getvalue())
        return out.getvalue() if text else json.loads(out.getvalue())

    def test_tied_chains_and_slack_for_small_self_loop(self):
        report = self.cli("--root", "album", "--target", "theme")
        self.assertEqual((report["edge_count"], report["group_edge_count"]), (12, 7))
        self.assertEqual(report["peak_width"], 2)
        self.assertEqual(report["longest_chain"], [2, 5, 3, 1])
        self.assertEqual([g["group_id"] for g in report["groups"]], [2, 6, 5, 3, 4, 1])
        focus = report["focus"]
        self.assertEqual(focus["chain"], [6, 1])
        self.assertEqual((focus["max_length"], focus["max_count"]), (2, "1"))
        self.assertEqual((focus["longest_through"], focus["slack"]), ("0", 2))
        selected = self.cli("--layer", "2", "--critical", "--target", "parser")
        self.assertEqual(len(selected["groups"]), 1)
        cycle = selected["groups"][0]
        self.assertEqual([m["name"] for m in cycle["members"]], ["lexer", "parser"])
        self.assertEqual((cycle["internal_edges"], cycle["dependencies"]), (2, [2]))
        self.assertEqual(selected["focus"]["max_count"], "2")
        self.assertEqual(selected["focus"]["chain"], [2, 5, 3, 1])

    def test_page_scope_offset_and_dictionary(self):
        page = self.cli("--chains", "--limit", 1, "--root", "album")
        self.assertEqual(page["chains"], [[2, 5, 3, 1]])
        self.assertEqual([g["group_id"] for g in page["chain_groups"]], [1, 2, 3, 5])
        self.assertEqual(page["next_offset"], "1")
        self.assertNotIn("groups", page)
        other = self.cli("--chains", "--target", "lexer", "--offset", page["next_offset"])
        self.assertEqual(other["chains"], [[2, 5, 4, 1]])
        self.assertIsNone(other["next_offset"])
        tiny = self.cli("--target", "theme", "--chains", "--alias-sources")
        self.assertEqual((tiny["longest_count"], tiny["chain_count"]), ("2", "1"))
        self.assertEqual((tiny["chain_length"], tiny["chains"]), (2, [[6, 1]]))
        self.assertIn("Next page with --offset 1", self.cli("--chains", "--limit", 1, text=True))
        self.assertIn("Longest chains through #6", self.cli("--target", "theme", "--chains", text=True))

    def test_page_bounds_and_errors_are_clear_with_aliases(self):
        last = "9" * 5000
        result = self.cli("--chains", "--offset", "00" + last)
        self.assertEqual(result["offset"], last)
        self.assertFalse(result["chains"])
        self.assertFalse(result["chain_groups"])
        self.assertIsNone(result["next_offset"])
        for args in (("--offset", 0), ("--limit", 1), ("--chains", "--summary"),
                     ("--chains", "--layer", 1), ("--chains", "--critical")):
            self.assertIn("--chains", self.cli(*args, "--alias-sources", error=True))
        for args in (("--offset", -1), ("--offset", "1.5"), ("--offset", "２"),
                     ("--limit", 0), ("--limit", 1001), ("--limit", 1, "--limit", 2),
                     ("--offset", 0, "--offset", 1)):
            self.cli("--chains", *args, error=True)
        self.assertIn("1 to 4", self.cli("--layer", 5, "--alias-sources", error=True))
        self.assertIn("Showing 5 of 6 groups (critical only)", self.cli("--critical", text=True))
        view = self.cli("--critical", "--layer", 3, "--target", "album", text=True)
        self.assertIn("Showing 2 of 6 groups (critical only, layer 3)", view)
        self.assertIn("Target (full scope)\nalbum@1.0.0", view)
        rows = self.cli("--chains", "--root", "editor", "--alias-sources", fixture="workspace")
        self.assertNotIn("https://", json.dumps(rows))
        self.assertIn("registry+source-", json.dumps(rows))

    def test_page_seek_deep_exponential_ties(self):
        n = 1200
        graph = Lockfile.from_bytes(layered_graph(n))
        target = "a618"
        page = dependency_order(graph, target=graph.select(target), chains=True,
                                offset=(1 << (n-1)) - 1, limit=1)
        groups = {g["group_id"]: g["members"][0]["name"] for g in page["chain_groups"]}
        actual = [groups[g] for g in page["chains"][0]]
        expected = ["sink", *(target if i == 618 else f"b{i}" for i in reversed(range(n))), "app"]
        self.assertEqual(actual, expected)
        self.assertIsNone(page["next_offset"])
        self.assertEqual(page["chain_count"], str(1 << (n-1)))

    def test_root_selection_changes_layer_window(self):
        data = self.cli("--root", "parser", "--target", "bytes", "--summary")
        self.assertEqual((data["group_count"], data["layer_count"]), (2, 2))
        self.assertEqual(data["focus"]["max_count"], "1")
        self.assertNotIn("groups", data)
        self.assertNotIn("longest_chain", data)
        self.assertNotIn("members", data["focus"])
        self.assertNotIn("chain", data["focus"])
        self.assertIn("outside", self.cli("--root", "parser", "--target", "capture", error=True))
        isolated = self.cli("--root", "lonely", fixture="cycles")
        self.assertEqual(isolated["longest_chain"], [1])
        self.assertTrue(isolated["groups"][0]["mandatory"])
        self.assertFalse(isolated["groups"][0]["cyclic"])

    def test_filters_preserve_full_counts(self):
        report = self.cli("--critical")
        self.assertEqual(report["group_count"], 6)
        self.assertEqual(len(report["groups"]), 5)
        self.assertTrue(all(g["slack"] == 0 for g in report["groups"]))
        raw = self.cli("--layer", 3, text=True)
        self.assertIn("Layer 3", raw)
        self.assertNotIn("Layer 1", raw)
        self.assertNotIn("One longest chain", raw)
        for args in (("--summary", "--layer", 2), ("--summary", "--critical"),
                     ("--layer", 1, "--layer", 2), ("--layer", 0), ("--layer", -1),
                     ("--layer", 5), ("--layer", "9" * 5000), ("--target", "missing")):
            self.cli(*args, error=True)

    def test_source_variants_and_overlapping_edges(self):
        self.cli("--target", "bridge", fixture="workspace", error=True)
        report = self.cli("--root", "editor", "--target", "bridge", "--alias-sources",
                          fixture="workspace")
        self.assertEqual(report["focus"]["target"]["source"], "registry+source-1")
        self.assertNotIn("https://", json.dumps(report))
        other = self.cli("--root", "plugin", "--target", "bridge::local", fixture="workspace")
        self.assertEqual(other["focus"]["longest_through"], "1")
        self.assertEqual(other["longest_count"], "2")

    def test_exact_exponential_ties_and_deep_cycle_summary(self):
        n = 1200
        graph = Lockfile.from_bytes(layered_graph(n))
        report = dependency_order(graph, graph.select("app"), target=graph.select("b632"))
        self.assertEqual(report["longest_count"], str(2**n))
        self.assertEqual(report["focus"]["longest_through"], str(2**(n-1)))
        self.assertEqual((report["critical_group_count"], report["mandatory_group_count"]),
                         (2*n + 2, 2))
        self.assertEqual(len(report["longest_chain"]), n + 2)
        self.assertIn(report["focus"]["group_id"], report["focus"]["chain"])
        cycle = Lockfile.from_bytes(layered_graph(n, cycle=True))
        focused = dependency_order(cycle, target=cycle.select("a0"), summary=True)
        self.assertEqual((focused["cyclic_group_count"], focused["layer_count"]), (1, 1))
        self.assertEqual(focused["focus"]["member_count"], 2*n + 2)
        self.assertLess(len(json.dumps(focused)), 1000)
