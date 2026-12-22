"""Check each verified ancestor against its direct child's SQLite selections."""

from contextlib import closing, redirect_stderr, redirect_stdout
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from shutil import copyfile
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from lockpaths.cli import main


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
FIRST = (2, 1, 2, 3)
SECOND = (2, 1, 4, 1, 4)  # Parent position 3 must still be checked against its own source.


def facts(path):
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        roots = [row[0] for row in db.execute("SELECT root_id FROM snapshots ORDER BY snapshot_id")]
        aliased, = db.execute("SELECT sources_aliased FROM metadata").fetchone()
    return roots, bool(aliased)


class AgainstOracleTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory())).resolve()

    def cli(self, *args, status=0):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main([*map(str, args), "--json"])
        self.assertEqual(code, status, (args, err.getvalue()))
        if status:
            self.assertEqual(out.getvalue(), "")
            self.assertTrue(err.getvalue().strip())
            return
        self.assertFalse(err.getvalue())
        return json.loads(out.getvalue())

    def chain(self, alias):
        original, parent, child = (self.folder / f"{s}.sqlite" for s in ("raw", "parent", "child"))
        inputs = [EXAMPLES / f"review-{s}.lock" for s in ("before", "after", "before")]
        self.cli("history", *inputs, "--root", "app", "--database", original)
        for src, dest, order, position in ((original, parent, FIRST, 2), (parent, child, SECOND, 4)):
            selection = [arg for n in order for arg in ("--build", n)]
            flags = ["--alias-sources"] if dest == parent and alias else []
            self.cli("history", src, "--from-history", *selection, "--root-at", position, "renderer",
                     *flags, "--database", dest)
        return child, parent, original

    def verify(self, child, *sources, status=0):
        flags = [arg for path in sources for arg in ("--against", path)]
        return self.cli("verify", child, "--history", *flags, status=status)

    def check_receipt(self, child, ancestors, generations):
        roots, aliased = facts(child)
        checks = []
        for path, selection in ancestors:
            previous, already_aliased = facts(path)
            checks.append({
                "sha256": sha256(path.read_bytes()).hexdigest(),
                "builds_checked": len(roots),
                "narrowed_builds": sum(a != previous[i - 1] for a, i in zip(roots, selection, strict=True)),
                "aliasing_applied": aliased and not already_aliased,
            })
            # Every earlier source is compared with its entire immediate child.
            # Composed mappings from the final output omit unselected intermediate evidence.
            roots, aliased = previous, already_aliased
        data = self.verify(child, *(path for path, _ in ancestors))
        self.assertIs(data["consistent"], True)
        self.assertEqual(data["lineage_count"], generations)
        self.assertEqual(data["verified_generations"], len(ancestors))
        self.assertEqual([{k: row[k] for k in checks[0]} for row in data["source_checks"]], checks)
        return data["source_checks"]

    def test_aliasing_narrowing_and_partial_or_full_chain(self):
        child, parent, original = self.chain(alias=True)
        self.check_receipt(parent, [(original, FIRST)], 1)
        self.check_receipt(child, [(parent, SECOND)], 2)
        checks = self.check_receipt(child, [(parent, SECOND), (original, FIRST)], 2)
        self.assertEqual([r["builds_checked"] for r in checks], [5, 4])
        self.assertEqual([r["narrowed_builds"] for r in checks], [1, 1])
        # A genuine ancestor at the wrong generation cannot substitute for its child.
        self.verify(child, original, status=2)
        self.verify(child, parent, parent, status=2)

    def test_internally_consistent_child_disagrees_with_parent(self):
        child, parent, original = self.chain(alias=False)
        self.check_receipt(child, [(parent, SECOND), (original, FIRST)], 2)
        altered = self.folder / "altered copy.sqlite"
        copyfile(child, altered)
        with closing(sqlite3.connect(altered)) as db, db:
            # Keep every checksum transition intact while changing the recorded content.
            changed = db.execute("UPDATE memberships SET checksum=? WHERE checksum=?",
                                 ("c" * 64, "a" * 64)).rowcount
            self.assertGreater(changed, 0)
        self.assertIs(self.verify(altered)["consistent"], True)
        self.verify(altered, parent, status=2)
        self.check_receipt(child, [(parent, SECOND)], 2)
