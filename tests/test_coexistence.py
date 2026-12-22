"""First-hop overlap comparisons, witness paths and large result bounds."""

import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from lockpaths.bundle import bundle
from lockpaths.coexistence import coexistence_report
from lockpaths.comparison import Comparison, comparison_report
from lockpaths.graph import branch_masks
from lockpaths.model import InputError, Lockfile
from lockpaths.replay import read_bundle
from tools.benchmark_coexistence import fixture


ROOT = Path(__file__).resolve().parents[1]
FILES = ("examples/coexist-before.lock", "examples/coexist-after.lock")
PAIR = (*FILES, "--root", "studio")


def variant_graph(branch_versions, reached):
    """Direct branches with the same name but distinct exact IDs."""
    return Lockfile({"package": [
        {"name": "app", "version": "1.0.0",
         "dependencies": [f"tool {n}.0.0" for n in branch_versions]},
        *({"name": "tool", "version": f"{n}.0.0",
           "dependencies": [f"codec {v}.0.0" for v in reached.get(n, [])]}
          for n in branch_versions),
        *({"name": "codec", "version": f"{v}.0.0"} for v in (1, 2, 3)),
    ]})


def comparison(old, new):
    return Comparison(old, new, old.select("app"), new.select("app"))


class CoexistenceTests(unittest.TestCase):
    def invoke(self, *options, files=PAIR, status=0, raw=False):
        command = [sys.executable, "-B", "-S", "-m", "lockpaths", "diff", *files,
                   "--coexistence", *options]
        if not raw:
            command.append("--json")
        proc = subprocess.run(command, cwd=ROOT, capture_output=True, timeout=30)
        self.assertEqual(proc.returncode, status, (proc.stdout[:1000], proc.stderr))
        if status == 2:
            self.assertFalse(proc.stdout)
            self.assertNotIn(b"Traceback", proc.stderr)
            return proc.stderr.decode()
        self.assertFalse(proc.stderr)
        return proc.stdout.decode() if raw else json.loads(proc.stdout)

    def test_version_overlap_and_source_overlap_move_independently(self):
        report = self.invoke("--trace", "codec", "--alias-sources", "--exit-code", status=1)
        self.assertNotIn(".invalid", json.dumps(report))
        result = report["coexistence"]
        self.assertEqual((result["names"], result["changed_names"]), (2, 2))
        self.assertEqual(result["multi_version"], dict(before=1, after=2, gained=1, lost=0, retained=1))
        self.assertEqual(result["source_twins"], dict(before=1, after=1, gained=1, lost=1, retained=0))
        rows = result["changes"]["rows"]
        self.assertEqual([(r["name"], r["multi_version"], r["source_twins"]) for r in rows],
                         [("codec", "gained", "none"), ("font", "retained", "lost"),
                          ("font", "none", "gained")])
        self.assertEqual(rows[0]["before"]["versions"], ["1.0.0"])
        self.assertEqual(rows[0]["after"]["versions"], ["1.0.0", "2.0.0"])
        self.assertEqual(rows[1]["before"]["source_twins"], ["1.0.0"])
        self.assertEqual(rows[2]["after"]["source_twins"], ["1.0.0"])
        old, new = (Lockfile.load(ROOT / file) for file in FILES)
        delta = Comparison(old, new, old.select("studio"), new.select("studio"))
        route_changes = comparison_report(delta, routes=True, limit=None)["routes"]["changes"]
        self.assertFalse(any(r["package"]["name"] == "codec" for r in route_changes["rows"]))
        # The return edge from shim to studio never carries viewer into editor.
        paths = result["witnesses"]["after"]["paths"]
        self.assertEqual([[p["name"] for p in path] for path in paths],
                         [["studio", "viewer", "codec"], ["studio", "viewer", "shim", "codec"]])
        self.assertEqual(paths[-1][-1]["version"], "2.0.0")

    def test_trace_and_main_sections_have_independent_limits(self):
        short = self.invoke("--trace", "font", "--limit", "1")["coexistence"]
        self.assertEqual(short["changes"]["omitted"], 2)
        self.assertEqual(short["changes"]["rows"][0]["name"], "codec")
        for side in ("before", "after"):
            subset = short["witnesses"][side]
            self.assertEqual((subset["total"], subset["omitted"]), (4, 3))
            self.assertEqual(subset["paths"][0][-1]["name"], "font")
        reverse = self.invoke("--limit", "all", files=(*FILES[::-1], "--root", "studio"))["coexistence"]
        self.assertEqual(reverse["multi_version"]["lost"], 1)
        self.assertEqual(reverse["changes"]["omitted"], 0)
        for form in ([], ["--markdown"]):
            output = self.invoke("--limit", "1", "--alias-sources", "--trace", "font", *form, raw=True)
            self.assertIn("Paths for changed pairs", output)
            self.assertIn("registry+source-", output)
            self.assertNotIn(".invalid", output)
            self.assertIn("--limit all", output)

    def test_unique_branch_upgrade_ambiguous_twins_and_empty_reach(self):
        first = variant_graph([1], {1: [1, 2]})
        second = variant_graph([2], {2: []})
        rows = coexistence_report(comparison(first, second), None, set())["changes"]["rows"]
        self.assertEqual(rows[0]["match"], "unique_name")
        self.assertEqual(rows[0]["after"]["packages"], [])
        left = variant_graph([1, 2], {1: [1, 2], 2: [1]})
        right = variant_graph([2, 3], {2: [1], 3: [1, 2]})
        result = coexistence_report(comparison(left, right), None, set())
        lost, gained = result["changes"]["rows"]
        self.assertTrue(lost["ambiguous"] and gained["ambiguous"])
        self.assertIsNone(lost["after"])
        self.assertIsNone(gained["before"])
        self.assertEqual((lost["match"], gained["match"]), ("removed", "added"))
        self.assertEqual(result["multi_version"]["retained"], 0)

    def test_only_the_exact_membership_changed(self):
        old = variant_graph([1], {1: [1, 2]})
        new = variant_graph([1], {1: [2, 3]})
        report = coexistence_report(comparison(old, new), None, set())
        self.assertEqual(report["changes"]["total"], 1)
        self.assertEqual(report["changes"]["rows"][0]["multi_version"], "retained")
        self.assertEqual(report["multi_version"]["gained"], 0)
        row = self.invoke("--exit-code", files=(FILES[0], FILES[0], "--root", "studio"))
        self.assertFalse(row["changed"])
        self.assertEqual(row["coexistence"]["changes"]["total"], 0)
        self.assertEqual(row["coexistence"]["source_twins"]["retained"], 1)

    def test_reuse_first_hops_and_bundle_round_trip(self):
        old, new = (Lockfile.load(ROOT / file) for file in FILES)
        delta = Comparison(old, new, old.select("studio"), new.select("studio"))
        with patch("lockpaths.branch_diff.branch_masks", wraps=branch_masks) as masks:
            views = comparison_report(delta, coexistence=True, by_branch=True, trace=["font"])
        self.assertEqual(masks.call_count, 2)
        with TemporaryDirectory() as folder:
            path = Path(folder).resolve() / "coexistence.zip"
            bundle(delta, path, trace=["font"])
            self.assertIn("coexistence", read_bundle(path).manifest["views"])
            with ZipFile(path) as archive:
                self.assertIn(b"Duplicate dependencies within each branch", archive.read("review.md"))
            saved = self.invoke("--trace", "font", files=(path, "--from-bundle"))
            self.assertEqual(saved["coexistence"], views["coexistence"])

    def test_million_pair_case_keeps_the_requested_rows(self):
        a, b = (Lockfile.from_bytes(fixture(1000, 1000, both)) for both in (False, True))
        delta = Comparison(a, b, a.select("studio"), b.select("studio"))
        result = coexistence_report(delta, 2, set())
        self.assertEqual(result["multi_version"]["gained"], 1_000_000)
        self.assertEqual(result["changes"]["omitted"], 999_998)
        self.assertEqual(len(result["changes"]["rows"]), 2)
        self.assertEqual(result["names"], 1000)

    def test_root_and_limit_errors(self):
        self.assertIn("requires --root", self.invoke(files=FILES, status=2))
        self.assertIn("limit", self.invoke("--limit", "0", status=2))
        self.assertIn("not allowed", self.invoke("--by-branch", status=2))
        graph = variant_graph([1], {1: [1, 2]})
        with self.assertRaises(InputError):
            coexistence_report(Comparison(graph, graph, None, None), 2, set())
        with self.assertRaises(InputError):
            coexistence_report(comparison(graph, graph), 0, set())
