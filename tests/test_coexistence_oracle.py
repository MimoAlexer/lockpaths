"""Independent first-hop reachability and exact package coexistence checks."""

from collections import defaultdict
import random
import unittest

from lockpaths.comparison import Comparison
from lockpaths.model import Lockfile, Package


def variants(name):
    return tuple(Package(name, version, f"registry+https://{host}.invalid/index")
                 for version in ("2.0.0", "10.0.0") for host in ("a", "b"))


ROOT, A, B, C = (Package(name, "1.0.0") for name in ("app", "adapter", "backend", "client"))
CODEC, MIME = variants("codec"), variants("mime")
BRANCHES = (A, B, C, CODEC[0])
NODES = (A, B, C, *CODEC, *MIME)


def lockfile(graph):
    def reference(p):
        return f"{p.name} {p.version} ({p.source})" if p.source else p.name

    return Lockfile({"version": 4, "package": [
        dict(p.record(), dependencies=list(map(reference, graph.get(p, ()))))
        for p in (ROOT, *NODES)
    ]})


def inventory(graph):
    members = defaultdict(set)
    for branch in set(graph[ROOT]) - {ROOT}:
        seen, stack = {ROOT}, [branch]
        while stack:
            node = stack.pop()
            if node not in seen:
                seen.add(node)
                members[branch, node.name].add(node)
                stack.extend(graph.get(node, ()))
    return members


def versions(packages):
    origins = defaultdict(set)
    for p in packages:
        origins[p.version].add(p.source)
    return set(origins), {v for v, sources in origins.items() if len(sources) > 1}


def overlaps_by_kind(inventory):
    multi, twins = set(), set()
    for key, packages in inventory.items():
        distinct, repeated = versions(packages)
        if len(distinct) > 1:
            multi.add(key)
        if repeated:
            twins.add(key)
    return {"multi_version": multi, "source_twins": twins}


class CoexistenceOracleTests(unittest.TestCase):
    def check_pair(self, old, new):
        from lockpaths.coexistence import coexistence_report

        delta = Comparison(lockfile(old), lockfile(new), ROOT, ROOT)
        report = coexistence_report(delta, limit=None, trace=set())
        left, right = inventory(old), inventory(new)
        overlaps = set()
        previous, current = overlaps_by_kind(left), overlaps_by_kind(right)
        for field, before in previous.items():
            after = current[field]
            self.assertEqual(report[field], {
                "before": len(before), "after": len(after), "lost": len(before - after),
                "gained": len(after - before), "retained": len(before & after),
            })
            overlaps.update(before | after)

        changed = {key for key in overlaps if left[key] != right[key]}
        section = report["changes"]
        self.assertEqual((section["total"], section["omitted"]), (len(changed), 0))
        self.assertCountEqual(
            [(Package(**r["before"]["branch"]), r["name"]) for r in section["rows"]], changed)
        for row in section["rows"]:
            self.assertEqual(row["match"], "exact")
            self.assertIs(row["ambiguous"], False)
            branch = Package(**row["before"]["branch"])
            for key, side in (("before", left), ("after", right)):
                detail = row[key]
                ids = side[branch, row["name"]]
                distinct, twins = versions(ids)
                self.assertEqual(detail["branch"], branch.record())
                self.assertCountEqual(detail["packages"], [p.record() for p in ids])
                self.assertCountEqual(detail["versions"], distinct)
                self.assertCountEqual(detail["source_twins"], twins)

    def test_retained_overlap_with_different_exact_members(self):
        common = {ROOT: (ROOT, *BRANCHES), C: MIME, MIME[0]: (C, ROOT), CODEC[2]: (ROOT,)}
        old = {**common, A: CODEC[:3], B: MIME[1:3]}
        new = {**common, A: CODEC[1:], B: (), CODEC[0]: (CODEC[1],)}
        self.check_pair(old, new)
        self.check_pair(new, new)

    def test_seeded_cyclic_pairs(self):
        rng = random.Random(91317)

        def graph():
            out = {p: [q for q in (ROOT, *NODES) if rng.random() < .11] for p in NODES}
            out[ROOT] = [ROOT, *BRANCHES]
            out[A] = [B, ROOT]
            out[B] = [A, *(p for p in out[B] if p != A)]
            return out

        for index in range(40):
            with self.subTest(pair=index):
                self.check_pair(graph(), graph())
