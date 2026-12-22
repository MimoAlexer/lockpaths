"""End-to-end DOT export and structured graph data."""

import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import unittest
from xml.etree import ElementTree as ET

from lockpaths.diagram import diagram, dot
from lockpaths.model import Lockfile

ROOT = Path(__file__).resolve().parents[1]
DETOURS = "examples/detours.lock"
CUTS = ("--root", "app", "--avoid", "plugin", "--avoid-edge", "app", "shared")


def render_xml(source):
    rendered = subprocess.check_output(
        ["dot", "-Tsvg"], input=source.encode("utf-8"), timeout=15,
    )
    return ET.fromstring(rendered)


class DiagramTests(unittest.TestCase):
    def cli(self, file, *args, code=0):
        p = subprocess.run(
            [sys.executable, "-B", "-S", "-m", "lockpaths", "graph", file, *args], cwd=ROOT,
            capture_output=True, encoding="utf-8", timeout=20,
        )
        self.assertEqual(p.returncode, code, (p.stdout, p.stderr))
        if code:
            self.assertFalse(p.stdout)
            self.assertNotIn("Traceback", p.stderr)
            return p.stderr
        self.assertFalse(p.stderr)
        return p.stdout

    def test_whole_file_and_source_variants(self):
        data = json.loads(self.cli("examples/workspace.lock", "--json"))
        self.assertIsNone(data["root"])
        self.assertEqual((len(data["nodes"]), len(data["edges"])), (4, 3))
        twins = [n for n in data["nodes"] if n["name"] == "bridge"]
        self.assertEqual(len({n["id"] for n in twins}), 2)
        self.assertTrue(all(n["source_variant"] and not n["multiple_versions"] for n in twins))
        text = self.cli("examples/workspace.lock")
        self.assertIn("registry+https://packages.invalid/index", text)
        self.assertIn("local", text)

    def test_filter_and_mandatory_edges(self):
        data = json.loads(self.cli(DETOURS, "--root", "app", "--target", "sink", "--json"))
        self.assertEqual(data["distance"], 4)
        self.assertEqual({n["name"] for n in data["nodes"] if n["mandatory"]}, {"gateway", "wire"})
        self.assertEqual(sum(e["shortest"] for e in data["edges"]), 4)
        self.assertEqual(sum(e["mandatory"] for e in data["edges"]), 1)
        data = json.loads(self.cli("examples/before.lock", "--target", "codec@1.0.0", "--json"))
        self.assertEqual({n["name"] for n in data["nodes"]}, {"app", "capture", "export", "codec"})
        self.assertIsNone(data["distance"])
        self.assertFalse(any(e["shortest"] for e in data["edges"]))

    def test_overlay_uses_original_scope(self):
        data = json.loads(self.cli("examples/removal.lock", *CUTS, "--json"))
        self.assertEqual((len(data["nodes"]), len(data["edges"])), (10, 16))
        self.assertEqual(sum(e["state"] == "cut" for e in data["edges"]), 1)
        self.assertEqual({n["name"] for n in data["nodes"] if n["state"] == "retained"},
                         {"shared", "leaf"})
        self.assertEqual({n["name"] for n in data["nodes"] if n["state"] == "disconnected"},
                         {"util", "x", "y"})
        self.assertEqual(sum(n["state"] == "excluded" for n in data["nodes"]), 1)
        self.assertEqual(self.cli("examples/removal.lock", *CUTS),
                         self.cli("examples/removal.lock", *CUTS[2:]))
        self.assertIn("outside", self.cli("examples/consumers.lock", "--root", "other",
                                          "--target", "wire@1.0.0", code=2))

    def test_dot_determinism_and_labels(self):
        packages = [{"name": "entry", "version": "1.0.0", "dependencies": ["demo"]},
                    {"name": "demo", "version": "1.0.0",
                     "source": 'registry+https://host.invalid/";fake->node;"'}]
        first = dot(diagram(Lockfile({"package": packages})))
        second = dot(diagram(Lockfile({"package": list(reversed(packages))})))
        self.assertEqual(first, second)
        self.assertEqual(len(re.findall(r"^  n\d+ -> n\d+ ", first, re.M)), 1)
        self.assertIn(r'\";fake->node;\"', first)
        if shutil.which("dot"):
            svg = render_xml(first)
            self.assertEqual(len(svg.findall(".//*[@class='node']")), 2)
            self.assertEqual(len(svg.findall(".//*[@class='edge']")), 1)

    @unittest.skipUnless(shutil.which("dot"), "Optional Graphviz rendering")
    def test_graphviz_renders_exact_nodes_and_edges(self):
        for file, args, nodes, edges in [
            ("examples/removal.lock", CUTS, 10, 16),
            (DETOURS, ("--root", "app", "--target", "sink"), 8, 10),
            ("examples/workspace.lock", (), 4, 3),
        ]:
            with self.subTest(file=file):
                svg = render_xml(self.cli(file, *args))
                self.assertEqual(len(svg.findall(".//*[@class='node']")), nodes)
                self.assertEqual(len(svg.findall(".//*[@class='edge']")), edges)
