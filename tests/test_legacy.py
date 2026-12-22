"""Cross-format comparisons of recorded text. All fixtures are synthetic."""

import json
import subprocess
import sys
import unittest
from pathlib import Path

from lockpaths.model import InputError, Lockfile
from lockpaths.reports import diff

ROOT = Path(__file__).resolve().parents[1]
LEGACY = "examples/legacy.lock"
MODERN = "examples/modern.lock"
SRC = "git+https://source.invalid/lib?branch=topic"


def snapshot(values, *sources, **row):
    packages = [
        dict(name="lib", version="1.2.0", **({"source": src} if src else {}), **row)
        for src in sources
    ]
    return Lockfile({"package": packages, "metadata": values})


def key(source):
    return f"checksum lib 1.2.0 ({source})"


class MetadataTests(unittest.TestCase):
    def test_full_source_and_version_are_required(self):
        graph = snapshot({
            key("registry+a"): "one", key("registry+b"): "two",
            "checksum lib 1.3.0 (registry+a)": "wrong",
            "checksum lib 1.2.0": "wrong",
            "checksum lib 1.2.0 (local)": "wrong",
            "checksum lib": 12, "other": {"some": "metadata"},
        }, "registry+b", None, "registry+a")
        self.assertEqual({p.source: c for p, c in graph.checksums.items()},
                         {"registry+a": "one", "registry+b": "two", None: None})

    def test_specificity_of_row_exact_and_unpinned_git(self):
        src = SRC + "#aa"
        base = {key(SRC): "fallback"}
        precise = {**base, key(src): "precise"}
        other_query = {key(SRC + "-other"): "different"}
        for metadata, override, expected in [
            (base, {}, "fallback"), (precise, {}, "precise"),
            (precise, {"checksum": "inline"}, "inline"),
            ({key(src): "<none>", **base}, {}, None),
            ({key(src): "bad\nvalue"}, {"checksum": "inline"}, "inline"),
            ({key(SRC + "#bb"): "other"}, {}, None), (other_query, {}, None),
        ]:
            with self.subTest(metadata=metadata, override=override):
                graph = snapshot(metadata, src, **override)
                self.assertEqual(graph.checksums[graph.select("lib")], expected)

    def test_ambiguous_abbreviation_never_guesses_a_pin(self):
        first, second = SRC + "#first", SRC + "#second"
        graph = snapshot({key(SRC): "ambiguous", key(second): "only-second"},
                         first, second)
        self.assertEqual({p.source: c for p, c in graph.checksums.items()},
                         {first: None, second: "only-second"})

    def test_unrelated_entries_ignored_and_effective_values_checked(self):
        for ignored in (17, [], {"unrelated": []}, {key("registry+other"): 2}):
            self.assertEqual(list(snapshot(ignored, SRC).checksums.values()), [None])
        for bad in (42, [], "", "not\nprintable"):
            with self.subTest(value=bad), self.assertRaisesRegex(InputError, "checksum"):
                snapshot({key(SRC): bad}, SRC)

    def test_field_change_only_affects_matching_identity(self):
        old = Lockfile.load(ROOT / LEGACY)
        new = Lockfile.from_bytes((ROOT / MODERN).read_bytes().replace(
            b"synthetic-value-42", b"edited-value"))
        report = diff(old, new, old.root(None), new.root(None))
        self.assertEqual(report["counts"]["checksum_changes"], 1)
        self.assertEqual(sum(report["counts"].values()), 1)
        self.assertEqual(report["checksum_changes"][0]["before"], "synthetic-value-42")
        self.assertEqual(report["checksum_changes"][0]["after"], "edited-value")

    def test_equivalent_snapshots_roundtrip_through_cli(self):
        for left, right in ((MODERN, LEGACY), (LEGACY, MODERN)):
            args = [sys.executable, "-B", "-S", "-m", "lockpaths", "diff", left, right,
                    "--json", "--alias-sources", "--exit-code", "--root", "desk",
                    "--trace", "filter", "--trace", "theme"]
            proc = subprocess.run(args, cwd=ROOT, capture_output=True, timeout=10)
            self.assertEqual(proc.returncode, 0, (proc.stdout, proc.stderr))
            self.assertEqual(proc.stderr, b"")
            self.assertNotIn(b".invalid", proc.stdout)
            report = json.loads(proc.stdout)
            self.assertFalse(report["changed"])
            for trace in report["traces"]:
                for side in ("before", "after"):
                    value = trace[side]["packages"][0]["checksum"]
                    self.assertEqual(value, "synthetic-value-42" if trace["name"] == "filter"
                                     else None)
