"""Verify anchor-preserving minimum cuts at the public command boundary."""

from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from lockpaths.bundle import bundle
from lockpaths.cli import main
from lockpaths.comparison import Comparison
from lockpaths.cycle_paths import cycle_cuts, cycle_paths
from lockpaths.model import InputError, Lockfile, Package


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
FILE = EXAMPLES / "cycle-cuts.lock"


class CutTests(unittest.TestCase):
    def cli(self, *args, source=FILE, raw=False, invalid=False):
        command = ["cycle", str(source), "editor", *args]
        if not raw:
            command.append("--json")
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            try:
                code = main(command)
            except SystemExit as e:
                code = e.code
        if invalid:
            self.assertEqual(code, 2)
            self.assertFalse(out.getvalue())
            self.assertNotIn("Traceback", err.getvalue())
            return err.getvalue()
        self.assertEqual(code, 0, err.getvalue())
        self.assertFalse(err.getvalue())
        return out.getvalue() if raw else json.loads(out.getvalue())

    def test_full_cut_replays_even_with_a_one_row_limit(self):
        for mode, count in (("edges", 3), ("packages", 2)):
            data = self.cli("--disjoint", mode, "--limit", "1", "--root", "studio")
            self.assertEqual(data["maximum"], count)
            self.assertEqual(len(data["paths"]), 1)
            self.assertEqual(data["omitted"], count - 1)
            self.assertEqual(data["cut"]["size"], count)
            self.assertEqual(data["cut"], self.cli("--disjoint", mode, "--limit", "all")["cut"])
            cut = []
            for p in data["cut"]["packages"]:
                cut.extend(["--avoid", p["name"]])
            for e in data["cut"]["edges"]:
                cut.extend(["--avoid-edge", e["from"]["name"], e["to"]["name"]])
            self.assertEqual(self.cli(*cut)["shortest_count"], "0")
            self.assertEqual(self.cli(*cut, "--disjoint", mode)["maximum"], 0)
        self.assertEqual(data["cut"]["packages"][0]["name"], "gate")
        self.assertEqual(data["cut"]["edges"], [{"from": data["anchor"], "to": data["anchor"]}])

    def test_self_loop_and_shared_intermediate_after_cuts(self):
        args = ("--avoid-edge", "editor", "editor", "--disjoint")
        nodes = self.cli(*args, "packages")
        links = self.cli(*args, "edges")
        self.assertEqual((links["maximum"], nodes["maximum"]), (2, 1))
        self.assertFalse(nodes["self_loop"])
        self.assertEqual((nodes["distance"], nodes["baseline_distance"]), (4, 1))
        self.assertEqual(nodes["cut"]["edges"], [])
        data = self.cli("--avoid", "gate", "--disjoint", "packages")
        self.assertTrue(data["self_loop"])
        self.assertEqual(data["cut"]["packages"], [])
        self.assertEqual(data["maximum"], 1)
        self.assertIn("self-loop has no intermediate", self.cli("--disjoint", "packages", raw=True))

    def test_replayed_cyclic_bundle(self):
        graph = Lockfile.load(FILE)
        other = Lockfile.load(EXAMPLES / "return.lock")
        with TemporaryDirectory() as folder:
            path = Path(folder).resolve() / "cycles.zip"
            bundle(Comparison(graph, other, graph.select("studio"), other.select("studio")),
                   path, alias=True)
            for side, source in (("before", FILE), ("after", EXAMPLES / "return.lock")):
                args = ("--disjoint", "edges", "--limit", "all")
                expected = self.cli(*args, "--root", "studio", "--alias-sources", source=source)
                replay = self.cli(*args, "--snapshot", side, source=path)
                self.assertEqual({key: replay[key] for key in expected}, expected)

    def test_disjoint_limit_accepts_large_integers_independently_of_path_cap(self):
        data = self.cli("--disjoint", "packages", "--limit", "1001")
        self.assertEqual((len(data["paths"]), data["omitted"]), (2, 0))
        self.assertIn("1–1000", self.cli("--limit", "1001", invalid=True))

    def test_empty_and_invalid_requests(self):
        for option in (("--via", "gate"), ("--alternatives",), ("--mandatory",),
                       ("--branches",), ("--offset", "1"), ("--max-extra-hops", "2")):
            self.cli("--disjoint", "edges", *option, invalid=True)
        self.cli("--limit", "all", invalid=True)
        self.cli("--disjoint", "unknown", invalid=True)
        graph = Lockfile.load(FILE)
        for opts in ({"limit": 0}, {"mode": "bad"}, {"avoid": [graph.select("editor")]}):
            with self.assertRaises(InputError):
                cycle_cuts(graph, graph.select("editor"), **opts)
        data = cycle_cuts(graph, graph.select("studio"))
        self.assertEqual(data["cut"], {"packages": [], "edges": [], "size": 0})

    def test_large_family_is_counted_and_the_cut_is_complete(self):
        n = 1200
        start = Package("anchor", "1.0.0")
        nodes = [Package(f"p{i}", "1.0.0") for i in range(n)]
        edges = [(start, start)] + [(p, q) for node in nodes for p, q in ((start, node), (node, start))]
        graph = Lockfile.from_resolved(dict.fromkeys([start, *nodes]), edges)
        for mode in ("edges", "packages"):
            data = cycle_cuts(graph, start, mode=mode, limit=1)
            self.assertEqual((data["maximum"], data["omitted"]), (n + 1, n))
            cut = data["cut"]
            packages = [Package(**p) for p in cut["packages"]]
            links = [(Package(**e["from"]), Package(**e["to"])) for e in cut["edges"]]
            self.assertEqual(len(packages) + len(links), n + 1)
            self.assertEqual(cycle_paths(graph, start, avoid=packages, avoid_edges=links)["paths"], [])
