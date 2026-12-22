"""Save selected histories without losing aliases or the origin of each build."""

from contextlib import closing
from hashlib import sha256
import sqlite3
from unittest.mock import patch

from tests.test_build_snapshot import EXAMPLES, SERIES, HistoryCLICase


class ProjectionTests(HistoryCLICase):
    def project(self, source, destination, *args, order=(3, 2, 3), **options):
        selection = [v for i in order for v in ("--build", i)]
        return self.cli("history", source, "--from-history", *selection, *args,
                        "--database", destination, **options)

    def test_replay_help_names_defaults_and_origin_details(self):
        import argparse
        from lockpaths.cli import parser

        commands = next(a.choices for a in parser()._actions if isinstance(a, argparse._SubParsersAction))
        view = " ".join(commands["history"].format_help().split())
        self.assertIn("saved roots if present", view)
        self.assertIn("source positions", view)
        show = " ".join(commands["verify"].format_help().split())
        self.assertIn("source history mappings and digests", show)

    def test_per_position_narrowing_recomputes_the_saved_closure(self):
        source = self.save(SERIES, "--root", "app")
        projected = self.folder / "focused.sqlite"
        selection = self.project(source, projected, "--root-at", 2, "preview", "--alias-sources",
                                 "--exit-code", code=1)
        self.assertTrue(selection["returned_to_baseline"])
        self.assertNotIn(b".invalid", projected.read_bytes())
        self.assertEqual(selection["lineage"][0]["sha256"], sha256(source.read_bytes()).hexdigest())
        self.assertFalse(selection["lineage"][0]["sources_aliased"])
        result = self.cli("verify", projected, "--history", "--list-builds")
        self.assertEqual([r["root"]["name"] for r in result["builds"]], ["app", "preview", "app"])
        self.assertEqual([r["packages"] for r in result["builds"]], [7, 5, 7])
        self.assertTrue(result["database_sources_aliased"])
        self.assertEqual(result["lineage"], selection["lineage"])
        self.assertNotIn("lineage", self.cli("verify", projected, "--history"))
        self.cli("stats", projected, "--build", 2, "--root", "app", error=True)
        self.assertEqual(self.cli("why", projected, "probe", "--build", 2)["distance"], 1)

    def test_complete_replay_works_without_any_original_file_at_read_time(self):
        f = EXAMPLES / "workspace.lock"
        source = self.save([f] * 3, "--root", "plugin", "--root-at", 2, "editor")
        result = self.folder / "all.db"
        receipt = self.project(source, result, order=())
        self.assertEqual(receipt["lineage"][0]["source_builds"], [1, 2, 3])
        # Only the saved output is needed, even when queried from another directory.
        detached = self.folder / "standalone"
        detached.mkdir()
        copy = detached / "copy.db"
        copy.write_bytes(result.read_bytes())
        with patch("lockpaths.history_lineage.file_digest", side_effect=AssertionError("unexpected read")):
            listed = self.cli("verify", copy, "--history", "--list-builds")
        self.assertFalse(listed["database_sources_aliased"])
        self.assertEqual(listed["lineage_count"], 1)
        self.assertIn("Source 1 | builds 1, 2, 3", self.cli("verify", copy, "--history", "--list-builds", raw=True))

    def test_third_generation_position_composition_and_aliased_ids(self):
        paths = [self.save(SERIES, "--root", "app", "--alias-sources")]
        for i, order in enumerate(((2, 3, 2, 1), (3, 1, 2), (3, 3, 1, 2))):
            dest = self.folder / f"saved-{i}.db"
            result = self.project(paths[-1], dest, order=order)
            self.assertTrue(result["sources_aliased"])
            paths.append(dest)
        detail = self.cli("verify", paths[-1], "--history", "--list-builds")
        self.assertEqual(detail["lineage_count"], 3)
        self.assertEqual([r["source_builds"] for r in detail["lineage"]],
                         [[3, 3, 1, 2], [2, 2, 3, 1], [3, 3, 2, 2]])
        self.assertEqual([r["sha256"] for r in detail["lineage"]],
                         [sha256(p.read_bytes()).hexdigest() for p in paths[-2::-1]])
        self.assertIn("11,stamp,0.3.0,git,git+source-2,", self.cli(
            "export", paths[-1], "--build", 1, "--alias-sources", raw=True))

    def test_exclusive_destination_and_no_partial_output_on_failure(self):
        source = self.save(SERIES, "--root", "app")
        content = source.read_bytes()
        self.assertIn("exists", self.project(source, source, error=True))
        dest = self.folder / "next.db"
        self.project(source, dest, "--root-at", 2, "absent", error=True)
        self.assertFalse(dest.exists())
        self.project(source, dest, order=(1, 4), error=True)
        self.assertFalse(dest.exists())
        self.project(source, dest, "--summary", error=True)
        self.assertFalse(dest.exists())
        sidecar = self.folder / "next.db-wal"
        sidecar.write_bytes(b"existing")
        self.assertIn("sidecar", self.project(source, dest, error=True))
        self.assertEqual(source.read_bytes(), content)
        self.assertEqual(sidecar.read_bytes(), b"existing")

    def test_inconsistent_lineage_blocks_verification_and_further_export(self):
        a = self.save(SERIES, "--root", "app", "--alias-sources")
        b, c = self.folder / "b.db", self.folder / "c.db"
        self.project(a, b)
        self.project(b, c, order=(1, 1, 2))
        cases = (
            "UPDATE history_sources SET sha256=replace(printf('%064d',0),'0','z') WHERE generation=1",
            "UPDATE history_sources SET history_version='unknown' WHERE generation=2",
            "UPDATE history_sources SET sources_aliased=0 WHERE generation=1",
            "UPDATE source_builds SET source_build=4 WHERE generation=1 AND snapshot_id=1",
            "UPDATE source_builds SET source_build=1 WHERE generation=2 AND snapshot_id=2",
            "UPDATE source_builds SET snapshot_id=99 WHERE generation=1 AND snapshot_id=2",
        )
        for i, sql in enumerate(cases):
            with self.subTest(sql=sql):
                bad, output = self.folder / f"bad-{i}.db", self.folder / f"out-{i}.db"
                bad.write_bytes(c.read_bytes())
                with closing(sqlite3.connect(bad)) as db, db:
                    db.execute("PRAGMA foreign_keys=OFF")
                    self.assertEqual(db.execute(sql).rowcount, 1)
                before = bad.read_bytes()
                self.cli("verify", bad, "--history", "--list-builds", error=True)
                self.project(bad, output, error=True)
                self.assertFalse(output.exists())
                self.assertEqual(bad.read_bytes(), before)
