"""Check link loss comparisons, reroute evidence, limits and root remapping."""

import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

from lockpaths.comparison import diff
from lockpaths.model import Lockfile
from tools.benchmark_dominators import chain

ROOT = Path(__file__).resolve().parents[1]
BEFORE = "examples/impact-before.lock"
AFTER = "examples/impact-after.lock"


class BridgeDiffCLI(unittest.TestCase):
    def query(self, *args, old=BEFORE, new=AFTER, root="studio", code=0, kind="json",
              payload=None):
        argv = [sys.executable, "-B", "-S", "-m", "lockpaths", "diff", old, new,
                "--bridges", *args]
        if root:
            argv.extend(("--root", root))
        if kind != "text":
            argv.append("--" + kind)
        run = subprocess.run(argv, cwd=ROOT, text=True, input=payload, capture_output=True, timeout=20)
        self.assertEqual(run.returncode, code, (run.stdout, run.stderr))
        if code == 2:
            self.assertFalse(run.stdout)
            self.assertNotIn("Traceback", run.stderr)
            return run.stderr
        self.assertFalse(run.stderr)
        return json.loads(run.stdout)["bridges"] if kind == "json" else run.stdout

    def test_existing_link_becomes_the_only_entrance(self):
        data = self.query("--trace", "asset", "--exit-code", code=1)
        self.assertEqual((data["before"], data["after"]), (4, 5))
        self.assertEqual(data["counts"]["unchanged"], 3)
        first, second = data["changes"]["rows"]
        self.assertEqual((first["state"], first["before"], first["after"]), ("expanded", 1, 2))
        self.assertEqual(first["before_link"]["from"]["version"], "1.0.0")
        self.assertEqual(first["after_link"]["from"]["version"], "2.0.0")
        self.assertEqual(second["before_link"], second["after_link"])
        self.assertEqual(second["state"], "became_bridge")
        self.assertEqual((second["before"], second["after"]), (0, 1))
        self.assertEqual(data["examples"]["rows"][0]["state"], "newly_dependent")
        bypass, = data["bypasses"]["rows"]
        self.assertEqual((bypass["side"], bypass["distance"]), ("before", 4))
        self.assertEqual([p["name"] for p in bypass["path"]],
                         ["studio", "editor", "render", "brush", "asset"])

    def test_reverse_direction_and_aliasing(self):
        data = self.query("--trace", "viewer", "--alias-sources", old=AFTER, new=BEFORE)
        self.assertEqual(data["counts"]["bypassed"], 1)
        self.assertEqual(data["counts"]["reduced"], 1)
        self.assertNotIn(".invalid", json.dumps(data))
        self.assertEqual(data["bypasses"]["rows"][0]["side"], "after")
        self.assertEqual(data["bypasses"]["rows"][0]["path"][0]["version"], "1.0.0")

    def test_ranking_does_not_limit_bypass_evidence(self):
        args = ("--trace", "asset", "--limit", "1")
        report = self.query(*args)
        self.assertEqual(report["changes"]["omitted"], 1)
        self.assertEqual(report["bypasses"]["rows"][0]["before_link"]["from"]["name"], "viewer")
        out = self.query(*args, kind="text")
        self.assertIn("Before bypass for viewer@1.0.0", out)
        md = self.query(*args, "--alias-sources", kind="markdown")
        self.assertIn("## Reachability bridges", md)
        self.assertIn("Shortest surviving route", md)
        self.assertNotIn(".invalid", md)

    def test_mixed_link_losses_include_destination_on_both_sides(self):
        data = self.query("--trace", "capture", old="examples/loss-before.lock",
                          new="examples/loss-after.lock")
        row = data["changes"]["rows"][0]
        self.assertEqual(row["after_link"]["to"]["name"], "capture")
        self.assertEqual((row["state"], row["before"], row["after"], row["lost_in_both"]),
                         ("mixed", 4, 4, 2))
        self.assertEqual((row["escaped"], row["newly_dependent"]), (1, 1))
        self.assertEqual((row["entered_scope"], row["left_scope"]), (1, 1))
        self.assertEqual(data["bypasses"]["total"], 0)

    def test_renaming_the_root_preserves_the_direct_edge_roles(self):
        payload = (ROOT / BEFORE).read_text(encoding="utf-8").replace('"studio"', '"studio-next"')
        data = self.query("--after-root", "studio-next", "--exit-code", code=1,
                          new="-", payload=payload)
        self.assertEqual((data["counts"]["unchanged"], data["changes"]["total"]), (4, 0))
        for kind in ("text", "markdown"):
            text = self.query("--after-root", "studio-next", new="-", payload=payload, kind=kind)
            self.assertIn("All bridge loss sets are unchanged", text)

    def test_invalid_view_scope_and_missing_input(self):
        self.assertIn("requires --root", self.query(root=None, code=2))
        self.assertIn("--dominators", self.query("--dominators", code=2))
        self.assertIn("only once", self.query(old="-", new="-", code=2))


class BridgeDiffScale(unittest.TestCase):
    def test_one_bypass_search_per_displayed_witness(self):
        from lockpaths.dominators import bypass_path

        def build(many):
            extra = [f"leaf{i}" for i in range(42)] if many else []
            names = [f"leaf{i}" for i in range(42)]
            rows = [("app", ["gate", "alternate"]), ("gate", names), ("alternate", extra)]
            rows.extend((name, []) for name in names)
            return Lockfile({"version": 4, "package": [
                {"name": n, "version": "1.0.0", "dependencies": edges} for n, edges in rows
            ]})

        old, new = build(True), build(False)
        root = old.select("app")
        with patch("lockpaths.dominator_diff.bypass_path", wraps=bypass_path) as calls:
            data = diff(old, new, root, root, bridges=True, limit=2)["bridges"]
            self.assertEqual(data["counts"]["became_bridge"], 42)
            self.assertEqual(calls.call_count, 0)
            data = diff(old, new, root, root, bridges=True, trace=["gate"], limit=2)["bridges"]
            self.assertEqual(calls.call_count, 2)
            self.assertEqual((data["bypasses"]["total"], data["bypasses"]["omitted"]), (42, 40))
            self.assertEqual(data["examples"]["total"], 84)

    def test_nested_chain(self):
        length = 4100
        old = Lockfile.from_bytes(chain(length))
        new = Lockfile.from_bytes(chain(length, True))
        root = old.select("app")
        data = diff(old, new, root, root, bridges=True, limit=1, trace=["p1"])["bridges"]
        self.assertEqual(data["counts"]["mixed"], length)
        self.assertEqual(data["counts"]["removed"], 2)
        self.assertEqual(data["counts"]["added"], 2)
        self.assertEqual(data["examples"]["total"], 4)
        self.assertEqual(data["bypasses"]["total"], 0)
