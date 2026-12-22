"""Black-box checks against exhaustive paths on small, synthetic lock graphs."""

import json
import random
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = "registry+https://example.invalid/index"


def identity(label):
    """Fixture labels double as Cargo's short or version-qualified references."""
    name, _, version = label.partition(" ")
    return name, version or "1.0.0", None if name == "app" else REGISTRY


def package_id(package):
    return package["name"], package["version"], package["source"]


def lock_text(graph):
    lines = ["version = 4"]
    # Put app last and include forward references in both directions.
    for label in reversed(graph):
        name, version, source = identity(label)
        lines.extend(["", "[[package]]", f'name = "{name}"', f'version = "{version}"'])
        if source:
            lines.append(f'source = "{source}"')
        if graph[label]:
            lines.append(f"dependencies = {json.dumps(graph[label])}")
    return "\n".join(lines) + "\n"


def random_graph(seed):
    rng = random.Random(seed)
    nodes = ["app", *(f"crate-{i}" for i in range(7))]
    density = (0.15, 0.25, 0.40)[seed % 3]
    graph = {
        node: [other for other in nodes if node != other and rng.random() < density]
        for node in nodes
    }
    if not graph["app"]:
        graph["app"].append("crate-0")
    return graph


def exhaustive_shortest(graph):
    """Walk every simple path first. No production code or BFS is shared."""
    paths = {node: [] for node in graph}

    def visit(path):
        paths[path[-1]].append(path)
        for child in graph[path[-1]]:
            if child not in path:
                visit(path + (child,))

    visit(("app",))
    result = {}
    for node, options in paths.items():
        if node != "app" and options:
            size = min(map(len, options))
            result[node] = [path for path in options if len(path) == size]
    return result


class GraphOracleTests(unittest.TestCase):
    def cli(self, *args):
        result = subprocess.run(
            [sys.executable, "-m", "lockpaths", *args, "--root", "app", "--json"],
            cwd=ROOT, capture_output=True, text=True, timeout=10,
        )
        self.assertEqual(result.returncode, 0, (args, result.stderr))
        return json.loads(result.stdout)

    def check_graph(self, graph, target=None):
        expected = exhaustive_shortest(graph)
        if target is None:
            # Exercise the deepest reachable node, preferring ties with more paths.
            target = max(expected, key=lambda n: (len(expected[n][0]), len(expected[n])))
        with tempfile.TemporaryDirectory() as scratch:
            lock = Path(scratch) / "Cargo.lock"
            lock.write_text(lock_text(graph), encoding="utf-8")
            deps = self.cli("deps", lock)
            for group, direct in (("direct", True), ("transitive", False)):
                wanted = [
                    identity(n) for n, paths in expected.items()
                    if (len(paths[0]) == 2) == direct
                ]
                self.assertCountEqual(map(package_id, deps[group]), wanted)

            wanted_paths = {tuple(map(identity, p)) for p in expected[target]}
            # At the exact count, reaching the limit does not imply truncation.
            for limit in sorted({1, len(wanted_paths)}):
                why = self.cli("why", lock, target, "--limit", str(limit))
                actual = [tuple(map(package_id, p)) for p in why["paths"]]
                self.assertEqual(len(actual), limit)
                self.assertEqual(len(set(actual)), limit)
                self.assertLessEqual(set(actual), wanted_paths)
                self.assertIs(why["truncated"], limit < len(wanted_paths))

    def test_seeded_graphs(self):
        for seed in (0, 1, 2, 3, 4, 5, 7):
            with self.subTest(seed=seed):
                self.check_graph(random_graph(seed))

    def test_diamond_with_parallel_versions_cycle_and_disconnected_parent(self):
        self.check_graph({
            "app": ["bridge 2.0.0", "bridge 1.0.0", "detour"],
            "bridge 1.0.0": ["sink"],
            "bridge 2.0.0": ["sink", "bridge 1.0.0"],
            "detour": ["bridge 2.0.0"],
            "sink": ["app"],
            "unused": ["sink"],
        }, target="sink")
