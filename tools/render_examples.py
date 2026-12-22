"""Regenerate the synthetic SVG diagrams with a local Graphviz installation."""

import argparse
from pathlib import Path
import shutil
import subprocess
import sys
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = {
    "layers": (["order", "examples/layers.lock", "--root", "album", "--diagram"], 6, 7),
    "returns": (["cycle", "examples/return.lock", "editor", "--diagram"], 6, 10),
    "detours": (["graph", "examples/detours.lock", "--root", "app", "--target", "sink"], 8, 10),
    "removal": (["graph", "examples/removal.lock", "--root", "app", "--avoid", "plugin",
                 "--avoid-edge", "app", "shared"], 10, 16),
    "changes": (["graph-diff", "examples/before.lock", "examples/after.lock", "--root", "app",
                 "--context", "1", "--alias-sources"], 9, 13),
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="new output folder")
    args = parser.parse_args()
    if not shutil.which("dot"):
        parser.error("the optional Graphviz 'dot' command is required to regenerate SVGs")
    args.out.mkdir(parents=True, exist_ok=True)
    for name, (options, nodes, edges) in EXAMPLES.items():
        source = subprocess.check_output(
            [sys.executable, "-B", "-S", "-m", "lockpaths", *options],
            cwd=ROOT, timeout=30,
        )
        rendered = subprocess.check_output(["dot", "-Tsvg"], input=source, timeout=30)
        # Store a self-contained SVG with no reference to an external DTD.
        svg = rendered[rendered.index(b"<svg "):]
        root = ET.fromstring(svg)
        for kind, count in (("node", nodes), ("edge", edges)):
            if len(root.findall(f".//*[@class='{kind}']")) != count:
                parser.error(f"unexpected {kind} count in {name}")
        output = args.out / f"{name}.svg"
        with output.open("xb") as handle:
            handle.write(svg)
        print(f"{output.name}: {nodes} nodes and {edges} edges")


if __name__ == "__main__":
    main()
