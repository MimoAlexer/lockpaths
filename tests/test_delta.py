"""Compare CLI reports, rendered identity labels, filter stability and status codes."""

import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import unittest
from xml.etree import ElementTree as ET

from lockpaths.delta import diff_dot, graph_diff
from lockpaths.model import Lockfile

ROOT = Path(__file__).resolve().parents[1]
BEFORE, AFTER = "examples/before.lock", "examples/after.lock"


class GraphDiffTests(unittest.TestCase):
    def cli(self, *args, command="graph-diff", code=0, dot=False, stdin=b""):
        proc = subprocess.run(
            [sys.executable, "-B", "-S", "-m", "lockpaths", command, *args,
             *([] if dot else ["--json"])], cwd=ROOT, input=stdin, capture_output=True, timeout=15,
        )
        self.assertEqual(proc.returncode, code, (proc.stdout, proc.stderr))
        if code == 2:
            self.assertFalse(proc.stdout)
            self.assertNotIn(b"Traceback", proc.stderr)
            return proc.stderr.decode()
        self.assertFalse(proc.stderr)
        return proc.stdout.decode() if dot else json.loads(proc.stdout)

    def test_parity_with_diff_and_stable_filtered_ids(self):
        args = [BEFORE, AFTER, "--root", "app", "--alias-sources"]
        expected = self.cli(*args, "--summary", command="diff")
        narrow = self.cli(*args, "--exit-code", code=1)
        wide = self.cli(*args, "--context", "1")
        self.assertEqual(narrow["command"], "graph-diff")
        for key in ("changed", "counts", "before", "after"):
            self.assertEqual(narrow[key], expected[key])
            self.assertEqual(narrow[key], wide[key])
        self.assertEqual((narrow["omitted_packages"], narrow["omitted_edges"]), (1, 2))
        self.assertEqual((len(wide["nodes"]), len(wide["edges"])), (9, 13))
        self.assertEqual(narrow["nodes"], [n for n in wide["nodes"] if not n["context_only"]])
        self.assertEqual([n["name"] for n in wide["nodes"] if n["context_only"]], ["preview"])
        role, = [n for n in wide["nodes"] if n["role_changed"]]
        self.assertEqual((role["name"], role["role_before"], role["role_after"]),
                         ("bits", "transitive", "direct"))
        self.assertNotIn(".invalid", json.dumps(wide))
        stamps = [n for n in wide["nodes"] if n["name"] == "stamp"]
        self.assertEqual({n["source"] for n in stamps}, {"git+source-1", "git+source-2"})
        self.assertEqual({n["state"] for n in stamps}, {"removed", "added"})

    def test_no_change_and_input_handling(self):
        same = self.cli(BEFORE, BEFORE, "--exit-code")
        self.assertEqual(same["nodes"] + same["edges"], [])
        self.assertFalse(same["changed"])
        self.assertIn("No changes", self.cli(BEFORE, BEFORE, dot=True))
        all_nodes = self.cli(BEFORE, "-", "--context", "all", stdin=(ROOT / BEFORE).read_bytes())
        self.assertIsNone(all_nodes["context"])
        self.assertEqual((len(all_nodes["nodes"]), len(all_nodes["edges"])), (8, 9))
        self.assertTrue(all(n["context_only"] for n in all_nodes["nodes"]))
        self.assertIn("--context", self.cli(BEFORE, AFTER, "--context", "-1", code=2))
        self.assertIn("--root", self.cli(BEFORE, AFTER, "--after-root", "app", code=2))
        self.assertIn("only once", self.cli("-", "-", code=2))

    def test_reversed_snapshots_and_root_selection(self):
        file = "examples/workspace.lock"
        old = self.cli(file, file, "--root", "editor", "--after-root", "plugin", "--context", "all")
        new = self.cli(file, file, "--root", "plugin", "--after-root", "editor", "--context", "all")
        flip = {"added": "removed", "removed": "added", "unchanged": "unchanged"}
        for a, b in zip(old["nodes"], new["nodes"], strict=True):
            self.assertEqual((a["id"], a["role_before"], a["role_after"], a["state"]),
                             (b["id"], b["role_after"], b["role_before"], flip[b["state"]]))
        for a, b in zip(old["edges"], new["edges"], strict=True):
            self.assertEqual((a["from"], a["to"], a["state"]),
                             (b["from"], b["to"], flip[b["state"]]))

    def test_checksum_only_and_unusual_dot_labels(self):
        name = 'git+https://demo.invalid/dev?query="quoted"\\n#v'
        def graph(mark):
            return Lockfile({"package": [
                {"name": "demo", "version": "0.2.0", "source": name, "checksum": mark}
            ]})
        data = graph_diff(graph("old"), graph("new"))
        output = diff_dot(data)
        self.assertIn("checksum changed", output)
        self.assertIn(r'\"quoted\"\\n', output)
        self.assertEqual(len(data["edges"]), 0)
        self.assertEqual(data["counts"]["checksum_changes"], 1)
        self.assertEqual(data["nodes"][0]["state"], "unchanged")
        self.assertTrue(data["nodes"][0]["checksum_changed"])

    def test_dot_annotations_and_optional_render(self):
        data = self.cli(BEFORE, AFTER, "--root", "app", "--context", "1", "--alias-sources", dot=True)
        self.assertIn("transitive to direct", data)
        self.assertIn("git+source-2", data)
        self.assertNotIn(".invalid", data)
        self.assertEqual(len(re.findall(r"^  n\d+ -> n\d+ ", data, re.M)), 13)
        self.assertEqual(data.count('label="removed"'), 4)
        self.assertEqual(data.count('label="added"'), 4)
        if shutil.which("dot"):
            rendered = subprocess.check_output(["dot", "-Tsvg"], input=data.encode(), timeout=15)
            root = ET.fromstring(rendered)
            self.assertEqual(len(root.findall(".//*[@class='node']")), 9)
            self.assertEqual(len(root.findall(".//*[@class='edge']")), 13)
