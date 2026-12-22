"""Compare arbitrary saved history pairs with reports from the two original files."""

from contextlib import closing, redirect_stderr, redirect_stdout
import csv
from io import StringIO
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from lockpaths.cli import main


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
APP = ("--root", "app")
QUERIES = (
    ("diff", "--review", "--trace", "codec"),
    ("diff", "--order", "--trace", "codec"),
    ("chain-diff", "--kind", "lost", "--explain"),
    ("chain-diff", "--kind", "retained", "--limit", "1"),
    ("chain-diff", "--kind", "gained"),
    ("graph-diff", "--context", "1"),
    ("path-diff", *APP, "--target", "bits", "--kind", "lost"),
    ("workspace-diff", "--root", "capture", "--root", "preview", "--trace", "bits"),
)


class HistoryPairOracleTests(unittest.TestCase):
    def cli(self, *args, as_csv=False):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            status = main([*map(str, args), *([] if as_csv else ["--json"])])
        self.assertEqual(status, 0, (args, err.getvalue()))
        self.assertFalse(err.getvalue())
        return out.getvalue() if as_csv else json.loads(out.getvalue())

    def capture(self, builds, *flags):
        folder = self.enterContext(TemporaryDirectory())
        self.db = Path(folder).resolve() / "saved builds.sqlite"
        self.files = [EXAMPLES / f"{name}.lock" for name in builds]
        self.aliased = "--alias-sources" in flags
        self.cli("history", *self.files, "--database", self.db, *flags)
        with closing(sqlite3.connect(self.db.as_uri() + "?mode=ro", uri=True)) as conn:
            self.ids = {(n, v, s): i for i, n, v, s in
                        conn.execute("SELECT package_id, name, version, source FROM packages")}

    def compare(self, pair, command, *options, implicit=(), remap=None):
        i, j = pair
        old, new = self.files[i - 1], self.files[j - 1]
        separator = ["--compare"] if command == "export" else []
        raw = [command, old, *separator, new, *implicit, *options]
        archived = [command, self.db, "--from-history", i, j, *options]
        expected = self.cli(*raw, *(["--alias-sources"] if self.aliased else []))
        if command == "export":
            # Pair-local numbers can be sparse in the three-build ID space.
            if expected["table"] == "packages":
                original = expected["rows"]
                if "--alias-sources" in options and not self.aliased:
                    # Recover the raw identities before applying query-time aliases.
                    original = self.cli(*(arg for arg in raw if arg != "--alias-sources"))["rows"]
                for row in original:
                    identity = row["name"], row["version"], row["source"]
                    remap[row["package_id"]] = self.ids[identity]
            for side in ("before", "after"):
                key = expected[side]["root_id"]
                if key is not None:
                    expected[side]["root_id"] = remap[key]
            for row in expected["rows"]:
                for field in ("package_id", "dependent_id", "dependency_id"):
                    if field in row:
                        row[field] = remap[row[field]]
            reader = csv.DictReader(StringIO(self.cli(*archived, as_csv=True)))
            self.assertEqual(reader.fieldnames, expected["columns"])
            self.assertEqual(list(reader), [
                {key: "" if val is None else str(val) for key, val in row.items()}
                for row in expected["rows"]
            ])

        actual = self.cli(*archived)
        self.assertIs(actual["from_history"], True)
        self.assertEqual((actual["before_build"], actual["after_build"]), pair)
        self.assertEqual(actual["build_count"], len(self.files))
        self.assertEqual({key: actual[key] for key in expected}, expected)

    def test_full_histories_in_both_directions_and_equal_builds(self):
        # Both endpoint builds together cover the entire source vocabulary.
        # Trial has only one registry, so its standalone aliases also agree.
        for flags in ((), ("--alias-sources",)):
            self.capture(("before", "trial", "after"), *flags)
            for pair in ((1, 3), (3, 1), (2, 2)):
                for query in QUERIES:
                    with self.subTest(pair=pair, command=query[0], flags=flags):
                        self.compare(pair, *query)
                with self.subTest(pair=pair, command="export", flags=flags):
                    remap = {}
                    for table in ("packages", "edges"):
                        self.compare(pair, "export", *APP, "--table", table, remap=remap)
                    self.assertTrue(any(p != q for p, q in remap.items()))

    def test_query_aliases_on_an_unaliased_history(self):
        self.capture(("before", "trial", "after"))
        for query in QUERIES:
            with self.subTest(command=query[0]):
                self.compare((3, 2), *query, "--alias-sources")
        remap = {}
        for table in ("packages", "edges"):
            self.compare((3, 2), "export", *APP, "--table", table, "--alias-sources", remap=remap)

    def test_saved_remapped_roots(self):
        self.capture(("suite", "suite-next", "suite"), "--root", "desktop", "--root-at", "2", "client")
        for pair, old, new in (((1, 2), "desktop", "client"), ((2, 3), "client", "desktop")):
            implicit = ("--root", old, "--after-root", new)
            for query in (("diff", "--summary"), ("graph-diff", "--context", "all"),
                          ("path-diff", "--target", "bytes", "--kind", "retained")):
                with self.subTest(pair=pair, command=query[0]):
                    self.compare(pair, *query, implicit=implicit)
