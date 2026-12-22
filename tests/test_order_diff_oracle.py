"""Compare build orders by explicit longest chains of exact component member sets."""

from collections import Counter
from random import Random
import unittest

from lockpaths.comparison import diff
from tests.test_order_oracle import IDS, components, lockfile, maximal_chains


STATES = ("added", "removed", "earlier", "later", "adjusted", "unchanged")
RECORDS = [p.record() for p in IDS]


class Snapshot:
    def __init__(self, graph, root):
        self.parts = components(graph, root)
        self.group = {p: part for part in self.parts for p in part}
        links = {(self.group[p], self.group[q]) for p in self.group for q in graph[p]
                 if self.group[p] != self.group[q]}
        paths = list(maximal_chains(self.parts, links))
        self.height = max(map(len, paths))
        self.longest = {p for p in paths if len(p) == self.height}
        self.rows = {}
        for i, part in enumerate(self.parts, 1):
            visits = [p for p in paths if part in p]
            layer = 1 + max(p.index(part) for p in visits)
            latest = self.height - max(p[::-1].index(part) for p in visits)
            count = sum(part in p for p in self.longest)
            for q in part:
                self.rows[q] = dict(
                    package=RECORDS[q], group_id=i, member_count=len(part),
                    cyclic=len(part) > 1 or q in graph[q], layer=layer, latest_layer=latest,
                    slack=latest - layer, critical=count > 0, mandatory=count == len(self.longest),
                    longest_through=str(count),
                )

    def align(self, mapping):
        # Keep the original record and group ID in output, even for renamed roots.
        parts = {part: frozenset(mapping.get(p, p) for p in part) for part in self.parts}
        chains = {tuple(parts[g] for g in chain) for chain in self.longest}
        records = {mapping.get(p, p): (row, parts[self.group[p]]) for p, row in self.rows.items()}
        return records, chains


def classify(a, b, old_members, new_members):
    if not a or not b:
        return ("added" if b else "removed"), []
    fields = [k for k in ("layer", "cyclic", "slack", "mandatory", "longest_through") if a[k] != b[k]]
    if old_members != new_members:
        fields.append("members")
    if "layer" in fields:
        return ("earlier" if b["layer"] < a["layer"] else "later"), fields
    return ("adjusted" if fields else "unchanged"), fields


def counts(left, right):
    return dict(lost=str(len(left - right)), retained=str(len(left & right)), gained=str(len(right - left)))


class OrderDiffOracleTests(unittest.TestCase):
    def check_pair(self, old, new, first=None, last=None):
        a, b = Snapshot(old, first), Snapshot(new, last)
        aligned = first is not None and first not in b.group and last not in a.group
        left, earlier = a.align({})
        right, later = b.align({last: first} if aligned else {})
        expected, changed_fields = {}, {}
        for p in left.keys() | right.keys():
            before, old_group = left.get(p, (None, None))
            after, new_group = right.get(p, (None, None))
            state, changed_fields[p] = classify(before, after, old_group, new_group)
            visits = counts({c for c in earlier if old_group in c}, {c for c in later if new_group in c})
            expected[p] = dict(state=state, before=before, after=after, **visits)

        names = sorted({IDS[p].name for p in a.group.keys() | b.group.keys()})
        data = diff(lockfile(old), lockfile(new), IDS[first] if first is not None else None,
                    IDS[last] if last is not None else None, order=True, limit=None, trace=names)["order"]
        self.assertIs(data["roots_aligned"], aligned)
        for key, snap in (("before", a), ("after", b)):
            self.assertEqual(data[key]["layer_count"], snap.height)
            self.assertEqual(data[key]["longest_count"], str(len(snap.longest)))
        self.assertEqual({k: data[k] for k in ("lost", "retained", "gained")}, counts(earlier, later))
        self.assertIs(data["chains_changed"], earlier != later)
        states = Counter(row["state"] for row in expected.values())
        self.assertEqual(data["states"], {k: states[k] for k in STATES})
        changed = {k for k in expected if expected[k]["state"] != "unchanged"}
        self.assertIs(data["changed"], bool(changed) or earlier != later)
        for key, items in (("changes", changed), ("traced", set(expected))):
            section = data[key]
            self.assertEqual((section["total"], section["omitted"]), (len(items), 0))
            seen = []
            for row in section["rows"]:
                p = RECORDS.index((row["before"] or row["after"])["package"])
                seen.append(p)
                self.assertCountEqual(row["fields"], changed_fields[p])
                fields = expected[p] if key == "traced" else ("state", "before", "after")
                self.assertEqual({k: row[k] for k in fields}, {k: expected[p][k] for k in fields})
            self.assertCountEqual(seen, items)

    def test_rewiring_preserves_layers_and_individual_chain_counts(self):
        old = [(), (), (0,), (1,), (2, 3)]
        self.check_pair(old, [(), (), (1,), (0,), (2, 3)])
        self.check_pair(old, [*old[:4], (0, 2, 3)])  # A shortcut changes no longest chain.
        self.check_pair(old, old, 2, 3)  # Same name and version, different registry.

    def test_one_layer_self_loops_and_merged_cycles(self):
        self.check_pair([(), (), (), ()], [(0,), (2,), (1,), ()])
        self.check_pair([(1,), (0,), (3,), (2,)], [(1,), (2,), (3,), (0,)])

    def test_renamed_root_in_component_and_cross_scope_collisions(self):
        old = [(), (3, 0), (0,), (1, 2), ()]
        new = [(), (4, 0), (0,), (), (1, 2)]
        self.check_pair(old, new, 3, 4)
        self.check_pair(old, [*new[:4], (1, 2, 3)], 3, 4)
        self.check_pair([*old[:3], (1, 2, 4), ()], [*new[:4], (1, 2, 3)], 3, 4)

    def test_seeded_build_pairs(self):
        rng = Random(1645)

        def graph():
            size = rng.randrange(3, len(IDS) + 1)
            return [[q for q in range(size) if rng.random() < .22] for _ in range(size)]

        for i in range(96):
            with self.subTest(pair=i):
                roots = ((None, None), (0, 0), (0, 1))[i % 3]
                self.check_pair(graph(), graph(), *roots)
