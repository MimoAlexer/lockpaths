"""Page boundaries, huge offsets, output channels and installed CLI semantics."""

from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from lockpaths.chain_diff import chain_diff
from lockpaths.cli import main
from lockpaths.comparison import Comparison
from lockpaths.model import Lockfile
from tools.benchmark_paths import changed_graph, layered_graph

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
ALBUM = (EXAMPLES / "layers.lock", EXAMPLES / "layers-next.lock")
ROOT = ("--root", "album")


class ChainDiffTests(unittest.TestCase):
    def cli(self, *args, files=ALBUM, status=0, text=False):
        argv = ["chain-diff", *map(str, files), *map(str, args)]
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            try:
                code = main(argv if text else [*argv, "--json"])
            except SystemExit as exc:
                code = exc.code
        self.assertEqual(code, status, (args, err.getvalue()))
        if status == 2:
            self.assertFalse(out.getvalue())
            self.assertNotIn("Traceback", err.getvalue())
            return err.getvalue()
        self.assertFalse(err.getvalue())
        return out.getvalue() if text else json.loads(out.getvalue())

    def test_album_examples_and_backward_order(self):
        for kind, path in (("lost", [2, 5, 4, 1]), ("retained", [2, 5, 3, 1]), ("gained", [2, 6, 4, 1])):
            data = self.cli(*ROOT, "--kind", kind, "--exit-code", status=1)
            self.assertEqual(data["chains"], [path])
            self.assertTrue(data["roots_aligned"])
            self.assertEqual([data[k] for k in ("lost", "retained", "gained")], ["1"]*3)
            self.assertEqual(data["side"], "after" if kind == "gained" else "before")
            self.assertIsNone(data["next_offset"])
            for row in data["chain_groups"]:
                self.assertEqual(row["other_group_id"], row["group_id"])
            markdown = self.cli(*ROOT, "--kind", kind, "--markdown", text=True)
            self.assertIn("## " + kind.title() + " chains", markdown)
            self.assertIn(" -> ".join(f"#{v}" for v in path), markdown)
        earlier = self.cli(*ROOT, files=ALBUM[::-1])
        self.assertEqual(earlier["chains"], [[2, 6, 4, 1]])
        whole = self.cli("--limit", "1")
        self.assertFalse(whole["roots_aligned"])
        self.assertEqual(whole["next_offset"], "1")
        self.assertEqual(whole["retained"], "0")
        self.assertIsNone(whole["chain_groups"][0]["other_group_id"])
        self.assertIn("Next page with --offset 1", self.cli("--limit", "1", text=True))

    def test_explanation_directions_and_missing_groups(self):
        self.assertNotIn("explanations", self.cli(*ROOT))
        for kind, group, build in (("lost", 5, "second"), ("gained", 6, "first")):
            opts = [*ROOT, "--explain", "--kind", kind]
            detail = self.cli(*opts)
            edges = [(5, 4)] if kind == "lost" else [(2, 6), (6, 4)]
            self.assertEqual(detail["explanations"], [{
                "state": "links_changed", "length_gap": None, "unmatched_groups": [],
                "missing_links": [{"from": a, "to": b, "other_from": a, "other_to": b}
                                  for a, b in edges]}])
            self.assertIn(f"in the {build} build.", self.cli(*opts, text=True))
            self.assertIn(f"`#{group} -> #4`", self.cli(*opts, "--markdown", text=True))
        retained = self.cli(*ROOT, "--explain", "--kind", "retained", "--exit-code", status=1)
        self.assertEqual(retained["explanations"], [{
            "state": "retained", "length_gap": 0, "unmatched_groups": [], "missing_links": []}])
        self.assertEqual(self.cli("--offset", 3, "--explain")["explanations"], [])
        whole = self.cli("--explain")
        self.assertEqual([row["state"] for row in whole["explanations"]], ["groups_changed"] * 2)
        self.assertEqual(whole["explanations"][1]["unmatched_groups"], [1])
        self.assertEqual(len(whole["explanations"][1]["missing_links"]), 1)
        album = whole["chain_groups"][0]
        self.assertEqual(album["missing_members"], album["members"])
        self.assertEqual(album["other_group_ids"], [])
        self.assertIn("absent `album@1.0.0::local`", self.cli("--markdown", "--explain", text=True))

    def test_shorter_chains_lose_longest_status_without_losing_links(self):
        files = (ALBUM[0], EXAMPLES / "layers-extended.lock")
        result = self.cli(*ROOT, "--explain", files=files)
        self.assertEqual(len(result["chains"]), 2)
        expected = {"state": "shorter", "length_gap": 1, "unmatched_groups": [], "missing_links": []}
        self.assertEqual(result["explanations"], [expected, expected])
        self.assertIn("1 more group.", self.cli(*ROOT, "--explain", files=files, text=True))
        gained = self.cli(*ROOT, "--explain", "--kind", "gained", files=files)
        self.assertEqual(gained["explanations"][0]["unmatched_groups"], [2])
        self.assertEqual(gained["chain_groups"][1]["missing_members"][0]["name"], "buffer")
        backward = self.cli(*ROOT, "--explain", "--kind", "gained", files=files[::-1])
        self.assertEqual(backward["explanations"], result["explanations"])

    def test_explanation_uses_same_source_aliases_as_catalog(self):
        files = (EXAMPLES / "workspace.lock", ALBUM[0])
        data = self.cli("--explain", "--alias-sources", files=files)
        self.assertNotIn(".invalid", json.dumps(data))
        missing = [p for row in data["chain_groups"] for p in row.get("missing_members", [])]
        self.assertIn("registry+source-", json.dumps(missing))
        self.assertNotIn(".invalid", self.cli("--explain", "--markdown", "--alias-sources",
                                                files=files, text=True))

    def test_empty_pages_keep_counts_and_status(self):
        far = "9"*5000
        page = self.cli("--offset", far, "--exit-code", status=1)
        self.assertEqual(page["offset"], far)
        self.assertEqual(page["chain_count"], "2")
        self.assertEqual(page["chains"], [])
        self.assertEqual(page["chain_groups"], [])
        self.assertIsNone(page["next_offset"])
        self.assertIn("No chains at this offset.", self.cli("--offset", 2, text=True))
        self.assertIn("No chains in this set.", self.cli("--kind", "retained", text=True))
        pages = self.cli("--kind", "retained", "--limit", "1", "--exit-code", files=ALBUM[:1]*2)
        self.assertFalse(pages["changed"])
        self.assertEqual(pages["next_offset"], "1")

    def test_layer_changes_can_leave_global_selection_intact(self):
        graph = ALBUM[0].read_text(encoding="utf-8")
        folder = Path(self.enterContext(TemporaryDirectory()))
        other = folder / "theme.lock"
        other.write_text(graph.replace('dependencies = ["theme"]', 'dependencies = ["bytes"]'),
                         encoding="utf-8")
        result = self.cli(*ROOT, "--exit-code", files=(ALBUM[0], other))
        self.assertEqual((result["lost"], result["gained"], result["retained"]), ("0", "0", "2"))
        self.assertFalse(result["changed"])
        self.assertNotEqual(result["before"]["cyclic_group_count"], result["after"]["cyclic_group_count"])

    def test_source_twins_and_errors(self):
        path = EXAMPLES / "workspace.lock"
        options = ("--kind", "retained", "--alias-sources")
        data = self.cli(*options, files=(path, path))
        self.assertNotIn(".invalid", json.dumps(data))
        self.assertIn("registry+source-", json.dumps(data))
        self.assertIn("registry+source-", self.cli(*options, "--markdown", text=True, files=(path, path)))
        for args in (("--offset", "-1"), ("--offset", "0", "--offset", "1"),
                     ("--limit", "0"), ("--limit", "1001"), ("--kind", "retained", "--kind", "lost"),
                     ("--limit", "1", "--limit", "2"), ("--kind", "changed"),
                     ("--target", "theme"), ("--after-root", "album")):
            self.cli(*args, status=2)

    def test_final_of_two_to_the_1099_witnesses(self):
        n = 1100
        a, b = Lockfile.from_bytes(layered_graph(n)), Lockfile.from_bytes(changed_graph(n))
        delta = Comparison(a, b, a.select("app"), b.select("app"))
        half = 2**(n-1)
        for kind, choice in (("lost", "b"), ("retained", "a"), ("gained", "c")):
            page = chain_diff(delta, kind=kind, offset=half - 1, limit=1)
            self.assertEqual(page["chain_count"], str(half))
            self.assertIsNone(page["next_offset"])
            self.assertEqual(len(page["chains"]), 1)
            names = {g["group_id"]: g["members"][0]["name"] for g in page["chain_groups"]}
            expected = ["sink", *(f"b{i}" for i in reversed(range(n))), "app"]
            expected[n - n//2] = f"{choice}{n//2}"
            self.assertEqual([names[g] for g in page["chains"][0]], expected)
