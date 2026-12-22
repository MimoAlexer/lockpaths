"""CLI contracts and exact longest-chain turnover on large build pairs."""

from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from lockpaths.cli import main
from lockpaths.comparison import diff
from lockpaths.model import Lockfile
from tools.benchmark_paths import changed_graph, layered_graph

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
ALBUM = (EXAMPLES / "layers.lock", EXAMPLES / "layers-next.lock")


class OrderDiffTests(unittest.TestCase):
    def cli(self, *args, files=ALBUM, status=0, text=False):
        command = ["diff", *map(str, files), *args]
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            try:
                code = main(command if text else command + ["--json"])
            except SystemExit as exc:
                code = exc.code
        self.assertEqual(code, status, (args, err.getvalue()))
        if code == 2:
            self.assertFalse(out.getvalue())
            self.assertNotIn("Traceback", err.getvalue())
            return err.getvalue()
        self.assertFalse(err.getvalue())
        return out.getvalue() if text else json.loads(out.getvalue())

    def test_layers_and_traces_are_capped_separately(self):
        args = ("--order", "--root", "album", "--trace", "export", "--trace", "parser")
        data = self.cli(*args, "--limit", "1", "--order-exit-code", status=1)["order"]
        self.assertEqual([data[k] for k in ("lost", "retained", "gained")], ["1"]*3)
        self.assertTrue(data["roots_aligned"])
        self.assertEqual(data["states"], {"earlier": 0, "later": 1, "adjusted": 2, "unchanged": 4,
                                          "added": 0, "removed": 0})
        self.assertEqual(data["changes"]["omitted"], 2)
        self.assertEqual(data["traced"]["omitted"], 1)
        tracked = data["traced"]["rows"][0]
        self.assertEqual(tracked["state"], "unchanged")
        self.assertEqual(tracked["before"]["package"]["name"], "export")
        self.assertEqual((tracked["lost"], tracked["retained"], tracked["gained"]), ("1", "0", "1"))
        full = self.cli(*args, "--limit", "all")["order"]
        self.assertEqual(full["traced"]["omitted"], 0)
        self.assertEqual(full["changes"]["rows"][:1], data["changes"]["rows"])
        self.assertEqual(full["traced"]["rows"][1]["retained"], "1")
        self.assertNotIn("traced", self.cli("--order")["order"])
        self.assertFalse(self.cli("--order")["order"]["roots_aligned"])
        self.assertEqual(self.cli("--order")["order"]["retained"], "0")

    def test_equal_positions_cannot_prove_same_longest_chains(self):
        folder = Path(self.enterContext(TemporaryDirectory()))
        def save(name, left, right, shortcut):
            rows = {"app": ["a", "b", *(["x"] if shortcut else [])], "a": [left],
                    "b": [right], "x": [], "y": []}
            path = folder / name
            path.write_text("version = 4\n" + "".join(
                f'[[package]]\nname="{p}"\nversion="1.0.0"\ndependencies={json.dumps(d)}\n'
                for p, d in rows.items()), encoding="utf-8")
            return path
        first, swapped = save("a", "x", "y", False), save("b", "y", "x", False)
        options = ("--order", "--order-exit-code")
        report = self.cli(*options, files=(first, swapped), status=1)["order"]
        self.assertEqual(report["changes"]["total"], 0)
        self.assertEqual([report[k] for k in ("lost", "retained", "gained")], ["2", "0", "2"])
        self.assertTrue(report["chains_changed"])
        short = save("c", "x", "y", True)
        same = self.cli(*options, files=(first, short))
        self.assertTrue(same["changed"])
        self.assertFalse(same["order"]["changed"])
        self.cli("--order", "--exit-code", files=(first, short), status=1)

    def test_named_root_versions_and_source_aliases_are_preserved(self):
        scoped = self.cli("--order", "--root", "album", "--trace", "album")["order"]
        root = scoped["traced"]["rows"][0]
        self.assertEqual(root["before"]["package"]["version"], "1.0.0")
        self.assertEqual(root["after"]["package"]["version"], "1.1.0")
        self.assertEqual(root["retained"], "1")
        files = (EXAMPLES / "before.lock", EXAMPLES / "after.lock")
        args = ("--root", "app", "--order", "--trace", "stamp", "--alias-sources")
        result = self.cli(*args, files=files)
        self.assertNotIn(".invalid", json.dumps(result))
        self.assertEqual(result["order"]["traced"]["total"], 2)
        md = self.cli(*args, "--markdown", files=files, text=True)
        self.assertIn("## Dependency order", md)
        self.assertIn("### Global longest chains containing traced packages", md)
        self.assertNotIn(".invalid", md)
        self.assertIn("git+source-", md)

    def test_status_and_summary_diagnostics(self):
        self.cli("--order", "--order-exit-code", files=(ALBUM[0], ALBUM[0]))
        self.assertIn("--order-exit-code requires --order",
                      self.cli("--order-exit-code", "--alias-sources", status=2))
        for flags in (("--cycles",), ("--summary",), ("--order-exit-code", "--exit-code"),
                      ("--cycle-exit-code",), ("--limit", "0")):
            self.cli("--order", *flags, status=2)
        text = self.cli("--order", "--root", "album", "--limit", "1", text=True)
        self.assertIn("lost 1 | retained 1 | gained 1", text)
        self.assertIn("2 more rows", text)

    def test_two_to_the_1100_chains_and_a_single_replaced_group(self):
        n = 1100
        old, new = Lockfile.from_bytes(layered_graph(n)), Lockfile.from_bytes(changed_graph(n))
        data = diff(old, new, old.select("app"), new.select("app"), order=True, limit=1)["order"]
        self.assertEqual(data["states"]["unchanged"], 2*n + 1)
        self.assertEqual(data["changes"]["total"], 2)
        self.assertEqual(data["changes"]["omitted"], 1)
        self.assertEqual([data[k] for k in ("lost", "retained", "gained")], [str(2**(n-1))]*3)
        self.assertLess(len(json.dumps(data)), 7000)
