"""Exercise real process streams, including interpreter shutdown."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
COMMAND = [sys.executable, "-B", "-S", "-m", "lockpaths"]


class OutputTests(unittest.TestCase):
    @unittest.skipUnless(os.name == "posix", "POSIX anonymous pipe")
    def test_closed_pipe_before_short_or_long_report(self):
        for args in (["--version"], ["--help"], ["why", "--help"],
                     ["deps", "examples/before.lock"],
                     ["diff", "examples/before.lock", "examples/after.lock", "--json"]):
            with self.subTest(command=args):
                read, write = os.pipe()
                os.close(read)
                with os.fdopen(write, "wb") as pipe:
                    result = subprocess.run([*COMMAND, *args], cwd=ROOT, stdout=pipe,
                                            stderr=subprocess.PIPE, timeout=20)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stderr, b"")

    def test_narrow_stdout_escapes_unavailable_characters(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "Cargo.lock"
            path.write_text('[[package]]\nname="café"\nversion="1.0.0"\n', encoding="utf-8")
            env = dict(os.environ, PYTHONIOENCODING="ascii")
            text = subprocess.check_output([*COMMAND, "roots", path], env=env, cwd=ROOT, timeout=20)
            self.assertIn(b"caf\\xe9@1.0.0", text)
            raw = subprocess.check_output([*COMMAND, "roots", path, "--json"],
                                          env=env, cwd=ROOT, timeout=20)
            self.assertEqual(json.loads(raw)["inferred"]["name"], "café")
