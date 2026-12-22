"""Verify impact route pagination by walking forward from every possible consumer."""

from contextlib import redirect_stderr, redirect_stdout
from io import BytesIO, StringIO, TextIOWrapper
import json
import unittest
from unittest.mock import patch

from lockpaths.cli import main


# Index order agrees with package order, including bridge 2 before bridge 10.
NAMES = ("app", "away", "bridge", "bridge", "direct", "gateway", "helper", "idle", "sink", "worker")
REGISTRY = "registry+https://packages.invalid/index"
IDS = [{"name": name, "version": {2: "2.0.0", 3: "10.0.0"}.get(i, "1.0.0"),
        "source": REGISTRY if i in (2, 3, 6, 8) else None} for i, name in enumerate(NAMES)]
TARGET = 8
GRAPH = {
    0: (7, 6, 5), 1: (0,), 2: (8,), 3: (8,), 4: (8,),
    5: (6, 4, 3, 2), 6: (5, 3, 2), 7: (), 8: (8, 4), 9: (6, 5),
}


def fixture():
    lines = ["version = 4"]
    for node, children in reversed(GRAPH.items()):
        lines.append("[[package]]")
        lines.extend(f"{k} = {json.dumps(v)}" for k, v in IDS[node].items() if v is not None)
        refs = [f"{NAMES[p]} {IDS[p]['version']}" for p in children]
        lines.append(f"dependencies = {json.dumps(refs)}")
    return "\n".join(lines).encode()


def walks(origin):
    pending = [(origin,)]
    while pending:
        path = pending.pop()
        yield path
        pending.extend((*path, p) for p in GRAPH[path[-1]] if p not in path)


def enumerate_routes(root):
    scope = set(GRAPH) if root is None else {p[-1] for p in walks(root)}
    entries = scope - {q for p in scope for q in GRAPH[p]}
    shortest = {}
    for source in scope - {TARGET}:
        paths = [p for p in walks(source) if p[-1] == TARGET]
        if paths:
            size = min(map(len, paths))
            shortest[source] = sorted(p for p in paths if len(p) == size)
    return entries, shortest


class ImpactRoutesOracleTests(unittest.TestCase):
    def cli(self, options, offset, limit):
        out, err = StringIO(), StringIO()
        with TextIOWrapper(BytesIO(fixture()), encoding="utf-8") as stream:
            with patch("sys.stdin", stream), redirect_stdout(out), redirect_stderr(err):
                status = main(["impact", "-", "sink", *options, "--offset", str(offset),
                               "--limit", str(limit), "--json"])
        self.assertEqual(status, 0, err.getvalue())
        return json.loads(out.getvalue())

    def check(self, root, mode):
        entries, shortest = enumerate_routes(root)
        options = [] if root is None else ["--root", NAMES[root]]
        chosen = (6, 0, 5)  # Deliberately different from report order.
        if mode == "selected":
            for p in chosen:
                options.extend(["--consumer", NAMES[p]])
        else:
            options.extend(["--routes", mode])
        selected = {"local": {i for i in shortest if IDS[i]["source"] is None},
                    "all": set(shortest), "entries": entries, "selected": set(chosen)}[mode]
        routes, starts = [], {}
        for p in sorted(selected.intersection(shortest), key=lambda i: (len(shortest[i][0]), i)):
            starts[p] = str(len(routes))
            routes.extend([[IDS[q] for q in path] for path in shortest[p]])

        for offset, limit in ((0, 100), (0, 2), (1, 3), (len(routes), 1), (len(routes) + 3, 2)):
            with self.subTest(root=root, mode=mode, offset=offset, limit=limit):
                data = self.cli(options, offset, limit)
                end = offset + limit
                self.assertEqual(data["paths"], routes[offset:end])
                self.assertIs(data["truncated"], end < len(routes))
                page = data["route_page"]
                self.assertEqual(page["origins"], mode)
                self.assertEqual(page["consumer_count"], len(starts))
                self.assertEqual(page["shortest_count"], str(len(routes)))
                self.assertEqual(page["offset"], str(offset))
                self.assertEqual(page["next_offset"], str(end) if end < len(routes) else None)
                for key in ("direct", "transitive"):
                    expected = [p for p, paths in shortest.items() if (len(paths[0]) == 2) == (key == "direct")]
                    seen = []
                    for row in data[key]:
                        p = IDS.index({field: row[field] for field in IDS[0]})
                        seen.append(p)
                        self.assertEqual(row["distance"], len(shortest[p][0]) - 1)
                        self.assertEqual(row["shortest_count"], str(len(shortest[p])))
                        self.assertEqual(row["path_offset"], starts.get(p))
                    self.assertCountEqual(seen, expected)

    def test_whole_graph_and_explicit_consumers(self):
        for mode in ("local", "entries", "all", "selected"):
            self.check(None, mode)

    def test_scoped_entries_and_closed_cycle(self):
        self.check(0, "entries")  # The predecessor of app is outside this scope.
        self.check(5, "entries")  # Every member of this closure has a predecessor.
        self.check(0, "all")
