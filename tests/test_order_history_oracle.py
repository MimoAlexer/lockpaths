"""Follow each explicitly enumerated longest chain through the entire history."""

from collections import Counter
from itertools import pairwise
from random import Random
import unittest

from lockpaths.history import history
from tests.test_order_diff_oracle import Snapshot, STATES, classify, counts
from tests.test_order_oracle import IDS, lockfile


def alignment(before, after):
    a, left = before
    b, right = after
    if a is not None and a not in right.group and b not in left.group:
        return {a: b}
    return {}


def translate(chain, mapping):
    return tuple(frozenset(mapping.get(p, p) for p in group) for group in chain)


def compare(before, after):
    mapping = alignment(before, after)
    left, old = before[1].align(mapping)
    right, new = after[1].align({})
    states = Counter()
    for p in left.keys() | right.keys():
        a, group_a = left.get(p, (None, None))
        b, group_b = right.get(p, (None, None))
        state, _ = classify(a, b, group_a, group_b)
        states[state] += 1
    return dict(
        **counts(old, new), roots_aligned=bool(mapping), chains_changed=old != new,
        states={k: states[k] for k in STATES},
        changed=old != new or states["unchanged"] != len(left.keys() | right.keys()),
    )


def continuous_chain_count(series):
    direct = alignment(series[0], series[-1])
    count = 0
    for original in series[0][1].longest:
        chain = original
        for before, after in pairwise(series):
            chain = translate(chain, alignment(before, after))
            if chain not in after[1].longest:
                break
        else:
            count += chain == translate(original, direct)
    return count


class OrderHistoryOracleTests(unittest.TestCase):
    def check(self, graphs, roots=None):
        root_at = {i: IDS[p].selector for i, p in enumerate(roots, 1)} if roots else None
        roots = roots or [None] * len(graphs)
        series = [(p, Snapshot(g, p)) for p, g in zip(roots, graphs, strict=True)]
        expected = [compare(a, b) for a, b in pairwise(series)]
        net = compare(series[0], series[-1])
        continuous = continuous_chain_count(series)
        steps = sum(r["changed"] for r in expected)
        report = history(map(lockfile, graphs), root_at=root_at, order=True, limit=None)["order_history"]
        for i, (row, (_, snap)) in enumerate(zip(report["snapshots"], series, strict=True), 1):
            self.assertEqual(row["index"], i)
            self.assertEqual(row["layer_count"], snap.height)
            self.assertEqual(row["longest_count"], str(len(snap.longest)))
        for row, values in zip([*report["transitions"], report["net"]], [*expected, net], strict=True):
            self.assertEqual({k: row[k] for k in values}, values)
        self.assertEqual(report["continuous"], str(continuous))
        self.assertEqual(report["restored"], str(int(net["retained"]) - continuous))
        self.assertEqual(report["changed_steps"], steps)
        self.assertIs(report["changed"], bool(steps))
        self.assertIs(report["returned_to_baseline"], bool(steps) and not net["changed"])

    def test_repeated_builds_same_layer_swaps_and_partial_restoration(self):
        base = [(), (), (0,), (1,), (2, 3)]
        swapped = [(), (), (1,), (0,), (2, 3)]
        half = [(), (), (0,), (0,), (2, 3)]
        self.check([base, base, base])
        self.check([base, base, swapped, base])
        self.check([base, half, base])
        self.check([[(), ()], [(0,), ()], [(), ()]])  # Changed cyclicity only.

    def test_nontransitive_renames_and_root_collisions(self):
        def build(root, extra=(), cycle=False):
            graph = [(), (), (0, 1, root) if cycle else (0, 1), (), (), ()]
            graph[root] = (2, *extra)
            return graph

        # Both steps retain both chains, but the first build contains the
        # eventual root 5 as a short dependency. The direct map cannot align it.
        self.check([build(3, (5,)), build(4), build(5)], [3, 4, 5])
        # A temporary root collision breaks continuity before rollback.
        self.check([build(3), build(4, (3,)), build(3)], [3, 4, 3])
        self.check([build(r, cycle=True) for r in (3, 4, 5)], [3, 4, 5])

    def test_seeded_sequences_with_and_without_roots(self):
        rng = Random(1659)
        for i in range(40):
            size = rng.randrange(4, len(IDS) + 1)
            graphs = [[[q for q in range(size) if rng.random() < .21] for _ in range(size)]
                      for _ in range(3 + i % 3)]
            roots = [rng.randrange(size) for _ in graphs] if i % 2 else None
            if i % 4 < 2:
                graphs[-1] = graphs[0]
                if roots:
                    roots[-1] = roots[0]
            with self.subTest(sequence=i):
                self.check(graphs, roots)
