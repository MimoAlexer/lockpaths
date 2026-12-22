"""End-to-end application mappings and changes that leave aggregate counts equal."""

import json
from pathlib import Path
import subprocess
import sys
import unittest

from lockpaths.model import Lockfile
from lockpaths.workspace_diff import workspace_diff

ROOT = Path(__file__).resolve().parents[1]
SPLIT = ("examples/split-before.lock", "examples/split-after.lock")
SUITE = ("examples/suite.lock", "examples/suite-next.lock")
ROOTS = ("--root", "app", "--root", "exporter")


class WorkspaceCommandTests(unittest.TestCase):
    def run_cli(self, *args, inputs=SPLIT, status=0, stream="", text=False):
        options = [] if text else ["--json"]
        proc = subprocess.run(
            [sys.executable, "-B", "-S", "-m", "lockpaths", "workspace-diff",
             *inputs, *args, *options], cwd=ROOT, input=stream,
            capture_output=True, encoding="utf-8", timeout=15,
        )
        self.assertEqual(proc.returncode, status, (proc.stdout, proc.stderr))
        if status == 2:
            self.assertFalse(proc.stdout)
            self.assertTrue(proc.stderr)
            self.assertNotIn("Traceback", proc.stderr)
            return proc.stderr
        self.assertFalse(proc.stderr)
        return proc.stdout if text else json.loads(proc.stdout)

    def test_unchanged_size_and_different_consumers(self):
        args = [*ROOTS, "--alias-sources", "--trace", "codec", "--limit", "1"]
        report = self.run_cli(*args, "--exit-code", status=1)
        self.assertEqual(report["command"], "workspace-diff")
        self.assertNotIn(".invalid", json.dumps(report))
        totals = report["counts"]
        self.assertEqual((totals["before"], totals["after"], totals["moved"]), (5, 5, 3))
        self.assertEqual((report["dependencies"]["omitted"], report["edges"]["omitted"]), (4, 7))
        first, = report["dependencies"]["rows"]
        self.assertEqual(first["before"]["transitive_in"], [0])
        self.assertEqual(first["after"]["direct_in"], [1])
        self.assertEqual(first["state"], "moved")
        trace, = report["traces"]
        self.assertEqual(trace["roots"][0]["before"][0]["version"], "1.0.0")
        self.assertEqual(trace["roots"][0]["after"][0]["version"], "2.0.0")
        self.assertEqual(trace["roots"][1]["after"][0]["distance"], 1)
        display = self.run_cli(*args, text=True)
        self.assertIn("codec@1.0.0  T[0] -> D[1]  (moved)", display)
        self.assertIn("7 more (use --limit all)", display)

    def test_rename_introduction_and_retirement_preserve_option_order(self):
        flags = ("--pair", "desktop", "client", "--root", "server", "--removed-root", "worker",
                 "--added-root", "importer", "--trace", "store", "--trace", "store")
        data = self.run_cli(*flags, inputs=SUITE)
        roots = data["roots"]
        self.assertEqual(roots[0]["before"]["root"]["name"], "desktop")
        self.assertEqual(roots[0]["after"]["root"]["name"], "client")
        self.assertEqual(roots[0]["counts"]["role_changes"], 1)
        self.assertFalse(roots[1]["changed"])
        self.assertIsNone(roots[2]["after"])
        self.assertIsNone(roots[3]["before"])
        self.assertEqual(roots[2]["counts"]["removed"], 5)
        self.assertEqual(roots[3]["counts"]["added"], 5)
        self.assertEqual(data["counts"]["roots_changed"], 3)
        trace, = data["traces"]
        self.assertIsNone(trace["roots"][2]["after"])
        self.assertEqual(trace["roots"][3]["after"], [])
        summary = self.run_cli(*flags, "--summary", inputs=SUITE)
        for key in ("counts", "roots", "traces", "changed"):
            self.assertEqual(data[key], summary[key])
        self.assertNotIn("edges", summary)
        self.assertNotIn("dependencies", summary)

    def test_unselected_edits_and_piped_input(self):
        baseline = (ROOT / SUITE[0]).read_text(encoding="utf-8")
        modified = baseline.replace('name = "mock"\nversion = "0.2.0"',
                                    'name = "mock"\nversion = "0.9.0"')
        for paths in ((SUITE[0], "-"), ("-", SUITE[0])):
            data = self.run_cli("--root", "desktop", "--root", "worker", "--exit-code",
                                "--limit", "all", inputs=paths, stream=modified)
            self.assertFalse(data["changed"])
            self.assertEqual(data["dependencies"]["rows"], [])
            self.assertEqual(data["edges"]["total"], 0)
            self.assertIsNone(data["limit"])

    def test_ambiguous_unknown_duplicate_and_invalid_arguments(self):
        for args, message in [
            ((), "two root"), (("--root", "app"), "two root"),
            ((*ROOTS, "--pair", "app@1.0.0", "view"), "before: duplicate"),
            ((*ROOTS, "--added-root", "app::local"), "after: duplicate"),
            (("--root", "app", "--pair", "view", "absent"), "after: unknown"),
            (("--root", "codec", "--root", "app"), "before: ambiguous"),
            ((*ROOTS, "--trace", "codec@1.0.0"), "bare package name"),
            ((*ROOTS, "--limit", "0"), "--limit"),
            ((*ROOTS, "--summary", "--limit", "5"), "not allowed"),
        ]:
            with self.subTest(args=args):
                self.assertIn(message, self.run_cli(*args, status=2))
        self.assertIn("only once", self.run_cli(*ROOTS, inputs=("-", "-"), status=2))
        self.assertNotIn(".invalid", self.run_cli("--root", "codec", "--root", "app",
                                                  "--alias-sources", status=2))

    def test_wide_root_indexes_and_shared_edges(self):
        size = 130
        apps = [f"tool-{i}" for i in range(size)]

        def snapshot(cut):
            links = {name: ([] if i == cut else ["shared"]) for i, name in enumerate(apps)}
            links.update(shared=["leaf"], leaf=["shared"])
            return Lockfile({"package": [
                {"name": n, "version": "1.0.0", "dependencies": children}
                for n, children in links.items()
            ]})
        a, b = snapshot(None), snapshot(size - 1)
        pairs = [(a.select(name), b.select(name)) for name in apps]
        result = workspace_diff(a, b, pairs, limit=None)
        self.assertEqual(result["counts"]["roots_changed"], 1)
        self.assertEqual(result["counts"]["coverage_changed"], 2)
        self.assertEqual(result["counts"]["edges_changed"], 3)
        self.assertEqual(result["roots"][-1]["counts"]["removed"], 2)
        edge = next(e for e in result["edges"]["rows"] if e["from"]["name"] == "shared")
        self.assertEqual(edge["before"], list(range(size)))
        self.assertEqual(edge["after"], list(range(size - 1)))
