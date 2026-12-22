"""Use explicit component-set chains as identity, and side-local IDs for display."""

from itertools import pairwise
from random import Random
import unittest

from lockpaths.comparison import Comparison
from tests.test_order_diagram_oracle import PACKAGES, labels, lockfile
from tests.test_order_pages_oracle import enumerate_order


class Side:
    def __init__(self, graph, root):
        self.parts, self.owner, paths = enumerate_order(graph, root)
        self.links = {(self.owner[q], self.owner[p]) for p in self.owner for q in graph[p]
                      if self.owner[p] != self.owner[q]}
        self.catalog = labels(self.parts, paths, graph)
        self.height = max(map(len, paths))
        self.chains = [path for path in paths if len(path) == self.height]

    def index(self, renames):
        members = {i: frozenset(renames.get(p, p) for p in group) for i, group in self.parts.items()}
        return {tuple(members[i] for i in path): path for path in self.chains}


def group_matches(side, other, rename):
    by_members = {part: i for i, part in other.parts.items()}
    matches = {}
    for group, part in side.parts.items():
        members = {p: rename.get(p, p) for p in part}
        equivalent = by_members.get(frozenset(members.values()))
        info = {"other_group_id": equivalent}
        if equivalent is None:
            info["missing_members"] = [PACKAGES[p].record() for p in sorted(part)
                                       if members[p] not in other.owner]
            info["other_group_ids"] = sorted({other.owner[q] for q in members.values() if q in other.owner})
        matches[group] = info
    return matches


def explanation(path, other, matches):
    paired = {i: matches[i]["other_group_id"] for i in path}
    unmatched = [i for i in path if paired[i] is None]
    missing = []
    for p, q in pairwise(path):
        a, b = paired[p], paired[q]
        if a is not None and b is not None and (a, b) not in other.links:
            missing.append({"from": p, "to": q, "other_from": a, "other_to": b})
    gap = None if unmatched or missing else other.height - len(path)
    if unmatched:
        state = "groups_changed"
    elif missing:
        state = "links_changed"
    else:
        state = "shorter" if gap else "retained"
    return dict(state=state, unmatched_groups=unmatched, missing_links=missing, length_gap=gap)


def layered(second):
    graph = [set() for _ in range(16)]
    for middle in (3, 6, 11):
        graph[middle].update((0, 1, 10))  # Two source twins plus a later leaf.
    for upper in (4, 7):
        graph[upper].update((6, 11) if second else (3, 6))
    for top in (5, 8, 15):
        graph[top].update((4, 7, 12))
    graph[4].add(12)
    graph[12].add(4)
    if not second:
        # A disconnected merge shifts group numbers on otherwise equal paths.
        graph[2].add(9)
        graph[9].add(2)
    return graph


