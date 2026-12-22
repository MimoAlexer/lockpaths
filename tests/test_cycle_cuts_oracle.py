"""Check anchored route packing using permutations and exhaustive hitting sets."""

from itertools import pairwise, permutations, product
import unittest

from lockpaths.model import Lockfile, Package


IDS = (
    Package("anchor", "1.0.0"),
    Package("bridge", "1.0.0", "registry+https://a.invalid/"),
    Package("bridge", "1.0.0", "registry+https://b.invalid/"),
    *(Package(name, "1.0.0") for name in ("hub", "left", "right", "outside")),
)
RECORDS = [p.record() for p in IDS]


def lockfile(graph):
    def reference(p):
        return f"{p.name} {p.version} ({p.source})" if p.source else p.name

    return Lockfile({"version": 4, "package": [
        dict(RECORDS[i], dependencies=[reference(IDS[j]) for j in children])
        for i, children in enumerate(graph)
    ]})


def cycles(graph, anchor, avoid, cuts):
    edges = {(p, q) for p, children in enumerate(graph) for q in children} - set(cuts)
    available = set(range(len(graph))) - {anchor} - set(avoid)
    for size in range(len(available) + 1):
        for interior in permutations(available, size):
            path = (anchor, *interior, anchor)
            if all(edge in edges for edge in pairwise(path)):
                yield path


def resources(path, mode):
    # A self-loop is the sole package-mode cycle with no removable interior vertex.
    return set(pairwise(path)) if mode == "edges" or len(path) == 2 else set(path[1:-1])


def minimum_hitting_set(family):
    if not family:
        return 0
    # Any feasible cut must hit this particular cycle. Try all ways to do so.
    pivot = min(family, key=len)
    return 1 + min(minimum_hitting_set([s for s in family if item not in s]) for item in pivot)


class CycleCutsOracleTests(unittest.TestCase):
    def check_graph(self, graph, anchor=0, avoid=(), cuts=(), limit=None):
        from lockpaths.cycle_paths import cycle_cuts

        lock = lockfile(graph)
        valid = set(cycles(graph, anchor, avoid, cuts))
        loop = (anchor, anchor)
        distance = min((len(p) - 1 for p in valid), default=None)
        for mode in ("edges", "packages"):
            with self.subTest(mode=mode, anchor=anchor, avoid=avoid, cuts=cuts, limit=limit):
                data = cycle_cuts(lock, IDS[anchor], mode=mode, limit=limit,
                                  avoid=[IDS[p] for p in avoid],
                                  avoid_edges=[(IDS[p], IDS[q]) for p, q in cuts])
                family = [resources(path, mode) for path in valid]
                best = minimum_hitting_set(family)
                self.assertIsNone(data["root"])
                self.assertEqual(data["anchor"], RECORDS[anchor])
                self.assertIs(data["self_loop"], loop in valid)
                self.assertEqual(data["distance"], distance)
                self.assertEqual(data["maximum"], best)

                paths = [tuple(map(RECORDS.index, path)) for path in data["paths"]]
                shown = best if limit is None else min(best, limit)
                self.assertEqual(len(paths), shown)
                self.assertEqual(data["omitted"], best - shown)
                self.assertLessEqual(set(paths), valid)
                used = set()
                for path in paths:
                    elements = resources(path, mode)
                    self.assertTrue(used.isdisjoint(elements))
                    used.update(elements)

                cut = data["cut"]
                vertices = list(map(RECORDS.index, cut["packages"]))
                links = [(RECORDS.index(e["from"]), RECORDS.index(e["to"])) for e in cut["edges"]]
                if mode == "edges":
                    self.assertEqual(vertices, [])
                else:
                    self.assertNotIn(anchor, vertices)
                    self.assertEqual(links, [loop] if loop in valid else [])
                selected = set(vertices + links)
                self.assertEqual(cut["size"], best)
                self.assertEqual(len(vertices) + len(links), best)
                self.assertEqual(len(selected), best)
                self.assertTrue(all(selected & cycle for cycle in family))

    def test_exhaustive_three_node_digraphs(self):
        links = list(product(range(3), repeat=2))
        for mask in range(1 << len(links)):
            graph = [[], [], []]
            for bit, (p, q) in enumerate(links):
                if mask & (1 << bit):
                    graph[p].append(q)
            with self.subTest(mask=mask):
                self.check_graph(graph)

    def test_shared_hub_self_loop_and_exclusions(self):
        # Two edge-disjoint detours can share hub 3. Only one is package-disjoint.
        graph = [(0, 1, 2), (3,), (3,), (3, 4, 5), (0,), (0,), (1,)]
        self.check_graph(graph)
        self.check_graph(graph, anchor=3, limit=1)
        self.check_graph(graph, avoid=(3,))
        self.check_graph(graph, cuts=((0, 0), (3, 5)))
        self.check_graph(graph, avoid=(1,), cuts=((4, 0),))
        self.check_graph(graph, avoid=(4, 5), cuts=((0, 0),))

    def test_rerouting_needed_for_maximum_packing(self):
        # Choosing 0-1-3-0 first would block both members of the optimal pair.
        self.check_graph([(1, 2), (3, 4), (3,), (0,), (0,)])
