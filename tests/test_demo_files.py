"""Visual examples must be self-contained and agree with the displayed topology."""

from pathlib import Path
from xml.etree import ElementTree as ET
import unittest

from lockpaths.cycle_diagram import cycle_diagram
from lockpaths.delta import graph_diff
from lockpaths.diagram import diagram
from lockpaths.model import Lockfile
from lockpaths.order_diagram import order_diagram

ROOT = Path(__file__).resolve().parents[1]


class DemoTests(unittest.TestCase):
    def test_diagrams_are_static_and_match_graph_ids(self):
        graph = Lockfile.load(ROOT / "examples" / "layers.lock")
        self.check_svg("layers", order_diagram(graph, graph.select("album")))
        graph = Lockfile.load(ROOT / "examples" / "return.lock")
        self.check_svg("returns", cycle_diagram(graph, graph.select("editor")))
        for name in ("detours", "removal"):
            graph = Lockfile.load(ROOT / "examples" / f"{name}.lock")
            data = diagram(graph, graph.select("app"), **(
                {"target": graph.select("sink")} if name == "detours" else
                {"avoid": [graph.select("plugin")],
                 "avoid_edges": [(graph.select("app"), graph.select("shared"))]}
            ))
            self.check_svg(name, data)
        old, new = [Lockfile.load(ROOT / "examples" / f"{name}.lock") for name in ("before", "after")]
        data = graph_diff(old, new, old.select("app"), new.select("app"), context=1)
        self.check_svg("changes", data)

    def check_svg(self, name, data):
        xml = (ROOT / "docs" / f"{name}.svg").read_bytes()
        self.assertNotIn(b"<!DOCTYPE", xml)
        svg = ET.fromstring(xml)
        for element in svg.iter():
            self.assertNotIn(element.tag.split("}")[-1], ("image", "script", "foreignObject"))
            self.assertFalse(any(k.endswith("href") for k in element.attrib))
        node_ids = {node.find("{*}title").text for node in svg.findall(".//*[@class='node']")}
        edge_ids = {edge.find("{*}title").text for edge in svg.findall(".//*[@class='edge']")}
        self.assertEqual(node_ids, {n["id"] for n in data["nodes"]})
        self.assertEqual(edge_ids, {f"{e['from']}->{e['to']}" for e in data["edges"]})
