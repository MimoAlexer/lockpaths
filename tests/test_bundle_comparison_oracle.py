"""Compare archived and live two-build reports through the public CLI."""

from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from lockpaths.cli import main


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


class BundleComparisonOracleTests(unittest.TestCase):
    def cli(self, *args):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            status = main([*map(str, args), "--json"])
        self.assertEqual(status, 0, (args, err.getvalue()))
        self.assertEqual(err.getvalue(), "")
        return json.loads(out.getvalue())

    def bundle(self, *selection, before="before", after="after"):
        folder = TemporaryDirectory(prefix="lockpaths-compare-")
        self.addCleanup(folder.cleanup)
        self.archive = Path(folder.name).resolve() / "build pair.zip"
        self.old = EXAMPLES / f"{before}.lock"
        self.new = EXAMPLES / f"{after}.lock"
        self.saved = selection
        self.cli("bundle", self.old, self.new, "--output", self.archive, *selection)

    def compare(self, command, *options, override=None):
        separator = ["--compare"] if command == "export" else []
        selection = self.saved if override is None else override
        expected = self.cli(command, self.old, *separator, self.new, *selection, *options)
        actual = self.cli(command, self.archive, "--from-bundle", *(override or ()), *options)
        # Archive provenance may be added only at the top level.
        self.assertEqual({key: actual[key] for key in expected}, expected)

    def test_all_diff_views_with_saved_roots(self):
        self.bundle("--root", "app")
        views = ("--review", "--impact", "--by-branch", "--routes", "--dominators", "--bridges", "--coexistence", "--cycles", "--order")
        for flags in [(), ("--summary",), *((view, "--limit", "all") for view in views)]:
            with self.subTest(flags=flags):
                self.compare("diff", *flags, "--trace", "codec", "--trace", "stamp", "--trace", "bits")

    def test_saved_root_pair_and_explicit_override(self):
        self.bundle("--root", "export", "--after-root", "preview")
        self.compare("diff", "--routes", "--trace", "bits")
        self.compare("diff", "--review", override=("--root", "bits"))
        for kind in ("lost", "retained", "gained"):
            self.compare("chain-diff", "--kind", kind, "--explain")
            self.compare("chain-diff", "--kind", kind, override=("--root", "bits"))

    def test_whole_file_workspace_and_graph(self):
        self.bundle(before="suite", after="suite-next")
        self.compare("workspace-diff", "--pair", "desktop", "client", "--root", "server",
                     "--pair", "worker", "importer", "--trace", "codec", "--limit", "2")
        self.compare("graph-diff", "--context", "all")
        self.compare("graph-diff", "--context", "1",
                     override=("--root", "desktop", "--after-root", "client"))

    def test_rooted_graph_and_export_tables(self):
        self.bundle("--root", "app")
        self.compare("graph-diff", "--context", "1")
        for table in ("packages", "edges"):
            with self.subTest(table=table):
                self.compare("export", "--table", table)
                self.compare("export", "--table", table, "--changes-only",
                             override=("--root", "export"))
