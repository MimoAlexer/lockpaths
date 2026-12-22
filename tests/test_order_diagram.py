"""DOT formatting, graph direction, aliasing and exact counts for component diagrams."""

from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import shutil
import unittest

from lockpaths.cli import main
from lockpaths.model import Lockfile
from lockpaths.order_diagram import order_diagram, order_dot
from tests.test_diagram import render_xml
from tools.benchmark_paths import layered_graph

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


class OrderDiagramTests(unittest.TestCase):
    def cli(self, *options, fixture="layers", error=False):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(["order", str(EXAMPLES / f"{fixture}.lock"), *options])
        if error:
            self.assertEqual(code, 2)
            self.assertFalse(out.getvalue())
            self.assertNotIn("Traceback", err.getvalue())
            return err.getvalue()
        self.assertEqual(code, 0, err.getvalue())
        self.assertFalse(err.getvalue())
        return out.getvalue()

    def test_package_multiplicity_and_counts_are_independent(self):
        report = json.loads(self.cli("--diagram", "--root", "album", "--json"))
        self.assertEqual(report["direction"], "dependency_to_consumer")
        self.assertTrue(report["nodes"][0]["root"])
        links = {(e["from"], e["to"]): e for e in report["edges"]}
        self.assertEqual(len(links), 7)
        self.assertEqual(links["g2", "g5"]["package_links"], 2)
        self.assertEqual(links["g2", "g5"]["chain_count"], "2")
        self.assertEqual(links["g5", "g3"]["package_links"], 2)
        self.assertEqual(links["g5", "g3"]["chain_count"], "1")
        self.assertEqual(links["g2", "g1"]["chain_count"], "0")
        self.assertFalse(links["g2", "g1"]["selected"])
        self.assertEqual([n["id"] for n in report["nodes"] if n["every_chain"]], ["g1", "g2", "g5"])

    def test_focus_restricts_both_counts_and_links(self):
        options = ("--diagram", "--target", "theme")
        short = json.loads(self.cli(*options, "--hide-context", "--json"))
        self.assertEqual((short["chain_length"], short["chain_count"]), (2, "1"))
        self.assertEqual((short["layer_count"], short["longest_count"]), (4, "2"))
        self.assertEqual([n["group_id"] for n in short["nodes"]], [1, 6])
        self.assertTrue(short["nodes"][1]["target"])
        self.assertTrue(short["nodes"][1]["cyclic"])
        self.assertEqual(short["nodes"][1]["internal_edges"], 1)
        body = self.cli(*options, "--hide-context")
        self.assertIn("1 longest chain through theme@1.0.0", body)
        self.assertIn('peripheries="2"', body)
        self.assertIn("g6 -> g1", body)
        self.assertNotIn("g2 -> g1", body)
        solitary = self.cli("--root", "theme", "--diagram")
        self.assertIn("1 group per chain", solitary)
        self.assertNotIn(" -> ", solitary)

    def test_hidden_sources_and_invalid_options(self):
        raw = self.cli("--diagram", fixture="workspace")
        self.assertIn("packages.invalid", raw)
        for flag in ([], ["--json"]):
            aliased = self.cli("--diagram", "--alias-sources", *flag, fixture="workspace")
            self.assertNotIn("packages.invalid", aliased)
            self.assertIn("registry+source-1", aliased)
        for args in (("--summary",), ("--critical",), ("--layer", "1"), ("--chains",),
                     ("--limit", "1"), ("--offset", "0")):
            message = self.cli("--diagram", "--alias-sources", *args, error=True)
            self.assertIn("--diagram", message)
        self.assertIn("--diagram", self.cli("--hide-context", error=True))

    def test_hidden_variants_and_large_cycles_keep_selected_identities(self):
        options = ("--diagram", "--root", "plugin", "--hide-context", "--target")
        local = self.cli(*options, "bridge::local", fixture="workspace")
        remote = self.cli(*options, "bridge::registry+https://packages.invalid/index", fixture="workspace")
        self.assertIn(" / local", local)
        self.assertIn(" / registry+https://packages.invalid/index", remote)
        self.assertNotEqual(local, remote)
        aliases = self.cli(*options, "bridge::registry+https://packages.invalid/index",
                           "--alias-sources", fixture="workspace")
        self.assertIn("registry+source-", aliases)
        self.assertNotIn("packages.invalid", aliases)
        names = ["a", "b", "c", "d", "viewer", "zebra"]
        graph = Lockfile({"package": [{"name": p, "version": "1.0.0", "dependencies": [next_name]}
                                     for p, next_name in zip(names, names[1:] + names[:1], strict=True)]})
        body = order_dot(order_diagram(graph, graph.select("zebra"), target=graph.select("viewer")))
        self.assertIn("root  zebra@1.0.0", body)
        self.assertIn("target  viewer@1.0.0", body)
        self.assertIn("+ 2 more in cycle", body)

    def test_deep_diagram_keeps_exact_counts_and_short_labels(self):
        n = 640
        lock = Lockfile.from_bytes(layered_graph(n))
        data = order_diagram(lock, target=lock.select("a320"), hide_context=True)
        self.assertEqual(data["chain_count"], str(2**(n - 1)))
        self.assertEqual(len(data["nodes"]), 2*n + 1)
        self.assertEqual(len(data["edges"]), 4*n - 4)
        self.assertEqual(sum(x["every_chain"] for x in data["nodes"]), 3)
        self.assertNotIn(data["chain_count"], order_dot(data))
        self.assertIn("digits)", order_dot(data))

    @unittest.skipUnless(shutil.which("dot"), "optional Graphviz unavailable")
    def test_rendering_uses_one_rank_per_earliest_layer(self):
        for target, hidden, count in (([], [], (6, 7)), (["--target", "theme"], ["--hide-context"], (2, 1)),
                                      (["--target", "lexer"], ["--hide-context"], (5, 5))):
            source = self.cli("--diagram", *target, *hidden)
            svg = render_xml(source)
            self.assertEqual(len(svg.findall(".//*[@class='node']")), count[0])
            self.assertEqual(len(svg.findall(".//*[@class='edge']")), count[1])
            if not hidden:
                self.assertIn("rank=same; g2; g6;", source)
                self.assertIn("rank=same; g3; g4;", source)
