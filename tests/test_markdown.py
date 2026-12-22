"""Generate and parse comparison notes entirely offline."""

import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

from lockpaths.markdown import literal

ROOT = Path(__file__).resolve().parents[1]
BEFORE, AFTER = "examples/before.lock", "examples/after.lock"


def walk(value):
    if isinstance(value, list):
        for item in value:
            yield from walk(item)
    elif isinstance(value, dict):
        if "t" in value:
            yield value
        for item in value.values():
            yield from walk(item)


def parse_gfm(doc):
    result = subprocess.check_output(["pandoc", "--from=gfm", "--to=json"],
                                     input=doc.encode("utf-8"), timeout=15)
    return list(walk(json.loads(result)["blocks"]))


class MarkdownTests(unittest.TestCase):
    def cli(self, *args, code=0, files=(BEFORE, AFTER), stdin=""):
        proc = subprocess.run(
            [sys.executable, "-B", "-S", "-m", "lockpaths", "diff", *files,
             "--markdown", *args], cwd=ROOT, input=stdin, capture_output=True,
            encoding="utf-8", timeout=15,
        )
        self.assertEqual(proc.returncode, code, (proc.stdout, proc.stderr))
        if code == 2:
            self.assertFalse(proc.stdout)
            self.assertTrue(proc.stderr)
            self.assertNotIn("Traceback", proc.stderr)
            return proc.stderr
        self.assertFalse(proc.stderr)
        return proc.stdout

    def test_checked_in_example_and_trace(self):
        flags = ["--root", "app", "--alias-sources", "--trace", "codec"]
        data = self.cli(*flags, "--exit-code", code=1)
        self.assertEqual(data, (ROOT / "docs/review.md").read_text(encoding="utf-8"))
        self.assertEqual(data, self.cli(*flags, "--review"))
        self.assertNotIn(".invalid", data)
        self.assertIn("## Direct dependencies (1)", data)
        self.assertIn("## Trace `codec`", data)
        self.assertEqual(data.count("<details>"), data.count("</details>"))
        self.assertIn("git+source-2", data)
        self.assertIn("**Version sets changed** 1", data)

    def test_limits_summary_unrooted_and_errors(self):
        data = self.cli("--root", "app", "--limit", "1")
        self.assertIn("**Rows omitted** 4", data)
        self.assertNotIn("**Rows omitted**", self.cli("--limit", "all"))
        self.assertNotIn("## Direct dependencies", self.cli())
        summary = self.cli("--summary", "--trace", "missing")
        self.assertNotIn("<details>", summary)
        self.assertIn("**After** (absent)", summary)
        self.assertIn("Whole file", summary)
        same = self.cli("--exit-code", files=(BEFORE, BEFORE))
        self.assertIn("**No changes.**", same)
        self.assertIn("--json", self.cli("--json", code=2))
        self.assertIn("--limit", self.cli("--summary", "--limit", "1", code=2))

    def test_literal_special_characters_from_raw_lockfile(self):
        value = 'registry+https://origin.invalid/p``x|[q](z)\\|<svg>'
        text = '[[package]]\nname="new"\nversion="0.1.0"\nsource=' + json.dumps(value)
        report = self.cli(files=(BEFORE, "-"), stdin=text)
        self.assertIn(literal("new@0.1.0::" + value), report)
        self.assertNotIn("|[q]", report)
        self.assertEqual(literal("a|b"), "`a`&#124;`b`")
        self.assertEqual(literal("`a`"), "`` `a` ``")

    @unittest.skipUnless(shutil.which("pandoc"), "optional local GFM parser")
    def test_gfm_roundtrip_and_review_structure(self):
        values = ["`a`", "x\\|``abc|</code>", "![image](https://demo.invalid)",
                  "registry+https://host.invalid/`[x](test)|a", "```", "  odd  ",
                  "https://host.invalid", "a|b||c"]
        doc = "| Value | Field |\n| --- | --- |\n"
        doc += "".join(f"| {literal(v)} | ok |\n" for v in values)
        blocks = parse_gfm(doc)
        self.assertFalse(any(b["t"] in ("Link", "Image", "RawInline", "RawBlock") for b in blocks))
        cells = [b["c"] for b in blocks if b["t"] == "Plain"]
        self.assertEqual(len(cells), 2 * (len(values) + 1))
        for cell, original in zip(cells[2::2], values, strict=True):
            content = "".join(x["c"][1] if x["t"] == "Code" else x["c"] for x in cell)
            self.assertEqual(content, original)
        sample = parse_gfm((ROOT / "docs/review.md").read_text(encoding="utf-8"))
        self.assertEqual(sum(b["t"] == "Table" for b in sample), 7)
        self.assertFalse(any(b["t"] in ("Link", "Image") for b in sample))