class ChainDiffOracleTests(unittest.TestCase):
    def check_pair(self, old, new, first=None, last=None, exhaustive=False):
        from lockpaths.chain_diff import chain_diff

        a, b = Side(old, first), Side(new, last)
        aligned = first is not None and first not in b.owner and last not in a.owner
        left = a.index({})
        right = b.index({last: first} if aligned else {})
        sets = {"lost": left.keys() - right.keys(), "retained": left.keys() & right.keys(),
                "gained": right.keys() - left.keys()}
        delta = Comparison(lockfile(old), lockfile(new),
                           PACKAGES[first] if first is not None else None,
                           PACKAGES[last] if last is not None else None)
        observed = set()
        for kind, keys in sets.items():
            side, index, label = (b, right, "after") if kind == "gained" else (a, left, "before")
            other, own_root, other_root = (a, last, first) if kind == "gained" else (b, first, last)
            matches = group_matches(side, other, {own_root: other_root} if aligned else {})
            paths = sorted(list(index[key]) for key in keys)
            count = len(paths)
            pages = {(0, 100), (0, 1), (1, 3), (count, 2), (count + 4, 1)}
            if exhaustive:
                pages.update((i, size) for i in range(count) for size in (1, 4))
            for offset, limit in sorted(pages):
                with self.subTest(kind=kind, offset=offset, limit=limit):
                    data = chain_diff(delta, kind=kind, offset=offset, limit=limit)
                    for name, items in sets.items():
                        self.assertEqual(data[name], str(len(items)))
                    self.assertIs(data["changed"], left.keys() != right.keys())
                    self.assertEqual(data["side"], label)
                    self.assertEqual(data["chain_count"], str(count))
                    self.assertEqual(data["chain_length"], side.height)
                    self.assertEqual(data["offset"], str(offset))
                    end = offset + limit
                    self.assertEqual(data["next_offset"], str(end) if end < count else None)
                    page = paths[offset:end]
                    self.assertEqual(data["chains"], page)
                    visible = {group for path in page for group in path}
                    self.assertCountEqual([r["group_id"] for r in data["chain_groups"]], visible)
                    for row in data["chain_groups"]:
                        expected = side.catalog[row["group_id"]]
                        for field in ("members", "cyclic", "layer"):
                            self.assertEqual(row[field], expected[field])

                    detail = chain_diff(delta, kind=kind, offset=offset, limit=limit, explain=True)
                    self.assertEqual(detail["chains"], page)
                    self.assertEqual(detail["explanations"], [explanation(p, other, matches) for p in page])
                    observed.update(e["state"] for e in detail["explanations"])
                    self.assertCountEqual([r["group_id"] for r in detail["chain_groups"]], visible)
                    for row in detail["chain_groups"]:
                        for key, value in matches[row["group_id"]].items():
                            self.assertEqual(row[key], value)
        return observed

    def test_every_offset_with_shared_prefixes_suffixes_and_shifted_group_ids(self):
        states = self.check_pair(layered(False), layered(True), exhaustive=True)
        self.assertEqual(states, {"retained", "links_changed"})
        self.check_pair(layered(True), layered(False), exhaustive=True)

    def test_aligned_root_in_cycle_and_opposite_scope_collision(self):
        def build(root):
            graph = [set() for _ in range(9)]
            graph[root].update((1, 2))
            graph[1].update((root, 4, 6))
            graph[2].update((4, 6))
            graph[4].add(5)
            graph[6].add(5)
            return graph

        old, new = build(0), build(8)
        self.check_pair(old, new, 0, 8)
        new[8].add(0)
        self.check_pair(old, new, 0, 8)

    def test_different_heights_and_chain_preserving_self_loops(self):
        short = [(), (), (0, 1), (2,)]
        tall = [(), (0,), (1,), (2,)]
        self.check_pair(short, tall)
        self.check_pair(tall, short)
        self.check_pair([(), (), ()], [(0,), (), (2,)])

    def test_intact_but_shorter_and_split_or_missing_members(self):
        # The 0 -> 1 chain stays intact while a separate 2 -> 3 -> 4 chain grows.
        short = [(), (0,), (), (), ()]
        tall = [(), (0,), (), (2,), (3,)]
        self.assertEqual(self.check_pair(short, tall), {"shorter", "links_changed"})
        self.check_pair(tall, short)
        merged = [(1,), (0,), (0, 1), (2,)]
        self.assertEqual(self.check_pair(merged, [(), (), (0, 1), (2,)]), {"groups_changed"})
        # Group changes take precedence even with a missing link between matched groups.
        self.check_pair(merged, [(), (), (0, 1), ()])
        self.check_pair([(), (0,), (1, 3), (2,)], [(), (0,), (1,)])

    def test_seeded_pairs(self):
        rng = Random(167)

        def build():
            size = rng.randrange(3, 10)
            return [[q for q in range(size) if rng.random() < .21] for _ in range(size)]

        for i in range(36):
            with self.subTest(pair=i):
                roots = ((None, None), (0, 0), (0, 1))[i % 3]
                self.check_pair(build(), build(), *roots)
