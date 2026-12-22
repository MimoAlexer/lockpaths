"""Cycle drawings keep original components, scoped omissions and shortest counts."""

from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import unittest
from tempfile import TemporaryDirectory

from lockpaths.bundle import bundle
from lockpaths.cli import main
from lockpaths.comparison import Comparison
from lockpaths.cycle_diagram import cycle_diagram, cycle_dot
from lockpaths.model import InputError, Lockfile
from tools.benchmark_paths import layered_graph


ROOT = Path(__file__).resolve().parents[1]
FILE = ROOT / "examples/return.lock"


class CycleDrawingTests(unittest.TestCase):
    def query(self, *args, source=FILE, anchor="editor", raw=False, invalid=False):
        command = ["cycle", str(source), anchor, "--diagram", *args]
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

    def test_shortest_counts_are_distinct_from_mandatory_links(self):
        data = self.query("--root", "studio")
        nodes = {p["name"]: p for p in data["nodes"]}
        self.assertEqual(set(nodes), {"editor", "capture", "preview", "filter", "render", "dispatch"})
        self.assertEqual([p["name"] for p in nodes.values() if p["mandatory"]], ["dispatch"])
        self.assertEqual(nodes["editor"]["shortest_count"], "2")
        self.assertEqual(nodes["capture"]["shortest_count"], "1")
        self.assertEqual(nodes["render"]["shortest_count"], "0")
        self.assertEqual(sum(e["mandatory"] for e in data["edges"]), 1)
        self.assertEqual(sum(e["shortest"] for e in data["edges"]), 5)
        self.assertEqual(sum(int(e["shortest_count"]) for e in data["edges"]), 6)
        dot = self.query(raw=True)
        self.assertTrue(dot.startswith("digraph lockpaths"))
        self.assertIn('label="1/2"', dot)
        self.assertIn('label="every cycle"', dot)

    def test_return_survives_when_selected_branch_cannot_reach_node(self):
        data = self.query("--via", "capture")
        node = next(p for p in data["nodes"] if p["name"] == "preview")
        self.assertIsNone(node["from_anchor"])
        self.assertEqual(node["to_anchor"], 2)
        self.assertIn("unreachable from anchor", self.query("--via", "capture", raw=True))
        self.assertEqual(sum(e["state"] == "other_branch" for e in data["edges"]), 2)
        chosen = next(e for e in data["edges"] if e["from"] == node["id"])
        self.assertFalse(chosen["shortest"])
        data = self.query("--via", "metrics")
        self.assertEqual(data["shortest_count"], "0")
        self.assertFalse(any(e["mandatory"] for e in data["edges"]))
        self.assertEqual(data["via"]["name"], "metrics")

    def test_cut_preserves_ids_and_removes_all_annotations(self):
        base = self.query()
        cut = self.query("--avoid-edge", "dispatch", "editor", "--avoid", "metrics")
        self.assertEqual([(p["id"], p["name"]) for p in cut["nodes"]],
                         [(p["id"], p["name"]) for p in base["nodes"]])
        self.assertEqual(len(cut["edges"]), len(base["edges"]))
        self.assertIsNone(cut["distance"])
        self.assertEqual(cut["excluded_packages"][0]["name"], "metrics")
        self.assertFalse(any(e["shortest"] or e["mandatory"] for e in cut["edges"] + cut["nodes"]))
        self.assertEqual(sum(e["state"] == "cut" for e in cut["edges"]), 1)
        node = next(p for p in cut["nodes"] if p["name"] == "dispatch")
        self.assertEqual((node["from_anchor"], node["to_anchor"]), (2, None))
        isolated = self.query(anchor="studio")
        self.assertEqual(len(isolated["nodes"]), 1)
        self.assertFalse(isolated["edges"])
        self.assertIn("No return path", self.query(anchor="studio", raw=True))

    def test_self_loop_and_longer_return(self):
        file = ROOT / "examples/cycles-next.lock"
        data = self.query(source=file, anchor="sink")
        self.assertEqual((data["distance"], data["shortest_count"]), (1, "1"))
        self.assertFalse(any(e["mandatory"] for e in data["edges"]))
        loop = next(e for e in data["edges"] if e["shortest"])
        self.assertEqual(loop["from"], loop["to"])
        cut = self.query("--avoid-edge", "sink", "sink", source=file, anchor="sink")
        self.assertEqual(cut["distance"], 2)
        self.assertEqual(sum(e["mandatory"] for e in cut["edges"]), 1)

    def test_archive_aliases_source_twins_and_dot_escaping(self):
        graph = Lockfile({"package": [
            {"name": "editor", "version": "1.0.0",
             "dependencies": ['worker 1.0.0 (git+https://a.invalid/a"b#1)',
                              'worker 1.0.0 (git+https://z.invalid/#2)']},
            {"name": "worker", "version": "1.0.0", "source": 'git+https://a.invalid/a"b#1',
             "dependencies": ["editor"]},
            {"name": "worker", "version": "1.0.0", "source": "git+https://z.invalid/#2",
             "dependencies": ["editor"]},
        ]})
        anchor = graph.select("editor")
        self.assertIn('a\\"b#1', cycle_dot(cycle_diagram(graph, anchor)))
        with TemporaryDirectory() as directory:
            output = Path(directory).resolve() / "cycle.zip"
            bundle(Comparison(graph, graph, anchor, anchor), output, alias=True)
            dot = self.query("--snapshot", "before", "--via", "worker::git+source-1",
                             source=output, raw=True)
            self.assertIn("git+source-1", dot)
            self.assertIn("git+source-2", dot)
            self.assertNotIn(".invalid", dot)
            data = self.query("--snapshot", "after", source=output)
            self.assertTrue(data["archive_sources_aliased"])
            self.assertEqual(data["shortest_count"], "2")

    def test_long_cycle_labels_are_bounded_while_counts_stay_exact(self):
        n = 640
        graph = Lockfile.from_bytes(layered_graph(n, cycle=True))
        data = cycle_diagram(graph, graph.select("app"))
        self.assertEqual(data["shortest_count"], str(2**n))
        nodes = {p["name"]: p for p in data["nodes"]}
        self.assertEqual(nodes["a0"]["shortest_count"], str(2**(n - 1)))
        self.assertTrue(nodes["sink"]["mandatory"])
        dot = cycle_dot(data)
        self.assertNotIn(str(2**n), dot)
        self.assertIn(f"({len(str(2**n))} digits)", dot)

    def test_invalid_options(self):
        for options in (("--alternatives",), ("--max-extra-hops", "1"), ("--offset", "0"),
                        ("--branches",), ("--limit", "1"), ("--disjoint", "edges"),
                        ("--via", "preview", "--avoid", "preview")):
            self.query(*options, invalid=True)
        graph = Lockfile.load(FILE)
        with self.assertRaises(InputError):
            cycle_diagram(graph, graph.select("editor"), via=graph.select("studio"))
