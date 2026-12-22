"""User entry point, dominator-tree invariants and simulation cross-checks."""

import json
from pathlib import Path
import subprocess
import sys
import unittest

from lockpaths.dominators import DominatorTree, dominators
from lockpaths.model import Lockfile

ROOT = Path(__file__).resolve().parents[1]
REMOVAL = ROOT / "examples/removal.lock"


def graph_from(edges):
    return Lockfile({"version": 4, "package": [
        {"name": name, "version": "1.0.0", "dependencies": list(links)}
        for name, links in edges.items()
    ]})


def names(rows):
    return [p["name"] for p in rows]


class DominatorCLI(unittest.TestCase):
    def query(self, *args, file=REMOVAL, code=0, payload=None, text=False):
        run = subprocess.run([sys.executable, "-B", "-S", "-m", "lockpaths", "dominators",
                              file, *args, *([] if text else ["--json"])],
                             input=payload, cwd=ROOT, capture_output=True, text=True, timeout=20)
        self.assertEqual(run.returncode, code, (run.stdout, run.stderr))
        if code:
            self.assertFalse(run.stdout)
            self.assertNotIn("Traceback", run.stderr)
            return run.stderr
        self.assertFalse(run.stderr)
        if text:
            return run.stdout
        data = json.loads(run.stdout)
        self.assertEqual((data["command"], data["schema_version"]), ("dominators", 1))
        return data

    def test_limit_does_not_truncate_focus(self):
        result = self.query("--limit", "1", "--target", "x")
        self.assertEqual((result["dependencies"], result["with_losses"]), (9, 3))
        self.assertEqual(result["rows"][0]["package"]["name"], "plugin")
        self.assertEqual(result["rows"][0]["disconnected"], 3)
        self.assertEqual(result["omitted"], 8)
        self.assertEqual(names(result["target"]["ancestors"]), ["app", "plugin"])
        self.assertEqual(names(result["target"]["disconnected"]), ["y"])
        rows = self.query("--limit", "all")["rows"]
        self.assertEqual([r["disconnected"] for r in rows], [3, 1, 1, 0, 0, 0, 0, 0, 0])

    def test_stdin_and_sources(self):
        data = self.query("--target", "plugin", "--alias-sources", file="-",
                          payload=REMOVAL.read_text(encoding="utf-8"))
        self.assertNotIn("packages.invalid", json.dumps(data))
        self.assertEqual(names(data["target"]["disconnected"]), ["util", "x", "y"])
        self.assertEqual(data["target"]["disconnected"][0]["version"], "2.0.0")
        self.assertEqual(data["target"]["disconnected"][0]["source"], "registry+source-1")

    def test_text_mentions_unavoidable_ids_in_order(self):
        out = self.query("--target", "y", "--limit", "2", text=True)
        self.assertIn("7 more (use --limit all)", out)
        self.assertIn("On every route, in order: app@1.0.0, plugin@1.0.0, x@1.0.0", out)
        self.assertIn("Other IDs disconnected (0)", out)

    def test_disconnected_and_invalid_selections(self):
        cycle = ROOT / "examples/cycles.lock"
        self.assertIn("outside", self.query("--root", "app", "--target", "lab", file=cycle, code=2))
        self.assertIn("root", self.query("--target", "app", code=2))
        self.assertIn("ambiguous", self.query("--target", "util", code=2))
        self.assertIn("--limit", self.query("--limit", "0", code=2))
        self.assertIn("only once", self.query("--target", "y", "--target", "x", code=2))
        standalone = self.query("--root", "lonely", file=cycle)
        self.assertEqual((standalone["with_losses"], standalone["rows"]), (0, []))


class DominatorTreeTests(unittest.TestCase):
    def test_correct_provisional_semidominator(self):
        graph = graph_from({"r": "ab", "a": "bc", "b": "c", "c": "d", "d": ""})
        tree = DominatorTree(graph.select("r"), graph.dependencies, graph.parents)
        self.assertEqual(tree.parent[graph.select("c")], graph.select("r"))
        self.assertEqual(tree.descendants(graph.select("c")), [graph.select("d")])

    def test_interleaved_cycle_and_external_predecessor(self):
        graph = graph_from({"r": "ab", "a": "c", "b": "c", "c": "uv", "u": "w",
                            "v": "w", "w": "cx", "x": "r", "outside": "w"})
        root = graph.select("r")
        data = dominators(graph, root, target=graph.select("x"), limit=2)
        self.assertEqual(names(data["target"]["ancestors"]), ["r", "c", "w"])
        self.assertEqual([(r["package"]["name"], r["disconnected"]) for r in data["rows"]],
                         [("c", 4), ("w", 1)])

    def test_tree_and_other_commands_agree_for_every_package(self):
        from lockpaths.reports import why
        from lockpaths.simulation import simulate

        graph = graph_from({"r": "ab", "a": "c", "b": "c", "c": "uv", "u": "w",
                            "v": "w", "w": "cx", "x": "r", "outside": "w"})
        root = graph.select("r")
        for row in dominators(graph, root, limit=None)["rows"]:
            p = graph.select(row["package"]["name"])
            detail = dominators(graph, root, target=p)["target"]
            required = why(graph, root, p, 1, mandatory=True)["mandatory"]
            self.assertEqual(detail["ancestors"][1:], required["packages"])
            lost = simulate(graph, root, avoid=[p])
            self.assertEqual(row["disconnected"], lost["counts"]["disconnected"])
            self.assertEqual(names(detail["disconnected"]),
                             [q["name"] for q in lost["lost"] if q["reason"] == "disconnected"])

    def test_deep_tree_and_path_compression(self):
        count = 6500
        edges = {f"n{i}": [f"n{i + 1}"] for i in range(count)}
        edges[f"n{count}"] = ["n0", "n1"]
        graph = graph_from(edges)
        data = dominators(graph, graph.select("n0"), target=graph.select(f"n{count}"), limit=1)
        self.assertEqual(data["with_losses"], count - 1)
        self.assertEqual(data["rows"][0]["disconnected"], count - 1)
        self.assertEqual(len(data["target"]["ancestors"]), count)
        self.assertEqual(data["target"]["disconnected"], [])
