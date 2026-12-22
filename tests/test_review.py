"""Manual review sections, row budgets and unchanged global diff semantics."""

import json
from pathlib import Path
import subprocess
import sys
import unittest

from lockpaths.model import Lockfile
from lockpaths.reports import diff

ROOT = Path(__file__).resolve().parents[1]
BEFORE, AFTER = "examples/before.lock", "examples/after.lock"
REVIEW = ("examples/review-before.lock", "examples/review-after.lock")


class ReviewTests(unittest.TestCase):
    def cli(self, *args, text=False, code=0):
        proc = subprocess.run(
            [sys.executable, "-B", "-S", "-m", "lockpaths", "diff", *args,
             *([] if text else ["--json"])], cwd=ROOT, capture_output=True, encoding="utf-8",
            timeout=15,
        )
        self.assertEqual(proc.returncode, code, (proc.stdout, proc.stderr))
        if code == 2:
            self.assertFalse(proc.stdout)
            self.assertNotIn("Traceback", proc.stderr)
            return proc.stderr
        self.assertFalse(proc.stderr)
        return proc.stdout if text else json.loads(proc.stdout)

    def test_exact_counts_and_summary_remain_independent_of_review_limit(self):
        args = [BEFORE, AFTER, "--root", "app", "--trace", "stamp", "--alias-sources"]
        baseline = self.cli(*args, "--summary")
        data = self.cli(*args, "--review", "--limit", "1", "--exit-code", code=1)
        self.assertNotIn(".invalid", json.dumps(data))
        review = data.pop("review")
        self.assertEqual(data, baseline)
        self.assertEqual(review["limit"], 1)
        self.assertEqual(review["direct"]["rows"][0]["name"], "bits")
        self.assertEqual(review["duplicates"]["rows"][0]["state"], "resolved")
        self.assertEqual(review["sources"]["rows"][0]["after"][0]["source"], "git+source-2")
        self.assertEqual(review["roles"]["rows"][0]["before"], "transitive")
        self.assertEqual(review["packages"]["omitted"], 1)
        links = review["relationships"]
        self.assertEqual((links["total"], links["omitted"]), (5, 4))
        self.assertEqual(sum(links["counts"].values()), 5)
        text = self.cli(*args, "--review", "--limit", "1", text=True)
        self.assertIn("4 more (use --limit all)", text)
        self.assertIn("Trace stamp", text)

    def test_same_id_sets_with_changed_pairing(self):
        data = self.cli(*REVIEW, "--review", "--limit", "all")
        review = data["review"]
        self.assertIsNone(review["limit"])
        self.assertIsNone(review["direct"])
        self.assertEqual(review["sources"]["total"], 0)
        self.assertEqual(review["checksums"]["rows"][0]["before"], "a" * 64)
        links = review["relationships"]
        self.assertEqual([r["state"] for r in links["rows"]],
                         ["target_changed", "rewired", "consumer_changed"])
        self.assertEqual(len(links["rows"][1]["before"]), 2)
        text = self.cli(*REVIEW, "--review", "--root", "app", "--alias-sources", text=True)
        self.assertIn("input -> wire  [same IDs, different links]", text)
        self.assertIn("renderer -> output  [consumer IDs changed]", text)
        self.assertNotIn(".invalid", text)

    def test_duplicate_introduction_removal_and_change(self):
        def graph(*versions):
            records = [{"name": "demo", "version": "0.1.0"}]
            records.extend({"name": "a", "version": f"{n}.0.0"} for n in versions)
            return Lockfile({"package": records})

        for before, after, expected in [
            ([], [10, 2], "introduced"), ([1], [1, 2], "introduced"),
            ([1, 2], [1, 3], "changed"), ([1, 2], [1], "resolved"),
            ([1, 2], [], "removed"),
        ]:
            data = diff(graph(*before), graph(*after), None, None, review=True)
            row, = data["review"]["duplicates"]["rows"]
            self.assertEqual(row["state"], expected)
            self.assertEqual(row["after"], [f"{n}.0.0" for n in sorted(after)])

    def test_no_changes_and_invalid_combinations(self):
        data = self.cli(BEFORE, BEFORE, "--review", "--exit-code")
        self.assertFalse(data["changed"])
        self.assertEqual(data["review"]["relationships"]["total"], 0)
        self.assertEqual(data["review"]["limit"], 20)
        for flags in [("--limit", "2"), ("--review", "--summary"),
                      ("--review", "--limit", "0"), ("--review", "--limit", "-1")]:
            with self.subTest(flags=flags):
                self.assertTrue(self.cli(BEFORE, AFTER, *flags, code=2))
