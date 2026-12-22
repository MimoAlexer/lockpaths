"""Check exact cyclic lifetimes and scope-dependent root alignment independently."""

from collections import Counter
from itertools import pairwise
import unittest

from lockpaths.history import history
from lockpaths.model import Lockfile


STATES = "formed dissolved merged split regrouped expanded contracted exchanged rewired unchanged".split()
LIFETIMES = "persistent introduced retired transient interrupted".split()


def record(p):
    if p in ("x", "y"):
        return dict(name="lib", version="1.0.0", source=f"registry+https://{p}.invalid/")
    return dict(name=p, version="1.0.0", source=None)


def lockfile(graph):
    def reference(p):
        return f"lib 1.0.0 ({record(p)['source']})" if p in ("x", "y") else p

    return Lockfile({"version": 4, "package": [
        dict(record(p), dependencies=list(map(reference, children))) for p, children in graph.items()
    ]})


class Scope:
    def __init__(self, graph, root):
        self.root = root
        reach = {}
        for start in graph:
            seen, todo = set(), list(graph[start])
            while todo:
                p = todo.pop()
                if p not in seen:
                    seen.add(p)
                    todo.extend(graph[p])
            reach[start] = seen
        self.scope = reach[root] | {root} if root else set(graph)
        self.links = {(p, q) for p in self.scope for q in graph[p]}
        self.edges = {(p, q) for p, q in self.links if p in reach[q]}
        self.packages = {p for p in self.scope if p in reach[p]}
        self.groups = {frozenset(q for q in reach[p] if p in reach[q]) for p in self.packages}

    def aligned(self):
        def name(p):
            return "*" if p == self.root else p

        return Scope({name(p): [name(q) for u, q in self.links if u == p] for p in self.scope}, None)


def classify(a, b):
    states = Counter()
    pending = a.groups | b.groups
    while pending:
        region = pending.pop()
        while overlap := {g for g in pending if g & region}:
            region = region.union(*overlap)
            pending -= overlap
        left = [g for g in a.groups if g <= region]
        right = [g for g in b.groups if g <= region]
        if not left or not right:
            state = "formed" if right else "dissolved"
        elif len(left) > 1:
            state = "regrouped" if len(right) > 1 else "merged"
        elif len(right) > 1:
            state = "split"
        elif left == right:
            state = "rewired" if any(p in region for p, _ in a.edges ^ b.edges) else "unchanged"
        elif left[0] < right[0]:
            state = "expanded"
        else:
            state = "contracted" if right[0] < left[0] else "exchanged"
        states[state] += 1
    return {k: states[k] for k in STATES}


def compare(a, b):
    aligned = a.root is not None and a.root not in b.scope and b.root not in a.scope
    if aligned:
        a, b = a.aligned(), b.aligned()
    result = dict(roots_aligned=aligned, changed=a.edges != b.edges, states=classify(a, b))
    for kind in ("packages", "edges"):
        left, right = getattr(a, kind), getattr(b, kind)
        result[kind] = dict(gained=len(right - left), lost=len(left - right), retained=len(right & left))
    result["edges"].update(added=len(b.edges - a.links), removed=len(a.edges - b.links),
                           became_cyclic=len((b.edges - a.edges) & a.links),
                           ceased_cyclic=len((a.edges - b.edges) & b.links))
    return result


def spans(bits):
    starts = [i + 1 for i, b in enumerate(bits) if b and (not i or not bits[i - 1])]
    ends = [i for i, b in enumerate(bits, 1) if b and (i == len(bits) or not bits[i])]
    state = {(True, True): "interrupted", (False, False): "transient",
             (True, False): "retired", (False, True): "introduced"}[bits[0], bits[-1]]
    return dict(state="persistent" if all(bits) else state, present=sum(bits),
                spans=[dict(first=i, last=j) for i, j in zip(starts, ends, strict=True)],
                additions=sum(not x and y for x, y in pairwise(bits)),
                removals=sum(x and not y for x, y in pairwise(bits)), reintroduced=len(starts) > 1)


class CycleHistoryOracleTests(unittest.TestCase):
    def check_lifetimes(self, data, scopes, names, summary):
        self.assertEqual(data["names"], sorted(names))
        for kind in ("packages", "edges"):
            actual = data[kind]
            observations = [getattr(s, kind) for s in scopes]
            rows = []
            for key in set.union(*observations):
                identity = ({"package": record(key)} if kind == "packages" else
                            {"from": record(key[0]), "to": record(key[1])})
                if not names or any(p["name"] in names for p in identity.values()):
                    rows.append({**identity, **spans([key in obs for obs in observations])})
            self.assertCountEqual(actual["rows"], [] if summary else rows)
            self.assertEqual(actual["total"], len(rows))
            self.assertEqual(actual["omitted"], len(rows) if summary else 0)
            counts = Counter(row["state"] for row in rows)
            self.assertEqual(actual["counts"], {s: counts[s] for s in LIFETIMES})
            for metric in ("additions", "removals", "reintroduced"):
                self.assertEqual(actual[metric], sum(row[metric] for row in rows))

    def check_sequence(self, graphs, roots):
        scopes = [Scope(g, r) for g, r in zip(graphs, roots, strict=True)]
        overrides = {i: p for i, p in enumerate(roots, 1) if p != roots[0]}
        transitions = [compare(a, b) for a, b in pairwise(scopes)]
        net = compare(scopes[0], scopes[-1])
        for names in ((), ("lib",), ("r",), ("z",)):
            for summary in (False, True):
                with self.subTest(names=names, summary=summary):
                    data = history(map(lockfile, graphs), root=roots[0], root_at=overrides,
                                   cycles=True, names=names, summary=summary, limit=None)["cycle_history"]
                    self.check_lifetimes(data["lifetimes"], scopes, names, summary)
                    for i, (row, s) in enumerate(zip(data["snapshots"], scopes, strict=True), 1):
                        self.assertEqual(row["index"], i)
                        for k in ("groups", "packages", "edges"):
                            self.assertEqual(row[k], len(getattr(s, k)))
                    actual = [*data["transitions"], data["net"]]
                    for row, expected in zip(actual, [*transitions, net], strict=True):
                        self.assertEqual({k: row[k] for k in expected}, expected)
                    changed = any(t["changed"] for t in transitions)
                    self.assertIs(data["changed"], changed)
                    self.assertIs(data["returned_to_baseline"], changed and not net["changed"])
                    for category in ("edges", "packages", "states"):
                        totals = {k: sum(step[category][k] for step in transitions)
                                  for k in net[category]}
                        self.assertEqual(data["totals"][category], totals)

    def test_rewiring_merge_interruption_and_rollback(self):
        base = {"a": "b", "b": "a", "x": "x", "y": "c", "c": "y", "z": ""}
        rewired = dict(base, a="ab")
        merged = dict(base, a="by", y="ca")
        gap = dict(base, b="", x="", c="", z="z")
        self.check_sequence([base, rewired, merged, base, gap, base], [None] * 6)

    def test_exact_lifetimes_under_aligned_renames_and_root_collisions(self):
        old = {"r": "x", "s": "", "x": "r", "z": "z"}
        new = {"s": "x", "r": "", "x": "s", "z": "z"}
        both = {"r": "sx", "s": "x", "x": "r", "z": "z"}
        self.check_sequence([old, new, old], "rsr")
        self.check_sequence([old, new, both, new], "rsrs")
