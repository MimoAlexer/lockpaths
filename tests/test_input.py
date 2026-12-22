"""The CLI takes one unmodified UTF-8 stream in any lockfile position."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from lockpaths.model import InputError, Lockfile

ROOT = Path(__file__).resolve().parents[1]
BEFORE = "examples/before.lock"
TRIAL = "examples/trial.lock"
AFTER = "examples/after.lock"
WORKSPACE = "examples/workspace.lock"
LONE_CR = b'# comment\r[[package]]\nname="crane"\nversion="1.0.0"\n'


class InputTests(unittest.TestCase):
    def cli(self, *args, data=b"", expected=0):
        result = subprocess.run(
            [sys.executable, "-B", "-S", "-m", "lockpaths", *args],
            cwd=ROOT, input=data, capture_output=True, timeout=10,
        )
        self.assertEqual(result.returncode, expected, (args, result.stderr))
        if expected == 2:
            self.assertFalse(result.stdout)
            self.assertNotIn(b"Traceback", result.stderr)
            return result.stderr.decode("utf-8")
        self.assertFalse(result.stderr)
        self.assertTrue(result.stdout)
        return result.stdout

    def test_pipe_matches_file_in_text_json_and_dot(self):
        raw = (ROOT / BEFORE).read_bytes()
        for command, options in [
            ("deps", ["--root", "app"]),
            ("why", ["codec@1.0.0", "--json"]),
            ("graph", ["--root", "app", "--alias-sources"]),
        ]:
            with self.subTest(command=command):
                self.assertEqual(self.cli(command, "-", *options, data=raw),
                                 self.cli(command, BEFORE, *options))

    def test_both_diff_positions_and_middle_history(self):
        flags = ["--exit-code", "--root", "app", "--json"]
        expected = self.cli("diff", BEFORE, AFTER, *flags, expected=1)
        for old, new, stream in [("-", AFTER, BEFORE), (BEFORE, "-", AFTER)]:
            self.assertEqual(self.cli("diff", old, new, *flags, expected=1,
                                      data=(ROOT / stream).read_bytes()), expected)
        report = json.loads(self.cli("history", BEFORE, "-", AFTER, *flags,
                                     data=(ROOT / TRIAL).read_bytes(), expected=1))
        self.assertEqual([s["file"] for s in report["snapshots"]], ["before.lock", "<stdin>", "after.lock"])
        self.assertEqual([p["name"] for p in report["transient"]], ["codec", "probe"])

    def test_reject_multiple_streams_empty_input_and_invalid_utf8(self):
        for args in [("diff", "-", "-"), ("history", "-", BEFORE, "-")]:
            self.assertIn("only once", self.cli(*args, expected=2))
        self.assertIn("at least two", self.cli("history", "-", expected=2))
        for data in (b"", b"\xff", b"[oops", LONE_CR):
            self.assertIn("<stdin>", self.cli("roots", "-", data=data, expected=2))
        message = self.cli("history", BEFORE, "-", AFTER, data=LONE_CR, expected=2)
        self.assertIn("snapshot 2", message)
        self.assertIn("<stdin>", message)

    def test_preserve_newlines_and_accept_utf8_bom(self):
        raw = (ROOT / BEFORE).read_bytes().replace(b"\r\n", b"\n")
        crlf = b"\xef\xbb\xbf" + raw.replace(b"\n", b"\r\n")
        self.assertEqual(self.cli("roots", "-", data=crlf), self.cli("roots", BEFORE))
        with tempfile.TemporaryDirectory(prefix="input ") as folder:
            path = Path(folder) / "Cargo.lock"
            path.write_bytes(crlf)
            self.assertEqual(Lockfile.load(path).root(None).name, "app")
            path.write_bytes(LONE_CR)
            with self.assertRaises(InputError):
                Lockfile.load(path)

    def test_selector_overrides_and_snapshot_context(self):
        for args in [
            ("deps", BEFORE, "--root", "missing", "--root=app"),
            ("diff", BEFORE, AFTER, "--root", "app", "--after-root", "a", "--after-root", "b"),
            ("graph", BEFORE, "--target", "bits", "--target", "preview"),
            ("tree", BEFORE, "--invert", "stamp", "--invert", "bits"),
        ]:
            self.assertIn("only once", self.cli(*args, expected=2))
        data = self.cli("workspace", WORKSPACE, "--root", "editor", "--root", "plugin", "--json")
        self.assertEqual(len(json.loads(data)["roots"]), 2)
        for old, new, side in [(BEFORE, WORKSPACE, "after"), (WORKSPACE, BEFORE, "before")]:
            message = self.cli("diff", old, new, "--root", "app", expected=2)
            self.assertIn(side, message.lower())
            self.assertIn("workspace.lock", message)
        hidden = self.cli("diff", BEFORE, WORKSPACE, "--root", "app", "--alias-sources", expected=2)
        self.assertNotIn("workspace.lock", hidden)

    def test_exact_unicode_identifier_spelling_and_references(self):
        names = ["किताब", "cafe\u0301", "caf\u00e9"]
        text = '[[package]]\nname="app"\nversion="0.1.0"\ndependencies=' + json.dumps(names)
        for name in names:
            text += f'\n[[package]]\nname="{name}"\nversion="1.0.0"\n'
        result = json.loads(self.cli("deps", "-", "--json", data=text.encode("utf-8")))
        self.assertCountEqual([p["name"] for p in result["direct"]], names)
