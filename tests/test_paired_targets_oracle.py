"""Compare paths by endpoint position, keeping interior identities untouched."""

import unittest

from lockpaths.comparison import Comparison
from lockpaths.consumer_diff import consumer_diff
from lockpaths.model import Lockfile, Package
from lockpaths.path_diff import path_diff


# Numeric labels follow canonical order. The two wire targets differ only by source.
A, B, C, D, R1, R2, T1, T2 = range(8)
IDS = (
    Package("alpha", "1.0.0"), Package("beta", "1.0.0", "registry+https://b.invalid/"),
    Package("charlie", "1.0.0"), Package("delta", "1.0.0"),
    Package("root", "1.0.0"), Package("root", "2.0.0"),
    Package("wire", "1.0.0", "registry+https://a.invalid/"),
    Package("wire", "1.0.0", "registry+https://z.invalid/"),
)


def lockfile(graph):
    def reference(p):
        return f"{p.name} {p.version}" + (f" ({p.source})" if p.source else "")

    return Lockfile({"version": 4, "package": [
        dict(IDS[p].record(), dependencies=[reference(IDS[q]) for q in children])
        for p, children in graph.items()
    ]})


def simple_paths(graph, source):
    pending = [(source,)]
    while pending:
        path = pending.pop()
        yield path
        pending.extend(path + (q,) for q in graph[path[-1]] if q not in path)


def routes(graph, root, target, mode):
    scope = set(graph) if root is None else {p[-1] for p in simple_paths(graph, root)}
    starts = scope - {target}
    if mode == "path":
        starts = {root}
    elif mode == "entries":
        starts -= {q for p in scope for q in graph[p]}
    elif mode == "local":
        starts = {p for p in starts if IDS[p].source is None}
    result = {}
    for p in starts:
        paths = [r for r in simple_paths(graph, p) if r[-1] == target]
        size = min(map(len, paths), default=0)
        for path in paths:
            if len(path) == size:
                # Omit the terminal, and reserve the first slot for a selected root.
                key = (-1 if p == root else p, *path[1:-1])
                result[key] = [IDS[i].record() for i in path]
    return result


class PairedTargetsOracleTests(unittest.TestCase):
    def check_pair(self, old, new, roots=(R1, R2), targets=(T1, T2)):
        delta = Comparison(lockfile(old), lockfile(new), *(IDS[r] if r is not None else None for r in roots))
        modes = ("all", "local", "entries") if roots[0] is None else ("path", "all", "local", "entries")
        for mode in modes:
            left = routes(old, roots[0], targets[0], mode)
            right = routes(new, roots[1], targets[1], mode)
            groups = {"lost": left.keys() - right.keys(), "retained": left.keys() & right.keys(),
                      "gained": right.keys() - left.keys()}
            run = path_diff if mode == "path" else consumer_diff
            options = {} if mode == "path" else {"mode": mode}
            for kind, keys in groups.items():
                side = right if kind == "gained" else left
                ordered = [side[k] for k in sorted(keys)]
                for offset, limit in ((0, 50), (0, 1), (1, 2), (len(keys), 1)):
                    with self.subTest(mode=mode, kind=kind, offset=offset, limit=limit):
                        data = run(delta, IDS[targets[0]], after_target=IDS[targets[1]], kind=kind,
                                   offset=offset, limit=limit, **options)
                        self.assertEqual(data["target"], IDS[targets[0]].record())
                        self.assertEqual(data["after_target"], IDS[targets[1]].record())
                        self.assertIs(data["target_changed"], targets[0] != targets[1])
                        self.assertIs(data["changed"], left.keys() != right.keys())
                        for name, members in groups.items():
                            self.assertEqual(data[name], str(len(members)))
                        end = offset + limit
                        self.assertEqual(data["paths"], ordered[offset:end])
                        self.assertEqual(data["offset"], str(offset))
                        self.assertEqual(data["next_offset"], str(end) if end < len(keys) else None)

    def test_crossed_root_and_target_identities_in_the_middle(self):
        old = {R1: [T2, R2, B, A], T2: [T1], R2: [T1], B: [T1], A: [T1], T1: [A, T1]}
        new = {R2: [T1, R1, C, A], T1: [T2], R1: [T2], C: [T2], A: [T2], T2: [A, T2]}
        # Only the path through alpha is retained from the selected root.
        self.check_pair(old, new)
        self.check_pair(old, new, roots=(None, None))

    def test_endpoint_only_change_with_a_tied_suffix(self):
        def build(root, target):
            return {root: [D], D: [B, A], B: [target], A: [D, target], target: []}

        self.check_pair(build(R1, T1), build(R2, T2))

    def test_root_and_terminal_trade_places(self):
        self.check_pair({R1: [R2, A], A: [R2], R2: []},
                        {R2: [R1, A], A: [R1], R1: []}, targets=(R2, R1))

    def test_same_explicit_target_with_changed_routes(self):
        self.check_pair({R1: [A], A: [T1], T1: []},
                        {R2: [B], B: [T1], T1: []}, targets=(T1, T1))
