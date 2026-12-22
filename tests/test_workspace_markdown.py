"""Exercise the public application review and its literal table values."""

import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

from lockpaths.markdown import literal
from tests.test_markdown import parse_gfm

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "docs/workspace-review.md"
SUITE = ("examples/suite.lock", "examples/suite-next.lock")
FLAGS = ("--pair", "desktop", "client", "--root", "server", "--removed-root", "worker",
         "--added-root", "importer", "--trace", "store", "--alias-sources")


class WorkspaceMarkdownTests(unittest.TestCase):
    def cli(self, *flags, pair=SUITE, stream="", status=0):
        proc = subprocess.run(
            [sys.executable, "-B", "-S", "-m", "lockpaths", "workspace-diff", *pair,
             "--markdown", *flags], cwd=ROOT, input=stream,
            capture_output=True, encoding="utf-8", timeout=15,
        )
        self.assertEqual(proc.returncode, status, (proc.stdout, proc.stderr))
        if status == 2:
            self.assertFalse(proc.stdout)
            self.assertNotIn("Traceback", proc.stderr)
            return proc.stderr
        self.assertFalse(proc.stderr)
        return proc.stdout

    def test_bundled_review_preserves_mapping_and_annotations(self):
        doc = self.cli(*FLAGS, "--exit-code", status=1)
        self.assertEqual(doc, EXAMPLE.read_text(encoding="utf-8"))
        self.assertIn("| 0 | `desktop@1.0.0::local` | `client@2.0.0::local` |", doc)
        self.assertIn("| 2 | Retired selection |", doc)
        self.assertIn("| 3 | New selection |", doc)
        self.assertIn("| 3 | After | – | No matching route |", doc)
        self.assertIn("| 3 | Before | – | Not selected |", doc)
        self.assertNotIn(".invalid", doc)

    def test_both_budgets_and_summary_preserve_traces(self):
        limited = self.cli(*FLAGS, "--limit", "1")
        self.assertIn("**Rows omitted** 5", limited)
        self.assertIn("**Rows omitted** 14", limited)
        self.assertNotIn("**Rows omitted**", self.cli(*FLAGS, "--limit", "all"))
        summary = self.cli(*FLAGS, "--summary")
        self.assertNotIn("## Dependency changes", summary)
        self.assertNotIn("## Link changes", summary)
        self.assertIn("## Trace `store`", summary)
        self.assertEqual(limited.split("## Trace ")[1], summary.split("## Trace ")[1])
        self.assertIn("--json", self.cli(*FLAGS, "--json", status=2))

    def test_unchanged_and_absent_name(self):
        args = ("--root", "desktop", "--root", "server", "--trace", "missing", "--exit-code")
        data = self.cli(*args, pair=(SUITE[0], SUITE[0]))
        self.assertIn("**Applications changed** 0 of 2", data)
        self.assertNotIn("### Application changes", data)
        self.assertEqual(data.count("No matching route"), 4)

    def test_literal_sources_across_workspace_tables(self):
        value = "registry+https://origin.invalid/a|``b\\\\|[entry](doc)<field>"
        raw = (ROOT / SUITE[0]).read_text(encoding="utf-8")
        modified = raw.replace('"registry+https://packages.invalid/index"', json.dumps(value))
        report = self.cli("--root", "desktop", "--root", "server", "--trace", "codec",
                          pair=(SUITE[0], "-"), stream=modified)
        self.assertIn(literal("codec@1.0.0::" + value), report)
        self.assertNotIn("a|``b", report)
        self.assertIn("&#124;", report)

    @unittest.skipUnless(shutil.which("pandoc"), "optional local GFM reader")
    def test_reparse_five_markdown_tables(self):
        parsed = parse_gfm(EXAMPLE.read_text(encoding="utf-8"))
        self.assertEqual(sum(b["t"] == "Table" for b in parsed), 5)
        self.assertFalse(any(b["t"] in ("Link", "Image", "RawInline", "RawBlock") for b in parsed))
