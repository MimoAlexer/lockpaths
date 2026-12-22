"""Branch change categories, cross-build paths, row limits and ambiguous matches."""

import json
from pathlib import Path
import subprocess
import sys
import unittest

from lockpaths.model import Lockfile
from lockpaths.reports import diff

ROOT = Path(__file__).resolve().parents[1]
PAIR = ("examples/owners-before.lock", "examples/owners-after.lock")


class BranchDiffTests(unittest.TestCase):
    def cli(self, *args, pair=PAIR, code=0, as_text=False):
        output = [] if as_text else ["--json"]
        process = subprocess.run(
            [sys.executable, "-B", "-S", "-m", "lockpaths", "diff", *pair,
             "--by-branch", *args, *output],
            capture_output=True, encoding="utf-8", cwd=ROOT, timeout=20,
        )
        self.assertEqual(process.returncode, code, (process.stdout, process.stderr))
        if code == 2:
            self.assertFalse(process.stdout)
            self.assertNotIn("Traceback", process.stderr)
            return process.stderr
        self.assertFalse(process.stderr)
        return process.stdout if as_text else json.loads(process.stdout)

    def test_changed_first_hops_and_separate_path_budgets(self):
        args = ["--root", "app", "--trace", "share", "--alias-sources"]
        report = self.cli(*args, "--limit", "1", "--exit-code", code=1)
        self.assertNotIn(".invalid", json.dumps(report))
        result = report["by_branch"]
        self.assertEqual(result["counts"], {
            "moved": 2, "identity_only": 1, "coverage_changed": 1,
            "added": 1, "removed": 1, "unchanged": 3,
        })
        self.assertEqual(result["changes"]["omitted"], 5)
        first, = result["changes"]["rows"]
        self.assertEqual(first["package"]["name"], "flux")
        self.assertEqual(first["before"][0]["source"], "registry+source-1")
        self.assertEqual(first["after"][0]["source"], "registry+source-2")
        paths = result["witnesses"]
        self.assertEqual((paths["before"]["omitted"], paths["after"]["omitted"]), (1, 0))
        self.assertEqual(paths["before"]["paths"][0][1]["name"], "active")
        self.assertEqual(paths["after"]["paths"][0][1]["name"], "backup")
        full = self.cli(*args, "--limit", "all")["by_branch"]
        self.assertEqual(full["changes"]["omitted"], 0)
        self.assertEqual(full["branches"], result["branches"])
        self.assertEqual(len(full["witnesses"]["before"]["paths"]), 2)

    def test_reverse_and_markdown(self):
        args = ["--root", "app", "--alias-sources"]
        normal = self.cli(*args)["by_branch"]
        backward = self.cli(*args, pair=PAIR[::-1])["by_branch"]
        for a, b in zip(normal["branches"], backward["branches"], strict=True):
            self.assertEqual((a["before"], a["lost"], a["gained"]),
                             (b["after"], b["gained"], b["lost"]))
        text = self.cli(*args, "--trace", "share", as_text=True)
        self.assertIn("First-hop paths before (2 of 2)", text)
        md = self.cli(*args, "--markdown", "--limit", "1", "--trace", "flux", as_text=True)
        self.assertIn("## First-hop changes", md)
        self.assertIn("**Dependency rows omitted** 5", md)
        self.assertIn("### First-hop paths after (1 of 1)", md)
        self.assertNotIn(".invalid", md)

    def test_unpaired_variant_and_implicit_reassignment(self):
        def graph(v):
            return Lockfile({"package": [
                {"name": "app", "version": "1.0.0", "dependencies": ["t 1.0.0", f"t {v}.0.0"]},
                {"name": "t", "version": "1.0.0"},
                {"name": "t", "version": f"{v}.0.0", "dependencies": ["child"]},
                {"name": "child", "version": "0.1.0", "dependencies": ["app"]},
            ]})

        old, new = graph(2), graph(3)
        data = diff(old, new, old.select("app"), new.select("app"), by_branch=True,
                    trace=["child"])["by_branch"]
        self.assertEqual([r["match"] for r in data["branches"]], ["exact", "removed", "added"])
        self.assertEqual([r["ambiguous"] for r in data["branches"]], [False, True, True])
        child = data["changes"]["rows"][0]
        self.assertEqual((child["package"]["name"], child["state"], child["ambiguous"]),
                         ("child", "moved", True))
        self.assertEqual(len(data["witnesses"]["before"]["paths"]), 1)
        self.assertEqual([p["name"] for p in data["witnesses"]["before"]["paths"][0]],
                         ["app", "t", "child"])

    def test_no_changes_and_invalid_scopes(self):
        for args in [[], ["--root", "app", "--review"], ["--root", "app", "--summary"]]:
            self.assertIn("--", self.cli(*args, code=2))
        snapshot = (PAIR[0], PAIR[0])
        unchanged = self.cli("--root", "app", "--exit-code", pair=snapshot)
        self.assertFalse(unchanged["changed"])
        self.assertEqual(unchanged["by_branch"]["counts"]["unchanged"], 8)
        leaf = self.cli("--root", "share", pair=snapshot)["by_branch"]
        self.assertEqual(leaf["branches"], [])
        self.assertEqual(sum(leaf["counts"].values()), 0)
