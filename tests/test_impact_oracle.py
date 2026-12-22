"""Check impact through forward enumeration only, including equal-length ties."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = "registry+https://example.invalid/index"
LOCAL = {"app", "worker", "aux", "mux", "feedback", "isolated"}
GRAPH = {
    "app": ["mux", "detour"],
    "worker": ["mux", "codec 1.0.0"],
    "aux": ["worker"],
    "mux": ["adapter 1.0.0", "adapter 2.0.0", "detour"],
    "detour": ["adapter 2.0.0"],
    "adapter 1.0.0": ["codec 1.0.0"],
    "adapter 2.0.0": ["codec 1.0.0", "codec 2.0.0"],
    "codec 1.0.0": ["feedback"],
    "feedback": ["codec 1.0.0"],
    "codec 2.0.0": [],
    "isolated": [],
}


def identity(label):
    name, _, version = label.partition(" ")
    return name, version or "1.0.0", None if label in LOCAL else REGISTRY


def package_id(record):
    return record["name"], record["version"], record["source"]


def fixture():
    lines = ["version = 4"]
    for label, children in GRAPH.items():
        name, version, source = identity(label)
        lines.extend(["", "[[package]]", f'name = "{name}"', f'version = "{version}"'])
        if source:
            lines.append(f'source = "{source}"')
        lines.append(f"dependencies = {json.dumps(children)}")
    return "\n".join(lines) + "\n"


def simple_paths(start):
    pending = [(start,)]
    while pending:
        path = pending.pop()
        yield path
        for child in GRAPH[path[-1]]:
            if child not in path:
                pending.append((*path, child))


def expected_impact(target, root):
    scope = set(GRAPH) if root is None else {p[-1] for p in simple_paths(root)}
    distances, witnesses = {}, {}
    for node in scope - {target}:
        options = [p for p in simple_paths(node) if p[-1] == target]
        if options:
            size = min(map(len, options))
            distances[identity(node)] = size - 1
            if node in LOCAL:
                witnesses[identity(node)] = {
                    tuple(map(identity, p)) for p in options if len(p) == size
                }
    return target in scope, distances, witnesses


class ImpactOracleTests(unittest.TestCase):
    def check_impact(self, target, root=None, limit=None):
        with tempfile.TemporaryDirectory() as scratch:
            lock = Path(scratch) / "Cargo.lock"
            lock.write_text(fixture(), encoding="utf-8")
            args = ["impact", lock, target.replace(" ", "@"), "--json"]
            if root is not None:
                args.extend(["--root", root.replace(" ", "@")])
            if limit is not None:
                args.extend(["--limit", str(limit)])
            run = subprocess.run(
                [sys.executable, "-B", "-S", "-m", "lockpaths", *args], cwd=ROOT,
                capture_output=True, encoding="utf-8", timeout=10,
            )
        self.assertEqual(run.returncode, 0, (args, run.stderr))
        report = json.loads(run.stdout)
        in_scope, distances, witnesses = expected_impact(target, root)
        self.assertIs(report["target_in_scope"], in_scope)
        for key, direct in (("direct", True), ("transitive", False)):
            actual = [(package_id(p), p["distance"]) for p in report[key]]
            wanted = [(p, d) for p, d in distances.items() if (d == 1) == direct]
            self.assertCountEqual(actual, wanted)

        count = len(witnesses)
        shown = count if limit is None else min(count, limit)
        self.assertEqual(report["local_count"], count)
        self.assertIs(report["truncated"], shown < count)
        paths = [tuple(map(package_id, path)) for path in report["paths"]]
        self.assertEqual(len(paths), shown)
        origins = set()
        for path in paths:
            self.assertTrue(path)
            self.assertIn(path[0], witnesses)
            self.assertIn(path, witnesses[path[0]])
            origins.add(path[0])
        self.assertEqual(len(origins), shown)

    def test_whole_graph_ties_and_limits(self):
        # app has three shortest routes, but consumes only one of five slots.
        for limit in (None, 2, 5):
            with self.subTest(limit=limit):
                self.check_impact("codec 1.0.0", limit=limit)

    def test_scoped_ancestors(self):
        for target, root in (
            ("codec 1.0.0", "app"),
            ("codec 1.0.0", "worker"),
            ("codec 1.0.0", "codec 1.0.0"),  # back edge within the cycle
            ("feedback", "app"),  # a local target never counts as its own ancestor
            ("codec 2.0.0", "adapter 2.0.0"),  # only a registry parent
            ("codec 2.0.0", "adapter 1.0.0"),  # target exists outside scope
            ("isolated", "isolated"),  # in scope with no incoming edges
        ):
            with self.subTest(target=target, root=root):
                self.check_impact(target, root)
