"""Exact identity timelines and output controls across real CLI launches."""

import gc
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch
import weakref

from lockpaths.history import history
from lockpaths.lifetimes import Presence
from lockpaths.model import InputError, Lockfile
from tools.benchmark_history import graph


ROOT = Path(__file__).resolve().parents[1]
FIRST, TRIAL, LAST = (f"examples/{name}.lock" for name in ("before", "trial", "after"))
DEFAULT = FIRST, TRIAL, LAST


class BuildLifetimeTests(unittest.TestCase):
    def command(self, *args, files=DEFAULT, status=0, raw=False, data=None):
        argv = [sys.executable, "-B", "-S", "-m", "lockpaths", "history", *files,
                "--root", "app", *args]
        result = subprocess.run(argv if raw else [*argv, "--json"], cwd=ROOT, input=data,
                                timeout=40, capture_output=True)
        self.assertEqual(result.returncode, status, (result.stderr, result.stdout[:500]))
        if status == 2:
            self.assertFalse(result.stdout)
            self.assertNotIn(b"Traceback", result.stderr)
            return result.stderr.decode()
        self.assertFalse(result.stderr)
        return result.stdout.decode() if raw else json.loads(result.stdout)

    def test_counts_reconcile_with_adjacent_comparisons(self):
        report = self.command("--lifetimes", "--limit", "all", "--exit-code", status=1)
        self.assertNotIn("transient", report)
        self.assertNotIn("reintroduced", report)
        view = report["lifetimes"]
        self.assertIsNone(view["limit"])
        for section, prefix in (("packages", ""), ("edges", "edges_")):
            group = view[section]
            self.assertEqual(group["additions"], report["totals"][prefix + "added"])
            self.assertEqual(group["removals"], report["totals"][prefix + "removed"])
            self.assertEqual(group["total"], sum(group["counts"].values()))
            self.assertEqual(group["total"], len(group["rows"]))
        self.assertEqual(view["packages"]["reintroduced"], report["reintroduced_count"])
        self.assertEqual(view["packages"]["counts"]["transient"], report["transient_count"])
        self.assertEqual([r["package"]["name"] for r in view["packages"]["rows"][:3]],
                         ["export", "codec", "probe"])

    def test_filtered_continuous_intervals_and_incident_links(self):
        report = self.command("--lifetimes", "--name", "export", "--name", "export",
                              "--trace", "codec", "--alias-sources")
        self.assertNotIn(".invalid", json.dumps(report))
        self.assertEqual(report["traces"][0]["name"], "codec")
        view = report["lifetimes"]
        self.assertEqual(view["names"], ["export"])
        self.assertEqual(view["packages"]["total"], 1)
        previous, following = {"first": 1, "last": 1}, {"first": 3, "last": 3}
        package = view["packages"]["rows"][0]
        self.assertEqual(package["spans"], [previous, following])
        self.assertTrue(package["reintroduced"])
        self.assertEqual((package["state"], package["present"]), ("interrupted", 2))
        self.assertEqual(view["edges"]["total"], 5)
        self.assertEqual(view["edges"]["rows"][0]["spans"], package["spans"])
        for link in view["edges"]["rows"]:
            self.assertIn("export", (link["from"]["name"], link["to"]["name"]))
        pins = [r["to"]["source"] for r in view["edges"]["rows"] if r["to"]["name"] == "stamp"]
        self.assertEqual(set(pins), {"git+source-1", "git+source-2"})
        text = self.command("--lifetimes", "--name", "export", "--limit", "1", raw=True)
        self.assertIn("app@0.4.0 -> export@0.6.0  (interrupted)  builds 1, 3", text)
        self.assertIn("4 more (use --limit all)", text)

    def test_summary_does_not_expand_spans_or_change_scope(self):
        summary = self.command("--lifetimes", "--summary", "--name", "no_such_package",
                               "--exit-code", status=1)
        self.assertEqual(summary["lifetimes"]["packages"]["total"], 0)
        self.assertEqual(summary["lifetimes"]["edges"]["total"], 0)
        self.assertTrue(summary["changed"])
        graphs = [Lockfile.load(ROOT / file) for file in DEFAULT]
        with patch.object(Presence, "row", side_effect=AssertionError("summary rendered a span")):
            summary = history(graphs, "app", lifetimes=True, summary=True)["lifetimes"]
        self.assertEqual(summary["limit"], 0)
        limited = history(graphs, "app", lifetimes=True, limit=1)["lifetimes"]
        for section in ("packages", "edges"):
            self.assertFalse(summary[section]["rows"])
            self.assertEqual(summary[section]["omitted"], summary[section]["total"])
            self.assertEqual(len(limited[section]["rows"]), 1)
            self.assertEqual(summary[section]["counts"], limited[section]["counts"])

    def test_rollback_stdin_and_repeated_snapshots(self):
        files = (FIRST, FIRST, "-", FIRST, FIRST)
        result = self.command("--lifetimes", "--name", "codec", "--limit", "all", files=files,
                              data=(ROOT / LAST).read_bytes())
        self.assertTrue(result["returned_to_baseline"])
        codec = result["lifetimes"]["packages"]["rows"][0]
        self.assertEqual(codec["package"]["version"], "1.0.0")
        self.assertEqual(codec["spans"], [{"first": 1, "last": 2}, {"first": 4, "last": 5}])
        self.assertEqual(codec["present"], 4)
        self.assertEqual(result["snapshots"][2]["file"], "<stdin>")

    def test_temporary_and_reintroduced_links_with_persistent_packages(self):
        refs = []
        builds = [graph(30, both) for both in (False, True)]

        def source():
            for i in range(31):
                if i % 7 == 6:
                    gc.collect()
                    self.assertLessEqual(sum(ref() is not None for ref in refs), 3)
                item = Lockfile.from_bytes(builds[i % 2])
                refs.append(weakref.ref(item))
                yield item

        data = history(source(), "app", lifetimes=True, limit=3)
        section = data["lifetimes"]
        self.assertTrue(data["returned_to_baseline"])
        self.assertEqual(section["packages"]["counts"]["persistent"], 32)
        self.assertEqual(section["edges"]["counts"]["transient"], 30)
        self.assertEqual(section["edges"]["reintroduced"], 30)
        self.assertEqual(section["edges"]["additions"], 450)
        first = section["edges"]["rows"][0]
        self.assertEqual(first["present"], 15)
        self.assertEqual(first["spans"], [{"first": i, "last": i} for i in range(2, 31, 2)])

    def test_invalid_options(self):
        for options, phrase in (
            (("--limit", "1"), "requires --lifetimes"),
            (("--name", "codec"), "requires --lifetimes"),
            (("--lifetimes", "--name", "codec@1.0.0"), "bare package name"),
            (("--lifetimes", "--limit", "0"), "limit"),
            (("--lifetimes", "--limit", "5", "--summary"), "not allowed"),
        ):
            with self.subTest(options=options):
                self.assertIn(phrase, self.command(*options, status=2))
        with self.assertRaises(InputError):
            history([], lifetimes=True, limit=0)
