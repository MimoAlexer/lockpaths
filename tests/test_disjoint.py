"""Check the disjoint route CLI, cut replay and non-recursive scaling."""

import json
from pathlib import Path
import subprocess
import sys
import unittest

from lockpaths.disjoint import _unpack, disjoint
from lockpaths.model import Lockfile, Package
from lockpaths.render import text_lines

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "examples/disjoint.lock"


def names(rows):
    return [p["name"] for p in rows]


def from_links(edges):
    return Lockfile({"version": 4, "package": [
        {"name": key, "version": "1.0.0", "dependencies": list(values)}
        for key, values in edges.items()
    ]})


class DisjointCLI(unittest.TestCase):
    def query(self, *args, file=SAMPLE, target="sink", code=0, command="disjoint", payload=None):
        result = subprocess.run(
            [sys.executable, "-B", "-S", "-m", "lockpaths", command, file, target,
             "--json", *args], cwd=ROOT, text=True, input=payload,
            capture_output=True, timeout=20,
        )
        self.assertEqual(result.returncode, code, (result.stdout, result.stderr))
        if code:
            self.assertNotIn("Traceback", result.stderr)
            self.assertFalse(result.stdout)
            return result.stderr
        self.assertFalse(result.stderr)
        data = json.loads(result.stdout)
        self.assertEqual(data["command"], command)
        self.assertEqual(data["schema_version"], 1)
        return data

    def test_limits_preserve_full_cut_and_alias_all_nested_ids(self):
        data = self.query("--mode", "packages", "--limit", "1", "--alias-sources")
        self.assertEqual((data["maximum"], data["omitted"], data["direct"]), (3, 2, True))
        self.assertNotIn("example.invalid", json.dumps(data))
        self.assertEqual([names(p) for p in data["paths"]], [["app", "sink"]])
        self.assertEqual(names(data["cut"]["packages"]), ["parser", "standalone"])
        self.assertEqual(data["cut"]["edges"], [{"from": data["root"], "to": data["target"]}])
        self.assertEqual(data["cut"]["size"], 3)

    def test_every_cut_can_be_replayed_with_why(self):
        for mode, expected in (("edges", 4), ("packages", 3)):
            with self.subTest(mode=mode):
                data = self.query("--mode", mode, "--limit", "all")
                self.assertEqual((len(data["paths"]), data["maximum"]), (expected, expected))
                self.assertEqual(data["omitted"], 0)
                flags = []
                for p in data["cut"]["packages"]:
                    flags.extend(("--avoid", p["name"]))
                for edge in data["cut"]["edges"]:
                    flags.extend(("--avoid-edge", edge["from"]["name"], edge["to"]["name"]))
                replay = self.query(*flags, command="why")
                self.assertIsNone(replay["distance"])
                self.assertEqual(replay["paths"], [])

    def test_stdin_and_in_memory_exclusions(self):
        original = SAMPLE.read_text(encoding="utf-8")
        self.assertEqual(self.query(file="-", payload=original), self.query("--mode", "edges"))
        data = self.query("--avoid-edge", "app", "sink", "--avoid", "standalone")
        self.assertEqual((data["baseline_distance"], data["distance"]), (1, 4))
        self.assertEqual((data["direct"], data["maximum"]), (False, 2))
        self.assertEqual(names(data["excluded_packages"]), ["standalone"])
        self.assertEqual(SAMPLE.read_text(encoding="utf-8"), original)

    def test_direct_only_and_no_route(self):
        flags = ("--mode", "packages", "--avoid", "parser", "--avoid", "standalone")
        direct = self.query(*flags)
        self.assertEqual((direct["maximum"], direct["cut"]["packages"]), (1, []))
        empty = self.query(*flags, "--avoid-edge", "app", "sink")
        outside = self.query("--root", "standalone", target="preview")
        self.assertIn("exclusions disconnected", " ".join(text_lines("disjoint", empty, [])))
        self.assertIn("No path from this root", " ".join(text_lines("disjoint", outside, [])))
        for data in (empty, outside):
            self.assertIsNone(data["distance"])
            self.assertFalse(data["direct"])
            self.assertEqual((data["maximum"], data["paths"]), (0, []))
            self.assertEqual(data["cut"], {"size": 0, "packages": [], "edges": []})

    def test_distinct_sources_for_same_package_name_and_version(self):
        payload = """
version = 4
[[package]]
name = "app"
version = "1.0.0"
dependencies = ["parse 1.0.0 (registry+a)", "parse 1.0.0 (registry+b)"]
[[package]]
name = "parse"
version = "1.0.0"
source = "registry+a"
dependencies = ["sink"]
[[package]]
name = "parse"
version = "1.0.0"
source = "registry+b"
dependencies = ["sink"]
[[package]]
name = "sink"
version = "1.0.0"
"""
        data = self.query("--mode", "packages", file="-", payload=payload)
        self.assertEqual(data["maximum"], 2)
        self.assertEqual([p["source"] for p in data["cut"]["packages"]],
                         ["registry+a", "registry+b"])
        self.assertIn("ambiguous", self.query(file="-", payload=payload, target="parse", code=2))

    def test_invalid_requests(self):
        for args, error in [
            (("--root", "sink"), "distinct root"),
            (("--avoid", "sink"), "endpoint"),
            (("--avoid", "app"), "endpoint"),
            (("--avoid-edge", "sink", "app"), "no edge"),
            (("--limit", "0"), "--limit"),
            (("--mode", "vertices"), "--mode"),
        ]:
            with self.subTest(args=args):
                self.assertIn(error, self.query(*args, code=2))


