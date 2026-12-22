"""Check shortest-set comparison counts, bounded rows and route-specific examples."""

import json
import subprocess
import sys
import unittest
from pathlib import Path

from lockpaths.model import InputError, Lockfile
from lockpaths.reports import diff
from tools.benchmark_paths import layered_graph

ROOT = Path(__file__).resolve().parents[1]
PAIR = ("examples/routes-before.lock", "examples/routes-after.lock")


class RouteChangeTests(unittest.TestCase):
    def invoke(self, *flags, pair=PAIR, stream=None, status=0, text=False):
        proc = subprocess.run([sys.executable, "-B", "-S", "-m", "lockpaths", "diff", *pair,
                               "--routes", *flags, *([] if text else ["--json"])],
                              cwd=ROOT, input=stream, capture_output=True, timeout=15)
        self.assertEqual(proc.returncode, status, (proc.stdout, proc.stderr))
        if status == 2:
            self.assertFalse(proc.stdout)
            self.assertTrue(proc.stderr)
            self.assertNotIn(b"Traceback", proc.stderr)
            return proc.stderr.decode()
        self.assertFalse(proc.stderr)
        return proc.stdout.decode() if text else json.loads(proc.stdout)

    def test_equal_count_change_uses_a_different_witness_from_normal_trace(self):
        args = ["--root", "studio", "--trace", "pixels", "--limit", "1", "--alias-sources"]
        data = self.invoke(*args, "--exit-code", status=1)
        self.assertNotIn(".invalid", json.dumps(data))
        view = data["routes"]
        self.assertEqual((view["changes"]["total"], view["changes"]["omitted"]), (6, 5))
        row, = view["changes"]["rows"]
        self.assertEqual(row["package"]["name"], "filter")
        self.assertEqual(row["state"], "rerouted")
        self.assertEqual(row["before"], {"distance": 2, "count": "2"})
        self.assertEqual(row["before"], row["after"])
        self.assertEqual((row["retained"], row["lost"], row["gained"]), ("1", "1", "1"))
        paths, = view["witnesses"]["rows"]
        self.assertEqual(paths["package"]["name"], "pixels")
        self.assertEqual(paths["lost"][1]["name"], "editor")
        self.assertEqual(paths["gained"][1]["name"], "export")
        for side in ("before", "after"):
            self.assertEqual(data["traces"][0][side]["packages"][0]["path"][1]["name"], "camera")
        text = self.invoke(*args, text=True)
        self.assertIn("5 more (use --limit all)", text)
        self.assertIn("lost  studio@1.0.0 -> editor@1.0.0", text)
        md = self.invoke(*args, "--markdown", text=True)
        self.assertIn("## Shortest route changes", md)
        self.assertIn("**Lost**", md)
        self.assertIn("**Rows omitted** 5", md)
        self.assertNotIn(".invalid", md)

    def test_route_example_limit_leaves_both_ordinary_traces(self):
        flags = ("--root", "studio", "--trace", "preview", "--trace", "metrics", "--limit", "1")
        output = self.invoke(*flags, "--markdown", text=True)
        self.assertIn("**Route examples omitted** 1", output)
        self.assertIn("## Trace `metrics`", output)
        self.assertIn("## Trace `preview`", output)
        self.assertIn("Route examples omitted: 1", self.invoke(*flags, text=True))

    def test_reversing_the_pair_swaps_lost_and_gained(self):
        args = ["--root", "studio", "--limit", "all", "--trace", "overlay", "--trace", "font"]
        forward = self.invoke(*args)["routes"]
        reverse = self.invoke(*args, pair=PAIR[::-1])["routes"]
        self.assertEqual(forward["counts"], {"shorter": 1, "longer": 1, "rerouted": 2,
                          "expanded": 1, "reduced": 1, "added": 0, "removed": 0, "unchanged": 3})
        self.assertIsNone(forward["limit"])
        for section in ("changes", "witnesses"):
            for a, b in zip(forward[section]["rows"], reverse[section]["rows"], strict=True):
                self.assertEqual(a["package"], b["package"])
                self.assertEqual((a["lost"], a["gained"]), (b["gained"], b["lost"]))
        font, overlay = forward["witnesses"]["rows"]
        self.assertIsNone(font["gained"])
        self.assertIsNone(overlay["lost"])

    def test_huge_route_sets_share_half_their_prefixes(self):
        layers = 512
        raw = layered_graph(layers)
        old, new = Lockfile.from_bytes(raw), Lockfile.from_bytes(raw.replace(b'"b0"', b'"z0"'))
        data = diff(old, new, old.select("app"), new.select("app"), routes=True, limit=None,
                    trace=["sink"])["routes"]
        row = next(r for r in data["changes"]["rows"] if r["package"]["name"] == "sink")
        self.assertEqual(row["before"]["count"], str(1 << layers))
        self.assertEqual(row["after"]["count"], str(1 << layers))
        for key in ("lost", "retained", "gained"):
            self.assertEqual(row[key], str(1 << (layers - 1)))
        witness, = data["witnesses"]["rows"]
        for key, start in (("lost", "b0"), ("gained", "z0")):
            expected = ["app", start, *(f"a{i}" for i in range(1, layers)), "sink"]
            self.assertEqual([p["name"] for p in witness[key]], expected)

    def test_longer_detour_does_not_change_shortest_sets_or_hide_global_status(self):
        original = (ROOT / PAIR[0]).read_bytes()
        modified = original.replace(b'["pixels"]', b'["pixels", "studio"]')
        data = self.invoke("--root", "studio", "--exit-code", pair=(PAIR[0], "-"),
                           stream=modified, status=1)
        self.assertEqual(data["counts"]["edges_added"], 1)
        self.assertTrue(data["changed"])
        self.assertEqual(data["routes"]["changes"]["total"], 0)
        self.assertEqual(data["routes"]["counts"]["unchanged"], 9)
        for options in ((), ("--markdown",)):
            output = self.invoke("--root", "studio", *options, pair=(PAIR[0], "-"),
                                 stream=modified, text=True)
            self.assertIn("All shortest dependency routes are unchanged.", output)

    def test_selection_required_and_modes_exclusive(self):
        self.assertIn("--routes requires --root", self.invoke(status=2))
        for extra in ("--summary", "--impact", "--review", "--by-branch"):
            self.assertIn("not allowed", self.invoke("--root", "studio", extra, status=2))
        graph = Lockfile.load(ROOT / PAIR[0])
        with self.assertRaisesRegex(InputError, "--root"):
            diff(graph, graph, None, None, routes=True)
