"""Context, aliases and CLI errors when revisiting an archived comparison."""

from contextlib import redirect_stdout, redirect_stderr
import csv
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from lockpaths.bundle import bundle
from lockpaths.cli import main
from lockpaths.comparison import Comparison
from lockpaths.model import InputError, Lockfile
from lockpaths.replay import read_bundle
from tests.test_replay import as_bytes, repack

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


class ComparisonReplayTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name).resolve()

    def save(self, graph, old=None, new=None, **kwargs):
        if isinstance(graph, str):
            graph = Lockfile.load(EXAMPLES / (graph + ".lock"))
        before = graph.select(old) if old else None
        after = graph.select(new) if new else None
        self.zip = self.folder / "pair.zip"
        bundle(Comparison(graph, graph, before, after), self.zip, **kwargs)

    def run_cli(self, command, *more, code=0, raw=False):
        argv = [command, str(self.zip), "--from-bundle", *map(str, more)]
        if not raw:
            argv.append("--json")
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            status = main(argv)
        self.assertEqual(status, code, (argv, err.getvalue(), out.getvalue()[:1000]))
        if code == 2:
            self.assertFalse(out.getvalue())
            return err.getvalue()
        self.assertFalse(err.getvalue())
        return out.getvalue() if raw else json.loads(out.getvalue())

    def test_crossed_scope_and_twins_without_preselected_trace(self):
        self.save("workspace", "editor", "plugin")
        data = self.run_cli("diff", "--trace", "bridge", "--impact", "--exit-code", code=1)
        self.assertTrue(data["from_bundle"])
        self.assertEqual(data["partial_trace_context"], ["bridge"])
        left = data["traces"][0]["before"]
        self.assertIsNone(left["outside_scope"][0]["source"])
        self.assertTrue(left["packages"][0]["source"].startswith("registry+"))
        self.assertIn("entered_scope", json.dumps(data["impact"]["after"]))
        self.assertIn("limited to the saved graphs",
                      self.run_cli("diff", "--trace", "bridge", "--markdown", raw=True))
        with ZipFile(self.zip) as archive:
            for name in ("packages", "edges"):
                self.assertEqual(self.run_cli("export", "--table", name, raw=True),
                                 archive.read(name + ".csv").decode())

    def test_hidden_context_never_creates_a_node(self):
        self.save("cycles", "app", "a", trace=["lab", "app"])
        data = self.run_cli("diff", "--trace", "lab", "--trace", "app", "--impact")
        self.assertEqual(data["partial_trace_context"], [])
        self.assertIn("left_scope", json.dumps(data["impact"]["before"]))
        for side in ("before", "after"):
            trace = data["traces"][0][side]
            self.assertEqual(trace["state"], "outside_scope")
            self.assertEqual(trace["outside_scope"][0]["name"], "lab")
            self.assertFalse(trace["packages"])
        self.assertIn("unknown", self.run_cli("diff", "--root", "lab", code=2))
        narrow = self.run_cli("diff", "--root", "a", "--trace", "app", "--exit-code")
        self.assertFalse(narrow["changed"])
        self.assertEqual(narrow["traces"][0]["before"]["state"], "outside_scope")
        self.assertEqual(narrow["selected_roots"]["before"]["name"], "app")

    def test_aliasing_includes_packages_known_only_from_a_trace(self):
        graph = Lockfile({"package": [
            {"name": "app", "version": "0.1.0"},
            {"name": "lab", "version": "1.0.0", "source": "git+https://lab.invalid/#123"},
        ]})
        self.save(graph, "app", "app", trace=["lab"])
        report = self.run_cli("diff", "--alias-sources", "--trace", "lab")
        self.assertFalse(report["archive_sources_aliased"])
        self.assertTrue(report["sources_aliased"])
        self.assertNotIn("lab.invalid", json.dumps(report))
        self.assertEqual(report["traces"][0]["after"]["outside_scope"][0]["source"],
                         "git+source-1")

    def test_gaps_and_twelve_source_aliases_keep_their_original_order(self):
        sources = [f"registry+https://synthetic.invalid/{i:02d}" for i in range(13)]
        entries = [{"name": "app", "version": "1.0.0", "dependencies": [
            f"codec 1.0.0 ({source})" for source in sources[1:]]},
            {"name": "a", "version": "1.0.0", "source": sources[0]}]
        entries.extend({"name": "codec", "version": "1.0.0", "source": s} for s in sources[1:])
        self.save(Lockfile({"package": entries}), "app", "app", alias=True, trace=["codec"])
        report = self.run_cli("diff", "--alias-sources", "--trace", "codec")
        labels = [p["source"] for p in report["traces"][0]["before"]["packages"]]
        self.assertEqual(labels, [f"registry+source-{i}" for i in range(2, 14)])
        with ZipFile(self.zip) as archive:
            for table in ("packages", "edges"):
                output = self.run_cli("export", "--table", table, "--alias-sources", raw=True)
                self.assertEqual(output, archive.read(table + ".csv").decode())
                if table == "packages":
                    self.assertEqual(next(csv.DictReader(StringIO(output)))["package_id"], "2")
        self.assertFalse(self.run_cli("export", "--exit-code", "--changes-only")["rows"])

    def test_traces_must_include_known_outside_ids_and_obey_alias_format(self):
        self.save("workspace", "editor", "plugin", trace=["bridge", "hidden"], alias=True)
        with ZipFile(self.zip) as archive:
            files = {name: archive.read(name) for name in archive.namelist()}
        for case in ("omission", "plain source"):
            data = json.loads(files["diff.json"])
            if case == "omission":
                data["traces"][0]["before"]["outside_scope"].clear()
            else:
                side = data["traces"][1]["before"]
                side["state"] = "outside_scope"
                side["outside_scope"].append({"name": "hidden", "version": "1.0.0",
                                               "source": "registry+https://x.invalid"})
            with self.subTest(case=case), self.assertRaises(InputError):
                read_bundle(repack({**files, "diff.json": as_bytes(data)}))

    def test_whole_file_default_and_exclusive_inputs(self):
        self.save("before")
        whole = self.run_cli("diff", "--exit-code")
        self.assertIsNone(whole["before"]["root"])
        self.assertFalse(whole["changed"])
        self.assertIn("requires --root", self.run_cli("diff", "--routes", code=2))
        narrowed = self.run_cli("diff", "--routes", "--root", "app")
        self.assertEqual(narrowed["before"]["root"]["name"], "app")
        for command, flags in (("diff", [self.zip]), ("export", ["--compare", self.zip]),
                               ("export", ["--snapshot", "after"]), ("graph-diff", [self.zip]),
                               ("workspace-diff", [self.zip, "--root", "a", "--root", "b"])):
            with self.subTest(command=command, flags=flags):
                self.assertIn("--from-bundle", self.run_cli(command, *flags, code=2))
        with redirect_stderr(StringIO()) as err:
            self.assertEqual(main(["diff", str(self.zip)]), 2)
            self.assertIn("--from-bundle", err.getvalue())
