"""Compare longitudinal counts against a fixture with one replaceable library."""

import unittest
from dataclasses import dataclass
from itertools import pairwise

from lockpaths.history import history
from lockpaths.model import Lockfile

INDEX = "registry+https://example.invalid/index"
V1 = ("lib", "1.0.0", INDEX)
V2 = ("lib", "2.0.0", INDEX)
COPY = ("lib", "2.0.0", "registry+https://mirror.invalid/index")
ISLAND = ("island", "1.0.0", None)


@dataclass(frozen=True)
class Build:
    lib: tuple = V1
    direct: bool = False
    checksum: str = "a"
    island: bool = False

    def lockfile(self):
        rows = [
            {"name": "app", "version": "1.0.0",
             "dependencies": ["bridge", "lib"] if self.direct else ["bridge"]},
            {"name": "bridge", "version": "1.0.0", "dependencies": ["lib"]},
            {"name": "lib", "version": self.lib[1], "source": self.lib[2],
             "checksum": self.checksum * 64},
        ]
        if self.island:
            rows.append({"name": "island", "version": "1.0.0"})
        return Lockfile({"version": 4, "package": rows})


def delta(a, b, root):
    # Every build has bridge -> lib and optionally app -> lib. The isolated
    # package has no edges and only contributes in a whole-file comparison.
    swap = a.lib != b.lib
    return {
        "added": int(swap) + int(not root and b.island and not a.island),
        "removed": int(swap) + int(not root and a.island and not b.island),
        "version_changes": int(a.lib[1] != b.lib[1]),
        "role_changes": int(bool(root) and not swap and a.direct != b.direct),
        "checksum_changes": int(not swap and a.checksum != b.checksum),
        "edges_added": int(swap) + int(b.direct and (swap or not a.direct)),
        "edges_removed": int(swap) + int(a.direct and (swap or not b.direct)),
    }


def identity(record):
    return record["name"], record["version"], record["source"]


class HistoryOracleTests(unittest.TestCase):
    def check_sequence(self, builds, root):
        changes = [delta(a, b, root) for a, b in pairwise(builds)]
        net = delta(builds[0], builds[-1], root)
        totals = {k: sum(c[k] for c in changes) for k in net}
        # App and bridge never leave scope. For other IDs, a gap in the
        # occupied interval implies reintroduction even if both ends are absent.
        visits = {}
        for i, build in enumerate(builds):
            visits.setdefault(build.lib, []).append(i)
            if build.island and root is None:
                visits.setdefault(ISLAND, []).append(i)
        transient = {p for p, v in visits.items() if v[0] > 0 and v[-1] < len(builds) - 1}
        reintroduced = {p for p, v in visits.items() if v[-1] - v[0] + 1 != len(v)}

        for summary in (False, True):
            graphs = (b.lockfile() for b in builds)
            data = history(graphs, root, summary=summary)
            self.assertEqual(data["totals"], totals)
            self.assertIs(data["changed"], any(totals.values()))
            self.assertIs(data["returned_to_baseline"], any(totals.values()) and not any(net.values()))
            self.assertEqual(data["net"]["counts"], net)
            self.assertIs(data["net"]["changed"], any(net.values()))
            self.assertEqual(len(data["transitions"]), len(changes))
            for i, (actual, expected) in enumerate(zip(data["transitions"], changes), 1):
                self.assertEqual((actual["from"], actual["to"]), (i, i + 1))
                self.assertEqual(actual["counts"], expected)
                self.assertIs(actual["changed"], any(expected.values()))
            if summary:
                self.assertNotIn("transient", data)
                self.assertNotIn("reintroduced", data)
            else:
                self.assertCountEqual(map(identity, data["transient"]), transient)
                self.assertCountEqual(map(identity, data["reintroduced"]), reintroduced)

    def test_rollbacks_gaps_and_net_changes(self):
        base = Build(V1, direct=True)
        indirect = Build(V1)
        upgrade = Build(V2)
        mirror = Build(COPY)
        altered = Build(COPY, checksum="b")
        detached = Build(V1, island=True)
        cases = [
            [base, base],
            [indirect, detached, indirect],
            [base, indirect, upgrade, mirror, mirror, altered, mirror, upgrade, indirect, base],
            [indirect, upgrade, mirror, upgrade, altered],
            [base, Build(V2, direct=True), detached, detached, mirror, Build(COPY, direct=True)],
            [mirror, altered, altered],
        ]
        for i, builds in enumerate(cases):
            for root in (None, "app"):
                with self.subTest(case=i, root=root):
                    self.check_sequence(builds, root)
