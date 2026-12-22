"""Check information boundaries and IDs when comparing saved build selections."""

from contextlib import closing
import csv
from io import StringIO
import sqlite3

from tests.test_build_snapshot import EXAMPLES, SERIES, HistoryCLICase


class HistoryPairTests(HistoryCLICase):
    def workspace(self):
        f = EXAMPLES / "workspace.lock"
        return self.save([f] * 3, "--root", "plugin", "--root-at", "2", "editor")

    def test_capture_boundaries_are_explicit_in_tables_traces_and_impact(self):
        path = self.workspace()
        for a, b, side in ((1, 2, "after"), (2, 1, "before")):
            pair = (path, "--from-history", a, b)
            records = self.cli("export", *pair)
            self.assertTrue(records["capture_relative"])
            self.assertEqual([r["package_id"] for r in records["rows"]], [1, 2, 3, 4])
            local = records["rows"][0]
            self.assertIsNone(local["source"])
            self.assertEqual(local[side + "_state"], "not_recorded")
            trace = self.cli("diff", *pair, "--trace", "plugin", "--trace", "plugin", "--impact")
            self.assertEqual(trace["traces"][0][side]["state"], "not_recorded")
            self.assertEqual(trace["partial_trace_context"], ["plugin"])
            other = "before" if side == "after" else "after"
            sites = trace["impact"][other]["sites"]["rows"]
            item, = (r for r in sites if r["package"]["name"] == "bridge")
            self.assertEqual(item["reasons"], ["left_capture" if a == 1 else "entered_capture"])
            text = self.cli("diff", *pair, "--impact", "--trace", "plugin", raw=True)
            self.assertNotIn("removed from file", text)
            self.assertNotIn("added to file", text)
            self.assertIn("not recorded", text)
        # One graph is restored exactly despite both adjacent scope changes.
        for a, b in ((1, 3), (3, 1), (2, 2)):
            data = self.cli("diff", path, "--from-history", a, b, "--exit-code")
            self.assertFalse(data["changed"])
        changed = self.cli("diff", path, "--from-history", "1", "2", "--exit-code", code=1)
        self.assertTrue(changed["changed"])

    def test_narrowed_capture_preserves_known_outside_ids(self):
        path = self.save(SERIES, "--root", "app")
        pair = (path, "--from-history", "1", "2", "--root", "preview", "--after-root", "capture")
        table = self.cli("export", *pair)
        capture, = (r for r in table["rows"] if r["name"] == "capture")
        self.assertEqual(capture["before_state"], "outside_scope")
        data = self.cli("diff", *pair, "--trace", "capture", "--trace", "probe")
        self.assertEqual(data["traces"][0]["before"]["state"], "outside_scope")
        self.assertEqual(data["traces"][1]["before"]["state"], "not_recorded")
        self.assertEqual(data["traces"][1]["after"]["state"], "outside_scope")
        self.assertEqual(data["selected_roots"]["before"]["name"], "app")
        self.assertEqual(data["before"]["root"]["name"], "preview")

    def test_full_capture_can_establish_absence(self):
        path = self.save()
        pair = (path, "--from-history", "1", "2")
        reply = self.cli("diff", *pair, "--trace", "probe", "--impact")
        self.assertFalse(reply["capture_relative"])
        self.assertEqual(reply["traces"][0]["before"]["state"], "absent")
        self.assertNotIn("partial_trace_context", reply)
        self.assertIn("added to file", self.cli("diff", *pair, "--impact", raw=True))
        self.assertIn("requires --root", self.cli("path-diff", *pair, "--target", "bits", error=True))

    def test_stable_aliases_and_identifiers_are_shared_across_output_modes(self):
        path = self.save(SERIES, "--root", "app", "--alias-sources")
        before = path.read_bytes()
        pair = (path, "--from-history", "3", "2", "--alias-sources")
        rows = list(csv.DictReader(StringIO(self.cli("export", *pair, raw=True))))
        stamp, = (r for r in rows if r["name"] == "stamp")
        self.assertEqual((stamp["package_id"], stamp["source"]), ("11", "git+source-2"))
        for command, options in (
            ("diff", ["--summary"]), ("diff", ["--markdown"]),
            ("workspace-diff", ["--root", "capture", "--root", "preview", "--markdown"]),
            ("path-diff", ["--target", "bits", "--markdown"]),
            ("graph-diff", ["--context", "all"]),
        ):
            text = self.cli(command, *pair, *options, raw=True)
            self.assertIn("build 3 to build 2", text)
            self.assertNotIn("https://", text)
            self.assertNotIn("aliases apply only to this comparison", text)
        self.assertEqual(path.read_bytes(), before)

    def test_reject_ambiguous_pair_sources_and_invalid_indexes(self):
        path = self.save()
        for command, flags in (
            ("diff", ("--from-bundle",)), ("diff", ("--from-history", 2, 3)),
            ("export", ("--snapshot", "after")), ("export", ("--build", 1)),
            ("export", ("--compare", SERIES[2])), ("export", ("--from-bundle",)),
        ):
            self.cli(command, path, "--from-history", 1, 2, *flags, error=True)
        self.cli("diff", path, SERIES[2], "--from-history", 1, 2, error=True)
        self.cli("diff", "-", "--from-history", 1, 2, error=True)
        self.cli("diff", path, "--from-history", 2, error=True)
        for bad in ("0", "-1", "1.0", "9" * 5000, "4"):
            self.cli("diff", path, "--from-history", 2, bad, "--alias-sources", error=True)

    def test_wrong_transition_metrics_are_never_used_to_compare_graphs(self):
        path = self.workspace()
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("UPDATE snapshots SET added=100 WHERE snapshot_id=2")
        pair = (path, "--from-history", 1, 2)
        self.assertEqual(self.cli("diff", *pair)["counts"]["added"], 1)
        # A modified graph fails even in CSV mode before a header is emitted.
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("UPDATE snapshots SET edges=10 WHERE snapshot_id=2")
        self.assertIn("edge count", self.cli("export", *pair, error=True, raw=True))
        self.assertFalse(self.cli("diff", path, "--from-history", 1, 3)["changed"])
