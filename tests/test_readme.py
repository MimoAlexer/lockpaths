"""Run the user guide's command arguments without a shell."""

import argparse
from contextlib import ExitStack, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import re
import shlex
import tempfile
import unittest
from unittest.mock import patch

from lockpaths import __version__
from lockpaths.cli import main, parser

ROOT = Path(__file__).resolve().parents[1]


class GuideTests(unittest.TestCase):
    def test_every_cli_example_and_expected_transcript(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        readme += "\n" + (ROOT / "docs/examples.md").read_text(encoding="utf-8")
        commands = re.findall(r"^python3 -m lockpaths (.+)$", readme, re.M)
        self.assertGreaterEqual(len(commands), 35)
        results = []
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        archives = {}
        for line in commands:
            with self.subTest(command=line):
                argv = shlex.split(line)
                argv = [str(ROOT / a) if a.startswith("examples/") else a for a in argv]
                buffer = StringIO()
                with ExitStack() as stack:
                    stack.enter_context(redirect_stdout(buffer))
                    if argv[0] == "bundle" or "--database" in argv:
                        i = argv.index("--database" if "--database" in argv else "--output") + 1
                        name = argv[i]
                        archives[name] = argv[i] = str(Path(temp.name) / Path(name).name)
                    if len(argv) > 1 and argv[1] in archives:
                        argv[1] = archives[argv[1]]
                    for position, token in enumerate(argv[:-1]):
                        if token == "--against":
                            argv[position + 1] = archives[argv[position + 1]]
                    if "<" in argv:
                        self.assertEqual(argv[-2], "<")
                        saved = argv[-1] in archives
                        path = Path(archives.get(argv[-1], argv[-1]))
                        self.assertEqual(path.parent, Path(temp.name) if saved else ROOT / "examples")
                        stream = stack.enter_context(path.open(encoding="utf-8"))
                        stack.enter_context(patch("sys.stdin", stream))
                        argv = argv[:-2]
                    if argv == ["--version"]:
                        with self.assertRaises(SystemExit) as exit:
                            main(argv)
                        self.assertEqual(exit.exception.code, 0)
                    else:
                        self.assertEqual(main(argv), 0)
                    if argv[0] == "bundle" or "--database" in argv:
                        self.assertTrue(Path(argv[i]).is_file())
                output = buffer.getvalue()
                self.assertTrue(output.strip())
                if "--json" in argv:
                    self.assertEqual(json.loads(output)["command"], argv[0])
                results.append(output)
        for transcript in re.findall(r"```text\n(.*?)```", readme, re.S):
            self.assertIn(transcript, results)
        versions = set(re.findall(r"lockpaths-([0-9.]+)(?:-py3-none-any)?\.(?:pyz|zip|whl)", readme))
        self.assertEqual(versions, {__version__})
        self.assertIn(f"dist/lockpaths-{__version__}-py3-none-any.whl", readme)
        for ext in ("zip", "pyz"):
            self.assertIn(f"dist/lockpaths-{__version__}.{ext}", readme)

    def test_every_command_is_listed_and_snapshot_support_is_current(self):
        commands = next(action.choices for action in parser()._actions
                        if isinstance(action, argparse._SubParsersAction))
        for page in (ROOT / "README.md", ROOT / "docs/reports.md"):
            doc = page.read_text(encoding="utf-8")
            table = doc.split("| Command |")[1].split("\n\n")[0]
            documented = re.findall(r"^\| \[?`([\w-]+)", table, re.M)
            self.assertCountEqual(documented, commands.keys())
        section = doc.split("Supported commands are ")[1].split(". ", 1)[0]
        saved = [name for name, cmd in commands.items() if "--snapshot" in cmd._option_string_actions]
        self.assertCountEqual(re.findall(r"`([\w-]+)`", section), saved)
        self.assertEqual(saved, [name for name, cmd in commands.items()
                                 if name != "history" and "--build" in cmd._option_string_actions])
        pair = [name for name, cmd in commands.items() if "--from-bundle" in cmd._option_string_actions]
        self.assertEqual(pair, [name for name, cmd in commands.items()
                                if name != "history" and "--from-history" in cmd._option_string_actions])

    def test_local_links_and_section_names(self):
        for page in [ROOT / "README.md", *(ROOT / "docs").glob("*.md")]:
            doc = page.read_text(encoding="utf-8")
            for link in re.findall(r"\]\(([^)]+)\)", doc):
                with self.subTest(page=page.name, link=link):
                    file, _, section = link.partition("#")
                    target = (page.parent / file).resolve() if file else page
                    self.assertTrue(target.is_relative_to(ROOT) and target.is_file())
                    if section:
                        content = target.read_text(encoding="utf-8")
                        headings = re.findall(r"^#+ (.*)$", content, re.M)
                        anchors = {re.sub(r"[^\w -]", "", h.lower()).replace(" ", "-")
                                   for h in headings}
                        self.assertIn(section, anchors)
