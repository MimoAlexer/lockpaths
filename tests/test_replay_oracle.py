"""Compare replayed graphs to independent walks of the input lockfiles."""

from collections import Counter
from pathlib import Path
import random
import tempfile
import unittest

from lockpaths.bundle import bundle
from lockpaths.comparison import Comparison
from lockpaths.model import Lockfile, Package
from lockpaths.replay import read_bundle

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
INDEX = "registry+https://example.invalid/"
GIT = "git+https://code.invalid/library?branch=release#"


def aliases(*graphs):
    sources = {p.source for graph in graphs for p in graph.dependencies if p.source}
    counts, names = Counter(), {}
    for source in sorted(sources):
        kind = source.partition("+")[0]
        if kind not in ("registry", "sparse", "git"):
            kind = "other"
        counts[kind] += 1
        names[source] = f"{kind}+source-{counts[kind]}"
    return names


def generated(seed, side):
    rng = random.Random(2 * seed + side)
    root = Package("app", f"{side + 1}.0.0")
    hidden = Package("a-hidden", "1.0.0", INDEX + "00")
    # Enough source twins to make lexical alias order differ from numeric order.
    twins = [Package("codec", "1.0.0", INDEX + f"{i:02d}") for i in range(1, 13)]
    nodes = [root, Package("codec", "1.0.0"), *twins,
             Package("tool", "0.1.0", GIT + ("ab"[side] * 40))]
    rows = []
    for p in [hidden, *nodes]:
        children = [q for q in nodes if rng.random() < 0.10]
        if p == root:
            children.extend([root, nodes[1], twins[0], twins[-1], nodes[-1]])
        refs = [f"{q.name} {q.version}" + (f" ({q.source})" if q.source else "") for q in children]
        row = dict(p.record(), dependencies=refs)
        if p in twins and rng.random() < 0.8:
            row["checksum"] = f"{rng.getrandbits(256):064x}"
        rows.append(row)
    return Lockfile({"version": 4, "package": rows}), root


class ReplayOracleTests(unittest.TestCase):
    def check_side(self, original, root, actual, replay_root, names):
        self.assertIsInstance(actual, Lockfile)
        pending = list(original.dependencies) if root is None else [root]
        scope = set()
        while pending:
            p = pending.pop()
            if p not in scope:
                scope.add(p)
                pending.extend(original.dependencies[p])

        def mapped(p):
            return Package(p.name, p.version, names.get(p.source, p.source))

        self.assertEqual(replay_root, mapped(root) if root else None)
        forward = {mapped(p): {mapped(q) for q in original.dependencies[p]} for p in scope}
        self.assertEqual(len(forward), len(scope))
        reverse = {p: set() for p in forward}
        for p, children in forward.items():
            for q in children:
                reverse[q].add(p)
        for expected, seen in ((forward, actual.dependencies), (reverse, actual.parents)):
            self.assertEqual(expected.keys(), seen.keys())
            for p in expected:
                self.assertCountEqual(seen[p], expected[p])
        self.assertEqual(actual.checksums, {mapped(p): original.checksums[p] for p in scope})

    def check_pair(self, old, new, first=None, last=None):
        with tempfile.TemporaryDirectory(prefix="lockpaths-replay-") as scratch:
            for alias in (False, True):
                with self.subTest(alias=alias, before=first, after=last):
                    path = Path(scratch) / ("aliases.zip" if alias else "original.zip")
                    bundle(Comparison(old, new, first, last), path, alias=alias)
                    archive = read_bundle(path)
                    names = aliases(old, new) if alias else {}
                    self.check_side(old, first, archive.before, archive.before_root, names)
                    self.check_side(new, last, archive.after, archive.after_root, names)

    def test_full_snapshot_and_scopes_with_missing_union_ids(self):
        old = Lockfile.load(EXAMPLES / "split-before.lock")
        new = Lockfile.load(EXAMPLES / "split-after.lock")
        self.check_pair(old, new)
        self.check_pair(old, new, old.select("app"), new.select("app"))

    def test_pinned_git_sources_and_cycles(self):
        graph = Lockfile.load(EXAMPLES / "sources.lock")
        self.check_pair(graph, graph, graph.select("app"), graph.select("helper"))
        pins = sorted((p for p in graph.dependencies if p.name == "service"), key=lambda p: p.source)
        self.check_pair(graph, graph, *pins)

    def test_seeded_twins_self_loops_and_root_upgrades(self):
        for seed in range(16):
            with self.subTest(seed=seed):
                old, first = generated(seed, 0)
                new, last = generated(seed, 1)
                if seed % 4 == 0:
                    self.check_pair(old, new)
                else:
                    self.check_pair(old, new, first, last)
