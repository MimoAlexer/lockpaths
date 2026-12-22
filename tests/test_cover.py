"""Real CLI arguments, scenario checks and non-recursive cover workloads."""

from contextlib import redirect_stderr, redirect_stdout
from io import BytesIO, StringIO
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from lockpaths.cli import main
from lockpaths.cover import cover
from lockpaths.model import Lockfile
from tools.benchmark_cover import paired_graph

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def names(rows):
    return [p["name"] for p in rows]


class CoverTests(unittest.TestCase):
    def cli(self, *args, command="cover", file="cover", root="app", status=0, text=False):
        argv = [command, str(EXAMPLES / f"{file}.lock")]
        if root is not None:
            argv.extend(("--root", root))
        argv.extend(map(str, args))
        if not text:
            argv.append("--json")
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            try:
                code = main(argv)
            except SystemExit as exc:
                code = exc.code
        self.assertEqual(code, status, (args, err.getvalue()))
        if status == 2:
            self.assertFalse(out.getvalue())
            self.assertNotIn("Traceback", err.getvalue())
            return err.getvalue()
        self.assertFalse(err.getvalue())
        return out.getvalue() if text else json.loads(out.getvalue())

    def test_two_independent_pairs_and_joint_edge_removal(self):
        data = self.cli()
        self.assertEqual(data["counts"], {"required": 1, "choice": 4, "covered": 2})
        self.assertEqual((data["minimum"], data["direct"], data["plan_count"]), (3, 7, "4"))
        self.assertEqual(names(data["selected"]), ["canvas", "engine", "image"])
        self.assertEqual([names(g["members"]) for g in data["groups"]],
                         [["canvas", "draw"], ["engine"], ["image", "ink"]])
        opts = []
        for row in data["branches"]:
            if not row["selected"]:
                opts.extend(("--avoid-edge", "app", row["branch"]["name"]))
        simulated = self.cli(*opts, command="simulate")
        self.assertEqual((simulated["before"]["packages"], simulated["after"]["packages"]), (8, 8))
        for name in names(data["selected"]):
            reduced = self.cli(*opts, "--avoid-edge", "app", name, command="simulate")
            self.assertLess(reduced["after"]["packages"], 8)

    def test_target_and_alternative_paths_for_selected_and_omitted(self):
        for target, kind, path in (
            ("app", "covered", ["app"]), ("engine", "required", ["app", "engine"]),
            ("canvas", "choice", ["app", "canvas"]), ("draw", "choice", ["app", "canvas", "draw"]),
            ("shared", "covered", ["app", "engine", "shared"]),
            ("tile", "transitive", ["app", "engine", "shared", "tile"]),
        ):
            report = self.cli("--summary", "--target", target)
            for key in ("groups", "branches", "selected"):
                self.assertNotIn(key, report)
            row = report["target"]
            self.assertEqual((row["kind"], names(row["path"])), (kind, path))
            self.assertEqual("alternative" in row, target == "canvas")
        alt = self.cli("--target", "canvas")["target"]["alternative"]
        self.assertEqual(alt["instead"]["name"], "draw")
        self.assertEqual(names(alt["path"]), ["app", "draw", "canvas"])
        text = self.cli("--target", "canvas", text=True)
        self.assertIn("Direct link used in 2 of 4 minimum plans", text)
        self.assertIn("With draw@1.0.0 selected instead", text)
        self.assertIn("A build may still need every direct dependency.", text)

    def test_source_variants_selected_separately_and_validation(self):
        opts = {"file": "workspace", "root": "plugin"}
        data = self.cli("--alias-sources", "--target", "bridge::local", **opts)
        self.assertNotIn(".invalid", json.dumps(data))
        self.assertEqual([p["source"] for p in data["selected"]], [None, "registry+source-1"])
        self.assertEqual(data["counts"]["required"], 2)
        self.assertIn("outside", self.cli("--target", "codec", root="bits", file="before", status=2))
        self.assertIn("root (self-link covered at zero hops)", self.cli("--target", "app", text=True))
        self.assertIn("ambiguous", self.cli("--target", "bridge", status=2, **opts))
        self.assertIn("outside", self.cli("--target", "editor", status=2, **opts))
        self.assertIn("only once", self.cli("--target", "engine", "--target", "tile", status=2))
        self.assertIn("--root", self.cli(root=None, status=2))
        self.assertEqual(self.cli(file="before", root=None)["root"]["name"], "app")

    def test_empty_selection_and_root_without_self_loop(self):
        report = self.cli("--target", "tile", root="tile")
        self.assertEqual((report["direct"], report["minimum"], report["plan_count"]), (0, 0, "1"))
        self.assertEqual(report["target"]["kind"], "root")
        self.assertEqual(report["selected"], [])
        self.assertEqual(report["branches"], [])
        self.assertEqual(report["groups"], [])
        self.assertEqual(names(report["target"]["path"]), ["tile"])

    def test_huge_exact_product_from_standard_input(self):
        groups = 1100
        stream = StringIO()
        with patch("sys.stdin") as stdin, redirect_stdout(stream):
            stdin.buffer = BytesIO(paired_graph(groups))
            self.assertEqual(main(["cover", "-", "--root", "app", "--summary", "--json"]), 0)
        doc = json.loads(stream.getvalue())
        self.assertEqual(doc["plan_count"], str(2 ** groups))
        self.assertEqual(doc["minimum"], groups + 1)
        self.assertLess(len(stream.getvalue()), 1200)

    def test_deep_route_and_component_with_non_direct_members(self):
        size = 1500
        raw = [{"name": f"n{i}", "version": "1.0.0", "dependencies": [f"n{(i+1)%size}"]}
               for i in range(size)]
        raw[0]["dependencies"].append("n1499")
        raw[3]["dependencies"].append("n1")
        graph = Lockfile({"version": 4, "package": raw})
        report = cover(graph, graph.select("n0"), target=graph.select("n1499"))
        self.assertEqual(report["minimum"], 1)
        self.assertEqual(len(report["target"]["path"]), size)
        self.assertEqual(names(report["groups"][0]["members"]), ["n1", "n2", "n3"])
        self.assertEqual(names(report["groups"][0]["candidates"]), ["n1"])
