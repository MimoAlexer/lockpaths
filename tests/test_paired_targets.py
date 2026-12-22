"""CLI acceptance for explicit endpoint comparisons across version or pin changes."""

from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest

from lockpaths.cli import main
from lockpaths.comparison import Comparison
from lockpaths.consumer_diff import consumer_diff
from lockpaths.model import InputError, Lockfile
from lockpaths.path_diff import path_diff
from tools.benchmark_paths import layered_graph

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
PAIR = (EXAMPLES / "before.lock", EXAMPLES / "after.lock")
ROOTED = (*PAIR, "--root", "app")
CODEC = ("--target", "codec@1.0.0", "--after-target", "codec@2.0.0")


class PairedTargetTests(unittest.TestCase):
    def invoke(self, *args, code=0):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            try:
                status = main(list(map(str, args)))
            except SystemExit as stop:
                status = stop.code
        self.assertEqual(status, code, (out.getvalue(), err.getvalue()))
        if code == 2:
            self.assertFalse(out.getvalue())
            self.assertNotIn("Traceback", err.getvalue())
            return err.getvalue()
        self.assertFalse(err.getvalue())
        return out.getvalue()

    def query(self, *args, code=0):
        return json.loads(self.invoke("path-diff", *args, "--json", code=code))

    def test_paired_version_transition_and_raw_controls(self):
        data = self.query(*ROOTED, *CODEC, "--kind", "retained", "--offset", 1,
                          "--alias-sources", "--exit-code", code=1)
        self.assertEqual(data["state"], "expanded")
        self.assertTrue(data["target_changed"])
        self.assertTrue(data["changed"])
        self.assertEqual([data[k] for k in ("lost", "retained", "gained")], ["0", "2", "1"])
        self.assertEqual(data["target"]["version"], "1.0.0")
        self.assertEqual(data["after_target"]["version"], "2.0.0")
        self.assertEqual(data["paths"][0][-1], data["target"])
        self.assertEqual([p["name"] for p in data["paths"][0]], ["app", "export", "codec"])
        self.assertNotIn(".invalid", json.dumps(data))
        unpaired = self.query(*ROOTED, "--target", "codec@1.0.0")
        self.assertNotIn("after_target", unpaired)
        self.assertEqual(unpaired["state"], "removed")
        identical = self.query(*ROOTED, "--target", "bits", "--after-target", "bits")
        self.assertFalse(identical["target_changed"])
        self.assertTrue(identical["changed"])
        self.assertEqual(identical["state"], "shorter")

    def test_aligned_pin_change_uses_the_two_independent_scopes(self):
        # Both stamp pins have the same bare name and version. Explicit
        # endpoints disambiguate the union without exposing these source URLs.
        flags = ("--target", "stamp", "--after-target", "stamp", "--alias-sources",
                 "--kind", "retained", "--exit-code")
        for options in ((), ("--consumers", "all")):
            data = self.query(*ROOTED, *flags, *options)
            self.assertTrue(data["target_changed"])
            self.assertFalse(data["changed"])
            self.assertEqual(data["target"]["source"], "git+source-1")
            self.assertEqual(data["after_target"]["source"], "git+source-2")
            self.assertTrue(data["paths"])
        self.assertIn("ambiguous", self.invoke("path-diff", *ROOTED, "--target", "stamp", code=2))

    def test_explicit_target_must_resolve_on_its_own_side(self):
        errors = [
            ((*ROOTED, "--target", "absent", "--after-target", "bits"), "before target"),
            ((*ROOTED, "--target", "bits", "--after-target", "codec@1.0.0"), "after target"),
            ((*ROOTED, "--target", "codec", "--after-target", "codec"), "ambiguous"),
            ((*ROOTED, "--target", "app", "--after-target", "bits"), "scope"),
            ((*ROOTED, *CODEC, "--after-target", "bits"), "only once"),
            ((*PAIR, "--target", "absent", "--after-target", "bits", "--consumers", "local"),
             "before target"),
        ]
        for args, message in errors:
            with self.subTest(args=args):
                self.assertIn(message, self.invoke("path-diff", *args, code=2))
        hidden = self.invoke("path-diff", *ROOTED, "--target", "codec", "--after-target", "private",
                             "--alias-sources", code=2)
        self.assertNotIn("private", hidden)
        self.assertNotIn(".invalid", hidden)

    def test_out_of_scope_variants_do_not_offer_unusable_qualifiers(self):
        pair = (EXAMPLES / "coexist-before.lock", EXAMPLES / "coexist-after.lock")
        for mode in ((), ("--consumers", "all")):
            for side, old, new in (("after", "codec", "font"), ("before", "font", "codec")):
                message = self.invoke("path-diff", *pair, "--root", "editor", "--target", old,
                                      "--after-target", new, *mode, code=2)
                self.assertIn(f"{side} target: outside", message)
                self.assertNotIn("ambiguous", message)
                self.assertNotIn("font@", message)

    def test_saved_selection_and_markdown(self):
        with tempfile.TemporaryDirectory() as folder:
            saved = Path(folder) / "pair.zip"
            self.invoke("bundle", *ROOTED, "--output", saved, "--alias-sources")
            flags = (*CODEC, "--kind", "gained", "--consumers", "all")
            before = self.invoke("path-diff", *ROOTED, *flags, "--alias-sources", "--markdown")
            after = self.invoke("path-diff", saved, "--from-bundle", *flags, "--markdown")
            self.assertEqual(before, after)
            self.assertNotIn(".invalid", after)
            self.assertIn("Retained paths show the earlier target", after)
            for name in ("codec@1.0.0", "codec@2.0.0", "preview@0.2.0"):
                self.assertIn(name, after)
            page = self.query(saved, "--from-bundle", *flags, "--paths-only")
            self.assertEqual(page["gained"], "2")
            self.assertEqual(page["retained"], "4")
            self.assertEqual([path[-1] for path in page["paths"]], [page["after_target"]] * 2)

    def test_renamed_endpoints_preserve_exponential_ties(self):
        n = 256
        old = Lockfile.from_bytes(layered_graph(n))
        new = Lockfile.from_bytes(layered_graph(n).replace(b'"app"', b'"client"')
                                  .replace(b'"sink"', b'"target"'))
        delta = Comparison(old, new, old.select("app"), new.select("client"))
        options = dict(kind="retained", limit=1, after_target=new.select("target"))
        for fn, count in ((path_diff, 1 << n), (consumer_diff, 3 * (1 << n) - 2)):
            data = fn(delta, old.select("sink"), offset=count - 1, **options)
            self.assertFalse(data["changed"])
            self.assertTrue(data["target_changed"])
            self.assertEqual(data["retained"], str(count))
            self.assertIsNone(data["next_offset"])
            self.assertEqual(data["paths"][0][-1]["name"], "sink")
            with self.assertRaisesRegex(InputError, "after target"):
                fn(delta, old.select("sink"), after_target=old.select("sink"))