class DisjointSolver(unittest.TestCase):
    def solve(self, edges, mode, limit=None):
        graph = from_links(edges)
        return disjoint(graph, graph.select("s"), graph.select("t"), mode=mode, limit=limit)

    def test_residual_reroute_with_real_opposite_arc(self):
        graph = {"s": "abt", "a": "cd", "b": "c", "c": "bt", "d": "t", "t": ""}
        for mode in ("edges", "packages"):
            report = self.solve(graph, mode)
            self.assertEqual(["".join(names(p)) for p in report["paths"]], ["st", "sadt", "sbct"])
            shuffled = {k: graph[k][::-1] for k in reversed(graph)}
            self.assertEqual(self.solve(shuffled, mode), report)

    def test_shortest_route_can_be_absent_from_a_maximum_set(self):
        edges = {"s": "ab", "a": "cd", "b": "e", "c": "t", "d": "f",
                 "e": "c", "f": "t", "t": ""}
        for mode in ("edges", "packages"):
            data = self.solve(edges, mode, limit=1)
            self.assertEqual((data["distance"], data["maximum"]), (3, 2))
            self.assertEqual(len(data["paths"][0]) - 1, 4)
            output = " ".join(text_lines("disjoint", data, []))
            self.assertIn("shortest route has 3 hops", output)
            self.assertIn("shortest in this maximum set has 4", output)

    def test_erase_circulation_during_flow_decomposition(self):
        s, a, b, t = (Package(ch, "1.0.0") for ch in "sabt")
        flow = {s: [a], a: [t, b], b: [a], t: []}
        self.assertEqual(list(_unpack(flow, s, t)), [[s, a, t]])

    def test_long_chain_with_backward_links(self):
        count = 4200
        edges = {"s": ["n0"], "t": []}
        for i in range(count):
            edges[f"n{i}"] = [f"n{i + 1}" if i + 1 < count else "t"]
            if i:
                edges[f"n{i}"].append(f"n{i - 1}")
        for mode in ("edges", "packages"):
            report = self.solve(edges, mode)
            self.assertEqual((report["distance"], report["maximum"]), (count + 1, 1))
            self.assertEqual(len(report["paths"][0]), count + 2)

    def test_wide_graph_caps_witnesses_without_truncating_separator(self):
        edges = {f"n{i}": ["t"] for i in range(1200)}
        edges.update(s=list(edges), t=[])
        data = self.solve(edges, "packages", limit=2)
        self.assertEqual((data["maximum"], data["omitted"]), (1200, 1198))
        self.assertEqual(len(data["paths"]), 2)
        self.assertEqual(len(data["cut"]["packages"]), 1200)
